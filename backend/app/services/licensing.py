"""Model weight licence classes — the honesty layer behind the research-mode notice.

Every council member's *weights* carry a licence that decides whether a paying clinic
may legally receive its output. None of the three foundation models shipped today is
commercially licensed (docs/RESEARCH.md §1), so `GET /analyses/{id}` exposes this table
and the UI can say so plainly instead of implying a cleared product.

`licence_class`:

- `non_commercial` — explicit no-commercial-use terms (CNCRL, CC BY-NC). Research only
  until written permission exists.
- `unlicensed` — weights published with no terms at all. Legally unclear; treat as
  research only.
- `permissive` — Apache-2.0/MIT-class weights that may ship commercially.
- `mock` — no real weights: a deterministic stub adapter. Never a clinical result.

Keyed by the `model_id` the ML service reports. Unknown ids are reported as `unlicensed`
so a newly wired adapter is conservative by default, and any result whose `stub` flag is
set is reported as `mock` regardless of the id (no weights were loaded, so no licence
applies to what actually produced the numbers).
"""
from __future__ import annotations

from typing import Any

MOCK = "mock"
NON_COMMERCIAL = "non_commercial"
UNLICENSED = "unlicensed"
PERMISSIVE = "permissive"

_COMMERCIAL_OK = frozenset({PERMISSIVE})

MODEL_LICENCES: dict[str, dict[str, str]] = {
    "retfound_green": {
        "display_name": "RETFound-Green",
        "licence_class": NON_COMMERCIAL,
        "licence_name": "CNCRL (custom non-commercial)",
        "notes": "Commercial use requires prior written permission from the authors.",
    },
    "visionfm": {
        "display_name": "VisionFM",
        "licence_class": NON_COMMERCIAL,
        "licence_name": "CC BY-NC 4.0",
        "notes": "Model card explicitly forbids commercial use; binds derivatives.",
    },
    "hrvrl": {
        "display_name": "HRVRL",
        "licence_class": UNLICENSED,
        "licence_name": "MIT code, weights unlicensed",
        "notes": "Weights published without terms; pretraining data may add constraints.",
    },
    "dinov2": {
        "display_name": "DINOv2 ViT-S",
        "licence_class": PERMISSIVE,
        "licence_name": "Apache-2.0",
        "notes": "Clean council member — commercially usable.",
    },
    "mock": {
        "display_name": "Mock adapter",
        "licence_class": MOCK,
        "licence_name": "n/a",
        "notes": "Deterministic stub output for demos and tests.",
    },
}

_UNKNOWN = {
    "licence_class": UNLICENSED,
    "licence_name": "unknown",
    "notes": "Model id not in the licence register — treated as research only.",
}


def for_model(model_id: str | None, *, stub: bool = False) -> dict[str, str]:
    """Licence record for one model id. `stub=True` overrides the class to `mock`."""
    entry = MODEL_LICENCES.get(model_id or "", _UNKNOWN)
    if stub:
        return {
            "licence_class": MOCK,
            "licence_name": entry.get("licence_name", "n/a"),
            "notes": (
                "Stub adapter — no weights were loaded, so this output is synthetic. "
                f"Real weights: {entry.get('licence_name', 'unknown')}."
            ),
        }
    return {
        "licence_class": entry["licence_class"],
        "licence_name": entry["licence_name"],
        "notes": entry["notes"],
    }


def summarize(results: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Per-model licensing summary for the analysis detail response.

    `research_mode` is True whenever *anything* in the council is stubbed or carries a
    non-commercial/unlicensed/unknown weight licence — i.e. whenever the result must not
    be presented to a paying clinic as a cleared product.
    """
    models: list[dict[str, Any]] = []
    for result in results or []:
        model_id = result.get("model_id")
        stub = bool(result.get("stub"))
        record = for_model(model_id, stub=stub)
        registered = MODEL_LICENCES.get(model_id or "", {})
        models.append(
            {
                "model_id": model_id,
                "display_name": result.get("display_name")
                or registered.get("display_name")
                or model_id,
                "stub": stub,
                "licence_class": record["licence_class"],
                "licence_name": record["licence_name"],
                "commercial_use_permitted": record["licence_class"] in _COMMERCIAL_OK,
                "notes": record["notes"],
            }
        )
    return {
        "research_mode": any(not m["commercial_use_permitted"] for m in models),
        "any_stub": any(m["stub"] for m in models),
        "models": models,
    }
