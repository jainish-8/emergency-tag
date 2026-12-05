"""QR and print-ready sticker PDF generation."""
import io

import segno
from reportlab.graphics.barcode import qr as rl_qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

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


def make_sticker_pdf(url: str, *, label: str, tag_type: str = "helmet") -> bytes:
    """Generate a print-ready A4 PDF sheet with 4 emergency stickers and cut marks."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    page_w, page_h = A4

    card_w = 72 * mm
    card_h = 90 * mm
    gap_x = 16 * mm
    gap_y = 20 * mm
    start_x = (page_w - (2 * card_w + gap_x)) / 2
    start_y = page_h - 45 * mm - card_h

    qr_size = 44 * mm

    for row in range(2):
        for col in range(2):
            x = start_x + col * (card_w + gap_x)
            y = start_y - row * (card_h + gap_y)

            # Outer cut marks (subtle dashed border)
            c.saveState()
            c.setStrokeColor(colors.HexColor("#9ca3af"))
            c.setDash(3, 3)
            c.rect(x, y, card_w, card_h)
            c.restoreState()

            # Red emergency header band
            header_h = 13 * mm
            c.setFillColor(colors.HexColor("#c0392b"))
            c.rect(x, y + card_h - header_h, card_w, header_h, fill=1, stroke=0)

            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 10)
            c.drawCentredString(
                x + card_w / 2,
                y + card_h - 8.5 * mm,
                "IN EMERGENCY, SCAN",
            )

            # High-contrast QR with level Q error correction
            qr_widget = rl_qr.QrCodeWidget(url, barLevel="Q")
            bounds = qr_widget.getBounds()
            w = bounds[2] - bounds[0]
            h = bounds[3] - bounds[1]
            drawing = Drawing(
                qr_size,
                qr_size,
                transform=[qr_size / w, 0, 0, qr_size / h, 0, 0],
            )
            drawing.add(qr_widget)
            qr_x = x + (card_w - qr_size) / 2
            qr_y = y + 24 * mm
            drawing.drawOn(c, qr_x, qr_y)

            # Footer text
            c.setFillColor(colors.HexColor("#111827"))
            c.setFont("Helvetica-Bold", 9)
            c.drawCentredString(x + card_w / 2, y + 17 * mm, label[:28])

            c.setFillColor(colors.HexColor("#4b5563"))
            c.setFont("Helvetica", 7.5)
            c.drawCentredString(
                x + card_w / 2,
                y + 11 * mm,
                f"Tag type: {tag_type}  |  No app needed",
            )
            c.drawCentredString(
                x + card_w / 2,
                y + 6 * mm,
                "Point phone camera to view medical info & alert family",
            )

    c.showPage()
    c.save()
    return buf.getvalue()
