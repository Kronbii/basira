from __future__ import annotations

import uuid

from app.services import mlclient
from app.workers import runner
from tests.conftest import auth_headers, login, png_bytes

LABELS = [
    "normal", "dr_mild", "dr_moderate", "dr_severe", "dr_proliferative",
    "glaucoma_suspect", "amd", "media_opacity", "other",
]


def _probs(top: str, p: float = 0.7) -> dict[str, float]:
    rest = (1.0 - p) / (len(LABELS) - 1)
    return {label: (p if label == top else round(rest, 4)) for label in LABELS}


def canned_ml_response(top: str = "dr_moderate") -> dict:
    """Contract-shaped RAW ML response (heatmap_path, pre-mapping)."""
    hm_dir = f"heatmaps/{uuid.uuid4()}"
    models = [
        ("retfound_green", "RETFound-Green", "1.2.0-stub"),
        ("visionfm", "VisionFM", "0.9.1-stub"),
        ("hrvrl", "HRVRL", "2.0.0-stub"),
    ]
    return {
        "quality": {"gradeable": True, "score": 0.91, "issues": []},
        "results": [
            {
                "model_id": mid,
                "display_name": name,
                "version": version,
                "stub": True,
                "probabilities": _probs(top),
                "top_label": top,
                "heatmap_path": f"{hm_dir}/{mid}.png",
                "latency_ms": 42,
            }
            for mid, name, version in models
        ],
        "consensus": {
            "probabilities": _probs(top),
            "top_label": top,
            "verdict": "unanimous",
            "agreement_score": 0.88,
            "urgency": "soon",
            "referable": True,
            "recommendation": "Refer to an ophthalmologist within 4 weeks.",
        },
    }


def _setup_study_with_image(client, token) -> int:
    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Ali", "last_name": "Fakhoury", "dob": "1969-01-30", "sex": "M"},
        headers=auth_headers(token),
    ).json()
    study = client.post(
        "/api/v1/studies",
        json={"patient_id": patient["id"], "modality": "fundus", "eye": "OD"},
        headers=auth_headers(token),
    )
    assert study.status_code == 201, study.text
    study_id = study.json()["id"]

    upload = client.post(
        f"/api/v1/studies/{study_id}/images",
        files={"file": ("fundus.png", png_bytes(), "image/png")},
        headers=auth_headers(token),
    )
    assert upload.status_code == 200, upload.text
    body = upload.json()
    assert body["image_id"]
    assert body["url"].startswith("/api/v1/assets/uploads/")
    return study_id


def test_full_analysis_flow(client, clinic_a, db, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    study_id = _setup_study_with_image(client, token)

    # queue the analysis — one credit is burned
    queued = client.post(
        f"/api/v1/studies/{study_id}/analyze", headers=auth_headers(token)
    )
    assert queued.status_code == 202, queued.text
    analysis_id = queued.json()["analysis_id"]

    ledger = client.get("/api/v1/billing/ledger", headers=auth_headers(token)).json()
    assert ledger["balance"] == 9
    assert any(e["delta"] == -1 for e in ledger["entries"])

    detail = client.get(
        f"/api/v1/analyses/{analysis_id}", headers=auth_headers(token)
    ).json()
    assert detail["status"] == "queued"
    assert detail["consensus"] is None

    # worker tick with the ML transport mocked at the request boundary,
    # so the heatmap_path -> heatmap_url mapping is exercised too
    monkeypatch.setattr(mlclient, "_request", lambda payload, timeout=180.0: canned_ml_response())
    assert runner.run_once() == 1

    detail = client.get(
        f"/api/v1/analyses/{analysis_id}", headers=auth_headers(token)
    ).json()
    assert detail["status"] == "done"
    assert detail["error"] is None
    assert detail["stub_mode"] is True
    assert detail["consensus"]["top_label"] == "dr_moderate"
    assert detail["consensus"]["urgency"] == "soon"
    assert detail["quality"]["gradeable"] is True
    assert len(detail["models"]) == 3
    for model in detail["models"]:
        assert model["heatmap_url"].startswith("/api/v1/assets/heatmaps/")
        assert "heatmap_path" not in model
    assert detail["image_urls"] and detail["image_urls"][0].startswith("/api/v1/assets/")
    assert detail["review"]["status"] == "pending"

    # shows up in list filters and dashboard
    pending = client.get(
        "/api/v1/analyses",
        params={"review": "pending"},
        headers=auth_headers(token),
    ).json()
    assert [a["id"] for a in pending] == [analysis_id]

    stats = client.get("/api/v1/dashboard/stats", headers=auth_headers(token)).json()
    assert stats["screenings_today"] == 1
    assert stats["pending_reviews"] == 1
    assert stats["referable_month"] == 1
    assert stats["urgency_breakdown"]["soon"] == 1
    assert stats["recent"][0]["id"] == analysis_id

    # doctor confirms the AI finding
    reviewed = client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={"action": "confirm", "notes": "Agree with council."},
        headers=auth_headers(token),
    )
    assert reviewed.status_code == 200, reviewed.text
    body = reviewed.json()
    assert body["status"] == "confirmed"
    assert body["label"] == "dr_moderate"
    assert body["reviewer"] == "Test Doctor"

    # timeline reflects the reviewed analysis
    patient_id = client.get(
        f"/api/v1/analyses/{analysis_id}", headers=auth_headers(token)
    ).json()["patient"]["id"]
    timeline = client.get(
        f"/api/v1/patients/{patient_id}/timeline", headers=auth_headers(token)
    ).json()
    assert timeline[0]["latest_analysis"]["review_status"] == "confirmed"
    assert timeline[0]["latest_analysis"]["top_label"] == "dr_moderate"

    # PDF report
    report = client.post(
        f"/api/v1/analyses/{analysis_id}/report",
        json={"lang": "en"},
        headers=auth_headers(token),
    )
    assert report.status_code == 201, report.text
    url = report.json()["url"]
    pdf = client.get(f"{url}?token={token}")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")


def test_technician_cannot_review(client, clinic_a, db, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    study_id = _setup_study_with_image(client, token)
    analysis_id = client.post(
        f"/api/v1/studies/{study_id}/analyze", headers=auth_headers(token)
    ).json()["analysis_id"]
    monkeypatch.setattr(mlclient, "_request", lambda payload, timeout=180.0: canned_ml_response())
    runner.run_once()

    tech_token = login(client, "tech.a@test.dev")
    response = client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={"action": "confirm"},
        headers=auth_headers(tech_token),
    )
    assert response.status_code == 403


def test_override_requires_canonical_label(client, clinic_a, db, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    study_id = _setup_study_with_image(client, token)
    analysis_id = client.post(
        f"/api/v1/studies/{study_id}/analyze", headers=auth_headers(token)
    ).json()["analysis_id"]
    monkeypatch.setattr(mlclient, "_request", lambda payload, timeout=180.0: canned_ml_response())
    runner.run_once()

    bad = client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={"action": "override", "label": "not_a_label"},
        headers=auth_headers(token),
    )
    assert bad.status_code == 422

    good = client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={"action": "override", "label": "glaucoma_suspect", "notes": "Disc looks suspicious."},
        headers=auth_headers(token),
    )
    assert good.status_code == 200
    assert good.json()["status"] == "overridden"
    assert good.json()["label"] == "glaucoma_suspect"


def test_analyze_without_credits_is_402(client, clinic_a, db):
    token = login(client, "doctor.a@test.dev")
    study_id = _setup_study_with_image(client, token)

    clinic = clinic_a["clinic"]
    clinic.credits_balance = 0
    db.add(clinic)
    db.commit()

    response = client.post(
        f"/api/v1/studies/{study_id}/analyze", headers=auth_headers(token)
    )
    assert response.status_code == 402


def test_ml_failure_marks_failed_and_refunds(client, clinic_a, db, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    study_id = _setup_study_with_image(client, token)
    analysis_id = client.post(
        f"/api/v1/studies/{study_id}/analyze", headers=auth_headers(token)
    ).json()["analysis_id"]

    def boom(payload, timeout=180.0):
        raise mlclient.MLServiceError("connection refused")

    monkeypatch.setattr(mlclient, "_request", boom)
    monkeypatch.setattr(runner, "RETRY_BACKOFF_SECONDS", [0.0, 0.0])
    runner.run_once()

    detail = client.get(
        f"/api/v1/analyses/{analysis_id}", headers=auth_headers(token)
    ).json()
    assert detail["status"] == "failed"
    assert "connection refused" in detail["error"]

    ledger = client.get("/api/v1/billing/ledger", headers=auth_headers(token)).json()
    assert ledger["balance"] == 10  # -1 for the run, +1 refund
    assert any(e["delta"] == 1 and e["reason"].startswith("refund:") for e in ledger["entries"])
