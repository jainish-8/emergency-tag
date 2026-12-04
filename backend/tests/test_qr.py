from app.services.qr import make_qr_svg, tag_url


def test_qr_is_svg_and_url_has_short_token():
    url = tag_url("abc123", 1)
    assert url.startswith("http") and "/t/" in url
    assert len(url.split("/t/")[1]) == 22
    assert make_qr_svg(url).lstrip().startswith(b"<?xml") or b"<svg" in make_qr_svg(url)
