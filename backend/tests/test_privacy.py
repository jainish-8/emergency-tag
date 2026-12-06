"""Every privacy rule has a test: hidden fields must never reach a stranger."""
from app.models import EmergencyContact


def test_only_public_fields_are_shown(client, make_tag):
    _, token = make_tag(public_fields=["blood_group"])
    html = client.get(f"/t/{token}").text
    assert "B+" in html
    for hidden in ("Penicillin", "Metformin", "Type 1 diabetes", "City Hospital", "20-29"):
        assert hidden not in html


def test_enabling_a_field_shows_it(client, make_tag):
    _, token = make_tag(public_fields=["blood_group", "allergies", "medicines"])
    html = client.get(f"/t/{token}").text
    assert "Penicillin" in html and "Metformin" in html
    assert "Type 1 diabetes" not in html


def test_contact_number_hidden_by_default(client, make_tag):
    _, token = make_tag()
    html = client.get(f"/t/{token}").text
    assert "9999900000" not in html
    assert "tel:112" in html  # emergency numbers are always present


def test_contact_number_shown_only_when_owner_enabled(client, make_tag):
    contacts = [
        EmergencyContact(
            name="Mom",
            relation="Mother",
            phone="+91 99999-00000",
            priority=1,
            show_number_on_page=True,
        )
    ]
    _, token = make_tag(contacts=contacts)
    assert "tel:+919999900000" in client.get(f"/t/{token}").text


def test_opted_out_contact_never_shown(client, make_tag):
    contacts = [
        EmergencyContact(
            name="Mom",
            phone="+919999900000",
            show_number_on_page=True,
            opted_out=True,
        )
    ]
    _, token = make_tag(contacts=contacts)
    assert "9999900000" not in client.get(f"/t/{token}").text


def test_script_injection_is_escaped(client, make_tag, db):
    from app.security import encrypt_json
    tag, token = make_tag(public_fields=["allergies"])
    tag.profile.medical_data_enc = encrypt_json({"allergies": ["<script>alert(1)</script>"]})
    db.commit()
    html = client.get(f"/t/{token}").text
    assert "<script>alert(1)</script>" not in html


def test_unknown_token_gives_generic_404(client):
    r = client.get("/t/doesnotexist1234567890")
    assert r.status_code == 404 and "112" in r.text


def test_paused_and_revoked_tags_show_nothing(client, make_tag):
    for status in ("paused", "revoked"):
        _, token = make_tag(status=status)
        r = client.get(f"/t/{token}")
        assert r.status_code == 404 and "B+" not in r.text


def test_security_headers_and_no_cache(client, make_tag):
    _, token = make_tag()
    r = client.get(f"/t/{token}")
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-robots-tag"] == "noindex"
    csp = r.headers["content-security-policy"]
    assert "script-src 'nonce-" in csp
    assert "base-uri 'none'" in csp
    assert "form-action 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"


def test_unknown_or_empty_blood_group_is_not_shown(client, db, make_tag):
    tag, token = make_tag(public_fields=["blood_group"])
    tag.profile.blood_group = "unknown"
    db.commit()
    html = client.get(f"/t/{token}").text
    assert "unknown" not in html.lower()
    assert "Blood group" not in html

    tag.profile.blood_group = ""
    db.commit()
    html_empty = client.get(f"/t/{token}").text
    assert "Blood group" not in html_empty


def test_display_name_and_notes_visibility_toggles(client, db, make_tag):
    from app.security import encrypt_json

    tag, token = make_tag(public_fields=["blood_group"])
    tag.profile.medical_data_enc = encrypt_json(
        {"notes": "Carry spare EpiPen in front pocket <script>alert(1)</script>"}
    )
    db.commit()

    hidden_html = client.get(f"/t/{token}").text
    assert "Rohan" not in hidden_html
    assert "Emergency Tag Holder" in hidden_html
    assert "Carry spare EpiPen" not in hidden_html

    tag.profile.public_fields = ["display_name", "blood_group", "notes"]
    db.commit()

    shown_html = client.get(f"/t/{token}").text
    assert "Rohan" in shown_html
    assert "Carry spare EpiPen in front pocket" in shown_html
    assert "<script>alert(1)</script>" not in shown_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in shown_html
