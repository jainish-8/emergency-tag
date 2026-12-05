from app.services.qr import make_qr_svg, make_sticker_pdf, tag_url
from tests.conftest import authenticate_client


def test_qr_is_svg_and_url_has_short_token():
    url = tag_url("abc123", 1)
    assert url.startswith("http") and "/t/" in url
    assert len(url.split("/t/")[1]) == 22
    assert make_qr_svg(url).lstrip().startswith(b"<?xml") or b"<svg" in make_qr_svg(url)


def test_sticker_pdf_bytes():
    pdf = make_sticker_pdf("https://example.com/t/1234567890123456789012", label="Helmet")
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 500


def test_owner_qr_and_sticker_download_endpoints(client):
    authenticate_client(client, "qrowner@example.com")
    profile = client.post(
        "/api/profiles",
        json={"display_first_name": "Rohan", "age_band": "18-30", "blood_group": "O+"},
    ).json()
    tag = client.post(
        "/api/tags",
        json={"profile_id": profile["id"], "label": "Blue Helmet", "tag_type": "helmet"},
    ).json()

    svg_resp = client.get(f"/api/tags/{tag['id']}/qr.svg")
    assert svg_resp.status_code == 200
    assert "image/svg+xml" in svg_resp.headers["content-type"]
    assert b"<svg" in svg_resp.content

    pdf_resp = client.get(f"/api/tags/{tag['id']}/sticker.pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")

    client.post(f"/api/tags/{tag['id']}/revoke")
    assert client.get(f"/api/tags/{tag['id']}/qr.svg").status_code == 400
    assert client.get(f"/api/tags/{tag['id']}/sticker.pdf").status_code == 400
