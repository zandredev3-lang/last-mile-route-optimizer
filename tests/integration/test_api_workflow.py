"""End-to-end integration tests for FastAPI endpoints, persistence, and ETA cascade."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from last_mile.api.app import create_app


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "integration_test.db"
    app = create_app(database_url=f"sqlite:///{db_file}", auto_create_tables=True)
    with TestClient(app) as test_client:
        yield test_client


def _create_sample_manifest(client: TestClient, code: str = "BFN-TEST-01") -> dict[str, object]:
    departure = datetime(2026, 12, 16, 8, 0, tzinfo=UTC).isoformat()
    payload = {
        "code": code,
        "depot_name": "Bloemfontein Central Depot",
        "depot_lat": -29.1183,
        "depot_lon": 26.2249,
        "departure_at": departure,
        "driver_name": "Thabo Mokoena",
        "vehicle_id": "FS-01",
        "avg_speed_kmh": 35.0,
        "stop_dwell_minutes": 4.0,
        "parcels": [
            {
                "external_ref": "ORD-1",
                "recipient_name": "Alice Smith",
                "address_line": "100 Far North Ave",
                "suburb": "Bayswater",
                "delivery_lat": -29.0750,
                "delivery_lon": 26.2350,
                "items": [
                    {"sku": "SKU-LAPTOP", "name": "Laptop Stand", "quantity": 1},
                    {"sku": "SKU-MOUSE", "name": "Wireless Mouse", "quantity": 2},
                ],
            },
            {
                "external_ref": "ORD-2",
                "recipient_name": "Bob Jones",
                "address_line": "12 Near CBD St",
                "suburb": "Westdene",
                "delivery_lat": -29.1140,
                "delivery_lon": 26.2180,
                "items": [
                    {"sku": "SKU-BOOK", "name": "Systems Architecture Book", "quantity": 1},
                ],
            },
            {
                "external_ref": "ORD-3",
                "recipient_name": "Carol Ndlovu",
                "address_line": "55 Far West Rd",
                "suburb": "Langenhoven Park",
                "delivery_lat": -29.0990,
                "delivery_lon": 26.1520,
                "items": [
                    {"sku": "SKU-EARBUDS", "name": "Noise-Canceling Earbuds", "quantity": 1},
                ],
            },
            {
                "external_ref": "ORD-4",
                "recipient_name": "Dan Botha",
                "address_line": "8 Mid North Cres",
                "suburb": "Dan Pienaar",
                "delivery_lat": -29.0920,
                "delivery_lon": 26.2050,
                "items": [
                    {"sku": "SKU-KETTLE", "name": "Electric Kettle", "quantity": 1},
                ],
            },
        ],
    }
    resp = client.post("/api/v1/routes", json=payload)
    assert resp.status_code == 201
    return resp.json()


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"


def test_static_ui_served(client: TestClient) -> None:
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "Company Operations" in root_resp.text

    js_resp = client.get("/static/app.js")
    assert js_resp.status_code == 200
    assert "L.map" in js_resp.text

    track_page = client.get("/track")
    assert track_page.status_code == 200
    assert "Your Parcel Tracker" in track_page.text

    track_token_page = client.get("/track/sample-token-123")
    assert track_token_page.status_code == 200
    assert "Your Parcel Tracker" in track_token_page.text

    track_js = client.get("/static/track.js")
    assert track_js.status_code == 200
    assert "renderCustomerView" in track_js.text

    favicon_resp = client.get("/favicon.ico")
    assert favicon_resp.status_code == 200
    assert "image/svg+xml" in favicon_resp.headers["content-type"]


def test_full_optimization_dispatch_eta_cascade_and_public_tracking(client: TestClient) -> None:
    manifest = _create_sample_manifest(client)
    route_id = manifest["id"]
    parcels = manifest["parcels"]
    assert isinstance(parcels, list)
    assert len(parcels) == 4
    assert all(p["status"] == "MANIFESTED" for p in parcels)

    # 1. Illegal state transition MANIFESTED -> DELIVERED returns 409 Conflict
    first_parcel_id = parcels[0]["id"]
    illegal_resp = client.post(
        f"/api/v1/parcels/{first_parcel_id}/transition",
        json={"target_status": "DELIVERED", "actor": "driver"},
    )
    assert illegal_resp.status_code == 409
    assert illegal_resp.json()["error_code"] == "INVALID_STATE_TRANSITION"

    # 2. Optimize manifest and verify distance & time savings
    opt_resp = client.post(f"/api/v1/routes/{route_id}/optimize")
    assert opt_resp.status_code == 200
    opt_body = opt_resp.json()
    assert opt_body["status"] == "OPTIMIZED"
    assert opt_body["optimized_distance_km"] < opt_body["unoptimized_distance_km"]
    assert opt_body["distance_saved_km"] > 0.0
    assert opt_body["estimated_minutes_saved"] > 0.0
    assert [s["stop_sequence"] for s in opt_body["ordered_stops"]] == [1, 2, 3, 4]

    # 3. Dispatch route -> Stop 1 becomes NEXT_STOP, Stops 2..4 become OUT_FOR_DELIVERY
    disp_resp = client.post(f"/api/v1/routes/{route_id}/dispatch")
    assert disp_resp.status_code == 200
    disp_body = disp_resp.json()
    assert disp_body["status"] == "IN_PROGRESS"
    ordered = sorted(disp_body["parcels"], key=lambda p: p["stop_sequence"])
    assert ordered[0]["status"] == "NEXT_STOP"
    assert all(p["status"] == "OUT_FOR_DELIVERY" for p in ordered[1:])

    # 4. Public recipient tracking checks PII isolation and queue position
    stop1_token = ordered[0]["tracking_token"]
    stop2_token = ordered[1]["tracking_token"]
    stop3_token = ordered[2]["tracking_token"]

    track1 = client.get(f"/api/v1/track/{stop1_token}")
    assert track1.status_code == 200
    t1 = track1.json()
    assert t1["stops_away"] == 0
    assert t1["status"] == "NEXT_STOP"
    assert "recipient_name" not in t1
    assert "address_line" not in t1
    assert "delivery_lat" not in t1
    assert [e["status"] for e in t1["events"]] == [
        "MANIFESTED",
        "SORTED",
        "OUT_FOR_DELIVERY",
        "NEXT_STOP",
    ]

    track3 = client.get(f"/api/v1/track/{stop3_token}")
    assert track3.status_code == 200
    assert track3.json()["stops_away"] == 2

    # 5. Driver marks Stop 1 DELIVERED -> Stop 2 auto-promoted to NEXT_STOP & ETAs cascade
    deliv_resp = client.post(
        f"/api/v1/parcels/{ordered[0]['id']}/transition",
        json={"target_status": "DELIVERED", "actor": "driver", "note": "Left at reception"},
    )
    assert deliv_resp.status_code == 200
    deliv_body = deliv_resp.json()
    assert deliv_body["parcel"]["status"] == "DELIVERED"
    assert deliv_body["promoted_next_parcel"]["id"] == ordered[1]["id"]
    assert deliv_body["promoted_next_parcel"]["status"] == "NEXT_STOP"
    assert deliv_body["remaining_stop_count"] == 3

    # Mutating DELIVERED parcel must return 409 Conflict
    mutate_delivered = client.post(
        f"/api/v1/parcels/{ordered[0]['id']}/transition",
        json={"target_status": "SORTED", "actor": "dispatcher"},
    )
    assert mutate_delivered.status_code == 409

    # Stop 2 is now stops_away == 0, Stop 3 dropped to stops_away == 1
    assert client.get(f"/api/v1/track/{stop2_token}").json()["stops_away"] == 0
    assert client.get(f"/api/v1/track/{stop3_token}").json()["stops_away"] == 1

    # 6. Driver reports a 20-minute delay -> Stop 3 ETA window shifts exactly +20 min
    before_eta_earliest = datetime.fromisoformat(
        client.get(f"/api/v1/track/{stop3_token}").json()["eta_earliest"]
    )
    delay_resp = client.post(
        f"/api/v1/routes/{route_id}/delay",
        json={"delay_minutes": 20.0, "actor": "driver", "reason": "N1 traffic jam"},
    )
    assert delay_resp.status_code == 200
    assert delay_resp.json()["total_delay_minutes"] == 20.0

    after_track3 = client.get(f"/api/v1/track/{stop3_token}").json()
    after_eta_earliest = datetime.fromisoformat(after_track3["eta_earliest"])
    assert after_track3["delay_minutes"] == 20.0
    assert after_eta_earliest - before_eta_earliest == timedelta(minutes=20)

    # 7. Driver marks Stop 2 FAILED_ATTEMPT -> Stop 3 promoted to NEXT_STOP
    fail_resp = client.post(
        f"/api/v1/parcels/{ordered[1]['id']}/transition",
        json={
            "target_status": "FAILED_ATTEMPT",
            "actor": "driver",
            "failure_reason": "Gate locked",
        },
    )
    assert fail_resp.status_code == 200
    assert fail_resp.json()["parcel"]["status"] == "FAILED_ATTEMPT"
    assert fail_resp.json()["parcel"]["failure_reason"] == "Gate locked"
    assert fail_resp.json()["promoted_next_parcel"]["id"] == ordered[2]["id"]

    # 8. Complete remaining stops -> Route transitions to COMPLETED
    for remaining_parcel in ordered[2:]:
        res = client.post(
            f"/api/v1/parcels/{remaining_parcel['id']}/transition",
            json={"target_status": "DELIVERED", "actor": "driver"},
        )
        assert res.status_code == 200

    telem_resp = client.get(f"/api/v1/routes/{route_id}/telemetry")
    assert telem_resp.status_code == 200
    telem = telem_resp.json()
    assert telem["route"]["status"] == "COMPLETED"
    assert telem["completed_stops"] == 3
    assert telem["failed_stops"] == 1
    assert telem["remaining_stops"] == 0
    assert telem["next_stop"] is None


def test_not_found_and_validation_errors(client: TestClient) -> None:
    missing_id = UUID("00000000-0000-0000-0000-000000000000")

    assert client.get(f"/api/v1/routes/{missing_id}/telemetry").status_code == 404
    assert client.get("/api/v1/track/nonexistent-token").status_code == 404
    assert (
        client.post(
            f"/api/v1/parcels/{missing_id}/transition",
            json={"target_status": "SORTED"},
        ).status_code
        == 404
    )

    _create_sample_manifest(client, code="BFN-DUP-01")
    dup_resp = client.post(
        "/api/v1/routes",
        json={
            "code": "BFN-DUP-01",
            "depot_name": "Depot",
            "depot_lat": -29.1,
            "depot_lon": 26.2,
            "departure_at": datetime(2026, 12, 16, 8, 0, tzinfo=UTC).isoformat(),
            "parcels": [],
        },
    )
    assert dup_resp.status_code == 422


def test_qr_handoff_privacy_queue_and_post_delivery_review(client: TestClient) -> None:
    manifest = _create_sample_manifest(client, code="BFN-QR-01")
    route_id = manifest["id"]
    assert client.post(f"/api/v1/routes/{route_id}/optimize").status_code == 200
    disp = client.post(f"/api/v1/routes/{route_id}/dispatch").json()
    ordered = sorted(disp["parcels"], key=lambda p: p["stop_sequence"])

    stop1 = ordered[0]
    stop2 = ordered[1]
    stop3 = ordered[2]

    # Public tracking for stop 3 shows queue #3, driver headed toward stop #1, and ZERO sibling PII
    track3_resp = client.get(f"/api/v1/track/{stop3['tracking_token']}")
    assert track3_resp.status_code == 200
    track3 = track3_resp.json()
    assert track3["queue_number"] == 3
    assert track3["driver_current_stop_number"] == 1
    assert "headed toward stop #1 of 4" in track3["approximate_driver_progress"]
    assert track3["review_available"] is False
    assert track3["qr_verified"] is False
    assert len(track3["items"]) >= 1
    # Ensure sibling recipient names and addresses are absent from tracking JSON
    raw_json = track3_resp.text
    for sibling in (stop1, stop2):
        assert sibling["recipient_name"] not in raw_json
        assert sibling["address_line"] not in raw_json
        assert sibling["tracking_token"] not in raw_json

    # QR SVG endpoints work for both driver label and recipient tracking token
    qr1 = client.get(f"/api/v1/parcels/{stop1['id']}/qr").json()
    qr2 = client.get(f"/api/v1/parcels/{stop2['id']}/qr").json()
    assert client.get(f"/api/v1/parcels/{stop1['id']}/qr.svg").status_code == 200
    svg_track = client.get(track3["qr_svg_url"])
    assert svg_track.status_code == 200
    assert "image/svg+xml" in svg_track.headers["content-type"]
    assert "<svg" in svg_track.text

    # Cannot submit review before parcel is delivered
    pre_review = client.post(
        f"/api/v1/track/{stop1['tracking_token']}/review",
        json={"condition_rating": "INTACT", "star_rating": 5, "item_checks": []},
    )
    assert pre_review.status_code == 409
    assert pre_review.json()["error_code"] == "REVIEW_NOT_ALLOWED"

    # Scanning stop 2's QR code when delivering stop 1 must fail with 409 Conflict
    wrong_qr = client.post(
        f"/api/v1/parcels/{stop1['id']}/verify-qr",
        json={"qr_payload": qr2["qr_payload"], "actor": "driver"},
    )
    assert wrong_qr.status_code == 409
    assert wrong_qr.json()["error_code"] == "QR_VERIFICATION_FAILED"

    # Scanning stop 1's matching QR code marks it DELIVERED & cascades NEXT_STOP to stop 2
    ok_qr = client.post(
        f"/api/v1/parcels/{stop1['id']}/verify-qr",
        json={"qr_payload": qr1["qr_payload"], "actor": "driver", "note": "Doorstep scan"},
    )
    assert ok_qr.status_code == 200
    ok_body = ok_qr.json()
    assert ok_body["parcel"]["status"] == "DELIVERED"
    assert ok_body["parcel"]["qr_verified_at"] is not None
    assert ok_body["promoted_next_parcel"]["id"] == stop2["id"]
    assert ok_body["promoted_next_parcel"]["status"] == "NEXT_STOP"

    # Stop 3 now sees driver headed toward stop #2 of 4
    track3_after = client.get(f"/api/v1/track/{stop3['tracking_token']}").json()
    assert track3_after["driver_current_stop_number"] == 2
    assert "headed toward stop #2 of 4" in track3_after["approximate_driver_progress"]

    # Stop 1 now has review_available == True and exposes ordered items to check off
    track1_delivered = client.get(f"/api/v1/track/{stop1['tracking_token']}").json()
    assert track1_delivered["qr_verified"] is True
    assert track1_delivered["review_available"] is True
    items = track1_delivered["items"]
    assert len(items) >= 1

    # Submit arrival review verifying all items present
    review_resp = client.post(
        f"/api/v1/track/{stop1['tracking_token']}/review",
        json={
            "condition_rating": "INTACT",
            "star_rating": 5,
            "item_checks": [
                {"item_id": item["id"], "verified_present": True} for item in items
            ],
            "comment": "Sealed box, everything inside!",
        },
    )
    assert review_resp.status_code == 201
    reviewed = review_resp.json()
    assert reviewed["review_available"] is False
    assert reviewed["review"]["condition_rating"] == "INTACT"
    assert reviewed["review"]["star_rating"] == 5
    assert reviewed["review"]["all_items_present"] is True
    assert all(it["verified_present"] is True for it in reviewed["items"])

    # Duplicate review submission is blocked with 409 Conflict
    dup_review = client.post(
        f"/api/v1/track/{stop1['tracking_token']}/review",
        json={"condition_rating": "INTACT", "star_rating": 5, "item_checks": []},
    )
    assert dup_review.status_code == 409
    assert dup_review.json()["error_code"] == "REVIEW_NOT_ALLOWED"

    # Deliver stop 2 via QR and submit a review flagging a missing/damaged issue
    qr2_deliver = client.post(
        f"/api/v1/parcels/{stop2['id']}/verify-qr",
        json={"qr_payload": qr2["qr_payload"], "actor": "driver"},
    )
    assert qr2_deliver.status_code == 200
    stop2_items = client.get(f"/api/v1/track/{stop2['tracking_token']}").json()["items"]
    assert client.post(
        f"/api/v1/track/{stop2['tracking_token']}/review",
        json={
            "condition_rating": "MINOR_DAMAGE",
            "star_rating": 3,
            "item_checks": [
                {"item_id": stop2_items[0]["id"], "verified_present": False}
            ],
            "comment": "Corner dented and item missing",
        },
    ).status_code == 201

    # Fail stop 3 -> Company telemetry sees everything (succeeded, failed, and all reviews)
    assert (
        client.post(
            f"/api/v1/parcels/{stop3['id']}/transition",
            json={
                "target_status": "FAILED_ATTEMPT",
                "actor": "driver",
                "failure_reason": "No answer at gate",
            },
        ).status_code
        == 200
    )

    company_telem = client.get(f"/api/v1/routes/{route_id}/telemetry").json()
    assert company_telem["completed_stops"] == 2
    assert company_telem["failed_stops"] == 1
    assert company_telem["remaining_stops"] == 1
    assert company_telem["reviewed_count"] == 2
    assert company_telem["flagged_issue_count"] == 1

    by_id = {p["id"]: p for p in company_telem["ordered_parcels"]}
    assert by_id[stop1["id"]]["review"]["condition_rating"] == "INTACT"
    assert by_id[stop2["id"]]["review"]["all_items_present"] is False
    assert by_id[stop2["id"]]["review"]["comment"] == "Corner dented and item missing"
    assert by_id[stop3["id"]]["failure_reason"] == "No answer at gate"
