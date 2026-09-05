"""WhatsApp delivery via wa.me deep links (no server-side sending).

Lebanon runs on WhatsApp: >75% penetration and ~90% of physicians already use it
clinically (docs/RESEARCH.md §4). v1 deliberately does **not** send messages itself — the
backend returns a `wa.me` deep link that opens the clinic's own WhatsApp with the message
pre-filled, which keeps us out of WhatsApp Business API onboarding, out of template
approval, and out of being the sender of record for patient health data.
"""
from __future__ import annotations

import re
from urllib.parse import quote

LEBANON_CC = "961"
_NON_DIGITS = re.compile(r"[^\d+]")


def normalize_lebanon_phone(raw: str | None) -> str | None:
    """Normalize a Lebanese number to E.164 (`+961XXXXXXXX`). None when unusable.

    Handles the formats clinics actually type: `03 123 456`, `+961 3 123 456`,
    `00961-3-123456`, `961 71 456 789`, `(03) 123456`.
    """
    if not raw:
        return None
    cleaned = _NON_DIGITS.sub("", raw.strip())
    if cleaned.startswith("+"):
        digits = cleaned[1:]
    elif cleaned.startswith("00"):
        digits = cleaned[2:]
    else:
        digits = cleaned
    if not digits.isdigit() or not digits:
        return None

    if digits.startswith(LEBANON_CC):
        national = digits[len(LEBANON_CC) :]
    else:
        # Local dialling: a single leading trunk 0 is dropped before the country code.
        national = digits[1:] if digits.startswith("0") else digits
    national = national.lstrip("0") if national.startswith("0") else national
    # Lebanese subscriber numbers are 7 (landline/older mobile) or 8 digits.
    if not 7 <= len(national) <= 8:
        return None
    return f"+{LEBANON_CC}{national}"


def wa_me_url(phone_e164: str | None, message: str) -> str | None:
    """wa.me deep link with a URL-encoded message. None without a usable number."""
    if not phone_e164:
        return None
    return f"https://wa.me/{phone_e164.lstrip('+')}?text={quote(message, safe='')}"


def wa_me_url_no_recipient(message: str) -> str:
    """Deep link with the message ready but no recipient — WhatsApp asks who to send to.

    Used when the patient record has no usable Lebanese number: the clinician still gets
    the correctly worded message instead of a dead button.
    """
    return f"https://wa.me/?text={quote(message, safe='')}"


# Patient-facing, deliberately non-diagnostic: the link carries the actual result so no
# finding travels through the message body itself.
MESSAGES: dict[str, str] = {
    "en": (
        "Hello {patient}, your retinal screening report from {clinic} is ready.\n"
        "View it here: {link}\n"
        "Suggested next check-up: {follow_up}.\n"
        "This link expires on {expires}. Please contact us with any questions."
    ),
    "fr": (
        "Bonjour {patient}, votre rapport de dépistage rétinien de {clinic} est prêt.\n"
        "Consultez-le ici : {link}\n"
        "Prochain contrôle conseillé : {follow_up}.\n"
        "Ce lien expire le {expires}. N'hésitez pas à nous contacter pour toute question."
    ),
    "ar": (
        "مرحباً {patient}، تقرير فحص شبكية العين الخاص بك من {clinic} جاهز.\n"
        "يمكنك الاطلاع عليه هنا: {link}\n"
        "موعد المراجعة المقترح: {follow_up}.\n"
        "تنتهي صلاحية هذا الرابط في {expires}. يسعدنا الإجابة عن أي استفسار."
    ),
}


def build_message(
    lang: str, *, patient: str, clinic: str, link: str, follow_up: str, expires: str
) -> str:
    """Render the patient message. Unknown languages fall back to English."""
    template = MESSAGES.get(lang, MESSAGES["en"])
    return template.format(
        patient=patient,
        clinic=clinic,
        link=link,
        follow_up=follow_up,
        expires=expires,
    )
