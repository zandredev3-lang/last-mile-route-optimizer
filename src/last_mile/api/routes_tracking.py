"""Public recipient tracking, QR image, and post-delivery review REST endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from last_mile.api.dependencies import (
    build_tracking_service,
    get_app_settings,
    get_db_session,
)
from last_mile.api.schemas import (
    PublicParcelItemResponse,
    PublicReviewResponse,
    PublicTrackingEventResponse,
    PublicTrackingResponse,
    SubmitDeliveryReviewRequest,
)
from last_mile.config import Settings
from last_mile.services.qr_renderer import render_qr_svg
from last_mile.services.tracking_service import ItemCheckInput, PublicTrackingView

router = APIRouter(prefix="/api/v1", tags=["Public Tracking"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def _to_public_response(view: PublicTrackingView) -> PublicTrackingResponse:
    return PublicTrackingResponse(
        tracking_token=view.tracking_token,
        external_ref=view.external_ref,
        status=view.status,
        suburb=view.suburb,
        route_code=view.route_code,
        route_status=view.route_status,
        queue_number=view.queue_number,
        driver_current_stop_number=view.driver_current_stop_number,
        stops_away=view.stops_away,
        completed_stops_on_route=view.completed_stops_on_route,
        total_stops_on_route=view.total_stops_on_route,
        eta_earliest=view.eta_earliest,
        eta_latest=view.eta_latest,
        delay_minutes=view.delay_minutes,
        approximate_driver_progress=view.approximate_driver_progress,
        qr_payload=view.qr_payload,
        qr_svg_url=view.qr_svg_url,
        qr_verified=view.qr_verified,
        qr_verified_at=view.qr_verified_at,
        items=[
            PublicParcelItemResponse(
                id=item.id,
                sku=item.sku,
                name=item.name,
                quantity=item.quantity,
                verified_present=item.verified_present,
            )
            for item in view.items
        ],
        review_available=view.review_available,
        review=(
            PublicReviewResponse(
                id=view.review.id,
                condition_rating=view.review.condition_rating,
                star_rating=view.review.star_rating,
                all_items_present=view.review.all_items_present,
                comment=view.review.comment,
                submitted_at=view.review.submitted_at,
            )
            if view.review is not None
            else None
        ),
        events=[
            PublicTrackingEventResponse(
                status=ev.status,
                occurred_at=ev.occurred_at,
                note=ev.note,
            )
            for ev in view.events
        ],
    )


@router.get("/track/{tracking_token}", response_model=PublicTrackingResponse)
def track_parcel(
    tracking_token: str,
    session: DbSessionDep,
    settings: SettingsDep,
) -> PublicTrackingResponse:
    """Lookup live queue position, ETA, QR code, items, and timeline by token."""
    service = build_tracking_service(session, settings)
    return _to_public_response(service.get_public_tracking(tracking_token))


@router.get("/track/{tracking_token}/qr.svg")
def track_parcel_qr_svg(
    tracking_token: str,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Response:
    """Return the recipient's scannable package QR code SVG image."""
    service = build_tracking_service(session, settings)
    _, qr_payload = service.get_tracking_qr_payload(tracking_token)
    return Response(content=render_qr_svg(qr_payload), media_type="image/svg+xml")


@router.post(
    "/track/{tracking_token}/review",
    response_model=PublicTrackingResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_parcel_review(
    tracking_token: str,
    payload: SubmitDeliveryReviewRequest,
    session: DbSessionDep,
    settings: SettingsDep,
) -> PublicTrackingResponse:
    """Submit a post-delivery package arrival condition and ordered-items review."""
    service = build_tracking_service(session, settings)
    view = service.submit_delivery_review(
        tracking_token=tracking_token,
        condition_rating=payload.condition_rating,
        star_rating=payload.star_rating,
        item_checks=[
            ItemCheckInput(item_id=c.item_id, verified_present=c.verified_present)
            for c in payload.item_checks
        ],
        comment=payload.comment,
    )
    return _to_public_response(view)
