"""Pydantic v2 request and response schemas for dispatcher, driver, and recipient APIs."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from last_mile.domain.enums import PackageCondition, ParcelStatus, RouteStatus


class ErrorResponse(BaseModel):
    """Structured JSON error payload."""

    model_config = ConfigDict(extra="forbid")

    error_code: str
    detail: str


class CreateParcelItemRequest(BaseModel):
    """Line item packed inside a manifested parcel."""

    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    quantity: int = Field(default=1, ge=1)


class CreateParcelRequest(BaseModel):
    """Incoming parcel stop definition inside a courier manifest."""

    model_config = ConfigDict(extra="forbid")

    external_ref: str = Field(min_length=1, max_length=64)
    recipient_name: str = Field(min_length=1, max_length=120)
    address_line: str = Field(min_length=1, max_length=255)
    suburb: str = Field(min_length=1, max_length=120)
    delivery_lat: float = Field(ge=-90.0, le=90.0)
    delivery_lon: float = Field(ge=-180.0, le=180.0)
    window_start: datetime | None = None
    window_end: datetime | None = None
    items: list[CreateParcelItemRequest] = Field(default_factory=list)


class CreateManifestRequest(BaseModel):
    """Request payload for creating a courier route manifest."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    depot_name: str = Field(min_length=1, max_length=120)
    depot_lat: float = Field(ge=-90.0, le=90.0)
    depot_lon: float = Field(ge=-180.0, le=180.0)
    departure_at: datetime
    driver_name: str | None = Field(default=None, max_length=120)
    vehicle_id: str | None = Field(default=None, max_length=64)
    avg_speed_kmh: float = Field(default=35.0, gt=0.0)
    stop_dwell_minutes: float = Field(default=4.0, ge=0.0)
    parcels: list[CreateParcelRequest] = Field(default_factory=list)


class ParcelItemSummaryResponse(BaseModel):
    """Ordered item packed inside a parcel."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sku: str
    name: str
    quantity: int
    verified_present: bool | None


class ParcelReviewSummaryResponse(BaseModel):
    """Submitted customer arrival review visible to the delivery company."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    condition_rating: PackageCondition
    star_rating: int
    all_items_present: bool
    comment: str | None
    submitted_at: datetime


class ParcelSummaryResponse(BaseModel):
    """Dispatcher/driver parcel view including coordinates, stop order, items, and review."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    route_id: UUID
    tracking_token: str
    external_ref: str
    recipient_name: str
    address_line: str
    suburb: str
    delivery_lat: float
    delivery_lon: float
    window_start: datetime | None
    window_end: datetime | None
    status: ParcelStatus
    stop_sequence: int | None
    eta_earliest: datetime | None
    eta_latest: datetime | None
    delivered_at: datetime | None
    qr_verified_at: datetime | None
    failure_reason: str | None
    items: list[ParcelItemSummaryResponse]
    review: ParcelReviewSummaryResponse | None = None


class RouteResponse(BaseModel):
    """Full route manifest response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    driver_name: str | None
    vehicle_id: str | None
    status: RouteStatus
    depot_name: str
    depot_lat: float
    depot_lon: float
    departure_at: datetime
    avg_speed_kmh: float
    stop_dwell_minutes: float
    delay_minutes: float
    unoptimized_distance_km: float | None
    optimized_distance_km: float | None
    estimated_minutes_saved: float | None
    optimized_at: datetime | None
    parcels: list[ParcelSummaryResponse]


class OptimizedStopResponse(BaseModel):
    """Per-stop leg telemetry returned immediately after route optimization."""

    parcel_id: UUID
    external_ref: str
    stop_sequence: int
    leg_distance_km: float
    cumulative_distance_km: float
    estimated_arrival_at: datetime
    eta_earliest: datetime
    eta_latest: datetime
    meets_time_window: bool


class OptimizationResponse(BaseModel):
    """Comparison metrics and ordered schedule produced by NN + 2-opt optimization."""

    route_id: UUID
    code: str
    status: RouteStatus
    unoptimized_distance_km: float
    optimized_distance_km: float
    distance_saved_km: float
    estimated_minutes_saved: float
    total_travel_minutes: float
    total_dwell_minutes: float
    ordered_stops: list[OptimizedStopResponse]


class RouteTelemetryResponse(BaseModel):
    """Operational telemetry snapshot for a route."""

    route: RouteResponse
    total_stops: int
    completed_stops: int
    failed_stops: int
    remaining_stops: int
    reviewed_count: int
    flagged_issue_count: int
    distance_saved_km: float | None
    next_stop: ParcelSummaryResponse | None
    ordered_parcels: list[ParcelSummaryResponse]


class TransitionParcelRequest(BaseModel):
    """Driver/dispatcher request to advance a parcel's lifecycle status."""

    model_config = ConfigDict(extra="forbid")

    target_status: ParcelStatus
    actor: str = Field(default="driver", min_length=1, max_length=80)
    note: str | None = Field(default=None, max_length=255)
    failure_reason: str | None = Field(default=None, max_length=255)


class VerifyQrDeliveryRequest(BaseModel):
    """Driver request to verify a scanned package QR code and mark the parcel DELIVERED."""

    model_config = ConfigDict(extra="forbid")

    qr_payload: str = Field(min_length=1, max_length=200)
    actor: str = Field(default="driver", min_length=1, max_length=80)
    note: str | None = Field(default=None, max_length=200)


class ParcelQrCodeResponse(BaseModel):
    """Package label QR code payload and inline SVG markup."""

    parcel_id: UUID
    external_ref: str
    qr_payload: str
    svg_markup: str


class TransitionParcelResponse(BaseModel):
    """Result of advancing a parcel status, including promoted NEXT_STOP."""

    parcel: ParcelSummaryResponse
    promoted_next_parcel: ParcelSummaryResponse | None
    route_status: RouteStatus
    remaining_stop_count: int


class ReportDelayRequest(BaseModel):
    """Request to record a route delay and shift remaining ETA windows."""

    model_config = ConfigDict(extra="forbid")

    delay_minutes: float = Field(gt=0.0)
    actor: str = Field(default="driver", min_length=1, max_length=80)
    reason: str | None = Field(default=None, max_length=200)


class ReportDelayResponse(BaseModel):
    """Updated route delay and shifted parcel ETAs."""

    route_id: UUID
    code: str
    total_delay_minutes: float
    updated_parcels: list[ParcelSummaryResponse]


class PublicTrackingEventResponse(BaseModel):
    """Publicly safe parcel milestone event."""

    status: ParcelStatus
    occurred_at: datetime
    note: str | None


class PublicParcelItemResponse(BaseModel):
    """Ordered item packed inside the recipient's own parcel."""

    id: UUID
    sku: str
    name: str
    quantity: int
    verified_present: bool | None


class PublicReviewResponse(BaseModel):
    """Submitted post-delivery arrival condition and completeness review."""

    id: UUID
    condition_rating: PackageCondition
    star_rating: int
    all_items_present: bool
    comment: str | None
    submitted_at: datetime


class ItemCheckRequest(BaseModel):
    """Recipient verification for a single ordered item."""

    model_config = ConfigDict(extra="forbid")

    item_id: UUID
    verified_present: bool


class SubmitDeliveryReviewRequest(BaseModel):
    """Recipient review submitted after parcel delivery."""

    model_config = ConfigDict(extra="forbid")

    condition_rating: PackageCondition
    star_rating: int = Field(ge=1, le=5)
    item_checks: list[ItemCheckRequest] = Field(default_factory=list)
    comment: str | None = Field(default=None, max_length=500)


class PublicTrackingResponse(BaseModel):
    """Recipient-scoped tracking payload containing zero sibling addresses or PII."""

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
    items: list[PublicParcelItemResponse]
    review_available: bool
    review: PublicReviewResponse | None
    events: list[PublicTrackingEventResponse]


class HealthResponse(BaseModel):
    """Service liveness payload."""

    status: str
    app_name: str
