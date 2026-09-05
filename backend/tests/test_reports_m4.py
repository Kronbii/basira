"""M4 reports: three languages × two audiences, Arabic shaping, branding."""
from __future__ import annotations

import io

import pytest
from pypdf import PdfReader

from app.services import reportgen, rtl
from tests.conftest import (
    auth_headers,
    completed_analysis,
    login,
    make_report,
    png_bytes,
    review,
)

LANGS = ("en", "fr", "ar")
KINDS = ("clinical", "patient")

# The Unicode blocks arabic_reshaper emits: contextual presentation forms. Their
# presence in the extracted text is the proof that shaping ran — an Arabic *letter*
# straight out of the U+0600 block would mean the text reached the PDF unshaped.
# Arabic punctuation (، ؛ ؟) has no presentation form and legitimately stays put.
PRESENTATION_FORMS = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
ARABIC_LETTERS = ((0x0620, 0x064A), (0x0671, 0x06D3))


def _in_ranges(ch: str, ranges) -> bool:
    return any(low <= ord(ch) <= high for low, high in ranges)


def contains_arabic(text: str, needle: str) -> bool:
    """True when every word of `needle` appears in extracted PDF text.

    Word-wise, for two reasons. (1) Arabic joining is word-internal, so a word reshaped
    on its own has exactly the glyphs it gets in a sentence. (2) The PDF draws each run
    as its own text-show operation — a whole sentence is never one contiguous string in
    the extraction. Both the reshaped (logical) and fully shaped (visual) forms are
    accepted because pypdf reverses RTL runs while extracting.
    """
    import arabic_reshaper

    for word in needle.split():
        if len(word) < 3:
            continue
        if not (
            word in text
            or arabic_reshaper.reshape(word) in text
            or rtl.shape(word) in text
        ):
            return False
    return True


def pdf_bytes(client, url: str, token: str) -> bytes:
    response = client.get(f"{url}?token={token}")
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF")
    return response.content


def read_pdf(content: bytes) -> tuple[PdfReader, str, set[str]]:
    reader = PdfReader(io.BytesIO(content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    fonts: set[str] = set()
    for page in reader.pages:
        resources = page.get("/Resources") or {}
        for font in (resources.get("/Font") or {}).values():
            fonts.add(str(font.get_object().get("/BaseFont")))
    return reader, text, fonts


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("kind", KINDS)
def test_every_variant_produces_a_valid_pdf(client, clinic_a, monkeypatch, lang, kind):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    review(client, token, analysis_id)

    created = make_report(client, token, analysis_id, lang=lang, kind=kind)
    assert created["lang"] == lang
    assert created["kind"] == kind

    content = pdf_bytes(client, created["url"], token)
    reader, text, _ = read_pdf(content)
    assert len(reader.pages) >= 1
    assert len(content) > 3000
    # Both kinds, in every language, carry the disclaimer and the consent line.
    s = reportgen.strings(lang)
    assert contains_arabic(text, s["disclaimer"].split()[0])
    assert contains_arabic(text, s["consent_default"].split()[0])


def test_patient_report_is_one_page_and_hides_model_internals(
    client, clinic_a, monkeypatch
):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    review(client, token, analysis_id)

    clinical = make_report(client, token, analysis_id, kind="clinical")
    patient = make_report(client, token, analysis_id, kind="patient")
    assert clinical["report_id"] != patient["report_id"]

    _, clinical_text, _ = read_pdf(pdf_bytes(client, clinical["url"], token))
    patient_reader, patient_text, _ = read_pdf(pdf_bytes(client, patient["url"], token))

    assert len(patient_reader.pages) == 1

    # The clinical page shows the council; the patient page must not.
    assert "Model council results" in clinical_text
    assert "RETFound-Green" in clinical_text
    assert "72%" in clinical_text
    assert "Agreement score" in clinical_text

    assert "Model council results" not in patient_text
    assert "RETFound-Green" not in patient_text
    assert "72%" not in patient_text
    assert "Agreement score" not in patient_text
    assert "Model licensing" not in patient_text

    # …and it says the human things instead.
    assert "What this means" in patient_text
    assert "What to do next" in patient_text
    assert "Your next check-up" in patient_text
    assert "NEEDS A SPECIALIST VISIT SOON" in patient_text


@pytest.mark.parametrize("kind", KINDS)
def test_arabic_pdf_embeds_the_arabic_font_and_reshaped_text(
    client, clinic_a, monkeypatch, kind
):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    review(client, token, analysis_id)
    created = make_report(client, token, analysis_id, lang="ar", kind=kind)

    reader, text, fonts = read_pdf(pdf_bytes(client, created["url"], token))

    # 1. The Noto Naskh faces are embedded (subset-prefixed, e.g. AAAAAA+NotoNaskh…).
    assert any("NotoNaskhArabic" in font for font in fonts), fonts
    # 2. Latin fallback is embedded too — the Arabic face has no Latin glyphs, so
    #    names and ISO dates must be drawn with Helvetica.
    assert any("Helvetica" in font for font in fonts), fonts
    # 3. The Arabic that reached the page is *shaped*: presentation forms, not the
    #    raw Arabic block.
    shaped = [ch for ch in text if _in_ranges(ch, PRESENTATION_FORMS)]
    unshaped = [ch for ch in text if _in_ranges(ch, ARABIC_LETTERS)]
    assert len(shaped) > 200, len(shaped)
    assert len(unshaped) == 0, "".join(unshaped[:40])
    # 4. Specific known strings survive the round trip: the report's own title and
    #    the Arabic name of the finding the council reported.
    s = reportgen.strings("ar")
    assert contains_arabic(text, s["title" if kind == "clinical" else "patient_title"])
    assert contains_arabic(text, s.label("dr_moderate"))
    assert contains_arabic(text, s["disclaimer"])
    # 5. Latin content is still readable in the Arabic report.
    assert "Nour Haddad" in text


def test_arabic_falls_back_to_french_without_font_support(
    client, clinic_a, monkeypatch
):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)

    monkeypatch.setattr(rtl, "fonts_available", lambda: False)
    created = make_report(client, token, analysis_id, lang="ar")
    assert created["lang"] == "fr"

    _, text, fonts = read_pdf(pdf_bytes(client, created["url"], token))
    assert not any("Noto" in font for font in fonts)
    assert "Rapport de dépistage rétinien par IA" in text


def test_report_carries_clinic_branding_and_consent(client, clinic_a, monkeypatch):
    owner_token = login(client, "owner.a@test.dev")
    client.put(
        "/api/v1/clinics/me",
        json={
            "name": "Beirut Retina Center",
            "address": "Hamra Street, Beirut",
            "phone": "+961 1 555 111",
            "license_number": "MOPH-BEY-2019-0142",
            "doctor_signature_name": "Dr. Rana Awad, MD",
            "consent_text": "Consent on file per Law 81/2018 art. 91.",
        },
        headers=auth_headers(owner_token),
    )
    logo = client.post(
        "/api/v1/clinics/me/logo",
        files={"file": ("logo.png", png_bytes(120, (20, 60, 120)), "image/png")},
        headers=auth_headers(owner_token),
    )
    assert logo.status_code == 200, logo.text

    analysis_id = completed_analysis(client, owner_token, monkeypatch)
    review(client, owner_token, analysis_id)
    created = make_report(client, owner_token, analysis_id)
    content = pdf_bytes(client, created["url"], owner_token)
    reader, text, _ = read_pdf(content)

    assert "Beirut Retina Center" in text
    assert "MOPH-BEY-2019-0142" in text
    assert "Dr. Rana Awad, MD" in text
    assert "Consent on file per Law 81/2018 art. 91." in text
    # The logo is a real XObject on page 1, not just a stored path.
    images = (reader.pages[0].get("/Resources") or {}).get("/XObject")
    assert images is not None and len(images) >= 1


def test_report_without_logo_still_renders_a_clean_header(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    created = make_report(client, token, analysis_id)
    _, text, _ = read_pdf(pdf_bytes(client, created["url"], token))
    assert "Clinic A" in text
    assert "AI Retinal Screening Report" in text


def test_report_includes_the_follow_up_date_in_both_kinds(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    reviewed = review(client, token, analysis_id)
    due = reviewed["recall"]["due_date"]

    for kind in KINDS:
        created = make_report(client, token, analysis_id, kind=kind)
        _, text, _ = read_pdf(pdf_bytes(client, created["url"], token))
        assert due in text, kind


def test_report_requires_a_completed_analysis(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "A", "last_name": "B", "dob": "1980-01-01", "sex": "M"},
        headers=auth_headers(token),
    ).json()
    study_id = client.post(
        "/api/v1/studies",
        json={"patient_id": patient["id"], "modality": "fundus", "eye": "OD"},
        headers=auth_headers(token),
    ).json()["id"]
    client.post(
        f"/api/v1/studies/{study_id}/images",
        files={"file": ("f.png", png_bytes(), "image/png")},
        headers=auth_headers(token),
    )
    analysis_id = client.post(
        f"/api/v1/studies/{study_id}/analyze", headers=auth_headers(token)
    ).json()["analysis_id"]

    response = client.post(
        f"/api/v1/analyses/{analysis_id}/report",
        json={"lang": "en", "kind": "patient"},
        headers=auth_headers(token),
    )
    assert response.status_code == 409


def test_report_is_tenant_isolated(client, clinic_a, clinic_b, monkeypatch):
    token_a = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token_a, monkeypatch)
    created = make_report(client, token_a, analysis_id)

    token_b = login(client, "owner.b@test.dev")
    assert (
        client.post(
            f"/api/v1/analyses/{analysis_id}/report",
            json={"lang": "en", "kind": "clinical"},
            headers=auth_headers(token_b),
        ).status_code
        == 404
    )
    assert client.get(f"{created['url']}?token={token_b}").status_code == 404
    # …and clinic A's PDF is not reachable through the raw asset route either.
    report_path = f"/api/v1/assets/reports/{clinic_a['clinic'].id}/{created['report_id']}.pdf"
    assert client.get(f"{report_path}?token={token_b}").status_code == 404
    assert client.get(f"{report_path}?token={token_a}").status_code == 200


def test_invalid_lang_or_kind_is_rejected(client, clinic_a, monkeypatch):
    token = login(client, "doctor.a@test.dev")
    analysis_id = completed_analysis(client, token, monkeypatch)
    for body in ({"lang": "de"}, {"kind": "marketing"}):
        response = client.post(
            f"/api/v1/analyses/{analysis_id}/report",
            json=body,
            headers=auth_headers(token),
        )
        assert response.status_code == 422, body
