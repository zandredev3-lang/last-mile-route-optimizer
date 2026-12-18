"""QR code SVG rendering helper backed by pure-Python segno."""

from __future__ import annotations

import io

import segno


def render_qr_svg(payload: str, *, scale: int = 5) -> str:
    """Encode ``payload`` into a crisp, standards-compliant SVG QR code."""
    qr = segno.make(payload, error="M")
    buffer = io.BytesIO()
    qr.save(buffer, kind="svg", scale=scale, dark="#0f172a", light="#ffffff")
    return buffer.getvalue().decode("utf-8")
