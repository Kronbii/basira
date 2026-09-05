"""Every label, verdict, urgency, heading and recommendation exists in all 3 languages.

These are cheap tests that catch the failure mode translations always have: a key added
in English and forgotten in Arabic, which would silently print English (or a raw key) on
a patient's report.
"""
from __future__ import annotations

import pytest

from app.core.labels import CANONICAL_LABELS
from app.services import recall as recall_rules
from app.services.report_strings import (
    LABEL_NAMES,
    LANGS,
    PLAIN_MEANING,
    STRINGS,
    strings,
)

URGENCIES = ("routine", "soon", "urgent", "abstain")
VERDICTS = ("unanimous", "majority", "split", "abstain")
SECTIONS = (
    "title",
    "patient_title",
    "model_results",
    "consensus",
    "quality",
    "review",
    "licensing",
    "recall",
    "images",
    "retinal_image",
    "what_it_means",
    "what_to_do",
    "your_next_visit",
    "disclaimer",
    "consent_default",
    "recall_convention",
)


def test_all_languages_share_one_key_set():
    reference = set(STRINGS["en"])
    for lang in LANGS:
        assert set(STRINGS[lang]) == reference, lang


@pytest.mark.parametrize("lang", LANGS)
def test_no_string_is_empty(lang):
    empty = [key for key, value in STRINGS[lang].items() if not value.strip()]
    assert empty == []


@pytest.mark.parametrize("lang", LANGS)
def test_every_canonical_label_is_named_and_explained(lang):
    for label in CANONICAL_LABELS:
        assert LABEL_NAMES[lang].get(label), (lang, label)
        assert PLAIN_MEANING[lang].get(label), (lang, label)
        assert strings(lang).label(label) == LABEL_NAMES[lang][label]
        assert strings(lang).meaning(label) == PLAIN_MEANING[lang][label]


@pytest.mark.parametrize("lang", LANGS)
def test_every_verdict_urgency_and_traffic_light_is_translated(lang):
    table = STRINGS[lang]
    for urgency in URGENCIES:
        assert table.get(f"urgency_{urgency}"), (lang, urgency)
        assert table.get(f"light_{urgency}"), (lang, urgency)
        assert table.get(f"do_{urgency}"), (lang, urgency)
    for verdict in VERDICTS:
        assert table.get(f"verdict_{verdict}"), (lang, verdict)


@pytest.mark.parametrize("lang", LANGS)
def test_every_recall_interval_and_action_is_translated(lang):
    table = STRINGS[lang]
    for interval in recall_rules.INTERVAL_DAYS:
        assert table.get(f"interval_{interval}"), (lang, interval)
    actions = [
        value
        for name, value in vars(recall_rules).items()
        if name.startswith("ACTION_")
    ]
    assert len(actions) == 5
    for action in actions:
        assert table.get(f"recall_action_{action}"), (lang, action)


@pytest.mark.parametrize("lang", LANGS)
def test_every_section_heading_is_translated(lang):
    for key in SECTIONS:
        assert STRINGS[lang].get(key), (lang, key)


def test_lookup_falls_back_instead_of_raising():
    s = strings("ar")
    assert s["nope_not_a_key"] == "nope_not_a_key"
    assert s.get("nope_not_a_key", "fallback") == "fallback"
    assert s.label(None) == "—"
    # An unknown language degrades to English rather than exploding.
    assert strings("de").lang == "en"
    assert strings("de")["title"] == STRINGS["en"]["title"]


def test_arabic_strings_are_stored_in_logical_order():
    """Presentation forms in the source would double-shape at render time."""
    for value in STRINGS["ar"].values():
        assert not any(0xFB50 <= ord(ch) <= 0xFEFF for ch in value), value
    for table in (LABEL_NAMES["ar"], PLAIN_MEANING["ar"]):
        for value in table.values():
            assert not any(0xFB50 <= ord(ch) <= 0xFEFF for ch in value), value
