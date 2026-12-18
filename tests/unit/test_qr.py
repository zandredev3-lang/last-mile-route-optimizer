"""Unit tests for pure domain QR payload generation and verification."""

from __future__ import annotations

import pytest

from last_mile.domain.exceptions import QrVerificationError
from last_mile.domain.qr import build_qr_payload, generate_qr_secret, verify_qr_payload


def test_qr_payload_round_trip_verifies_successfully() -> None:
    secret = generate_qr_secret()
    parcel_id = "11111111-2222-3333-4444-555555555555"
    payload = build_qr_payload(parcel_id, secret)

    verify_qr_payload(
        expected_parcel_id=parcel_id,
        expected_secret=secret,
        scanned_payload=f"  {payload}  ",
    )


def test_qr_verification_rejects_wrong_parcel_or_tampered_secret() -> None:
    secret = generate_qr_secret()
    other_secret = generate_qr_secret()
    parcel_a = "11111111-2222-3333-4444-555555555555"
    parcel_b = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    wrong_parcel_qr = build_qr_payload(parcel_b, other_secret)
    with pytest.raises(QrVerificationError):
        verify_qr_payload(
            expected_parcel_id=parcel_a,
            expected_secret=secret,
            scanned_payload=wrong_parcel_qr,
        )

    tampered_qr = build_qr_payload(parcel_a, other_secret)
    with pytest.raises(QrVerificationError):
        verify_qr_payload(
            expected_parcel_id=parcel_a,
            expected_secret=secret,
            scanned_payload=tampered_qr,
        )

    with pytest.raises(QrVerificationError):
        verify_qr_payload(
            expected_parcel_id=parcel_a,
            expected_secret=secret,
            scanned_payload="NOT-A-VALID-QR",
        )
