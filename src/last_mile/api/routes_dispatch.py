"""Dispatcher and courier driver REST endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from last_mile.api.dependencies import (
    build_route_service,
    build_tracking_service,
    get_app_settings,
    get_db_session,
)
from last_mile.api.schemas import (
    CreateManifestRequest,
    OptimizationResponse,
    OptimizedStopResponse,
    ParcelQrCodeResponse,
    ParcelSummaryResponse,
    ReportDelayRequest,
    ReportDelayResponse,
    RouteResponse,
    RouteTelemetryResponse,
    TransitionParcelRequest,
    TransitionParcelResponse,
    VerifyQrDeliveryRequest,
)
from last_mile.config import Settings
from last_mile.services.qr_renderer import render_qr_svg
from last_mile.services.route_service import (
    CreateManifestInput,
    NewParcelInput,
    NewParcelItemInput,
)

router = APIRouter(prefix="/api/v1", tags=["Dispatch & Driver"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]


@router.post(
    "/routes",
    response_model=RouteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_manifest(
    payload: CreateManifestRequest,
    session: DbSessionDep,
    settings: SettingsDep,
) -> RouteResponse:
    """Create a new courier delivery manifest with initial parcels."""
    service = build_route_service(session, settings)
    manifest_input = CreateManifestInput(
        code=payload.code,
        depot_name=payload.depot_name,
        depot_lat=payload.depot_lat,
        depot_lon=payload.depot_lon,
        departure_at=payload.departure_at,
        driver_name=payload.driver_name,
        vehicle_id=payload.vehicle_id,
        avg_speed_kmh=payload.avg_speed_kmh,
        stop_dwell_minutes=payload.stop_dwell_minutes,
        parcels=tuple(
            NewParcelInput(
                external_ref=item.external_ref,
                recipient_name=item.recipient_name,
                address_line=item.address_line,
                suburb=item.suburb,
                delivery_lat=item.delivery_lat,
                delivery_lon=item.delivery_lon,
                window_start=item.window_start,
                window_end=item.window_end,
                items=tuple(
                    NewParcelItemInput(
                        sku=line.sku,
                        name=line.name,
                        quantity=line.quantity,
                    )
                    for line in item.items
                ),
            )
            for item in payload.parcels
        ),
    )
    route = service.create_manifest(manifest_input)
    return RouteResponse.model_validate(route)


@router.get("/routes", response_model=list[RouteResponse])
def list_routes(
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[RouteResponse]:
    """List all delivery manifests."""
    service = build_route_service(session, settings)
    routes = service.list_routes()
    return [RouteResponse.model_validate(r) for r in routes]


@router.post("/routes/{route_id}/optimize", response_model=OptimizationResponse)
def optimize_route_manifest(
    route_id: UUID,
    session: DbSessionDep,
    settings: SettingsDep,
) -> OptimizationResponse:
    """Run Nearest-Neighbor + 2-opt optimization on a manifest."""
    service = build_route_service(session, settings)
    route, plan = service.optimize_manifest(route_id)
    parcel_lookup = {str(p.id): p for p in route.parcels}
    return OptimizationResponse(
        route_id=route.id,
        code=route.code,
        status=route.status,
        unoptimized_distance_km=plan.unoptimized_distance_km,
        optimized_distance_km=plan.optimized_distance_km,
        distance_saved_km=plan.distance_saved_km,
        estimated_minutes_saved=plan.estimated_minutes_saved,
        total_travel_minutes=plan.total_travel_minutes,
        total_dwell_minutes=plan.total_dwell_minutes,
        ordered_stops=[
            OptimizedStopResponse(
                parcel_id=parcel_lookup[s.stop_id].id,
                external_ref=parcel_lookup[s.stop_id].external_ref,
                stop_sequence=s.stop_sequence,
                leg_distance_km=s.leg_distance_km,
                cumulative_distance_km=s.cumulative_distance_km,
                estimated_arrival_at=s.estimated_arrival_at,
                eta_earliest=s.eta_earliest,
                eta_latest=s.eta_latest,
                meets_time_window=s.meets_time_window,
            )
            for s in plan.ordered_stops
        ],
    )


@router.post("/routes/{route_id}/dispatch", response_model=RouteResponse)
def dispatch_route_manifest(
    route_id: UUID,
    session: DbSessionDep,
    settings: SettingsDep,
) -> RouteResponse:
    """Dispatch a manifest, advancing parcels to OUT_FOR_DELIVERY and stop 1 to NEXT_STOP."""
    service = build_route_service(session, settings)
    route = service.dispatch_route(route_id)
    return RouteResponse.model_validate(route)


@router.get("/routes/{route_id}/telemetry", response_model=RouteTelemetryResponse)
def get_route_telemetry(
    route_id: UUID,
    session: DbSessionDep,
    settings: SettingsDep,
) -> RouteTelemetryResponse:
    """Inspect route optimization metrics, progress counts, and ordered stops."""
    service = build_route_service(session, settings)
    telemetry = service.get_telemetry(route_id)
    return RouteTelemetryResponse(
        route=RouteResponse.model_validate(telemetry.route),
        total_stops=telemetry.total_stops,
        completed_stops=telemetry.completed_stops,
        failed_stops=telemetry.failed_stops,
        remaining_stops=telemetry.remaining_stops,
        reviewed_count=telemetry.reviewed_count,
        flagged_issue_count=telemetry.flagged_issue_count,
        distance_saved_km=telemetry.distance_saved_km,
        next_stop=(
            ParcelSummaryResponse.model_validate(telemetry.next_stop_parcel)
            if telemetry.next_stop_parcel is not None
            else None
        ),
        ordered_parcels=[
            ParcelSummaryResponse.model_validate(p) for p in telemetry.ordered_parcels
        ],
    )


@router.post("/routes/{route_id}/delay", response_model=ReportDelayResponse)
def report_route_delay(
    route_id: UUID,
    payload: ReportDelayRequest,
    session: DbSessionDep,
    settings: SettingsDep,
) -> ReportDelayResponse:
    """Report a courier delay and dynamically shift live ETA windows for remaining stops."""
    service = build_tracking_service(session, settings)
    route, updated = service.report_delay(
        route_id=route_id,
        delay_minutes=payload.delay_minutes,
        actor=payload.actor,
        reason=payload.reason,
    )
    return ReportDelayResponse(
        route_id=route.id,
        code=route.code,
        total_delay_minutes=route.delay_minutes,
        updated_parcels=[ParcelSummaryResponse.model_validate(p) for p in updated],
    )


@router.get("/parcels/{parcel_id}/qr", response_model=ParcelQrCodeResponse)
def get_parcel_qr_code(
    parcel_id: UUID,
    session: DbSessionDep,
    settings: SettingsDep,
) -> ParcelQrCodeResponse:
    """Generate the package label QR payload and SVG markup for a parcel."""
    service = build_tracking_service(session, settings)
    parcel, qr_payload = service.get_parcel_qr_payload(parcel_id)
    return ParcelQrCodeResponse(
        parcel_id=parcel.id,
        external_ref=parcel.external_ref,
        qr_payload=qr_payload,
        svg_markup=render_qr_svg(qr_payload),
    )


@router.get("/parcels/{parcel_id}/qr.svg")
def get_parcel_qr_svg(
    parcel_id: UUID,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Response:
    """Return the package's scannable QR code as an SVG image."""
    service = build_tracking_service(session, settings)
    _, qr_payload = service.get_parcel_qr_payload(parcel_id)
    return Response(content=render_qr_svg(qr_payload), media_type="image/svg+xml")


@router.post("/parcels/{parcel_id}/verify-qr", response_model=TransitionParcelResponse)
def verify_parcel_qr_and_deliver(
    parcel_id: UUID,
    payload: VerifyQrDeliveryRequest,
    session: DbSessionDep,
    settings: SettingsDep,
) -> TransitionParcelResponse:
    """Verify the scanned package QR code and mark the parcel DELIVERED with ETA cascade."""
    service = build_tracking_service(session, settings)
    result = service.verify_qr_and_deliver(
        parcel_id=parcel_id,
        scanned_qr_payload=payload.qr_payload,
        actor=payload.actor,
        note=payload.note,
    )
    return TransitionParcelResponse(
        parcel=ParcelSummaryResponse.model_validate(result.parcel),
        promoted_next_parcel=(
            ParcelSummaryResponse.model_validate(result.promoted_next_parcel)
            if result.promoted_next_parcel is not None
            else None
        ),
        route_status=result.route.status,
        remaining_stop_count=len(result.remaining_parcels),
    )


@router.post("/parcels/{parcel_id}/transition", response_model=TransitionParcelResponse)
def transition_parcel(
    parcel_id: UUID,
    payload: TransitionParcelRequest,
    session: DbSessionDep,
    settings: SettingsDep,
) -> TransitionParcelResponse:
    """Advance a parcel state and cascade NEXT_STOP + live ETAs on completion."""
    service = build_tracking_service(session, settings)
    result = service.transition_parcel_status(
        parcel_id=parcel_id,
        target_status=payload.target_status,
        actor=payload.actor,
        note=payload.note,
        failure_reason=payload.failure_reason,
    )
    return TransitionParcelResponse(
        parcel=ParcelSummaryResponse.model_validate(result.parcel),
        promoted_next_parcel=(
            ParcelSummaryResponse.model_validate(result.promoted_next_parcel)
            if result.promoted_next_parcel is not None
            else None
        ),
        route_status=result.route.status,
        remaining_stop_count=len(result.remaining_parcels),
    )
