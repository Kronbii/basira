"""M4 clinic branding: profile fields, logo upload validation, licence disclosure."""
from __future__ import annotations

import io

from PIL import Image

from app.api.clinics import MAX_LOGO_BYTES
from tests.conftest import auth_headers, completed_analysis, login, png_bytes


def _big_png(target_bytes: int = MAX_LOGO_BYTES + 200_000) -> bytes:
    """A genuine PNG comfortably over the 2 MB limit (random noise resists deflate)."""
    import os

    side = 1400
    noise = os.urandom(side * side * 3)
    buf = io.BytesIO()
    Image.frombytes("RGB", (side, side), noise).save(buf, format="PNG")
    content = buf.getvalue()
    assert len(content) > MAX_LOGO_BYTES, len(content)
    return content


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


def test_clinic_profile_round_trips_the_new_fields(client, clinic_a):
    token = login(client, "owner.a@test.dev")
    before = client.get("/api/v1/clinics/me", headers=auth_headers(token)).json()
    assert before["logo_url"] is None
    assert before["consult_fee_usd"] == 40  # sensible default for the ROI maths
    assert before["license_number"] is None

    updated = client.put(
        "/api/v1/clinics/me",
        json={
            "license_number": "MOPH-BEY-2019-0142",
            "doctor_signature_name": "Dr. Rana Awad, MD",
            "consent_text": "Consent on file per Law 81/2018 art. 91.",
            "consult_fee_usd": 65,
        },
        headers=auth_headers(token),
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["license_number"] == "MOPH-BEY-2019-0142"
    assert body["doctor_signature_name"] == "Dr. Rana Awad, MD"
    assert body["consent_text"] == "Consent on file per Law 81/2018 art. 91."
    assert body["consult_fee_usd"] == 65

    assert client.get("/api/v1/clinics/me", headers=auth_headers(token)).json() == body


# ---------------------------------------------------------------------------
# Logo upload
# ---------------------------------------------------------------------------


def test_logo_upload_and_serve(client, clinic_a):
    token = login(client, "owner.a@test.dev")
    response = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", png_bytes(180, (20, 60, 120)), "image/png")},
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    logo_url = response.json()["logo_url"]
    clinic_id = clinic_a["clinic"].id
    assert logo_url == f"/api/v1/assets/branding/{clinic_id}/logo.png"

    served = client.get(f"{logo_url}?token={token}")
    assert served.status_code == 200
    assert served.content.startswith(b"\x89PNG")


def test_logo_replacement_leaves_no_stale_file(client, clinic_a):
    token = login(client, "owner.a@test.dev")
    client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", png_bytes(64), "image/png")},
        headers=auth_headers(token),
    )
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (9, 9, 9)).save(buf, format="JPEG")
    second = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.jpg", buf.getvalue(), "image/jpeg")},
        headers=auth_headers(token),
    )
    assert second.status_code == 200, second.text
    assert second.json()["logo_url"].endswith("logo.jpg")

    # The superseded PNG is gone, so it can never be served again.
    stale = client.get(
        f"/api/v1/assets/branding/{clinic_a['clinic'].id}/logo.png?token={token}"
    )
    assert stale.status_code == 404


def test_logo_rejects_oversized_upload(client, clinic_a):
    token = login(client, "owner.a@test.dev")
    response = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("huge.png", _big_png(), "image/png")},
        headers=auth_headers(token),
    )
    assert response.status_code == 413
    assert client.get("/api/v1/clinics/me", headers=auth_headers(token)).json()[
        "logo_url"
    ] is None


def test_logo_rejects_non_image_content_type(client, clinic_a):
    token = login(client, "owner.a@test.dev")
    response = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("evil.pdf", b"%PDF-1.4 not an image", "application/pdf")},
        headers=auth_headers(token),
    )
    assert response.status_code == 415


def test_logo_rejects_a_renamed_non_image(client, clinic_a):
    """A declared content type is not evidence — the pixels are."""
    token = login(client, "owner.a@test.dev")
    response = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", b"MZ\x90\x00 this is an executable", "image/png")},
        headers=auth_headers(token),
    )
    assert response.status_code == 400


def test_logo_rejects_gif_even_when_readable(client, clinic_a):
    token = login(client, "owner.a@test.dev")
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (1, 2, 3)).save(buf, format="GIF")
    response = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", buf.getvalue(), "image/png")},
        headers=auth_headers(token),
    )
    assert response.status_code == 415


def test_logo_removal_deletes_the_file_and_clears_the_profile(client, clinic_a):
    """A wrong logo must come off every future report — bytes and reference both."""
    token = login(client, "owner.a@test.dev")
    logo_url = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", png_bytes(), "image/png")},
        headers=auth_headers(token),
    ).json()["logo_url"]
    assert client.get(f"{logo_url}?token={token}").status_code == 200

    removed = client.delete("/api/v1/clinics/me/logo", headers=auth_headers(token))
    assert removed.status_code == 200, removed.text
    assert removed.json()["logo_url"] is None
    assert client.get("/api/v1/clinics/me", headers=auth_headers(token)).json()[
        "logo_url"
    ] is None
    # The file is gone, not merely unreferenced.
    assert client.get(f"{logo_url}?token={token}").status_code == 404

    # Idempotent: removing again is a no-op, not a 404.
    again = client.delete("/api/v1/clinics/me/logo", headers=auth_headers(token))
    assert again.status_code == 200
    assert again.json()["logo_url"] is None


def test_only_the_owner_may_remove_a_logo(client, clinic_a):
    token = login(client, "owner.a@test.dev")
    client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", png_bytes(), "image/png")},
        headers=auth_headers(token),
    )
    for email in ("doctor.a@test.dev", "tech.a@test.dev"):
        response = client.delete(
            "/api/v1/clinics/me/logo", headers=auth_headers(login(client, email))
        )
        assert response.status_code == 403, email
    assert client.get("/api/v1/clinics/me", headers=auth_headers(token)).json()[
        "logo_url"
    ] is not None


def test_logo_removal_is_tenant_scoped(client, clinic_a, clinic_b):
    """Clinic B removing its (absent) logo must not touch clinic A's file."""
    token_a = login(client, "owner.a@test.dev")
    logo_url = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", png_bytes(), "image/png")},
        headers=auth_headers(token_a),
    ).json()["logo_url"]

    token_b = login(client, "owner.b@test.dev")
    assert (
        client.delete("/api/v1/clinics/me/logo", headers=auth_headers(token_b)).status_code
        == 200
    )
    assert client.get(f"{logo_url}?token={token_a}").status_code == 200


def test_only_the_owner_may_upload_a_logo(client, clinic_a):
    for email in ("doctor.a@test.dev", "tech.a@test.dev"):
        token = login(client, email)
        response = client.post(
            "/api/v1/clinics/me/logo",
            files={"file": ("logo.png", png_bytes(), "image/png")},
            headers=auth_headers(token),
        )
        assert response.status_code == 403, email


def test_branding_assets_are_tenant_isolated(client, clinic_a, clinic_b):
    token_a = login(client, "owner.a@test.dev")
    logo_url = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", png_bytes(), "image/png")},
        headers=auth_headers(token_a),
    ).json()["logo_url"]

    token_b = login(client, "owner.b@test.dev")
    assert client.get(f"{logo_url}?token={token_b}").status_code == 404
    assert client.get("/api/v1/clinics/me", headers=auth_headers(token_b)).json()[
        "logo_url"
    ] is None


# ---------------------------------------------------------------------------
# Licence transparency
# ---------------------------------------------------------------------------


def test_analysis_exposes_model_licensing(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    detail = client.get(
        f"/api/v1/analyses/{analysis_id}", headers=auth_headers(token)
    ).json()

    licensing = detail["models_licensing"]
    assert isinstance(licensing, list) and len(licensing) == 3
    by_id = {row["model_id"]: row for row in licensing}
    assert set(by_id) == {"retfound_green", "visionfm", "hrvrl"}
    for row in licensing:
        assert set(("model_id", "display_name", "stub", "licence_class")) <= set(row)
        # Every council member ran stubbed here, so no real weight licence applies.
        assert row["stub"] is True
        assert row["licence_class"] == "mock"
    assert detail["research_mode"] is True

    # The pre-M4 fields are untouched.
    assert detail["consensus"]["top_label"] == "dr_moderate"
    assert len(detail["models"]) == 3
    assert detail["review"]["status"] == "pending"
    assert detail["recall"] is None


def test_licence_classes_for_real_weights():
    from app.services import licensing

    summary = licensing.summarize(
        [
            {"model_id": "retfound_green", "stub": False},
            {"model_id": "visionfm", "stub": False},
            {"model_id": "hrvrl", "stub": False},
            {"model_id": "dinov2", "stub": False},
            {"model_id": "brand_new_thing", "stub": False},
        ]
    )
    classes = {row["model_id"]: row["licence_class"] for row in summary["models"]}
    assert classes == {
        "retfound_green": "non_commercial",
        "visionfm": "non_commercial",
        "hrvrl": "unlicensed",
        "dinov2": "permissive",
        "brand_new_thing": "unlicensed",  # unknown ids are conservative by default
    }
    assert summary["research_mode"] is True

    clean = licensing.summarize([{"model_id": "dinov2", "stub": False}])
    assert clean["research_mode"] is False
