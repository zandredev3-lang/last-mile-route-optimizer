"""Unit tests for the pure route optimization and ETA scheduling domain engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from last_mile.domain.exceptions import DomainValidationError
from last_mile.domain.optimizer import (
    DeliveryStop,
    GeoPoint,
    calculate_open_tour_distance,
    compute_distance_matrix,
    compute_eta_schedule,
    haversine_km,
    nearest_neighbor_order,
    optimize_route,
    two_opt_improve,
)


def _utc(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 16, hour, minute, tzinfo=UTC)


def test_empty_manifest_returns_zero_metrics() -> None:
    depot = GeoPoint(lat=-29.1183, lon=26.2249)  # Bloemfontein CBD
    plan = optimize_route(depot, _utc(8, 0), [])

    assert plan.ordered_stops == ()
    assert plan.unoptimized_distance_km == 0.0
    assert plan.optimized_distance_km == 0.0
    assert plan.distance_saved_km == 0.0
    assert plan.estimated_minutes_saved == 0.0
    assert plan.total_travel_minutes == 0.0
    assert plan.total_dwell_minutes == 0.0
    assert plan.distance_matrix_km == ((0.0,),)


def test_single_stop_route_computes_exact_leg_and_zero_savings() -> None:
    depot = GeoPoint(lat=-29.1183, lon=26.2249)
    stop_point = GeoPoint(lat=-29.1021, lon=26.1856)
    stop = DeliveryStop(stop_id="P-001", coord=stop_point)

    plan = optimize_route(
        depot,
        _utc(8, 0),
        [stop],
        avg_speed_kmh=30.0,
        stop_dwell_minutes=5.0,
        eta_half_width_minutes=10.0,
    )

    expected_km = round(haversine_km(depot, stop_point), 4)
    assert len(plan.ordered_stops) == 1
    scheduled = plan.ordered_stops[0]
    assert scheduled.stop_id == "P-001"
    assert scheduled.stop_sequence == 1
    assert scheduled.leg_distance_km == expected_km
    assert scheduled.cumulative_distance_km == expected_km
    assert plan.unoptimized_distance_km == expected_km
    assert plan.optimized_distance_km == expected_km
    assert plan.distance_saved_km == 0.0
    assert plan.estimated_minutes_saved == 0.0
    assert plan.total_dwell_minutes == 5.0
    assert scheduled.eta_earliest == scheduled.estimated_arrival_at - timedelta(minutes=10)
    assert scheduled.eta_latest == scheduled.estimated_arrival_at + timedelta(minutes=10)


def test_haversine_and_distance_matrix_symmetry() -> None:
    jhb = GeoPoint(lat=-26.2041, lon=28.0473)
    bfn = GeoPoint(lat=-29.0852, lon=26.1596)

    dist = haversine_km(jhb, bfn)
    # Great-circle distance between Johannesburg and Bloemfontein is ~370 km
    assert 365.0 < dist < 380.0
    assert haversine_km(jhb, jhb) == 0.0

    matrix = compute_distance_matrix([jhb, bfn])
    assert matrix[0][0] == 0.0
    assert matrix[1][1] == 0.0
    assert matrix[0][1] == pytest.approx(matrix[1][0], abs=1e-12)


def test_two_opt_uncrosses_bowtie_tour_and_reduces_distance() -> None:
    # Depot at origin; 4 stops forming a rectangle where input order crosses diagonals:
    # (0, 0) -> (0, 0.1) -> (0.1, 0) -> (0.1, 0.1) -> (0, 0.2)
    # Crossed order [0, 1, 3, 2, 4] has longer edges than [0, 1, 2, 3, 4]
    points = [
        GeoPoint(lat=-29.10, lon=26.20),  # 0: Depot
        GeoPoint(lat=-29.10, lon=26.24),  # 1: East
        GeoPoint(lat=-29.14, lon=26.24),  # 2: South-East
        GeoPoint(lat=-29.14, lon=26.20),  # 3: South
        GeoPoint(lat=-29.18, lon=26.20),  # 4: Far South
    ]
    matrix = compute_distance_matrix(points)
    crossed_order = [0, 1, 3, 2, 4]
    crossed_distance = calculate_open_tour_distance(crossed_order, matrix)

    improved_order = two_opt_improve(crossed_order, matrix)
    improved_distance = calculate_open_tour_distance(improved_order, matrix)

    assert improved_order[0] == 0
    assert set(improved_order) == {0, 1, 2, 3, 4}
    assert improved_distance < crossed_distance


def test_optimize_route_improves_zigzag_manifest_and_reports_savings() -> None:
    depot = GeoPoint(lat=-26.2041, lon=28.0473)
    # Deliberately zigzag stops far apart so input order is highly suboptimal
    stops = [
        DeliveryStop(stop_id="far-north", coord=GeoPoint(lat=-26.0500, lon=28.0500)),
        DeliveryStop(stop_id="near-cbd", coord=GeoPoint(lat=-26.1950, lon=28.0500)),
        DeliveryStop(stop_id="far-north-2", coord=GeoPoint(lat=-26.0600, lon=28.0650)),
        DeliveryStop(stop_id="midtown", coord=GeoPoint(lat=-26.1500, lon=28.0550)),
        DeliveryStop(stop_id="near-east", coord=GeoPoint(lat=-26.1850, lon=28.0750)),
    ]

    plan = optimize_route(
        depot,
        _utc(8, 30),
        stops,
        avg_speed_kmh=35.0,
        stop_dwell_minutes=4.0,
    )

    assert plan.optimized_distance_km < plan.unoptimized_distance_km
    assert plan.distance_saved_km > 0.0
    assert plan.estimated_minutes_saved > 0.0
    assert [s.stop_sequence for s in plan.ordered_stops] == [1, 2, 3, 4, 5]
    assert {s.stop_id for s in plan.ordered_stops} == {s.stop_id for s in stops}


def test_nearest_neighbor_and_two_opt_handle_trapped_greedy_crossing() -> None:
    # Construct a case where Nearest-Neighbor picks a greedy bridge that 2-opt improves:
    # Depot (0) -> A (close, +lon) -> B (closer to A than C, across path) -> C -> D
    depot = GeoPoint(lat=-29.100, lon=26.200)
    stops = [
        DeliveryStop(stop_id="A", coord=GeoPoint(lat=-29.100, lon=26.220)),
        DeliveryStop(stop_id="B", coord=GeoPoint(lat=-29.130, lon=26.200)),
        DeliveryStop(stop_id="C", coord=GeoPoint(lat=-29.130, lon=26.225)),
        DeliveryStop(stop_id="D", coord=GeoPoint(lat=-29.105, lon=26.250)),
    ]
    matrix = compute_distance_matrix([depot, *(s.coord for s in stops)])
    nn_order = nearest_neighbor_order(stops, matrix)
    nn_dist = calculate_open_tour_distance(nn_order, matrix)
    refined = two_opt_improve(nn_order, matrix)
    refined_dist = calculate_open_tour_distance(refined, matrix)

    assert refined[0] == 0
    assert refined_dist <= nn_dist


def test_compute_eta_schedule_with_delay_and_time_windows() -> None:
    anchor = GeoPoint(lat=-29.1183, lon=26.2249)
    stops = [
        DeliveryStop(
            stop_id="S1",
            coord=GeoPoint(lat=-29.1183, lon=26.2249),  # 0 km from anchor
            window_start=_utc(8, 0),
            window_end=_utc(8, 20),
        ),
        DeliveryStop(
            stop_id="S2",
            coord=GeoPoint(lat=-29.1000, lon=26.2249),
            window_start=_utc(8, 0),
            window_end=_utc(8, 5),  # tight window guaranteed to miss with 15m delay
        ),
    ]

    schedule = compute_eta_schedule(
        anchor_coord=anchor,
        anchor_time=_utc(8, 0),
        stops=stops,
        avg_speed_kmh=30.0,
        stop_dwell_minutes=4.0,
        eta_half_width_minutes=5.0,
        delay_minutes=15.0,
        starting_sequence=3,
    )

    assert len(schedule) == 2
    assert schedule[0].stop_sequence == 3
    assert schedule[0].estimated_arrival_at == _utc(8, 15)
    assert schedule[0].meets_time_window is True

    assert schedule[1].stop_sequence == 4
    assert schedule[1].estimated_arrival_at > _utc(8, 19)
    assert schedule[1].meets_time_window is False


@pytest.mark.parametrize(
    ("lat", "lon"),
    [
        (-90.1, 26.0),
        (90.1, 26.0),
        (-29.0, -180.1),
        (-29.0, 180.1),
        (float("nan"), 26.0),
        (-29.0, float("inf")),
    ],
)
def test_geopoint_rejects_invalid_coordinates(lat: float, lon: float) -> None:
    with pytest.raises(DomainValidationError):
        GeoPoint(lat=lat, lon=lon)


def test_domain_validation_guards_edge_inputs() -> None:
    depot = GeoPoint(lat=-29.1, lon=26.2)

    with pytest.raises(DomainValidationError):
        DeliveryStop(stop_id="   ", coord=depot)

    with pytest.raises(DomainValidationError):
        DeliveryStop(
            stop_id="S1",
            coord=depot,
            window_start=_utc(10, 0),
            window_end=_utc(9, 0),
        )

    with pytest.raises(DomainValidationError):
        DeliveryStop(
            stop_id="S1",
            coord=depot,
            window_start=datetime(2026, 12, 16, 9, 0),  # naive
        )

    with pytest.raises(DomainValidationError):
        optimize_route(depot, _utc(8, 0), [], avg_speed_kmh=0.0)

    with pytest.raises(DomainValidationError):
        optimize_route(depot, _utc(8, 0), [], stop_dwell_minutes=-1.0)

    with pytest.raises(DomainValidationError):
        optimize_route(
            depot,
            _utc(8, 0),
            [
                DeliveryStop(stop_id="DUP", coord=depot),
                DeliveryStop(stop_id="DUP", coord=GeoPoint(lat=-29.2, lon=26.3)),
            ],
        )
