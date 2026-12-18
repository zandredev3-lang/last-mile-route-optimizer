"""Pure stdlib QR payload generation and constant-time package verification."""

from __future__ import annotations

import hmac
import secrets

from last_mile.domain.exceptions import QrVerificationError

_QR_PREFIX = "lm:v1:"


def generate_qr_secret() -> str:
    """Generate a high-entropy per-parcel secret for QR handoff verification."""
    return secrets.token_urlsafe(18)


def build_qr_payload(parcel_id: str, qr_secret: str) -> str:
    """Construct the canonical QR payload encoded on a parcel's label."""
    return f"{_QR_PREFIX}{parcel_id}:{qr_secret}"


def verify_qr_payload(
    *,
    expected_parcel_id: str,
    expected_secret: str,
    scanned_payload: str,
) -> None:
    """Verify a scanned QR payload matches ``expected_parcel_id`` in constant time."""
    normalized = scanned_payload.strip()
    if not normalized.startswith(_QR_PREFIX):
        raise QrVerificationError(
            expected_parcel_id,
            "Invalid QR code format: unrecognized Last-Mile QR header.",
        )

    expected_full = build_qr_payload(expected_parcel_id, expected_secret)
    if not hmac.compare_digest(normalized, expected_full):
        raise QrVerificationError(expected_parcel_id)
