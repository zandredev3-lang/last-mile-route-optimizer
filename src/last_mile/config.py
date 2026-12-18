"""Runtime configuration loaded from environment variables with safe local defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Settings:
    """Application settings without external framework dependencies."""

    app_name: str
    database_url: str
    default_avg_speed_kmh: float
    default_stop_dwell_minutes: float
    eta_window_half_width_minutes: float


def get_settings() -> Settings:
    """Read application settings from environment variables."""
    return Settings(
        app_name=os.getenv("LAST_MILE_APP_NAME", "Last-Mile Route & Tracking Platform"),
        database_url=os.getenv("LAST_MILE_DATABASE_URL", "sqlite:///./last_mile.db"),
        default_avg_speed_kmh=float(os.getenv("LAST_MILE_DEFAULT_AVG_SPEED_KMH", "35.0")),
        default_stop_dwell_minutes=float(
            os.getenv("LAST_MILE_DEFAULT_STOP_DWELL_MINUTES", "4.0")
        ),
        eta_window_half_width_minutes=float(
            os.getenv("LAST_MILE_ETA_WINDOW_HALF_WIDTH_MINUTES", "7.5")
        ),
    )
