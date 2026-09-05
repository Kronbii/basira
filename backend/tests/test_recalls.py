"""M4 recalls: auto-scheduling on sign-off, the worklist, and the ROI numbers."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from app.models.recall import RecallTask
from app.services import recall as recall_rules
from app.services.recall_tasks import INTERVAL_MONTHS
from tests.conftest import (
    auth_headers,
    completed_analysis,
    create_patient,
    login,
    review,
)

# The interval convention under test (app/services/recall.py). This table is the
# contract: it is a Basira clinical-workflow convention, not a medical guideline.
EXPECTED = [
    ("dr_proliferative", "2_weeks", 14, "urgent_referral"),
    ("dr_severe", "2_weeks", 14, "urgent_referral"),
    ("dr_moderate", "3_months", 90, "ophthalmology_review"),
    ("dr_mild", "6_months", 180, "rescreen"),
    ("glaucoma_suspect", "1_month", 30, "specialist_opinion"),
    ("amd", "1_month", 30, "specialist_opinion"),
    ("other", "1_month", 30, "specialist_opinion"),
    ("media_opacity", "2_weeks", 14, "retake"),
]


def _recalls(client, token, **params) -> list[dict]:
    response = client.get("/api/v1/recalls", params=params, headers=auth_headers(token))
    assert response.status_code == 200, response.text
    return response.json()


def _stats(client, token) -> dict:
    response = client.get("/api/v1/recalls/stats", headers=auth_headers(token))
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# The interval mapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("label,interval,days,action", EXPECTED)
def test_plan_for_label(label, interval, days, action):
    plan = recall_rules.plan_for(label, verdict="unanimous", diabetic=True)
    assert (plan.interval_label, plan.days, plan.action) == (interval, days, action)
    assert plan.due_date(date(2026, 1, 1)) == date(2026, 1, 1) + timedelta(days=days)


def test_plan_for_normal_depends_on_diabetes():
    assert recall_rules.plan_for("normal", diabetic=True).interval_label == "12_months"
    assert recall_rules.plan_for("normal", diabetic=False).interval_label == "24_months"


def test_abstain_verdict_always_schedules_a_retake():
    plan = recall_rules.plan_for("normal", verdict="abstain", diabetic=False)
    assert (plan.interval_label, plan.action) == ("2_weeks", "retake")


# ---------------------------------------------------------------------------
# Auto-creation on doctor sign-off
# ---------------------------------------------------------------------------


def test_confirming_a_review_creates_the_recall(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch, top="dr_moderate")

    assert _recalls(client, token) == []

    body = review(client, token, analysis_id)
    recall = body["recall"]
    assert recall["status"] == "pending"
    assert recall["finding"] == "dr_moderate"
    assert recall["interval"] == "3_months"
    assert recall["interval_months"] == 3
    assert recall["urgency"] == "soon"
    assert recall["due_date"] == (date.today() + timedelta(days=90)).isoformat()
    assert recall["patient_name"] == "Nour Haddad"
    assert recall["patient_phone"] == "03 123 456"
    assert recall["overdue"] is False

    listed = _recalls(client, token)
    assert [r["id"] for r in listed] == [recall["id"]]

    # It is attached to the analysis payload too.
    detail = client.get(
        f"/api/v1/analyses/{analysis_id}", headers=auth_headers(token)
    ).json()
    assert detail["recall"]["id"] == recall["id"]


@pytest.mark.parametrize("label,interval,days,action", EXPECTED)
def test_override_reschedules_with_the_label_interval(
    client, clinic_a, monkeypatch, label, interval, days, action
):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch, top="dr_mild")
    body = review(client, token, analysis_id, action="override", label=label)
    recall = body["recall"]
    assert recall["finding"] == label
    assert recall["interval"] == interval
    assert recall["interval_months"] == INTERVAL_MONTHS[interval]
    assert recall["due_date"] == (date.today() + timedelta(days=days)).isoformat()


def test_re_reviewing_updates_one_task_and_keeps_clinic_work(
    client, clinic_a, monkeypatch
):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch, top="dr_mild")
    first = review(client, token, analysis_id)["recall"]

    patched = client.patch(
        f"/api/v1/recalls/{first['id']}",
        json={"status": "booked", "channel": "whatsapp", "notes": "Appointment 10:30"},
        headers=auth_headers(token),
    )
    assert patched.status_code == 200, patched.text

    second = review(
        client, token, analysis_id, action="override", label="dr_proliferative"
    )["recall"]

    assert second["id"] == first["id"]  # one task per analysis, never a duplicate
    assert second["interval"] == "2_weeks"  # re-derived from the corrected label
    assert second["status"] == "booked"  # …but the booking survives
    assert second["channel"] == "whatsapp"
    assert second["notes"] == "Appointment 10:30"
    assert len(_recalls(client, token)) == 1


def test_ungradeable_analysis_schedules_a_retake(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(
        client, token, monkeypatch, top="media_opacity", verdict="abstain"
    )
    recall = review(client, token, analysis_id)["recall"]
    assert recall["interval"] == "2_weeks"
    assert recall["due_date"] == (date.today() + timedelta(days=14)).isoformat()


# ---------------------------------------------------------------------------
# The worklist
# ---------------------------------------------------------------------------


def test_filters_by_status_due_date_and_overdue(client, clinic_a, db, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    soon = review(
        client,
        token,
        completed_analysis(client, token, monkeypatch, top="dr_moderate"),
    )["recall"]
    later = review(
        client,
        token,
        completed_analysis(
            client,
            token,
            monkeypatch,
            top="normal",
            patient=create_patient(client, token, first_name="Maya", diabetic=False),
        ),
    )["recall"]

    # Age one task into the past.
    row = db.get(RecallTask, soon["id"])
    row.due_date = date.today() - timedelta(days=3)
    db.add(row)
    db.commit()

    overdue = _recalls(client, token, overdue=True)
    assert [r["id"] for r in overdue] == [soon["id"]]
    assert overdue[0]["overdue"] is True

    pending = _recalls(client, token, status="pending")
    assert {r["id"] for r in pending} == {soon["id"], later["id"]}

    # `due` is accepted as an alias of `pending` (the worklist's own vocabulary).
    assert len(_recalls(client, token, status="due")) == 2

    due_soon = _recalls(
        client, token, status="due", due_before=(date.today() + timedelta(days=14)).isoformat()
    )
    assert [r["id"] for r in due_soon] == [soon["id"]]

    assert _recalls(client, token, status="booked") == []
    assert _recalls(client, token, status="not_a_status") == []


def test_patch_moves_the_task_through_the_worklist(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    recall = review(client, token, analysis_id)["recall"]

    contacted = client.patch(
        f"/api/v1/recalls/{recall['id']}",
        json={"status": "contacted", "channel": "whatsapp", "notes": "Left a message"},
        headers=auth_headers(token),
    ).json()
    assert contacted["status"] == "contacted"
    assert contacted["channel"] == "whatsapp"
    assert contacted["notes"] == "Left a message"
    assert contacted["contacted_at"] is not None
    first_contact = contacted["contacted_at"]

    booked = client.patch(
        f"/api/v1/recalls/{recall['id']}",
        json={"status": "booked"},
        headers=auth_headers(token),
    ).json()
    assert booked["status"] == "booked"
    # First-engagement timestamp is stamped once, not moved by later transitions.
    assert booked["contacted_at"] == first_contact

    # Display aliases are accepted on input.
    done = client.patch(
        f"/api/v1/recalls/{recall['id']}",
        json={"status": "done"},
        headers=auth_headers(token),
    ).json()
    assert done["status"] == "completed"


def test_patch_rejects_unknown_status_or_channel(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    recall = review(
        client, token, completed_analysis(client, token, monkeypatch)
    )["recall"]
    for body in ({"status": "invented"}, {"channel": "carrier_pigeon"}):
        response = client.patch(
            f"/api/v1/recalls/{recall['id']}", json=body, headers=auth_headers(token)
        )
        assert response.status_code == 422, body


# ---------------------------------------------------------------------------
# Stats — the owner-facing ROI number
# ---------------------------------------------------------------------------


def test_stats_math(client, clinic_a, db, monkeypatch):
    owner = login(client, "owner.a@test.dev")
    client.put(
        "/api/v1/clinics/me", json={"consult_fee_usd": 55}, headers=auth_headers(owner)
    )

    empty = _stats(client, owner)
    assert empty == {
        "due_this_week": 0,
        "overdue": 0,
        "contacted_this_month": 0,
        "booked_this_month": 0,
        "estimated_revenue_usd": 0,
        "consult_fee_usd": 55,
    }

    recalls = []
    for index, name in enumerate(("Nour", "Georges", "Maya", "Ali")):
        patient = create_patient(client, owner, first_name=name)
        analysis_id = completed_analysis(
            client, owner, monkeypatch, top="dr_moderate", patient=patient
        )
        recalls.append(review(client, owner, analysis_id)["recall"])

    # Two are due inside the week, one is overdue, one stays far out.
    rows = [db.get(RecallTask, r["id"]) for r in recalls]
    rows[0].due_date = date.today() + timedelta(days=2)
    rows[1].due_date = date.today() + timedelta(days=6)
    rows[2].due_date = date.today() - timedelta(days=10)
    db.add_all(rows)
    db.commit()

    stats = _stats(client, owner)
    assert stats["due_this_week"] == 2
    assert stats["overdue"] == 1
    assert stats["contacted_this_month"] == 0
    assert stats["estimated_revenue_usd"] == 0

    # Contact two of them; book one of those.
    for recall in recalls[:2]:
        client.patch(
            f"/api/v1/recalls/{recall['id']}",
            json={"status": "contacted", "channel": "whatsapp"},
            headers=auth_headers(owner),
        )
    client.patch(
        f"/api/v1/recalls/{recalls[0]['id']}",
        json={"status": "booked"},
        headers=auth_headers(owner),
    )

    stats = _stats(client, owner)
    assert stats["contacted_this_month"] == 2
    assert stats["booked_this_month"] == 1
    # Engaged recalls × the clinic's consult fee — booked patients are counted once.
    assert stats["estimated_revenue_usd"] == 2 * 55
    # Contacting a task takes it out of the pending buckets.
    assert stats["due_this_week"] == 0
    assert stats["overdue"] == 1


def test_stats_ignore_last_months_contacts(client, clinic_a, db, monkeypatch):
    token = login(client, "owner.a@test.dev")
    recall = review(
        client, token, completed_analysis(client, token, monkeypatch)
    )["recall"]
    client.patch(
        f"/api/v1/recalls/{recall['id']}",
        json={"status": "contacted"},
        headers=auth_headers(token),
    )
    assert _stats(client, token)["contacted_this_month"] == 1

    row = db.get(RecallTask, recall["id"])
    row.contacted_at = datetime(2020, 1, 15, 9, 0)
    db.add(row)
    db.commit()
    assert _stats(client, token)["contacted_this_month"] == 0
    assert _stats(client, token)["estimated_revenue_usd"] == 0


# ---------------------------------------------------------------------------
# Tenancy
# ---------------------------------------------------------------------------


def test_recalls_are_tenant_isolated(client, clinic_a, clinic_b, monkeypatch):
    token_a = login(client, "doctor.a@test.dev")
    recall = review(
        client, token_a, completed_analysis(client, token_a, monkeypatch)
    )["recall"]

    token_b = login(client, "doctor.b@test.dev")
    assert _recalls(client, token_b) == []
    assert _stats(client, token_b)["due_this_week"] == 0
    assert (
        client.patch(
            f"/api/v1/recalls/{recall['id']}",
            json={"status": "contacted"},
            headers=auth_headers(token_b),
        ).status_code
        == 404
    )
    # …and clinic A still sees its own untouched row.
    assert _recalls(client, token_a)[0]["status"] == "pending"
