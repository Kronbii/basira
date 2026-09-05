"""Idempotent demo seed. Run:  python -m app.seed

Creates: Demo Eye Clinic (100 credits), three users, four patients, and
two studies with synthetic fundus-like images (Pillow-generated).
"""
from __future__ import annotations

import io
import random
from datetime import date

from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_sessionmaker, init_db
from app.core.security import hash_password
from app.models import (
    Clinic,
    CreditLedgerEntry,
    ImageAsset,
    Patient,
    Study,
    User,
)
from app.services import storage

CLINIC_NAME = "Demo Eye Clinic"

USERS = [
    ("Dr. Rana Awad", "demo@basira.health", "demo1234", "owner"),
    ("Dr. Karim Fares", "doctor@basira.health", "demo1234", "doctor"),
    ("Joelle Sleiman", "tech@basira.health", "demo1234", "technician"),
]

PATIENTS = [
    dict(first_name="Nour", last_name="Haddad", dob=date(1974, 3, 12), sex="F",
         phone="+961 3 123 456", diabetic=True,
         medical_notes="Type 2 diabetes since 2011. Last HbA1c 8.2%."),
    dict(first_name="Georges", last_name="Khoury", dob=date(1958, 11, 2), sex="M",
         phone="+961 70 234 567", diabetic=True,
         medical_notes="Type 2 diabetes, hypertension. On metformin."),
    dict(first_name="Maya", last_name="Saab", dob=date(1990, 7, 25), sex="F",
         phone="+961 76 345 678", diabetic=False,
         medical_notes="Family history of glaucoma (father)."),
    dict(first_name="Ali", last_name="Fakhoury", dob=date(1969, 1, 30), sex="M",
         phone="+961 71 456 789", diabetic=True,
         medical_notes="Type 1 diabetes since adolescence."),
]


def demo_logo(name: str, size: tuple[int, int] = (420, 160)) -> bytes:
    """A placeholder clinic letterhead mark, so the demo report is visibly branded."""
    img = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(img)
    cx, cy = 80, size[1] // 2
    draw.ellipse([cx - 52, cy - 52, cx + 52, cy + 52], fill=(26, 60, 94))
    draw.ellipse([cx - 30, cy - 30, cx + 30, cy + 30], fill=(240, 246, 250))
    draw.ellipse([cx - 13, cy - 13, cx + 13, cy + 13], fill=(26, 60, 94))
    draw.text((150, cy - 16), name[:22], fill=(26, 60, 94))
    draw.text((150, cy + 2), "AI retinal screening", fill=(95, 99, 104))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _bezier_points(p0, p1, p2, steps: int = 40) -> list[tuple[float, float]]:
    points = []
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t**2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t**2 * p2[1]
        points.append((x, y))
    return points


def synthetic_fundus(seed: int, size: int = 512) -> bytes:
    """A fundus-like PNG: orange-red retina disc, bright optic disc, dark vessels."""
    rng = random.Random(seed)
    img = Image.new("RGB", (size, size), (4, 4, 6))
    draw = ImageDraw.Draw(img)

    cx = cy = size / 2
    retina_r = size * 0.46
    draw.ellipse(
        [cx - retina_r, cy - retina_r, cx + retina_r, cy + retina_r],
        fill=(166, 52, 22),
    )
    inner_r = retina_r * 0.72
    draw.ellipse(
        [cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r],
        fill=(184, 62, 26),
    )
    # macula: darker region temporal to center
    mx, my = cx - retina_r * 0.32, cy + rng.uniform(-12, 12)
    draw.ellipse([mx - 34, my - 30, mx + 34, my + 30], fill=(140, 38, 16))

    # optic disc: brighter circle, nasal side
    dx, dy = cx + retina_r * 0.38, cy - retina_r * 0.06 + rng.uniform(-10, 10)
    draw.ellipse([dx - 42, dy - 42, dx + 42, dy + 42], fill=(236, 168, 78))
    draw.ellipse([dx - 24, dy - 24, dx + 24, dy + 24], fill=(250, 206, 122))

    # vessels: dark red quadratic beziers arcing out of the optic disc
    vessel = (110, 16, 12)
    for _ in range(7):
        angle_end_x = cx + rng.uniform(-0.95, 0.4) * retina_r
        angle_end_y = cy + rng.uniform(-0.9, 0.9) * retina_r
        ctrl_x = (dx + angle_end_x) / 2 + rng.uniform(-90, 90)
        ctrl_y = (dy + angle_end_y) / 2 + rng.uniform(-90, 90)
        pts = _bezier_points((dx, dy), (ctrl_x, ctrl_y), (angle_end_x, angle_end_y))
        width = rng.randint(3, 6)
        for a, b in zip(pts, pts[1:]):
            draw.line([a, b], fill=vessel, width=width)
        # thinner distal branch
        branch_end = (
            angle_end_x + rng.uniform(-70, 70),
            angle_end_y + rng.uniform(-70, 70),
        )
        bpts = _bezier_points(pts[len(pts) // 2], (angle_end_x, angle_end_y), branch_end)
        for a, b in zip(bpts, bpts[1:]):
            draw.line([a, b], fill=vessel, width=max(1, width - 2))

    # vignette ring to soften the retina edge
    draw.ellipse(
        [cx - retina_r, cy - retina_r, cx + retina_r, cy + retina_r],
        outline=(60, 18, 8),
        width=6,
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# The demo clinic deliberately leaves `consent_text` unset. A clinic-authored consent
# line is printed verbatim in whatever language it was written in, so seeding an English
# one would put an English legal paragraph in the footer of the French and Arabic
# reports. Unset means every language falls back to its own localised Law 81/2018
# art. 91 default from `report_strings` — which is what makes the demo genuinely
# trilingual. A real clinic types its own wording in Settings.
CONSENT_TEXT: str | None = None


def _seed_clinic(db: Session) -> Clinic:
    clinic = db.scalar(select(Clinic).where(Clinic.name == CLINIC_NAME))
    if clinic is None:
        clinic = Clinic(
            name=CLINIC_NAME,
            address="Badaro Main Street, Beirut, Lebanon",
            phone="+961 1 555 000",
            report_footer="Demo Eye Clinic — Badaro, Beirut · +961 1 555 000 · demo@basira.health",
            credits_balance=100,
            # M4 branding / compliance / recall-ROI fields.
            license_number="MOPH-BEY-2019-0142",
            doctor_signature_name="Dr. Rana Awad, MD — Ophthalmology",
            consent_text=CONSENT_TEXT,
            consult_fee_usd=40,
        )
        db.add(clinic)
        db.flush()
        db.add(
            CreditLedgerEntry(
                clinic_id=clinic.id, delta=100, reason="initial_grant", actor_id=None
            )
        )
        print(f"created clinic '{CLINIC_NAME}' with 100 credits")
    else:
        # A database seeded before M4 has empty branding fields. Fill only the blanks —
        # never overwrite wording a clinic has already customised.
        if not clinic.license_number:
            clinic.license_number = "MOPH-BEY-2019-0142"
        if not clinic.doctor_signature_name:
            clinic.doctor_signature_name = "Dr. Rana Awad, MD — Ophthalmology"
        if CONSENT_TEXT and not clinic.consent_text:
            clinic.consent_text = CONSENT_TEXT
        if not clinic.consult_fee_usd:
            clinic.consult_fee_usd = 40

    db.flush()
    if not clinic.logo_path:
        clinic.logo_path = storage.save_branding_logo(
            clinic.id, ".png", demo_logo(CLINIC_NAME)
        )
        print(f"created demo clinic logo ({clinic.logo_path})")
    return clinic


def _seed_users(db: Session, clinic: Clinic) -> None:
    for name, email, password, role in USERS:
        if db.scalar(select(User).where(User.email == email)) is None:
            db.add(
                User(
                    clinic_id=clinic.id,
                    name=name,
                    email=email,
                    password_hash=hash_password(password),
                    role=role,
                )
            )
            print(f"created {role}: {email} / {password}")


def _seed_patients(db: Session, clinic: Clinic) -> list[Patient]:
    patients: list[Patient] = []
    for spec in PATIENTS:
        patient = db.scalar(
            select(Patient).where(
                Patient.clinic_id == clinic.id,
                Patient.first_name == spec["first_name"],
                Patient.last_name == spec["last_name"],
            )
        )
        if patient is None:
            patient = Patient(clinic_id=clinic.id, **spec)
            db.add(patient)
            db.flush()
            print(f"created patient {spec['first_name']} {spec['last_name']}")
        patients.append(patient)
    return patients


def _seed_studies(db: Session, clinic: Clinic, patients: list[Patient]) -> None:
    owner = db.scalar(select(User).where(User.email == USERS[0][1]))
    for index, patient in enumerate(patients[:2]):
        existing = db.scalar(
            select(Study).where(Study.patient_id == patient.id).limit(1)
        )
        if existing is not None:
            continue
        study = Study(
            clinic_id=clinic.id,
            patient_id=patient.id,
            modality="fundus",
            eye="OD",
            notes="Seeded demo study with a synthetic fundus image.",
            created_by=owner.id if owner else None,
        )
        db.add(study)
        db.flush()
        content = synthetic_fundus(seed=1000 + index)
        rel_path = storage.save_bytes(
            clinic.id, study.id, f"fundus_od_{patient.last_name.lower()}.png", content
        )
        db.add(
            ImageAsset(
                study_id=study.id,
                clinic_id=clinic.id,
                path=rel_path,
                original_filename=f"fundus_od_{patient.last_name.lower()}.png",
                content_type="image/png",
                size_bytes=len(content),
            )
        )
        print(
            f"created study {study.id} for {patient.first_name} {patient.last_name} "
            f"with synthetic fundus image ({rel_path})"
        )


def run() -> None:
    init_db()
    db = get_sessionmaker()()
    try:
        clinic = _seed_clinic(db)
        _seed_users(db, clinic)
        patients = _seed_patients(db, clinic)
        _seed_studies(db, clinic, patients)
        db.commit()
        print("seed complete — login: demo@basira.health / demo1234")
    finally:
        db.close()


if __name__ == "__main__":
    run()
