"""Tracking, QR handoff verification, ETA cascade, and post-delivery review service."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from last_mile.domain.enums import PackageCondition, ParcelStatus, RouteStatus
from last_mile.domain.exceptions import (
    DomainValidationError,
    EntityNotFoundError,
    ReviewNotAllowedError,
)
from last_mile.domain.optimizer import DeliveryStop, GeoPoint, compute_eta_schedule
from last_mile.domain.qr import build_qr_payload, verify_qr_payload
from last_mile.domain.state_machine import is_terminal_status, validate_transition
from last_mile.repositories.models import Parcel, ParcelEvent, ParcelReview, Route, utc_now
from last_mile.repositories.parcel_repository import ParcelRepository
from last_mile.repositories.route_repository import RouteRepository


@dataclass(frozen=True, slots=True)
class StopTransitionResult:
    """Result returned after advancing a parcel stop state."""

    parcel: Parcel
    promoted_next_parcel: Parcel | None
    remaining_parcels: tuple[Parcel, ...]
    route: Route


@dataclass(frozen=True, slots=True)
class PublicEventItem:
    """Sanitized event item safe for public recipient display."""

    status: ParcelStatus
    occurred_at: datetime
    note: str | None


@dataclass(frozen=True, slots=True)
class PublicParcelItem:
    """Ordered item packed inside the recipient's own parcel."""

    id: UUID
    sku: str
    name: str
    quantity: int
    verified_present: bool | None


@dataclass(frozen=True, slots=True)
class PublicReviewView:
    """Submitted post-delivery arrival condition and item-completeness review."""

    id: UUID
    condition_rating: PackageCondition
    star_rating: int
    all_items_present: bool
    comment: str | None
    submitted_at: datetime


@dataclass(frozen=True, slots=True)
class ItemCheckInput:
    """Recipient confirmation for whether an ordered item arrived in the package."""

    item_id: UUID
    verified_present: bool


@dataclass(frozen=True, slots=True)
class PublicTrackingView:
    """PII-safe tracking projection returned for a recipient's tracking token."""

    tracking_token: str
    external_ref: str
    status: ParcelStatus
    suburb: str
    route_code: str
    route_status: RouteStatus
    queue_number: int
    driver_current_stop_number: int | None
    stops_away: int
    completed_stops_on_route: int
    total_stops_on_route: int
    eta_earliest: datetime | None
    eta_latest: datetime | None
    delay_minutes: float
    approximate_driver_progress: str
    qr_payload: str
    qr_svg_url: str
    qr_verified: bool
    qr_verified_at: datetime | None
    items: tuple[PublicParcelItem, ...]
    review_available: bool
    review: PublicReviewView | None
    events: tuple[PublicEventItem, ...]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class TrackingService:
    """Handles state transitions, QR handoff verification, ETA cascades, and reviews."""

    def __init__(
        self,
        session: Session,
        *,
        eta_half_width_minutes: float = 7.5,
    ) -> None:
        self._session = session
        self._parcels = ParcelRepository(session)
        self._routes = RouteRepository(session)
        self._eta_half_width_minutes = eta_half_width_minutes

    def transition_parcel_status(
        self,
        parcel_id: UUID,
        target_status: ParcelStatus,
        *,
        actor: str = "driver",
        note: str | None = None,
        failure_reason: str | None = None,
        occurred_at: datetime | None = None,
    ) -> StopTransitionResult:
        """Validate and apply a state transition, triggering dynamic ETA cascade if terminal."""
        parcel = self._parcels.get_by_id(parcel_id)
        if parcel is None:
            raise EntityNotFoundError("Parcel", str(parcel_id))

        route = self._routes.get_by_id(parcel.route_id)
        if route is None:
            raise EntityNotFoundError("Route", str(parcel.route_id))

        event_time = _ensure_utc(occurred_at) if occurred_at is not None else utc_now()
        previous_status = parcel.status
        validate_transition(previous_status, target_status, parcel_id=str(parcel.id))

        parcel.status = target_status
        if target_status == ParcelStatus.DELIVERED:
            parcel.delivered_at = event_time
        elif target_status == ParcelStatus.FAILED_ATTEMPT:
            parcel.failure_reason = failure_reason or note

        self._parcels.add_event(
            ParcelEvent(
                parcel_id=parcel.id,
                route_id=route.id,
                from_status=previous_status,
                to_status=target_status,
                actor=actor.strip() or "driver",
                note=note,
                occurred_at=event_time,
            )
        )

        promoted: Parcel | None = None
        remaining: list[Parcel] = []

        if target_status in (ParcelStatus.DELIVERED, ParcelStatus.FAILED_ATTEMPT):
            promoted, remaining = self._cascade_after_stop_completion(
                route=route,
                completed_parcel=parcel,
                event_time=event_time,
            )
        else:
            if target_status in (
                ParcelStatus.OUT_FOR_DELIVERY,
                ParcelStatus.NEXT_STOP,
            ) and route.status in (RouteStatus.PLANNED, RouteStatus.OPTIMIZED):
                route.status = RouteStatus.IN_PROGRESS
            remaining = [
                p for p in self._parcels.list_by_route(route.id) if not is_terminal_status(p.status)
            ]

        self._parcels.flush()
        return StopTransitionResult(
            parcel=parcel,
            promoted_next_parcel=promoted,
            remaining_parcels=tuple(remaining),
            route=route,
        )

    def verify_qr_and_deliver(
        self,
        parcel_id: UUID,
        scanned_qr_payload: str,
        *,
        actor: str = "driver",
        note: str | None = None,
        occurred_at: datetime | None = None,
    ) -> StopTransitionResult:
        """Verify the recipient/package QR code and mark the parcel DELIVERED."""
        parcel = self._parcels.get_by_id(parcel_id)
        if parcel is None:
            raise EntityNotFoundError("Parcel", str(parcel_id))

        # Validate state machine legality first (e.g. must be NEXT_STOP)
        validate_transition(parcel.status, ParcelStatus.DELIVERED, parcel_id=str(parcel.id))

        # Verify scanned QR payload matches this exact parcel in constant time
        verify_qr_payload(
            expected_parcel_id=str(parcel.id),
            expected_secret=parcel.qr_secret,
            scanned_payload=scanned_qr_payload,
        )

        event_time = _ensure_utc(occurred_at) if occurred_at is not None else utc_now()
        parcel.qr_verified_at = event_time
        audit_note = "Verified via QR scan"
        if note and note.strip():
            audit_note = f"{audit_note}: {note.strip()}"

        return self.transition_parcel_status(
            parcel_id=parcel.id,
            target_status=ParcelStatus.DELIVERED,
            actor=actor,
            note=audit_note[:255],
            occurred_at=event_time,
        )

    def get_parcel_qr_payload(self, parcel_id: UUID) -> tuple[Parcel, str]:
        """Return a parcel and its canonical QR verification payload."""
        parcel = self._parcels.get_by_id(parcel_id)
        if parcel is None:
            raise EntityNotFoundError("Parcel", str(parcel_id))
        return parcel, build_qr_payload(str(parcel.id), parcel.qr_secret)

    def get_tracking_qr_payload(self, tracking_token: str) -> tuple[Parcel, str]:
        """Return a recipient's parcel and QR payload using their secret tracking token."""
        parcel = self._parcels.get_by_tracking_token(tracking_token)
        if parcel is None:
            raise EntityNotFoundError("TrackingToken", tracking_token)
        return parcel, build_qr_payload(str(parcel.id), parcel.qr_secret)

    def report_delay(
        self,
        route_id: UUID,
        delay_minutes: float,
        *,
        actor: str = "driver",
        reason: str | None = None,
    ) -> tuple[Route, tuple[Parcel, ...]]:
        """Apply an operational delay to a route and shift live ETAs for remaining stops."""
        del actor, reason
        if delay_minutes <= 0.0:
            raise DomainValidationError("delay_minutes must be greater than 0.")

        route = self._routes.get_by_id(route_id)
        if route is None:
            raise EntityNotFoundError("Route", str(route_id))
        if route.status == RouteStatus.COMPLETED:
            raise DomainValidationError(f"Route '{route.code}' is already completed.")

        route.delay_minutes = round(route.delay_minutes + delay_minutes, 2)
        ordered = self._parcels.list_by_route(route.id)
        remaining = [p for p in ordered if not is_terminal_status(p.status)]

        if not remaining:
            self._routes.flush()
            return route, ()

        delay_delta = timedelta(minutes=delay_minutes)
        if all(p.eta_earliest is not None and p.eta_latest is not None for p in remaining):
            for parcel in remaining:
                assert parcel.eta_earliest is not None
                assert parcel.eta_latest is not None
                parcel.eta_earliest = _ensure_utc(parcel.eta_earliest) + delay_delta
                parcel.eta_latest = _ensure_utc(parcel.eta_latest) + delay_delta
        else:
            self._recalculate_remaining_etas(
                route=route,
                anchor_coord=GeoPoint(lat=route.depot_lat, lon=route.depot_lon),
                anchor_time=_ensure_utc(route.departure_at),
                remaining=remaining,
                delay_minutes=route.delay_minutes,
            )

        self._routes.flush()
        return route, tuple(remaining)

    def submit_delivery_review(
        self,
        tracking_token: str,
        *,
        condition_rating: PackageCondition,
        star_rating: int,
        item_checks: Sequence[ItemCheckInput] = (),
        comment: str | None = None,
    ) -> PublicTrackingView:
        """Persist a recipient's post-delivery arrival condition & item-completeness review."""
        parcel = self._parcels.get_by_tracking_token(tracking_token)
        if parcel is None:
            raise EntityNotFoundError("TrackingToken", tracking_token)

        if parcel.status != ParcelStatus.DELIVERED:
            raise ReviewNotAllowedError(
                f"Review cannot be submitted while parcel status is '{parcel.status.value}'. "
                "Reviews open once the parcel is DELIVERED."
            )
        if parcel.review is not None:
            raise ReviewNotAllowedError("A delivery review has already been submitted.")
        if not (1 <= star_rating <= 5):
            raise DomainValidationError("star_rating must be between 1 and 5.")

        item_map = {item.id: item for item in parcel.items}
        for check in item_checks:
            if check.item_id not in item_map:
                raise DomainValidationError(
                    f"Item '{check.item_id}' does not belong to parcel '{parcel.external_ref}'."
                )
            item_map[check.item_id].verified_present = check.verified_present

        # Default unchecked items to False if the recipient submitted partial checks
        if item_checks:
            for item in parcel.items:
                if item.verified_present is None:
                    item.verified_present = False
            all_present = all(item.verified_present is True for item in parcel.items)
        else:
            all_present = all(item.verified_present is not False for item in parcel.items)

        review = ParcelReview(
            id=uuid4(),
            parcel_id=parcel.id,
            condition_rating=condition_rating,
            star_rating=star_rating,
            all_items_present=all_present,
            comment=comment.strip() if comment and comment.strip() else None,
            submitted_at=utc_now(),
        )
        parcel.review = review
        self._parcels.flush()
        return self.get_public_tracking(tracking_token)

    def get_public_tracking(self, tracking_token: str) -> PublicTrackingView:
        """Return privacy-safe, queue-numbered tracking info with zero sibling PII."""
        parcel = self._parcels.get_by_tracking_token(tracking_token)
        if parcel is None:
            raise EntityNotFoundError("TrackingToken", tracking_token)

        route = parcel.route
        ordered = self._parcels.list_by_route(route.id)
        total_stops = len(ordered)
        completed_stops = sum(1 for p in ordered if is_terminal_status(p.status))

        queue_number = (
            parcel.stop_sequence
            if parcel.stop_sequence is not None
            else ordered.index(parcel) + 1
        )
        active_next_parcel = next(
            (p for p in ordered if p.status == ParcelStatus.NEXT_STOP),
            None,
        )
        driver_current_stop_number: int | None = None
        if active_next_parcel is not None:
            driver_current_stop_number = (
                active_next_parcel.stop_sequence
                if active_next_parcel.stop_sequence is not None
                else ordered.index(active_next_parcel) + 1
            )

        if is_terminal_status(parcel.status) or parcel.status == ParcelStatus.NEXT_STOP:
            stops_away = 0
        else:
            stops_away = sum(
                1
                for idx, p in enumerate(ordered, start=1)
                if not is_terminal_status(p.status)
                and p.id != parcel.id
                and (p.stop_sequence if p.stop_sequence is not None else idx) < queue_number
            )

        if parcel.status == ParcelStatus.DELIVERED:
            progress = f"Delivered (Queue #{queue_number} of {total_stops})"
        elif parcel.status == ParcelStatus.FAILED_ATTEMPT:
            progress = f"Delivery attempted (Queue #{queue_number} of {total_stops})"
        elif parcel.status == ParcelStatus.NEXT_STOP:
            progress = (
                f"Driver is headed to your stop now (Queue #{queue_number} of {total_stops})"
            )
        elif driver_current_stop_number is not None:
            progress = (
                f"Driver is currently headed toward stop #{driver_current_stop_number} "
                f"of {total_stops}"
            )
        elif route.status == RouteStatus.OPTIMIZED:
            progress = f"Queued as stop #{queue_number} of {total_stops} — awaiting dispatch"
        else:
            progress = f"Scheduled at depot (Queue #{queue_number} of {total_stops})"

        safe_events = tuple(
            PublicEventItem(
                status=ev.to_status,
                occurred_at=_ensure_utc(ev.occurred_at),
                note=ev.note,
            )
            for ev in sorted(parcel.events, key=lambda e: e.occurred_at)
        )
        safe_items = tuple(
            PublicParcelItem(
                id=item.id,
                sku=item.sku,
                name=item.name,
                quantity=item.quantity,
                verified_present=item.verified_present,
            )
            for item in parcel.items
        )
        review_view: PublicReviewView | None = None
        if parcel.review is not None:
            review_view = PublicReviewView(
                id=parcel.review.id,
                condition_rating=parcel.review.condition_rating,
                star_rating=parcel.review.star_rating,
                all_items_present=parcel.review.all_items_present,
                comment=parcel.review.comment,
                submitted_at=_ensure_utc(parcel.review.submitted_at),
            )

        return PublicTrackingView(
            tracking_token=parcel.tracking_token,
            external_ref=parcel.external_ref,
            status=parcel.status,
            suburb=parcel.suburb,
            route_code=route.code,
            route_status=route.status,
            queue_number=queue_number,
            driver_current_stop_number=driver_current_stop_number,
            stops_away=stops_away,
            completed_stops_on_route=completed_stops,
            total_stops_on_route=total_stops,
            eta_earliest=_ensure_utc(parcel.eta_earliest) if parcel.eta_earliest else None,
            eta_latest=_ensure_utc(parcel.eta_latest) if parcel.eta_latest else None,
            delay_minutes=route.delay_minutes,
            approximate_driver_progress=progress,
            qr_payload=build_qr_payload(str(parcel.id), parcel.qr_secret),
            qr_svg_url=f"/api/v1/track/{parcel.tracking_token}/qr.svg",
            qr_verified=parcel.qr_verified_at is not None,
            qr_verified_at=(
                _ensure_utc(parcel.qr_verified_at) if parcel.qr_verified_at else None
            ),
            items=safe_items,
            review_available=(parcel.status == ParcelStatus.DELIVERED and parcel.review is None),
            review=review_view,
            events=safe_events,
        )

    def _cascade_after_stop_completion(
        self,
        *,
        route: Route,
        completed_parcel: Parcel,
        event_time: datetime,
    ) -> tuple[Parcel | None, list[Parcel]]:
        ordered = self._parcels.list_by_route(route.id)
        remaining = [p for p in ordered if not is_terminal_status(p.status)]

        if not remaining:
            route.status = RouteStatus.COMPLETED
            return None, []

        promoted: Parcel | None = None
        next_parcel = remaining[0]
        if next_parcel.status == ParcelStatus.OUT_FOR_DELIVERY:
            validate_transition(
                next_parcel.status,
                ParcelStatus.NEXT_STOP,
                parcel_id=str(next_parcel.id),
            )
            next_parcel.status = ParcelStatus.NEXT_STOP
            self._parcels.add_event(
                ParcelEvent(
                    parcel_id=next_parcel.id,
                    route_id=route.id,
                    from_status=ParcelStatus.OUT_FOR_DELIVERY,
                    to_status=ParcelStatus.NEXT_STOP,
                    actor="system",
                    note="Auto-promoted to NEXT_STOP",
                    occurred_at=event_time,
                )
            )
            promoted = next_parcel

        anchor_time = max(event_time, _ensure_utc(route.departure_at))
        anchor_coord = GeoPoint(
            lat=completed_parcel.delivery_lat,
            lon=completed_parcel.delivery_lon,
        )
        self._recalculate_remaining_etas(
            route=route,
            anchor_coord=anchor_coord,
            anchor_time=anchor_time,
            remaining=remaining,
            delay_minutes=0.0,
        )
        return promoted, remaining

    def _recalculate_remaining_etas(
        self,
        *,
        route: Route,
        anchor_coord: GeoPoint,
        anchor_time: datetime,
        remaining: list[Parcel],
        delay_minutes: float,
    ) -> None:
        parcel_by_id = {str(p.id): p for p in remaining}
        stops = [
            DeliveryStop(
                stop_id=str(p.id),
                coord=GeoPoint(lat=p.delivery_lat, lon=p.delivery_lon),
                window_start=_ensure_utc(p.window_start) if p.window_start else None,
                window_end=_ensure_utc(p.window_end) if p.window_end else None,
            )
            for p in remaining
        ]
        schedule = compute_eta_schedule(
            anchor_coord=anchor_coord,
            anchor_time=anchor_time,
            stops=stops,
            avg_speed_kmh=route.avg_speed_kmh,
            stop_dwell_minutes=route.stop_dwell_minutes,
            eta_half_width_minutes=self._eta_half_width_minutes,
            delay_minutes=delay_minutes,
        )
        for item in schedule:
            target = parcel_by_id[item.stop_id]
            target.eta_earliest = item.eta_earliest
            target.eta_latest = item.eta_latest
