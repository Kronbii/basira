from __future__ import annotations

from pathlib import Path

from app.services import storage
from tests.conftest import auth_headers, login, png_bytes


def _upload_asset(client, token) -> str:
    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Maya", "last_name": "Saab", "dob": "1990-07-25", "sex": "F"},
        headers=auth_headers(token),
    ).json()
    study = client.post(
        "/api/v1/studies",
        json={"patient_id": patient["id"], "modality": "fundus", "eye": "OS"},
        headers=auth_headers(token),
    ).json()
    upload = client.post(
        f"/api/v1/studies/{study['id']}/images",
        files={"file": ("scan.png", png_bytes(), "image/png")},
        headers=auth_headers(token),
    )
    assert upload.status_code == 200
    return upload.json()["url"]


def test_asset_served_with_bearer_and_query_token(client, clinic_a):
    token = login(client, "doctor.a@test.dev")
    url = _upload_asset(client, token)

    with_header = client.get(url, headers=auth_headers(token))
    assert with_header.status_code == 200
    assert with_header.headers["content-type"] == "image/png"

    with_query = client.get(f"{url}?token={token}")
    assert with_query.status_code == 200
    assert with_query.content == with_header.content


def test_asset_requires_auth(client, clinic_a):
    token = login(client, "doctor.a@test.dev")
    url = _upload_asset(client, token)
    assert client.get(url).status_code == 401
    assert client.get(f"{url}?token=garbage").status_code == 401


def test_asset_scoped_to_clinic(client, clinic_a, clinic_b):
    token_a = login(client, "doctor.a@test.dev")
    token_b = login(client, "owner.b@test.dev")
    url = _upload_asset(client, token_a)
    response = client.get(url, headers=auth_headers(token_b))
    assert response.status_code == 404


def test_traversal_attempts_rejected(client, clinic_a):
    token = login(client, "doctor.a@test.dev")

    # plant a file just OUTSIDE DATA_DIR to prove it is unreachable
    outside = Path(storage.data_dir()).parent / "outside-secret.txt"
    outside.write_text("secret")
    try:
        for candidate in (
            "..%2Foutside-secret.txt",
            "uploads%2F..%2F..%2Foutside-secret.txt",
            "%2e%2e/%2e%2e/etc/passwd",
            "heatmaps/../../etc/passwd",
            "//etc/passwd",
            "..",
        ):
            response = client.get(
                f"/api/v1/assets/{candidate}", headers=auth_headers(token)
            )
            assert response.status_code == 404, candidate
    finally:
        outside.unlink(missing_ok=True)


def test_resolve_asset_guard_directly(clinic_a):
    import pytest

    for bad in ("../x.png", "/etc/passwd", "a/../../x", "", "uploads/./x.png"):
        with pytest.raises(storage.AssetNotFound):
            storage.resolve_asset(bad)


def test_missing_asset_is_404(client, clinic_a):
    token = login(client, "doctor.a@test.dev")
    response = client.get(
        "/api/v1/assets/heatmaps/nope/model.png", headers=auth_headers(token)
    )
    assert response.status_code == 404
