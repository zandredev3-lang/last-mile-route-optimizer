"""Idempotent database seed script with realistic Bloemfontein & Johannesburg routes."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta

from last_mile.config import get_settings
from last_mile.repositories.db import (
    create_db_engine,
    create_session_factory,
    init_db,
    managed_session,
)
from last_mile.repositories.models import Base
from last_mile.repositories.route_repository import RouteRepository
from last_mile.services.route_service import (
    CreateManifestInput,
    NewParcelInput,
    NewParcelItemInput,
    RouteService,
)


def _build_manifests(departure_base: datetime) -> list[CreateManifestInput]:
    bloemfontein_manifest = CreateManifestInput(
        code="BFN-CENTRAL-01",
        depot_name="Bloemfontein CBD Hub",
        depot_lat=-29.1183,
        depot_lon=26.2249,
        departure_at=departure_base,
        driver_name="Thabo Mokoena",
        vehicle_id="FS-LM-104",
        avg_speed_kmh=38.0,
        stop_dwell_minutes=4.0,
        parcels=(
            NewParcelInput(
                external_ref="BFN-ORD-901",
                recipient_name="Lerato Ndlovu",
                address_line="14 Paul Kruger Ave",
                suburb="Universitas",
                delivery_lat=-29.1145,
                delivery_lon=26.1830,
                window_start=departure_base,
                window_end=departure_base + timedelta(hours=2),
                items=(
                    NewParcelItemInput(sku="ELEC-USB-C", name="65W GaN USB-C Charger", quantity=1),
                    NewParcelItemInput(sku="CABLE-2M", name="Braided USB-C Cable (2m)", quantity=2),
                ),
            ),
            NewParcelInput(
                external_ref="BFN-ORD-902",
                recipient_name="Pieter van Wyk",
                address_line="42 Waverley Rd",
                suburb="Waverley",
                delivery_lat=-29.0928,
                delivery_lon=26.2275,
                window_start=departure_base,
                window_end=departure_base + timedelta(hours=3),
                items=(
                    NewParcelItemInput(
                        sku="COF-BEANS-1KG", name="Single-Origin Coffee Beans 1kg", quantity=1
                    ),
                    NewParcelItemInput(
                        sku="FLT-PAPERS", name="V60 Pour-Over Filter Pack", quantity=1
                    ),
                ),
            ),
            NewParcelInput(
                external_ref="BFN-ORD-903",
                recipient_name="Nomsa Khumalo",
                address_line="88 Nelson Mandela Dr",
                suburb="Westdene",
                delivery_lat=-29.1120,
                delivery_lon=26.2112,
                window_start=departure_base,
                window_end=departure_base + timedelta(hours=2),
                items=(
                    NewParcelItemInput(
                        sku="AUDIO-NC-01", name="Wireless Noise-Canceling Headphones", quantity=1
                    ),
                    NewParcelItemInput(sku="CASE-HARD", name="Hardshell Carry Case", quantity=1),
                    NewParcelItemInput(sku="ADAPT-AIR", name="3.5mm Flight Adapter", quantity=1),
                ),
            ),
            NewParcelInput(
                external_ref="BFN-ORD-904",
                recipient_name="Johan Pretorius",
                address_line="19 Du Plooy Cres",
                suburb="Langenhoven Park",
                delivery_lat=-29.0992,
                delivery_lon=26.1522,
                window_start=departure_base,
                window_end=departure_base + timedelta(hours=3),
                items=(
                    NewParcelItemInput(
                        sku="HOME-LED-4P", name="Smart Warm LED Bulbs (4-Pack)", quantity=1
                    ),
                ),
            ),
            NewParcelInput(
                external_ref="BFN-ORD-905",
                recipient_name="Ayesha Patel",
                address_line="7 Louw Wepener St",
                suburb="Dan Pienaar",
                delivery_lat=-29.0865,
                delivery_lon=26.2041,
                window_start=departure_base,
                window_end=departure_base + timedelta(hours=3),
                items=(
                    NewParcelItemInput(
                        sku="BOOK-ARCH", name="Designing Data-Intensive Apps", quantity=1
                    ),
                    NewParcelItemInput(
                        sku="STAT-NOTE", name="A5 Dotted Hardcover Notebook", quantity=2
                    ),
                ),
            ),
            NewParcelInput(
                external_ref="BFN-ORD-906",
                recipient_name="Kagiso Molefe",
                address_line="31 Castelyn St",
                suburb="Pellissier",
                delivery_lat=-29.1562,
                delivery_lon=26.2015,
                window_start=departure_base,
                window_end=departure_base + timedelta(hours=4),
                items=(
                    NewParcelItemInput(
                        sku="SPORT-BOT", name="Insulated Steel Bottle 1L", quantity=1
                    ),
                    NewParcelItemInput(sku="SPORT-TOW", name="Microfiber Gym Towel", quantity=2),
                ),
            ),
        ),
    )

    johannesburg_manifest = CreateManifestInput(
        code="JHB-NORTH-02",
        depot_name="Sandton Micro-Fulfillment Hub",
        depot_lat=-26.1076,
        depot_lon=28.0567,
        departure_at=departure_base + timedelta(minutes=30),
        driver_name="Sipho Dlamini",
        vehicle_id="GP-LM-208",
        avg_speed_kmh=32.0,
        stop_dwell_minutes=5.0,
        parcels=(
            NewParcelInput(
                external_ref="JHB-ORD-401",
                recipient_name="Claire Botha",
                address_line="10 William Nicol Dr",
                suburb="Fourways",
                delivery_lat=-26.0172,
                delivery_lon=28.0091,
                items=(
                    NewParcelItemInput(
                        sku="KB-MECH-75", name="75% Mechanical Keyboard", quantity=1
                    ),
                    NewParcelItemInput(sku="WRIST-REST", name="Walnut Wrist Rest", quantity=1),
                ),
            ),
            NewParcelInput(
                external_ref="JHB-ORD-402",
                recipient_name="David Mahlangu",
                address_line="55 Oxford Rd",
                suburb="Rosebank",
                delivery_lat=-26.1467,
                delivery_lon=28.0416,
                items=(
                    NewParcelItemInput(
                        sku="CAM-WEBCAM", name="4K USB-C Conference Webcam", quantity=1
                    ),
                ),
            ),
            NewParcelInput(
                external_ref="JHB-ORD-403",
                recipient_name="Zanele Nkosi",
                address_line="23 Grosvenor Rd",
                suburb="Bryanston",
                delivery_lat=-26.0589,
                delivery_lon=28.0235,
                items=(
                    NewParcelItemInput(
                        sku="SKINCARE-01", name="SPF 50 Daily Moisturizer", quantity=2
                    ),
                    NewParcelItemInput(sku="SKINCARE-02", name="Vitamin C Serum 30ml", quantity=1),
                ),
            ),
            NewParcelInput(
                external_ref="JHB-ORD-404",
                recipient_name="Rohan Naidoo",
                address_line="18 Jan Smuts Ave",
                suburb="Randburg",
                delivery_lat=-26.0936,
                delivery_lon=27.9896,
                items=(
                    NewParcelItemInput(
                        sku="NET-MESH-2", name="Wi-Fi 6 Mesh Router (2-Pack)", quantity=1
                    ),
                ),
            ),
            NewParcelInput(
                external_ref="JHB-ORD-405",
                recipient_name="Mpho Sebeko",
                address_line="9 Atholl Oaklands Rd",
                suburb="Melrose",
                delivery_lat=-26.1319,
                delivery_lon=28.0686,
                items=(
                    NewParcelItemInput(sku="KITCH-KNIFE", name="Chef's Knife 20cm", quantity=1),
                    NewParcelItemInput(sku="KITCH-BOARD", name="Bamboo Cutting Board", quantity=1),
                ),
            ),
            NewParcelInput(
                external_ref="JHB-ORD-406",
                recipient_name="Hannah Meyer",
                address_line="77 Rivonia Rd",
                suburb="Morningside",
                delivery_lat=-26.0853,
                delivery_lon=28.0604,
                items=(
                    NewParcelItemInput(
                        sku="MON-STAND", name="Aluminum Dual Monitor Arm", quantity=1
                    ),
                    NewParcelItemInput(
                        sku="HDMI-21", name="Ultra High Speed HDMI Cable", quantity=2
                    ),
                ),
            ),
        ),
    )
    return [bloemfontein_manifest, johannesburg_manifest]


def seed_database(*, database_url: str | None = None, reset: bool = False) -> None:
    """Seed realistic South African delivery manifests and optimize them."""
    settings = get_settings()
    resolved_url = database_url if database_url is not None else settings.database_url
    engine = create_db_engine(resolved_url)
    if reset:
        Base.metadata.drop_all(bind=engine)
    init_db(engine)

    session_factory = create_session_factory(engine)
    departure_base = datetime.now(UTC).replace(second=0, microsecond=0) + timedelta(minutes=15)

    with managed_session(session_factory) as session:
        repo = RouteRepository(session)
        service = RouteService(
            session,
            eta_half_width_minutes=settings.eta_window_half_width_minutes,
        )

        for index, manifest in enumerate(_build_manifests(departure_base)):
            existing = repo.get_by_code(manifest.code)
            if existing is not None:
                print(f"[SKIP] Route {manifest.code} already exists ({existing.id})")
                continue

            route = service.create_manifest(manifest, actor="seed-script")
            route, plan = service.optimize_manifest(route.id)
            if index == 0:
                route = service.dispatch_route(route.id, actor="seed-script")

            print(
                f"[SEEDED] {route.code} ({route.status.value}) | "
                f"unoptimized={plan.unoptimized_distance_km:.2f} km -> "
                f"optimized={plan.optimized_distance_km:.2f} km "
                f"(saved {plan.distance_saved_km:.2f} km / {plan.estimated_minutes_saved:.1f} min)"
            )
            for parcel in sorted(route.parcels, key=lambda p: p.stop_sequence or 0):
                print(
                    f"   Stop {parcel.stop_sequence}: {parcel.external_ref} "
                    f"[{parcel.status.value}] ({parcel.suburb}) "
                    f"token={parcel.tracking_token}"
                )

    engine.dispose()


def main() -> None:
    """CLI entrypoint for seeding the local SQLite database."""
    parser = argparse.ArgumentParser(description="Seed Last-Mile demo routes.")
    parser.add_argument("--db-url", default=None, help="Optional database URL override.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate all tables before seeding.",
    )
    args = parser.parse_args()
    seed_database(database_url=args.db_url, reset=args.reset)


if __name__ == "__main__":
    main()
