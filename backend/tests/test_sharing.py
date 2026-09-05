"""M4 sharing: public report links, revocation, expiry, rate limits, WhatsApp."""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from app.core.db import utcnow
from app.models.share import ReportShare
from app.services import ratelimit, whatsapp
from tests.conftest import (
    auth_headers,
    completed_analysis,
    create_patient,
    login,
    make_report,
    review,
)


def _share(client, token, report_id: str, **body) -> dict:
    response = client.post(
        f"/api/v1/reports/{report_id}/share", json=body, headers=auth_headers(token)
    )
    assert response.status_code == 201, response.text
    return response.json()


def _public_path(share_url: str) -> str:
    return urlparse(share_url).path


# ---------------------------------------------------------------------------
# Share links
# ---------------------------------------------------------------------------


def test_share_link_serves_the_pdf_with_no_auth(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    review(client, token, analysis_id)
    report = make_report(client, token, analysis_id, lang="ar", kind="patient")

    share = _share(client, token, report["report_id"], expires_in_days=14)
    assert len(share["token"]) >= 40  # token_urlsafe(32) → 43 chars
    assert share["share_url"].endswith(share["token"])
    assert share["view_count"] == 0
    assert share["kind"] == "patient" and share["lang"] == "ar"

    # No Authorization header at all.
    fetched = client.get(_public_path(share["share_url"]))
    assert fetched.status_code == 200, fetched.text
    assert fetched.content.startswith(b"%PDF")
    assert fetched.headers["content-type"] == "application/pdf"
    assert fetched.headers["content-disposition"].startswith("inline")

    # The view is counted for the controller's records.
    listed = client.get(
        f"/api/v1/analyses/{analysis_id}/shares", headers=auth_headers(token)
    ).json()
    assert len(listed) == 1
    assert listed[0]["view_count"] == 1
    assert listed[0]["share_id"] == share["share_id"]


def test_share_link_is_also_served_under_the_api_prefix(client, clinic_a, monkeypatch):
    """Deployments that only proxy /api/* must still serve patient links."""
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    report = make_report(client, token, analysis_id)
    share = _share(client, token, report["report_id"])
    assert client.get(f"/api/v1{_public_path(share['share_url'])}").status_code == 200


def test_unknown_token_is_404_and_leaks_nothing(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    make_report(client, token, analysis_id)

    response = client.get("/public/reports/not-a-real-token")
    assert response.status_code == 404
    body = response.text
    assert "Clinic A" not in body
    assert "Nour" not in body and "Haddad" not in body
    assert analysis_id not in body


def test_revoked_link_is_404(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    report = make_report(client, token, analysis_id)
    share = _share(client, token, report["report_id"])
    path = _public_path(share["share_url"])
    assert client.get(path).status_code == 200

    revoked = client.delete(
        f"/api/v1/reports/{report['report_id']}/share/{share['share_id']}",
        headers=auth_headers(token),
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked"] is True

    response = client.get(path)
    assert response.status_code == 404
    assert "Haddad" not in response.text


def test_expired_link_is_410(client, clinic_a, db, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    report = make_report(client, token, analysis_id)
    share = _share(client, token, report["report_id"], expires_in_days=1)

    row = db.get(ReportShare, share["share_id"])
    row.expires_at = utcnow() - timedelta(minutes=1)
    db.add(row)
    db.commit()

    response = client.get(_public_path(share["share_url"]))
    assert response.status_code == 410
    assert "Haddad" not in response.text


def test_public_endpoint_is_rate_limited(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    report = make_report(client, token, analysis_id)
    share = _share(client, token, report["report_id"])
    path = _public_path(share["share_url"])

    capacity = int(ratelimit.PUBLIC_REPORT_LIMITER.capacity)
    statuses = [client.get(path).status_code for _ in range(capacity + 5)]
    assert statuses[0] == 200
    assert 429 in statuses, statuses
    # The burst is honoured before the throttle kicks in.
    assert statuses.count(200) >= capacity - 1

    # Enumeration of unknown tokens is throttled by the same bucket.
    assert client.get("/public/reports/whatever").status_code == 429

    ratelimit.reset_all()
    assert client.get(path).status_code == 200


def test_share_link_lifetime_is_clamped(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    report = make_report(client, token, analysis_id)

    default = _share(client, token, report["report_id"])
    days = (
        __import__("datetime").datetime.fromisoformat(default["expires_at"]) - utcnow()
    ).days
    assert 13 <= days <= 14

    long = _share(client, token, report["report_id"], expires_in_days=365)
    days = (
        __import__("datetime").datetime.fromisoformat(long["expires_at"]) - utcnow()
    ).days
    assert days <= 90  # SHARE_LINK_MAX_DAYS


def test_share_can_be_created_without_a_request_body(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    report = make_report(client, token, analysis_id)
    response = client.post(
        f"/api/v1/reports/{report['report_id']}/share", headers=auth_headers(token)
    )
    assert response.status_code == 201, response.text
    assert response.json()["share_url"]


def test_share_creation_and_views_are_audited(client, clinic_a, db, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    report = make_report(client, token, analysis_id)
    share = _share(client, token, report["report_id"])
    client.get(_public_path(share["share_url"]))
    client.delete(
        f"/api/v1/reports/{report['report_id']}/share/{share['share_id']}",
        headers=auth_headers(token),
    )

    from app.models.audit import AuditLog

    rows = (
        db.query(AuditLog)
        .filter(AuditLog.entity_type == "report_share")
        .order_by(AuditLog.id)
        .all()
    )
    actions = [row.action for row in rows]
    assert actions == [
        "report.share.created",
        "report.share.viewed",
        "report.share.revoked",
    ]
    created, viewed, _ = rows
    assert created.actor_id is not None and created.clinic_id == clinic_a["clinic"].id
    # A public view has no actor but is still attributed to the controlling clinic.
    assert viewed.actor_id is None
    assert viewed.clinic_id == clinic_a["clinic"].id
    assert viewed.meta["view_count"] == 1
    assert viewed.meta["report_id"] == report["report_id"]


def test_technician_cannot_create_or_revoke_shares(client, clinic_a, monkeypatch):
    doctor = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, doctor, monkeypatch)
    report = make_report(client, doctor, analysis_id)
    share = _share(client, doctor, report["report_id"])

    tech = login(client, "tech.a@test.dev")
    assert (
        client.post(
            f"/api/v1/reports/{report['report_id']}/share",
            json={},
            headers=auth_headers(tech),
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/reports/{report['report_id']}/share/{share['share_id']}",
            headers=auth_headers(tech),
        ).status_code
        == 403
    )


def test_sharing_is_tenant_isolated(client, clinic_a, clinic_b, monkeypatch):
    token_a = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token_a, monkeypatch)
    report = make_report(client, token_a, analysis_id)
    share = _share(client, token_a, report["report_id"])

    token_b = login(client, "doctor.b@test.dev")
    assert (
        client.post(
            f"/api/v1/reports/{report['report_id']}/share",
            json={},
            headers=auth_headers(token_b),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/reports/{report['report_id']}/share/{share['share_id']}",
            headers=auth_headers(token_b),
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/analyses/{analysis_id}/shares", headers=auth_headers(token_b)
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/analyses/{analysis_id}/whatsapp", headers=auth_headers(token_b)
        ).status_code
        == 404
    )
    # The token still works for the patient it was minted for — revocation, not
    # tenancy, is what kills a share link.
    assert client.get(_public_path(share["share_url"])).status_code == 200


# ---------------------------------------------------------------------------
# WhatsApp
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("03 123 456", "+9613123456"),
        ("+961 3 123 456", "+9613123456"),
        ("00961-3-123456", "+9613123456"),
        ("961 71 456 789", "+96171456789"),
        ("(03) 123456", "+9613123456"),
        ("71456789", "+96171456789"),
        ("0096171456789", "+96171456789"),
        (None, None),
        ("", None),
        ("12", None),
        ("not a phone", None),
    ],
)
def test_lebanese_phone_normalization(raw, expected):
    assert whatsapp.normalize_lebanon_phone(raw) == expected


def test_whatsapp_link_carries_a_share_url_and_e164_number(
    client, clinic_a, monkeypatch
):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    review(client, token, analysis_id)

    response = client.get(
        f"/api/v1/analyses/{analysis_id}/whatsapp",
        params={"lang": "ar", "kind": "patient"},
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    body = response.json()

    # Leading 0 stripped, +961 prefixed, and no "+" in the wa.me path.
    assert body["phone_e164"] == "+9613123456"
    assert body["wa_url"].startswith("https://wa.me/9613123456?text=")

    parsed = urlparse(body["wa_url"])
    text = parse_qs(parsed.query)["text"][0]
    assert text == body["message_preview"]
    assert body["share_url"] in text
    assert "مرحبا" in text or "مرحباً" in text  # Arabic template was used
    assert body["kind"] == "patient" and body["lang"] == "ar"

    # The link in the message is live and public.
    assert client.get(_public_path(body["share_url"])).status_code == 200
    # Nothing was sent: the message body carries no finding, only the link.
    assert "dr_moderate" not in text
    assert "Moderate" not in text


def test_whatsapp_message_is_urlencoded(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    response = client.get(
        f"/api/v1/analyses/{analysis_id}/whatsapp",
        params={"lang": "en", "kind": "patient"},
        headers=auth_headers(token),
    ).json()
    raw_query = urlparse(response["wa_url"]).query
    assert " " not in raw_query and "\n" not in raw_query
    assert unquote(raw_query[len("text=") :]) == response["message_preview"]


def test_whatsapp_reuses_one_live_share_link(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    first = client.get(
        f"/api/v1/analyses/{analysis_id}/whatsapp", headers=auth_headers(token)
    ).json()
    second = client.get(
        f"/api/v1/analyses/{analysis_id}/whatsapp", headers=auth_headers(token)
    ).json()
    assert first["share_url"] == second["share_url"]
    listed = client.get(
        f"/api/v1/analyses/{analysis_id}/shares", headers=auth_headers(token)
    ).json()
    assert len(listed) == 1


def test_whatsapp_without_a_patient_phone_still_returns_a_link(
    client, clinic_a, monkeypatch
):
    token = login(client, "doctor.a@test.dev")
    patient = create_patient(client, token, phone=None, first_name="Sami")
    analysis_id = completed_analysis(client, token, monkeypatch, patient=patient)
    body = client.get(
        f"/api/v1/analyses/{analysis_id}/whatsapp", headers=auth_headers(token)
    ).json()
    assert body["phone_e164"] is None
    assert body["wa_url"].startswith("https://wa.me/?text=")
    assert body["share_url"] in unquote(body["wa_url"])
