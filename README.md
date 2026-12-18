# Last-Mile Parcel Tracking & Route Optimization Platform

A production-grade last-mile delivery backend and lightweight interactive map console that replaces vague *"out for delivery today"* courier windows with **optimized multi-stop manifests**, **strict lifecycle state enforcement**, and **live, dynamic customer ETAs**.

---

## Architecture Highlights

- **Strict Layered Architecture:**
  - `domain/` — Pure Python 3.12+ route optimization (`optimizer.py`), strict parcel state machine (`state_machine.py`), enums (`enums.py`), and domain exceptions (`exceptions.py`) with **zero external framework imports**.
  - `repositories/` — SQLAlchemy 2.0 ORM models (`Route`, `Parcel`, `ParcelEvent`), Alembic migrations, PostgreSQL-compatible relational modeling, foreign key enforcement (`PRAGMA foreign_keys=ON` on SQLite), and query repositories.
  - `services/` — Transactional use-case orchestration (`RouteService`, `TrackingService`), atomic state transitions + `parcel_events` audit logging, and **Dynamic ETA Cascade** recalculation.
  - `api/` — FastAPI routers, strict Pydantic v2 DTOs, and domain-to-HTTP error mapping (`409 Conflict`, `404 Not Found`, `422 Unprocessable Content`).
  - `static/` — Dependency-free HTML/CSS/Vanilla JS + Leaflet.js (OpenStreetMap) console showing the optimized polyline route, numbered stop pins, driver actions, and live public tracking card.
- **Deterministic Optimization:** Haversine distance matrix + Nearest-Neighbor tour construction + open-path 2-opt local search refinement comparing unoptimized vs. optimized distance (km) and estimated minutes saved.
- **Privacy by Design:** Public recipient tracking (`GET /api/v1/track/{tracking_token}`) uses 192-bit `secrets.token_urlsafe(24)` tokens and exposes only `stops_away`, coarse suburb/progress, live ETA window, and safe milestone events—never sibling stop coordinates or recipient PII.
- **Strict Static Typing:** Enforced with `mypy --strict` (`disallow_any_explicit = true`) and `ruff` with zero `Any` types across `src/`.

Detailed architecture documentation (arc42 + ADRs) is available in [docs/architecture.md](docs/architecture.md).

---

## Quick Start

### 1. Create Virtual Environment & Install Dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

*(On Linux/macOS: `python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"`)*

### 2. Run Database Migrations & Seed Demo Routes

```powershell
alembic upgrade head
python scripts/seed.py
```

`scripts/seed.py` seeds two realistic South African courier manifests (`BFN-CENTRAL-01` around Bloemfontein and `JHB-NORTH-02` around Sandton/Johannesburg), computes their Nearest-Neighbor + 2-opt routes, and prints the generated `tracking_token`s.

### 3. Start the API & Map Console

```powershell
uvicorn last_mile.api.app:app --reload
```

- **Interactive Map Console:** http://127.0.0.1:8000/
- **OpenAPI / Swagger Docs:** http://127.0.0.1:8000/docs
- **Health Check:** http://127.0.0.1:8000/health

### 4. Run Tests, Type Checking & Linting

```powershell
pytest -v
mypy src
ruff check src tests scripts
```

---

## API Overview

| Role | Method & Path | Purpose |
| :--- | :--- | :--- |
| Dispatcher | `POST /api/v1/routes` | Create a delivery manifest with parcels |
| Dispatcher | `GET /api/v1/routes` | List all route manifests |
| Dispatcher | `POST /api/v1/routes/{route_id}/optimize` | Run Haversine + NN + 2-opt optimization |
| Dispatcher | `POST /api/v1/routes/{route_id}/dispatch` | Advance parcels to `OUT_FOR_DELIVERY` & stop 1 to `NEXT_STOP` |
| Dispatcher / Driver | `GET /api/v1/routes/{route_id}/telemetry` | Inspect route metrics, progress counts, and ordered stops |
| Driver | `POST /api/v1/parcels/{parcel_id}/transition` | Advance parcel state & trigger Dynamic ETA Cascade |
| Driver | `POST /api/v1/routes/{route_id}/delay` | Report delay (minutes) & shift live ETAs downstream |
| Recipient (Public) | `GET /api/v1/track/{tracking_token}` | Token-scoped live ETA, `stops_away`, and event timeline |

---

## Sample API Responses

### Route Optimization (`POST /api/v1/routes/{route_id}/optimize`)

```json
{
  "route_id": "822307ba-3adb-4e8a-b5af-0373229e4f18",
  "code": "JHB-NORTH-02",
  "status": "OPTIMIZED",
  "unoptimized_distance_km": 55.1538,
  "optimized_distance_km": 31.8097,
  "distance_saved_km": 23.3441,
  "estimated_minutes_saved": 43.77,
  "total_travel_minutes": 59.64,
  "total_dwell_minutes": 30.0,
  "ordered_stops": [
    {
      "parcel_id": "ccd7d1d4-d689-4bbe-8859-5404297474e8",
      "external_ref": "JHB-ORD-406",
      "stop_sequence": 1,
      "leg_distance_km": 2.507,
      "cumulative_distance_km": 2.507,
      "estimated_arrival_at": "2026-12-16T16:27:42.040451Z",
      "eta_earliest": "2026-12-16T16:20:12.040451Z",
      "eta_latest": "2026-12-16T16:35:12.040451Z",
      "meets_time_window": true
    }
  ]
}
```

### Public Recipient Tracking (`GET /api/v1/track/{tracking_token}`)

```json
{
  "tracking_token": "ZuTtZHaT2ZLWW6TC-HM1WbFLLVp5rgKI",
  "external_ref": "BFN-ORD-903",
  "status": "NEXT_STOP",
  "suburb": "Westdene",
  "route_code": "BFN-CENTRAL-01",
  "route_status": "IN_PROGRESS",
  "stops_away": 0,
  "completed_stops_on_route": 0,
  "total_stops_on_route": 6,
  "eta_earliest": "2026-12-16T15:47:52.483550Z",
  "eta_latest": "2026-12-16T16:02:52.483550Z",
  "delay_minutes": 0.0,
  "approximate_driver_progress": "Driver is en route to your stop next",
  "events": [
    {
      "status": "MANIFESTED",
      "occurred_at": "2026-12-16T15:38:32.184185Z",
      "note": "Manifested on route BFN-CENTRAL-01"
    },
    {
      "status": "SORTED",
      "occurred_at": "2026-12-16T15:38:32.213032Z",
      "note": "Sorted at depot"
    },
    {
      "status": "OUT_FOR_DELIVERY",
      "occurred_at": "2026-12-16T15:38:32.213032Z",
      "note": "Loaded onto courier vehicle"
    },
    {
      "status": "NEXT_STOP",
      "occurred_at": "2026-12-16T15:38:32.213032Z",
      "note": "First stop dispatched as NEXT_STOP"
    }
  ]
}
```

### Stop Completion & Dynamic ETA Cascade (`POST /api/v1/parcels/{parcel_id}/transition`)

```json
{
  "parcel": {
    "id": "ff61ed12-148f-4756-9561-50a0c226ebaf",
    "external_ref": "BFN-ORD-903",
    "status": "DELIVERED",
    "delivered_at": "2026-12-16T15:38:32.370070Z"
  },
  "promoted_next_parcel": {
    "id": "95ada211-0471-41ec-9676-a38cfb4c9309",
    "external_ref": "BFN-ORD-902",
    "status": "NEXT_STOP",
    "stop_sequence": 2,
    "eta_earliest": "2026-12-16T15:49:41.828343Z",
    "eta_latest": "2026-12-16T16:04:41.828343Z"
  },
  "route_status": "IN_PROGRESS",
  "remaining_stop_count": 5
}
```

### Illegal State Transition (`409 Conflict`)

```json
{
  "error_code": "INVALID_STATE_TRANSITION",
  "detail": "Parcel 'ff61ed12-148f-4756-9561-50a0c226ebaf': Illegal state transition from 'DELIVERED' to 'SORTED'."
}
```
