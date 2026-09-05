from __future__ import annotations

from tests.conftest import auth_headers, login


def test_login_success_returns_token_and_user(client, clinic_a):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "doctor.a@test.dev", "password": "secret123"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    user = body["user"]
    assert user["email"] == "doctor.a@test.dev"
    assert user["role"] == "doctor"
    assert user["clinic"]["name"] == "Clinic A"
    assert user["clinic"]["id"] == clinic_a["clinic"].id


def test_login_wrong_password_rejected(client, clinic_a):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "doctor.a@test.dev", "password": "wrong-password"},
    )
    assert response.status_code == 401


def test_login_unknown_email_rejected(client, clinic_a):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@test.dev", "password": "secret123"},
    )
    assert response.status_code == 401


def test_token_grants_access_to_protected_endpoint(client, clinic_a):
    token = login(client, "owner.a@test.dev")
    response = client.get("/api/v1/clinics/me", headers=auth_headers(token))
    assert response.status_code == 200
    assert response.json()["name"] == "Clinic A"


def test_missing_token_is_401(client, clinic_a):
    assert client.get("/api/v1/clinics/me").status_code == 401


def test_garbage_token_is_401(client, clinic_a):
    response = client.get(
        "/api/v1/clinics/me", headers=auth_headers("not-a-real-token")
    )
    assert response.status_code == 401


def test_health_is_public(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
