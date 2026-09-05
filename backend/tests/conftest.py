"""Test fixtures: isolated tmp DATA_DIR + SQLite, TestClient, seeded clinics.

Environment must be configured BEFORE any app module is imported, because
Settings is cached and the engine is created lazily from it.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_TMP = tempfile.mkdtemp(prefix="basira-test-")
os.environ["DATA_DIR"] = _TMP
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["JWT_SECRET"] = "test-secret-0123456789-0123456789-0123456789"
os.environ["ML_SERVICE_URL"] = "http://ml-service.invalid:8001"

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.core.db import Base, get_engine, get_sessionmaker
from app.core.security import hash_password
from app.main import app
from app.models import Clinic, CreditLedgerEntry, User
from app.services import mlclient, ratelimit, storage
from app.workers import runner


@pytest.fixture(autouse=True)
def fresh_db():
    storage.ensure_dirs()
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    # Rate limiters are process-global token buckets: without this, one test that
    # deliberately exhausts a bucket would fail the next test that shares it.
    ratelimit.reset_all()
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def db() -> Session:
    session = get_sessionmaker()()
    yield session
    session.close()


def make_clinic(db: Session, name: str, credits: int = 10) -> Clinic:
    clinic = Clinic(name=name, credits_balance=credits)
    db.add(clinic)
    db.flush()
    db.add(
        CreditLedgerEntry(
            clinic_id=clinic.id, delta=credits, reason="initial_grant", actor_id=None
        )
    )
    db.commit()
    return clinic


def make_user(
    db: Session, clinic: Clinic, role: str, email: str, password: str = "secret123"
) -> User:
    user = User(
        clinic_id=clinic.id,
        name=f"Test {role.title()}",
        email=email,
        password_hash=hash_password(password),
        role=role,
    )
    db.add(user)
    db.commit()
    return user


def login(client: TestClient, email: str, password: str = "secret123") -> str:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def png_bytes(size: int = 64, color: tuple[int, int, int] = (150, 40, 20)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (size, size), color).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def clinic_a(db: Session) -> dict:
    clinic = make_clinic(db, "Clinic A", credits=10)
    owner = make_user(db, clinic, "owner", "owner.a@test.dev")
    doctor = make_user(db, clinic, "doctor", "doctor.a@test.dev")
    technician = make_user(db, clinic, "technician", "tech.a@test.dev")
    return {"clinic": clinic, "owner": owner, "doctor": doctor, "technician": technician}


@pytest.fixture
def clinic_b(db: Session) -> dict:
    clinic = make_clinic(db, "Clinic B", credits=10)
    owner = make_user(db, clinic, "owner", "owner.b@test.dev")
    doctor = make_user(db, clinic, "doctor", "doctor.b@test.dev")
    return {"clinic": clinic, "owner": owner, "doctor": doctor}


# ---------------------------------------------------------------------------
# M4 helpers: a completed analysis, reachable through the real HTTP surface.
# ---------------------------------------------------------------------------

LABELS = [
    "normal", "dr_mild", "dr_moderate", "dr_severe", "dr_proliferative",
    "glaucoma_suspect", "amd", "media_opacity", "other",
]

_URGENCY = {
    "dr_severe": "urgent",
    "dr_proliferative": "urgent",
    "dr_moderate": "soon",
    "glaucoma_suspect": "soon",
    "amd": "soon",
}


def probabilities(top: str, p: float = 0.72) -> dict[str, float]:
    rest = (1.0 - p) / (len(LABELS) - 1)
    return {label: (p if label == top else round(rest, 4)) for label in LABELS}


def canned_ml_response(top: str = "dr_moderate", *, verdict: str = "unanimous") -> dict:
    """Contract-shaped RAW ML response (heatmap_path, pre-mapping)."""
    hm_dir = f"heatmaps/{uuid.uuid4()}"
    models = [
        ("retfound_green", "RETFound-Green", "1.2.0"),
        ("visionfm", "VisionFM", "0.9.1"),
        ("hrvrl", "HRVRL", "2.0.0"),
    ]
    gradeable = verdict != "abstain"
    return {
        "quality": {
            "gradeable": gradeable,
            "score": 0.91 if gradeable else 0.21,
            "issues": [] if gradeable else ["blur", "low_contrast"],
        },
        "results": [
            {
                "model_id": mid,
                "display_name": name,
                "version": version,
                "stub": True,
                "probabilities": probabilities(top),
                "top_label": top,
                "heatmap_path": f"{hm_dir}/{mid}.png",
                "latency_ms": 42,
            }
            for mid, name, version in models
        ],
        "consensus": {
            "probabilities": probabilities(top),
            "top_label": top,
            "verdict": verdict,
            "agreement_score": 0.88,
            "urgency": _URGENCY.get(top, "routine"),
            "referable": top in {"dr_moderate", "dr_severe", "dr_proliferative", "glaucoma_suspect", "amd"},
            "recommendation": "Refer to an ophthalmologist within 4 weeks.",
        },
    }


def create_patient(client: TestClient, token: str, **overrides) -> dict:
    body = {
        "first_name": "Nour",
        "last_name": "Haddad",
        "dob": "1974-03-12",
        "sex": "F",
        "phone": "03 123 456",
        "diabetic": True,
    }
    body.update(overrides)
    response = client.post("/api/v1/patients", json=body, headers=auth_headers(token))
    assert response.status_code in (200, 201), response.text
    return response.json()


def completed_analysis(
    client: TestClient,
    token: str,
    monkeypatch,
    *,
    top: str = "dr_moderate",
    verdict: str = "unanimous",
    patient: dict | None = None,
) -> str:
    """Patient → study → image → analyze → worker tick. Returns the analysis id."""
    patient = patient or create_patient(client, token)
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
    queued = client.post(
        f"/api/v1/studies/{study_id}/analyze", headers=auth_headers(token)
    )
    assert queued.status_code == 202, queued.text
    monkeypatch.setattr(
        mlclient,
        "_request",
        lambda payload, timeout=180.0: canned_ml_response(top, verdict=verdict),
    )
    assert runner.run_once() == 1
    return queued.json()["analysis_id"]


def review(client: TestClient, token: str, analysis_id: str, **body) -> dict:
    payload = {"action": "confirm"}
    payload.update(body)
    response = client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json=payload,
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


def make_report(
    client: TestClient, token: str, analysis_id: str, lang: str = "en", kind: str = "clinical"
) -> dict:
    response = client.post(
        f"/api/v1/analyses/{analysis_id}/report",
        json={"lang": lang, "kind": kind},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()
