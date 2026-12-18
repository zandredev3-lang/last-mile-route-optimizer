# Last-Mile Parcel Tracking & Route Optimization Platform — Architecture (arc42)

## 1. Introduction and Goals

### 1.1 Requirements Overview
Last-mile delivery operations routinely give recipients vague *"out for delivery today"* windows because static dispatch manifests ignore stop ordering and fail to propagate real-time progress downstream. This platform solves both problems by:

1. **Optimizing multi-stop delivery manifests** from a depot origin using Haversine geodesic distances, Nearest-Neighbor tour construction, and 2-opt local search refinement.
2. **Enforcing a strict parcel state machine** (`MANIFESTED -> SORTED -> OUT_FOR_DELIVERY -> NEXT_STOP -> DELIVERED | FAILED_ATTEMPT`) backed by an immutable event audit log (`parcel_events`).
3. **Recalculating live customer ETA windows** (`eta_earliest`, `eta_latest`) and queue positions (`stops_away`) dynamically whenever a stop is completed, fails, or encounters a route delay.
4. **Isolating public recipient tracking** behind cryptographically random `tracking_token`s so customers see live ETAs and coarse progress without exposing other recipients' addresses or PII.

### 1.2 Quality Goals

| Priority | Quality Goal | Architectural Mechanism |
| :--- | :--- | :--- |
| 1 | **Correctness & Determinism** | Pure `domain/` layer with zero framework imports, explicit state-transition table, deterministic tie-breaking in route optimization, and strict Python 3.12+ typing (zero `Any`). |
| 2 | **Auditability & Data Integrity** | Append-only `parcel_events` log, foreign keys (`PRAGMA foreign_keys=ON` on SQLite), check constraints, and SQLAlchemy 2.0 explicit unit-of-work transactions. |
| 3 | **Privacy by Design** | Public tracking endpoints accept only opaque high-entropy tokens and project a strict PII-free response schema. |
| 4 | **Portability & Zero-Friction Run** | SQLAlchemy 2.0 + Alembic schema designed for SQLite locally and PostgreSQL in production without vendor-specific column lock-in. |

### 1.3 Stakeholders

| Role | Interest |
| :--- | :--- |
| **Dispatcher** | Creates route manifests, triggers route optimization, monitors distance/time savings and SLA adherence. |
| **Courier / Driver** | Views ordered stop sequence and advances stop states (`DELIVERED`, `FAILED_ATTEMPT`, route delays). |
| **Recipient (Customer)** | Queries public tracking link/token for live ETA window, stops away, and delivery timeline. |
| **Platform Engineer** | Maintains strict layer boundaries, test coverage, and zero-downtime schema evolution via Alembic. |

---

## 2. Architecture Constraints

- **Language & Typing:** Python 3.12+ using native union/generic syntax (`X | None`, `list[T]`), `StrEnum`, `dataclasses`, and **zero `Any` types**.
- **Strict Layering:** `domain/` has zero external dependencies (no FastAPI, Pydantic, or SQLAlchemy imports). Dependencies point strictly inward toward `domain/`.
- **Persistence:** SQLite (`sqlite:///./last_mile.db`) for local execution; all column types, constraints, and indexes are PostgreSQL-compatible (`Uuid`, timezone-aware `DateTime`, non-native `Enum` + `CheckConstraint`).
- **Frontend:** Dependency-free static HTML/Vanilla JS + Leaflet.js (OpenStreetMap tiles) served directly by FastAPI under `/static`.

---

## 3. System Scope and Context

### 3.1 Business & Technical Context

```mermaid
flowchart LR
    Dispatcher["Dispatcher / Ops UI"] -->|"REST JSON (Create Manifest, Optimize, Telemetry)"| API["FastAPI Platform"]
    Driver["Courier / Driver Client"] -->|"REST JSON (Advance Stop, Report Delay)"| API
    Recipient["Parcel Recipient"] -->|"GET /api/v1/track/{tracking_token}"| API
    MapUI["Static Map UI (Leaflet.js)"] -->|"REST JSON + Static Assets"| API
    MapUI -->|"Map Tiles (HTTPS)"| OSM["OpenStreetMap Tile Server"]
    API -->|"SQLAlchemy 2.0 / Alembic"| DB[("SQLite (Local) / PostgreSQL (Prod)")]
```

| Interface | Protocol / Format | Purpose |
| :--- | :--- | :--- |
| Dispatcher & Driver API | HTTP/1.1 JSON (`/api/v1/routes/...`, `/api/v1/parcels/...`) | Manifest ingestion, route optimization, stop progression, telemetry. |
| Public Tracking API | HTTP/1.1 JSON (`/api/v1/track/{tracking_token}`) | Read-only, token-scoped recipient ETA & timeline lookup. |
| Map Frontend | Static HTML/JS + Leaflet.js | Route polyline, numbered stop pins, and recipient tracking card. |
| Database | SQLite file / PostgreSQL TCP | Transactional state for routes, parcels, and immutable audit events. |

---

## 4. Solution Strategy

1. **Clean Layered Modular Monolith:** Separate pure algorithmic and invariant logic (`domain/`) from persistence (`repositories/`), transactional orchestration (`services/`), and HTTP/serialization (`api/`).
2. **Deterministic Heuristic Optimization:** Construct an initial feasible tour from the depot using Nearest-Neighbor and refine it via 2-opt edge swaps until local optimality, comparing optimized vs. input-order distance and travel time.
3. **Explicit State Machine + Event Audit:** Centralize allowed transitions in an immutable transition mapping. Every status change validates the transition, mutates the parcel row, appends a `parcel_events` record, and triggers downstream ETA recalculation in one atomic database transaction.
4. **PII-Isolated Projections:** Separate internal manifest schemas from public tracking schemas at the API boundary so recipient tracking never queries or serializes sibling stop coordinates or customer names/addresses.

---

## 5. Building Block View

### 5.1 Level 1 — Layered Architecture

```mermaid
flowchart TB
    subgraph API["api/ (FastAPI & Pydantic v2)"]
        Routes["Dispatcher, Driver & Tracking Routers"]
        Schemas["Request / Response Schemas"]
        Errors["Domain-to-HTTP Exception Handlers"]
    end

    subgraph Services["services/ (Use-Case Orchestration)"]
        DispatchSvc["Route & Optimization Service"]
        TrackingSvc["Tracking & Dynamic ETA Service"]
    end

    subgraph Domain["domain/ (Pure Python, Zero Frameworks)"]
        Enums["RouteStatus, ParcelStatus"]
        Optimizer["optimizer.py (Haversine, NN + 2-opt)"]
        StateMachine["state_machine.py (Transition Rules)"]
        Exceptions["Domain Exceptions"]
    end

    subgraph Repositories["repositories/ (SQLAlchemy 2.0)"]
        Models["ORM Models: Route, Parcel, ParcelEvent"]
        Repo["Route & Parcel Repositories"]
        DB["Engine, Session, SQLite FK Pragma"]
    end

    Routes --> DispatchSvc
    Routes --> TrackingSvc
    DispatchSvc --> Optimizer
    DispatchSvc --> Repo
    TrackingSvc --> StateMachine
    TrackingSvc --> Optimizer
    TrackingSvc --> Repo
    Repo --> Models
    Models --> Enums
```

### 5.2 Level 2 — Module Responsibilities

| Package / Module | Responsibility | Allowed Dependencies |
| :--- | :--- | :--- |
| `last_mile.domain` | Pure route optimization (Haversine distance matrix, Nearest-Neighbor, 2-opt, ETA travel-time math), parcel state machine, domain exceptions, enums. | Python stdlib only (`math`, `dataclasses`, `datetime`, `enum`). |
| `last_mile.repositories` | SQLAlchemy 2.0 declarative models (`Route`, `Parcel`, `ParcelEvent`), session management, CRUD & query repositories, Alembic migrations. | `domain.enums`, `sqlalchemy`. |
| `last_mile.services` | Transactional workflows: manifest creation, optimization persistence, stop progression, delay propagation, dynamic ETA cascade, telemetry aggregation. | `domain`, `repositories`. |
| `last_mile.api` | FastAPI app factory, Pydantic v2 DTOs, dependency injection, domain exception to HTTP status mapping (`409 Conflict`, `404 Not Found`, `422 Unprocessable Content`). | `services`, `domain`, `fastapi`, `pydantic`. |
| `static/` | Vanilla HTML/CSS/JS + Leaflet.js map visualization and live recipient tracking card. | Browser DOM + Leaflet CDN + Platform REST API. |

### 5.3 Relational Data Model

```mermaid
erDiagram
    ROUTES ||--o{ PARCELS : contains
    ROUTES ||--o{ PARCEL_EVENTS : scopes
    PARCELS ||--o{ PARCEL_EVENTS : records

    ROUTES {
        uuid id PK
        string code UK
        string driver_name
        string vehicle_id
        string status
        string depot_name
        float depot_lat
        float depot_lon
        datetime departure_at
        float avg_speed_kmh
        float stop_dwell_minutes
        float delay_minutes
        float unoptimized_distance_km
        float optimized_distance_km
        float estimated_minutes_saved
        datetime optimized_at
        datetime created_at
        datetime updated_at
    }

    PARCELS {
        uuid id PK
        uuid route_id FK
        string tracking_token UK
        string external_ref
        string recipient_name
        string address_line
        string suburb
        float delivery_lat
        float delivery_lon
        datetime window_start
        datetime window_end
        string status
        int stop_sequence
        datetime eta_earliest
        datetime eta_latest
        datetime delivered_at
        string failure_reason
        datetime created_at
        datetime updated_at
    }

    PARCEL_EVENTS {
        uuid id PK
        uuid parcel_id FK
        uuid route_id FK
        string from_status
        string to_status
        string actor
        string note
        datetime occurred_at
    }
```

---

## 6. Runtime View

### 6.1 Manifest Creation & Route Optimization

```mermaid
sequenceDiagram
    actor Dispatcher
    participant API as FastAPI Router
    participant Service as RouteService
    participant Domain as optimizer.py
    participant DB as SQLite / SQLAlchemy

    Dispatcher->>API: POST /api/v1/routes/{id}/optimize
    API->>Service: optimize_route(route_id)
    Service->>DB: Load Route + Parcels
    Service->>Domain: solve_route(depot, stops, speed, dwell, departure)
    Domain-->>Service: OrderedStops + Unoptimized/Optimized km + Minutes Saved
    Service->>DB: Update stop_sequence, ETAs, Route metrics, status=OPTIMIZED
    Service-->>API: OptimizationTelemetry
    API-->>Dispatcher: 200 OK (Route telemetry + ordered stops)
```

### 6.2 Stop Completion & Dynamic ETA Cascade

```mermaid
sequenceDiagram
    actor Driver
    participant API as FastAPI Router
    participant Service as TrackingService
    participant SM as state_machine.py
    participant Domain as optimizer.py
    participant DB as SQLite / SQLAlchemy

    Driver->>API: POST /api/v1/parcels/{id}/transition (DELIVERED or FAILED_ATTEMPT)
    API->>Service: advance_parcel_status(parcel_id, target_status, actor, note)
    Service->>DB: Load Parcel + Route + Remaining Stops
    Service->>SM: validate_transition(current_status, target_status)
    alt Illegal Transition
        SM-->>Service: raises InvalidStateTransitionError
        Service-->>API: propagated
        API-->>Driver: 409 Conflict
    else Legal Transition
        SM-->>Service: Transition valid
        Service->>DB: Update parcel status + append ParcelEvent
        Service->>SM: validate_transition(next_stop.status, NEXT_STOP)
        Service->>DB: Promote next pending parcel to NEXT_STOP + append ParcelEvent
        Service->>Domain: compute_eta_schedule(current_anchor, remaining_stops, speed, dwell, delay)
        Domain-->>Service: Updated (eta_earliest, eta_latest) per remaining parcel
        Service->>DB: Persist updated ETAs and commit transaction
        Service-->>API: Updated route & parcel state
        API-->>Driver: 200 OK
    end
```

### 6.3 Public Recipient Tracking Lookup

```mermaid
sequenceDiagram
    actor Recipient
    participant API as Tracking Router
    participant Service as TrackingService
    participant DB as SQLite / SQLAlchemy

    Recipient->>API: GET /api/v1/track/{tracking_token}
    API->>Service: get_public_tracking(tracking_token)
    Service->>DB: Query Parcel by unique tracking_token + ordered ParcelEvents + Route progress
    Service-->>API: PublicTrackingView (stops_away, eta_earliest, eta_latest, coarse locality, events)
    API-->>Recipient: 200 OK (Zero sibling addresses or PII)
```

---

## 7. Deployment View

- **Local Development / Portfolio Demo:** Single Uvicorn ASGI process serving FastAPI + `/static` assets, reading/writing a local SQLite file (`last_mile.db`) initialized via Alembic (`alembic upgrade head`).
- **Production Target:** Containerized stateless FastAPI workers behind an HTTPS reverse proxy (Nginx / Envoy / Cloud Load Balancer) connected to managed PostgreSQL 16+ with connection pooling (`psycopg` + SQLAlchemy). Because all state lives in relational tables and `domain/` is stateless and deterministic, API instances scale horizontally without sticky sessions.

---

## 8. Cross-Cutting Concepts

- **Strict State Machine & Auditability:** `ParcelStatus` transitions are governed by an explicit adjacency map. Terminal state `DELIVERED` has no outgoing transitions. Every mutation writes an immutable `parcel_events` row in the same database transaction.
- **Error Handling & HTTP Semantics:**
  - `InvalidStateTransitionError` -> `409 Conflict`
  - `EntityNotFoundError` -> `404 Not Found`
  - `DomainValidationError` (invalid coordinates, negative speed/dwell, invalid time window) -> `422 Unprocessable Content`
- **Security & Privacy:** Public tracking tokens are generated using `secrets.token_urlsafe(24)` (192 bits of entropy), preventing sequential enumeration. Public endpoints never expose `recipient_name`, `address_line`, or other stops' coordinates.

---

## 9. Architecture Decisions

### ADR-001: Nearest-Neighbor + 2-opt Local Search for Route Optimization

- **Status:** Accepted
- **Context:** Last-mile delivery routes typically contain 10–150 stops per courier shift. An exact Traveling Salesperson / Vehicle Routing Problem (TSP/VRP) solver using Held-Karp dynamic programming ($O(n^2 2^n)$) or integer linear programming (ILP) becomes computationally prohibitive beyond ~20 stops or introduces heavy native solver dependencies (e.g., OR-Tools C++ bindings) that violate the zero-dependency pure-Python `domain/` constraint.
- **Decision:** Implement an **open-path** route solver in pure Python using:
  1. **Haversine Distance Matrix:** Great-circle distances in kilometers between depot and all stop coordinates.
  2. **Nearest-Neighbor Construction:** Greedy $O(n^2)$ tour construction starting from the depot, breaking ties deterministically (e.g., earlier `window_end`, then input index) and respecting soft/hard time-window ordering preferences.
  3. **2-opt Local Search Refinement:** Iteratively evaluates non-adjacent edge swaps that reverse a sub-segment whenever total route distance strictly improves (beyond floating-point epsilon), preserving the fixed depot origin.
- **Consequences:**
  - *Positive:* Zero external dependencies; deterministic sub-10ms execution for typical 20–100 stop urban routes; typically eliminates 10–25% of crossing-path mileage over naive insertion/Nearest-Neighbor alone; simple to test and verify mathematically.
  - *Negative / Trade-off:* Heuristic solution is locally optimal rather than globally proven optimal, and Haversine measures straight-line geodesic distance rather than road-network turn-by-turn distance (a configurable urban speed factor compensates for road-network circuity). Future iterations can swap in an OSRM/Valhalla distance matrix behind a domain port without changing `services/` or `api/`.

### ADR-002: SQLAlchemy 2.0 + Non-Native Enums for SQLite/PostgreSQL Portability

- **Status:** Accepted
- **Context:** Local portfolio execution requires zero-friction SQLite startup, while production readiness targets PostgreSQL.
- **Decision:** Use SQLAlchemy 2.0 `Mapped[...]` annotations with `Uuid`, timezone-aware `DateTime(timezone=True)`, `Enum(..., native_enum=False, length=32)`, explicit `CheckConstraint`s, and a SQLite `PRAGMA foreign_keys=ON` connection hook.
- **Consequences:** Identical ORM models and Alembic migrations run cleanly on both SQLite and PostgreSQL without conditional dialect branching or `ALTER TYPE ... ADD VALUE` migration locks.

---

## 10. Quality Requirements

- **Unit Testability:** `domain/optimizer.py` and `domain/state_machine.py` must be testable in milliseconds with `pytest` and zero database or HTTP mocks.
- **Edge-Case Determinism:** Empty manifests (0 parcels) and single-stop manifests must return valid zero/single-leg metrics without division-by-zero or index errors.
- **API Integrity:** Every illegal state transition via HTTP must roll back cleanly, preserve existing `parcel_events`, and return RFC-compliant JSON error details with HTTP `409`.

---

## 11. Risks and Technical Debts

| Risk | Mitigation |
| :--- | :--- |
| Haversine underestimates true road distance in cities with rivers, highways, or one-way grids. | Parameterize `avg_speed_kmh` as effective urban travel speed and expose dynamic `delay_minutes` / ETA buffer half-width (`eta_window_half_width_minutes`). |
| Concurrent driver updates on the same route could race on `NEXT_STOP` promotion. | Wrap state updates + cascade recalculation in a single database transaction; PostgreSQL deployment can add `SELECT ... FOR UPDATE` on the route row. |

---

## 12. Glossary

- **Manifest / Route:** A courier's scheduled batch of parcels departing a depot at a planned `departure_at` timestamp.
- **Stop Dwell Time:** Fixed service time (`stop_dwell_minutes`) spent parking, walking, and handing off at each stop.
- **2-opt:** Local search operator that removes two edges from a tour and reconnects the path in reversed order if total distance decreases.
- **Dynamic ETA Cascade:** Automatic recomputation of `eta_earliest`, `eta_latest`, and `stops_away` for all remaining parcels when a stop completes or a delay is reported.
