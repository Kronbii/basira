from __future__ import annotations

from tests.conftest import auth_headers, login

PATIENT = {
    "first_name": "Nour",
    "last_name": "Haddad",
    "dob": "1974-03-12",
    "sex": "F",
    "phone": "+961 3 123 456",
    "diabetic": True,
}


def _create_patient(client, token, payload=PATIENT):
    response = client.post(
        "/api/v1/patients", json=payload, headers=auth_headers(token)
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_patient_crud(client, clinic_a):
    token = login(client, "doctor.a@test.dev")

    created = _create_patient(client, token)
    assert created["first_name"] == "Nour"
    assert created["diabetic"] is True
    pid = created["id"]

    listed = client.get("/api/v1/patients", headers=auth_headers(token)).json()
    assert [p["id"] for p in listed] == [pid]

    fetched = client.get(f"/api/v1/patients/{pid}", headers=auth_headers(token))
    assert fetched.status_code == 200
    assert fetched.json()["last_name"] == "Haddad"

    updated = client.put(
        f"/api/v1/patients/{pid}",
        json={"phone": "+961 71 999 999", "medical_notes": "Updated notes"},
        headers=auth_headers(token),
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["phone"] == "+961 71 999 999"
    assert body["medical_notes"] == "Updated notes"
    assert body["first_name"] == "Nour"  # untouched fields survive


def test_patient_search(client, clinic_a):
    token = login(client, "doctor.a@test.dev")
    _create_patient(client, token)
    _create_patient(
        client, token, {**PATIENT, "first_name": "Georges", "last_name": "Khoury"}
    )

    results = client.get(
        "/api/v1/patients", params={"q": "khou"}, headers=auth_headers(token)
    ).json()
    assert len(results) == 1
    assert results[0]["last_name"] == "Khoury"


def test_tenancy_isolation(client, clinic_a, clinic_b):
    token_a = login(client, "doctor.a@test.dev")
    token_b = login(client, "owner.b@test.dev")

    patient_a = _create_patient(client, token_a)

    # Clinic B cannot see clinic A's patient: 404, not 403
    response = client.get(
        f"/api/v1/patients/{patient_a['id']}", headers=auth_headers(token_b)
    )
    assert response.status_code == 404

    response = client.put(
        f"/api/v1/patients/{patient_a['id']}",
        json={"first_name": "Hacked"},
        headers=auth_headers(token_b),
    )
    assert response.status_code == 404

    assert client.get("/api/v1/patients", headers=auth_headers(token_b)).json() == []

    timeline = client.get(
        f"/api/v1/patients/{patient_a['id']}/timeline", headers=auth_headers(token_b)
    )
    assert timeline.status_code == 404


def test_timeline_empty_for_new_patient(client, clinic_a):
    token = login(client, "doctor.a@test.dev")
    patient = _create_patient(client, token)
    timeline = client.get(
        f"/api/v1/patients/{patient['id']}/timeline", headers=auth_headers(token)
    )
    assert timeline.status_code == 200
    assert timeline.json() == []
