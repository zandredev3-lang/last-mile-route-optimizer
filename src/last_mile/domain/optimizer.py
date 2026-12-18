"""Pure route optimization and ETA scheduling domain logic.

Implements Haversine geodesic distance matrices, Nearest-Neighbor tour construction,
open-path 2-opt local search refinement, and dynamic ETA schedule calculation with
zero external framework dependencies.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from last_mile.domain.exceptions import DomainValidationError

EARTH_RADIUS_KM = 6371.0088
_IMPROVEMENT_EPSILON_KM = 1e-9
_DISTANCE_TIE_EPSILON_KM = 1e-9
_MAX_DATETIME_UTC = datetime.max.replace(tzinfo=UTC)


def _validate_finite_float(value: float, field_name: str) -> None:
    if not math.isfinite(value):
        raise DomainValidationError(f"{field_name} must be a finite number.")


def _validate_aware_datetime(dt: datetime, field_name: str) -> None:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise DomainValidationError(f"{field_name} must be timezone-aware.")


@dataclass(frozen=True, slots=True)
class GeoPoint:
    """Validated WGS-84 geographic coordinate."""

    lat: float
    lon: float

    def __post_init__(self) -> None:
        _validate_finite_float(self.lat, "lat")
        _validate_finite_float(self.lon, "lon")
        if not (-90.0 <= self.lat <= 90.0):
            raise DomainValidationError(
                f"lat must be between -90.0 and 90.0, got {self.lat}."
            )
        if not (-180.0 <= self.lon <= 180.0):
            raise DomainValidationError(
                f"lon must be between -180.0 and 180.0, got {self.lon}."
            )


@dataclass(frozen=True, slots=True)
class DeliveryStop:
    """Stop input descriptor for route optimization and ETA computation."""

    stop_id: str
    coord: GeoPoint
    window_start: datetime | None = None
    window_end: datetime | None = None

    def __post_init__(self) -> None:
        if not self.stop_id.strip():
            raise DomainValidationError("stop_id must not be empty.")
        if self.window_start is not None:
            _validate_aware_datetime(self.window_start, "window_start")
        if self.window_end is not None:
            _validate_aware_datetime(self.window_end, "window_end")
        if (
            self.window_start is not None
            and self.window_end is not None
            and self.window_start > self.window_end
        ):
            raise DomainValidationError(
                f"Stop '{self.stop_id}' has window_start after window_end."
            )


@dataclass(frozen=True, slots=True)
class ScheduledStop:
    """Ordered stop with leg telemetry and computed ETA window."""

    stop_id: str
    coord: GeoPoint
    stop_sequence: int
    leg_distance_km: float
    cumulative_distance_km: float
    estimated_arrival_at: datetime
    eta_earliest: datetime
    eta_latest: datetime
    meets_time_window: bool


@dataclass(frozen=True, slots=True)
class OptimizedRoutePlan:
    """Full optimization output comparing input order vs. Nearest-Neighbor + 2-opt."""

    ordered_stops: tuple[ScheduledStop, ...]
    unoptimized_distance_km: float
    optimized_distance_km: float
    distance_saved_km: float
    estimated_minutes_saved: float
    total_travel_minutes: float
    total_dwell_minutes: float
    distance_matrix_km: tuple[tuple[float, ...], ...]


def haversine_km(origin: GeoPoint, destination: GeoPoint) -> float:
    """Compute great-circle distance in kilometers between two WGS-84 coordinates."""
    if origin == destination:
        return 0.0

    lat1 = math.radians(origin.lat)
    lon1 = math.radians(origin.lon)
    lat2 = math.radians(destination.lat)
    lon2 = math.radians(destination.lon)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    sin_half_dlat = math.sin(dlat / 2.0)
    sin_half_dlon = math.sin(dlon / 2.0)
    a = (
        sin_half_dlat * sin_half_dlat
        + math.cos(lat1) * math.cos(lat2) * sin_half_dlon * sin_half_dlon
    )
    a = min(1.0, max(0.0, a))
    central_angle = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * central_angle


def compute_distance_matrix(points: Sequence[GeoPoint]) -> tuple[tuple[float, ...], ...]:
    """Build a symmetric pairwise Haversine distance matrix (km) for ``points``."""
    count = len(points)
    matrix: list[list[float]] = [[0.0] * count for _ in range(count)]
    for i in range(count):
        for j in range(i + 1, count):
            dist = haversine_km(points[i], points[j])
            matrix[i][j] = dist
            matrix[j][i] = dist
    return tuple(tuple(row) for row in matrix)


def calculate_open_tour_distance(
    order: Sequence[int],
    matrix: Sequence[Sequence[float]],
) -> float:
    """Compute total open-path distance for a sequence of matrix indices."""
    if len(order) < 2:
        return 0.0
    total = 0.0
    for idx in range(len(order) - 1):
        total += matrix[order[idx]][order[idx + 1]]
    return total


def nearest_neighbor_order(
    stops: Sequence[DeliveryStop],
    matrix: Sequence[Sequence[float]],
) -> list[int]:
    """Construct an initial open tour starting at depot index ``0``.

    Matrix indices ``1..len(stops)`` correspond to ``stops[0..len(stops)-1]``.
    Ties within ``_DISTANCE_TIE_EPSILON_KM`` are broken deterministically by
    earlier ``window_end`` and then original manifest index.
    """
    stop_count = len(stops)
    if len(matrix) != stop_count + 1:
        raise DomainValidationError(
            "Distance matrix dimension must equal len(stops) + 1."
        )

    tour: list[int] = [0]
    unvisited = set(range(1, stop_count + 1))
    current = 0

    while unvisited:
        best_node = min(
            unvisited,
            key=lambda node: (
                round(matrix[current][node] / _DISTANCE_TIE_EPSILON_KM),
                stops[node - 1].window_end or _MAX_DATETIME_UTC,
                node,
            ),
        )
        tour.append(best_node)
        unvisited.remove(best_node)
        current = best_node

    return tour


def two_opt_improve(
    order: Sequence[int],
    matrix: Sequence[Sequence[float]],
) -> list[int]:
    """Refine an open-path tour via 2-opt segment reversals, keeping index 0 fixed."""
    tour = list(order)
    length = len(tour)
    if length < 4:
        return tour

    improved = True
    while improved:
        improved = False
        for i in range(1, length - 1):
            prev_node = tour[i - 1]
            node_i = tour[i]
            for j in range(i + 1, length):
                node_j = tour[j]
                after_node = tour[j + 1] if j + 1 < length else None

                current_cost = matrix[prev_node][node_i] + (
                    matrix[node_j][after_node] if after_node is not None else 0.0
                )
                swapped_cost = matrix[prev_node][node_j] + (
                    matrix[node_i][after_node] if after_node is not None else 0.0
                )

                if swapped_cost < current_cost - _IMPROVEMENT_EPSILON_KM:
                    tour[i : j + 1] = reversed(tour[i : j + 1])
                    improved = True
                    break
            if improved:
                break

    return tour


def _validate_kinematics(
    avg_speed_kmh: float,
    stop_dwell_minutes: float,
    eta_half_width_minutes: float,
    delay_minutes: float,
) -> None:
    _validate_finite_float(avg_speed_kmh, "avg_speed_kmh")
    _validate_finite_float(stop_dwell_minutes, "stop_dwell_minutes")
    _validate_finite_float(eta_half_width_minutes, "eta_half_width_minutes")
    _validate_finite_float(delay_minutes, "delay_minutes")

    if avg_speed_kmh <= 0.0:
        raise DomainValidationError("avg_speed_kmh must be greater than 0.")
    if stop_dwell_minutes < 0.0:
        raise DomainValidationError("stop_dwell_minutes must be non-negative.")
    if eta_half_width_minutes < 0.0:
        raise DomainValidationError("eta_half_width_minutes must be non-negative.")
    if delay_minutes < 0.0:
        raise DomainValidationError("delay_minutes must be non-negative.")


def _check_time_window(stop: DeliveryStop, arrival: datetime) -> bool:
    if stop.window_start is not None and arrival < stop.window_start:
        return False
    return not (stop.window_end is not None and arrival > stop.window_end)


def compute_eta_schedule(
    anchor_coord: GeoPoint,
    anchor_time: datetime,
    stops: Sequence[DeliveryStop],
    *,
    avg_speed_kmh: float = 35.0,
    stop_dwell_minutes: float = 4.0,
    eta_half_width_minutes: float = 7.5,
    delay_minutes: float = 0.0,
    starting_sequence: int = 1,
) -> tuple[ScheduledStop, ...]:
    """Project sequential travel distances and live ETA windows from an anchor state."""
    _validate_aware_datetime(anchor_time, "anchor_time")
    _validate_kinematics(
        avg_speed_kmh=avg_speed_kmh,
        stop_dwell_minutes=stop_dwell_minutes,
        eta_half_width_minutes=eta_half_width_minutes,
        delay_minutes=delay_minutes,
    )
    if starting_sequence < 1:
        raise DomainValidationError("starting_sequence must be >= 1.")

    if not stops:
        return ()

    seen_ids: set[str] = set()
    scheduled: list[ScheduledStop] = []
    current_coord = anchor_coord
    current_time = anchor_time + timedelta(minutes=delay_minutes)
    cumulative_distance_km = 0.0
    half_window = timedelta(minutes=eta_half_width_minutes)
    dwell_delta = timedelta(minutes=stop_dwell_minutes)

    for offset, stop in enumerate(stops):
        if stop.stop_id in seen_ids:
            raise DomainValidationError(f"Duplicate stop_id '{stop.stop_id}'.")
        seen_ids.add(stop.stop_id)

        leg_distance = haversine_km(current_coord, stop.coord)
        cumulative_distance_km += leg_distance
        travel_minutes = (leg_distance / avg_speed_kmh) * 60.0
        arrival_at = current_time + timedelta(minutes=travel_minutes)

        scheduled.append(
            ScheduledStop(
                stop_id=stop.stop_id,
                coord=stop.coord,
                stop_sequence=starting_sequence + offset,
                leg_distance_km=round(leg_distance, 4),
                cumulative_distance_km=round(cumulative_distance_km, 4),
                estimated_arrival_at=arrival_at,
                eta_earliest=arrival_at - half_window,
                eta_latest=arrival_at + half_window,
                meets_time_window=_check_time_window(stop, arrival_at),
            )
        )

        current_coord = stop.coord
        current_time = arrival_at + dwell_delta

    return tuple(scheduled)


def optimize_route(
    depot_coord: GeoPoint,
    departure_at: datetime,
    stops: Sequence[DeliveryStop],
    *,
    avg_speed_kmh: float = 35.0,
    stop_dwell_minutes: float = 4.0,
    eta_half_width_minutes: float = 7.5,
) -> OptimizedRoutePlan:
    """Optimize an open-path delivery route from ``depot_coord`` using NN + 2-opt."""
    _validate_aware_datetime(departure_at, "departure_at")
    _validate_kinematics(
        avg_speed_kmh=avg_speed_kmh,
        stop_dwell_minutes=stop_dwell_minutes,
        eta_half_width_minutes=eta_half_width_minutes,
        delay_minutes=0.0,
    )

    seen_ids: set[str] = set()
    for stop in stops:
        if stop.stop_id in seen_ids:
            raise DomainValidationError(f"Duplicate stop_id '{stop.stop_id}'.")
        seen_ids.add(stop.stop_id)

    points = [depot_coord, *(stop.coord for stop in stops)]
    distance_matrix = compute_distance_matrix(points)

    if not stops:
        return OptimizedRoutePlan(
            ordered_stops=(),
            unoptimized_distance_km=0.0,
            optimized_distance_km=0.0,
            distance_saved_km=0.0,
            estimated_minutes_saved=0.0,
            total_travel_minutes=0.0,
            total_dwell_minutes=0.0,
            distance_matrix_km=distance_matrix,
        )

    input_order = list(range(len(stops) + 1))
    unoptimized_km = calculate_open_tour_distance(input_order, distance_matrix)

    nn_order = nearest_neighbor_order(stops, distance_matrix)
    best_order = two_opt_improve(nn_order, distance_matrix)
    optimized_km = calculate_open_tour_distance(best_order, distance_matrix)

    ordered_input_stops = [stops[idx - 1] for idx in best_order[1:]]
    scheduled_stops = compute_eta_schedule(
        anchor_coord=depot_coord,
        anchor_time=departure_at,
        stops=ordered_input_stops,
        avg_speed_kmh=avg_speed_kmh,
        stop_dwell_minutes=stop_dwell_minutes,
        eta_half_width_minutes=eta_half_width_minutes,
    )

    distance_saved_km = max(0.0, unoptimized_km - optimized_km)
    estimated_minutes_saved = (distance_saved_km / avg_speed_kmh) * 60.0
    total_travel_minutes = (optimized_km / avg_speed_kmh) * 60.0
    total_dwell_minutes = len(stops) * stop_dwell_minutes

    return OptimizedRoutePlan(
        ordered_stops=scheduled_stops,
        unoptimized_distance_km=round(unoptimized_km, 4),
        optimized_distance_km=round(optimized_km, 4),
        distance_saved_km=round(distance_saved_km, 4),
        estimated_minutes_saved=round(estimated_minutes_saved, 2),
        total_travel_minutes=round(total_travel_minutes, 2),
        total_dwell_minutes=round(total_dwell_minutes, 2),
        distance_matrix_km=distance_matrix,
    )
