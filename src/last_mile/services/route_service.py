"""Use-case orchestration for route manifests, optimization, dispatch, and telemetry."""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from last_mile.domain.enums import PackageCondition, ParcelStatus, RouteStatus
from last_mile.domain.exceptions import DomainValidationError, EntityNotFoundError
from last_mile.domain.optimizer import (
    DeliveryStop,
    GeoPoint,
    OptimizedRoutePlan,
    optimize_route,
)
from last_mile.domain.qr import generate_qr_secret
from last_mile.domain.state_machine import is_terminal_status, validate_transition
from last_mile.repositories.models import Parcel, ParcelEvent, ParcelItem, Route, utc_now
from last_mile.repositories.parcel_repository import ParcelRepository
from last_mile.repositories.route_repository import RouteRepository


@dataclass(frozen=True, slots=True)
class NewParcelItemInput:
    """Ordered line item packed inside a parcel."""

    sku: str
    name: str
    quantity: int = 1


@dataclass(frozen=True, slots=True)
class NewParcelInput:
    """Input payload for adding a parcel to a new manifest."""

    external_ref: str
    recipient_name: str
    address_line: str
    suburb: str
    delivery_lat: float
    delivery_lon: float
    window_start: datetime | None = None
    window_end: datetime | None = None
    items: tuple[NewParcelItemInput, ...] = ()


@dataclass(frozen=True, slots=True)
class CreateManifestInput:
    """Validated input for creating a courier route manifest."""

    code: str
    depot_name: str
    depot_lat: float
    depot_lon: float
    departure_at: datetime
    driver_name: str | None = None
    vehicle_id: str | None = None
    avg_speed_kmh: float = 35.0
    stop_dwell_minutes: float = 4.0
    parcels: tuple[NewParcelInput, ...] = ()


@dataclass(frozen=True, slots=True)
class RouteTelemetry:
    """Operational summary and stop breakdown for dispatchers and drivers."""

    route: Route
    total_stops: int
    completed_stops: int
    failed_stops: int
    remaining_stops: int
    reviewed_count: int
    flagged_issue_count: int
    distance_saved_km: float | None
    next_stop_parcel: Parcel | None
    ordered_parcels: tuple[Parcel, ...]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _generate_tracking_token() -> str:
    return secrets.token_urlsafe(24)


class RouteService:
    """Coordinates manifest creation, route optimization, dispatch, and telemetry."""

    def __init__(
        self,
        session: Session,
        *,
        eta_half_width_minutes: float = 7.5,
    ) -> None:
        self._session = session
        self._routes = RouteRepository(session)
        self._parcels = ParcelRepository(session)
        self._eta_half_width_minutes = eta_half_width_minutes

    def create_manifest(
        self,
        payload: CreateManifestInput,
        *,
        actor: str = "dispatcher",
    ) -> Route:
        """Create a new delivery manifest and manifest all initial parcels."""
        code = payload.code.strip()
        if not code:
            raise DomainValidationError("Route code must not be empty.")
        if self._routes.get_by_code(code) is not None:
            raise DomainValidationError(f"Route with code '{code}' already exists.")

        GeoPoint(lat=payload.depot_lat, lon=payload.depot_lon)
        if payload.avg_speed_kmh <= 0.0:
            raise DomainValidationError("avg_speed_kmh must be greater than 0.")
        if payload.stop_dwell_minutes < 0.0:
            raise DomainValidationError("stop_dwell_minutes must be non-negative.")

        seen_refs: set[str] = set()
        for item in payload.parcels:
            ref = item.external_ref.strip()
            if not ref:
                raise DomainValidationError("Parcel external_ref must not be empty.")
            if ref in seen_refs:
                raise DomainValidationError(f"Duplicate external_ref '{ref}' in manifest.")
            seen_refs.add(ref)
            DeliveryStop(
                stop_id=ref,
                coord=GeoPoint(lat=item.delivery_lat, lon=item.delivery_lon),
                window_start=_ensure_utc(item.window_start) if item.window_start else None,
                window_end=_ensure_utc(item.window_end) if item.window_end else None,
            )
            for line_item in item.items:
                if not line_item.sku.strip() or not line_item.name.strip():
                    raise DomainValidationError("Parcel item sku and name must not be empty.")
                if line_item.quantity < 1:
                    raise DomainValidationError("Parcel item quantity must be >= 1.")

        now = utc_now()
        route_id = uuid4()
        route = Route(
            id=route_id,
            code=code,
            driver_name=payload.driver_name,
            vehicle_id=payload.vehicle_id,
            status=RouteStatus.PLANNED,
            depot_name=payload.depot_name.strip(),
            depot_lat=payload.depot_lat,
            depot_lon=payload.depot_lon,
            departure_at=_ensure_utc(payload.departure_at),
            avg_speed_kmh=payload.avg_speed_kmh,
            stop_dwell_minutes=payload.stop_dwell_minutes,
            delay_minutes=0.0,
        )

        for index, item in enumerate(payload.parcels, start=1):
            parcel_id = uuid4()
            parcel = Parcel(
                id=parcel_id,
                route_id=route_id,
                tracking_token=_generate_tracking_token(),
                qr_secret=generate_qr_secret(),
                external_ref=item.external_ref.strip(),
                recipient_name=item.recipient_name.strip(),
                address_line=item.address_line.strip(),
                suburb=item.suburb.strip(),
                delivery_lat=item.delivery_lat,
                delivery_lon=item.delivery_lon,
                window_start=_ensure_utc(item.window_start) if item.window_start else None,
                window_end=_ensure_utc(item.window_end) if item.window_end else None,
                status=ParcelStatus.MANIFESTED,
                stop_sequence=index,
            )
            for line_item in item.items:
                parcel.items.append(
                    ParcelItem(
                        id=uuid4(),
                        parcel_id=parcel_id,
                        sku=line_item.sku.strip(),
                        name=line_item.name.strip(),
                        quantity=line_item.quantity,
                    )
                )
            parcel.events.append(
                ParcelEvent(
                    route_id=route_id,
                    from_status=None,
                    to_status=ParcelStatus.MANIFESTED,
                    actor=actor,
                    note=f"Manifested on route {code}",
                    occurred_at=now,
                )
            )
            route.parcels.append(parcel)

        self._routes.add(route)
        return route

    def optimize_manifest(self, route_id: UUID) -> tuple[Route, OptimizedRoutePlan]:
        """Run NN + 2-opt route optimization and persist stop order, ETAs, and savings."""
        route = self._get_route_or_raise(route_id)
        if route.status in (RouteStatus.IN_PROGRESS, RouteStatus.COMPLETED):
            raise DomainValidationError(
                f"Cannot re-optimize route '{route.code}' while status is {route.status.value}."
            )

        parcels = self._parcels.list_by_route(route.id)
        parcel_by_id: dict[str, Parcel] = {str(parcel.id): parcel for parcel in parcels}
        stops = [
            DeliveryStop(
                stop_id=str(parcel.id),
                coord=GeoPoint(lat=parcel.delivery_lat, lon=parcel.delivery_lon),
                window_start=_ensure_utc(parcel.window_start) if parcel.window_start else None,
                window_end=_ensure_utc(parcel.window_end) if parcel.window_end else None,
            )
            for parcel in parcels
        ]

        plan = optimize_route(
            depot_coord=GeoPoint(lat=route.depot_lat, lon=route.depot_lon),
            departure_at=_ensure_utc(route.departure_at),
            stops=stops,
            avg_speed_kmh=route.avg_speed_kmh,
            stop_dwell_minutes=route.stop_dwell_minutes,
            eta_half_width_minutes=self._eta_half_width_minutes,
        )

        for scheduled in plan.ordered_stops:
            parcel = parcel_by_id[scheduled.stop_id]
            parcel.stop_sequence = scheduled.stop_sequence
            parcel.eta_earliest = scheduled.eta_earliest
            parcel.eta_latest = scheduled.eta_latest

        route.unoptimized_distance_km = plan.unoptimized_distance_km
        route.optimized_distance_km = plan.optimized_distance_km
        route.estimated_minutes_saved = plan.estimated_minutes_saved
        route.optimized_at = utc_now()
        route.status = RouteStatus.OPTIMIZED
        self._routes.flush()

        return route, plan

    def dispatch_route(self, route_id: UUID, *, actor: str = "dispatcher") -> Route:
        """Advance parcels through sorting to OUT_FOR_DELIVERY and promote stop 1 to NEXT_STOP."""
        route = self._get_route_or_raise(route_id)
        if route.status == RouteStatus.COMPLETED:
            raise DomainValidationError(f"Route '{route.code}' is already completed.")

        parcels = self._parcels.list_by_route(route.id)
        if not parcels:
            raise DomainValidationError(f"Route '{route.code}' has no parcels to dispatch.")

        if route.optimized_at is None:
            route, _ = self.optimize_manifest(route.id)
            parcels = self._parcels.list_by_route(route.id)

        now = utc_now()
        for parcel in parcels:
            if parcel.status == ParcelStatus.MANIFESTED:
                self._transition_parcel(
                    parcel,
                    ParcelStatus.SORTED,
                    actor=actor,
                    note="Sorted at depot",
                    occurred_at=now,
                )
            if parcel.status == ParcelStatus.SORTED:
                self._transition_parcel(
                    parcel,
                    ParcelStatus.OUT_FOR_DELIVERY,
                    actor=actor,
                    note="Loaded onto courier vehicle",
                    occurred_at=now,
                )

        # Promote first non-terminal stop if no stop is currently NEXT_STOP
        if not any(p.status == ParcelStatus.NEXT_STOP for p in parcels):
            first_pending = next((p for p in parcels if not is_terminal_status(p.status)), None)
            if first_pending is not None and first_pending.status == ParcelStatus.OUT_FOR_DELIVERY:
                self._transition_parcel(
                    first_pending,
                    ParcelStatus.NEXT_STOP,
                    actor=actor,
                    note="First stop dispatched as NEXT_STOP",
                    occurred_at=now,
                )

        route.status = RouteStatus.IN_PROGRESS
        self._routes.flush()
        return route

    def list_routes(self) -> Sequence[Route]:
        """List all manifests ordered by departure time."""
        return self._routes.list_all()

    def get_telemetry(self, route_id: UUID) -> RouteTelemetry:
        """Return live telemetry, optimization savings, and ordered stops for a route."""
        route = self._get_route_or_raise(route_id)
        ordered = tuple(self._parcels.list_by_route(route.id))
        completed = sum(1 for p in ordered if p.status == ParcelStatus.DELIVERED)
        failed = sum(1 for p in ordered if p.status == ParcelStatus.FAILED_ATTEMPT)
        remaining = sum(1 for p in ordered if not is_terminal_status(p.status))
        reviewed_count = sum(1 for p in ordered if p.review is not None)
        flagged_issue_count = sum(
            1
            for p in ordered
            if p.review is not None
            and (
                not p.review.all_items_present
                or p.review.condition_rating != PackageCondition.INTACT
            )
        )
        next_stop = next((p for p in ordered if p.status == ParcelStatus.NEXT_STOP), None)

        distance_saved: float | None = None
        if (
            route.unoptimized_distance_km is not None
            and route.optimized_distance_km is not None
        ):
            distance_saved = round(
                max(0.0, route.unoptimized_distance_km - route.optimized_distance_km),
                4,
            )

        return RouteTelemetry(
            route=route,
            total_stops=len(ordered),
            completed_stops=completed,
            failed_stops=failed,
            remaining_stops=remaining,
            reviewed_count=reviewed_count,
            flagged_issue_count=flagged_issue_count,
            distance_saved_km=distance_saved,
            next_stop_parcel=next_stop,
            ordered_parcels=ordered,
        )

    def _get_route_or_raise(self, route_id: UUID) -> Route:
        route = self._routes.get_by_id(route_id)
        if route is None:
            raise EntityNotFoundError("Route", str(route_id))
        return route

    def _transition_parcel(
        self,
        parcel: Parcel,
        target_status: ParcelStatus,
        *,
        actor: str,
        note: str | None,
        occurred_at: datetime,
    ) -> None:
        previous = parcel.status
        validate_transition(previous, target_status, parcel_id=str(parcel.id))
        parcel.status = target_status
        self._parcels.add_event(
            ParcelEvent(
                parcel_id=parcel.id,
                route_id=parcel.route_id,
                from_status=previous,
                to_status=target_status,
                actor=actor,
                note=note,
                occurred_at=occurred_at,
            )
        )
