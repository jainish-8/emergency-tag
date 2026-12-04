"""QR generation for stickers."""
import io

import segno

from app.config import get_settings
from app.security import derive_token


def tag_url(tag_id: str, version: int) -> str:
    return f"{get_settings().base_url.rstrip('/')}/t/{derive_token(tag_id, version)}"


def make_qr_svg(url: str) -> bytes:
    """Error correction Q (25%) so the code survives scratches and dirt; 4-module quiet zone."""
    qr = segno.make(url, error="q")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=10, border=4)
    return buf.getvalue()
