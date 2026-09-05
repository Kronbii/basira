"""Full-contract tests for /v1/analyze, /v1/models and /health via TestClient."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from service.labels import CANONICAL_LABELS, REFERABLE_LABELS
from tests.conftest import make_synthetic_fundus

RESULT_KEYS = {
    "model_id",
    "display_name",
    "version",
    "stub",
    "probabilities",
    "top_label",
    "heatmap_path",
    "latency_ms",
}
CONSENSUS_KEYS = {
    "probabilities",
    "top_label",
    "verdict",
    "agreement_score",
    "urgency",
    "referable",
    "recommendation",
}


def save_fundus(data_dir: Path, name: str = "case.png", seed: int = 0) -> Path:
    uploads = data_dir / "uploads"
    uploads.mkdir(exist_ok=True)
    path = uploads / name
    make_synthetic_fundus(seed=seed).save(path)
    return path


def test_health(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_models_listing(client) -> None:
    payload = client.get("/v1/models").json()
    models = payload["models"]
    assert {m["model_id"] for m in models} == {"retfound_green", "visionfm", "hrvrl"}
    for model in models:
        assert set(model) == {
            "model_id",
            "display_name",
            "version",
            "modalities",
            "loaded",
            "stub",
            "encoder_only",
            "head_id",
        }
        assert isinstance(model["modalities"], list)
        assert isinstance(model["encoder_only"], bool)
        # A stub never claims to serve a trained head, and a real adapter
        # always names the head it is serving.
        if model["stub"]:
            assert model["loaded"] is False
            assert model["head_id"] is None
        else:
            assert model["loaded"] is True
            assert model["encoder_only"] is False
            assert model["head_id"]


def test_encoder_only_models_do_not_serve_predictions(client) -> None:
    """An encoder that loaded without a trained head must stay a stub.

    This is the safety property: a model with no trained head has nothing to
    predict with, so it must report stub/encoder_only rather than emit numbers
    from a randomly initialized head.
    """
    models = {m["model_id"]: m for m in client.get("/v1/models").json()["models"]}
    for model in models.values():
        if model["encoder_only"]:
            assert model["stub"] is True
            assert model["loaded"] is False
            assert model["head_id"] is None


def test_analyze_contract_shape(client, data_dir: Path) -> None:
    save_fundus(data_dir)
    response = client.post(
        "/v1/analyze", json={"image_path": "uploads/case.png", "modality": "fundus"}
    )
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"quality", "results", "consensus"}

    quality = payload["quality"]
    assert set(quality) == {"gradeable", "score", "issues"}
    assert quality["gradeable"] is True
    assert 0.0 <= quality["score"] <= 1.0

    results = payload["results"]
    assert len(results) == 3
    for result in results:
        assert set(result) == RESULT_KEYS
        # The contract requires a boolean flag, not a particular value. The empty
        # WEIGHTS_DIR fixture makes this stub mode; asserting the value here would
        # make the suite fail on any machine that has the checkpoints downloaded.
        assert isinstance(result["stub"], bool)
        probs = result["probabilities"]
        assert set(probs) == set(CANONICAL_LABELS)
        assert sum(probs.values()) == pytest.approx(1.0, abs=1e-3)
        assert result["top_label"] == max(probs, key=probs.__getitem__)
        assert isinstance(result["latency_ms"], int)
        assert result["latency_ms"] >= 0
        # Heatmap written under DATA_DIR at the declared relative path.
        assert result["heatmap_path"].startswith("heatmaps/")
        assert result["heatmap_path"].endswith(f"{result['model_id']}.png")
        heatmap_file = data_dir / result["heatmap_path"]
        assert heatmap_file.is_file()
        with Image.open(heatmap_file) as overlay:
            assert overlay.mode == "RGBA"

    consensus = payload["consensus"]
    assert set(consensus) == CONSENSUS_KEYS
    assert set(consensus["probabilities"]) == set(CANONICAL_LABELS)
    assert consensus["verdict"] in {"unanimous", "majority", "split"}
    assert 0.0 <= consensus["agreement_score"] <= 1.0
    assert consensus["urgency"] in {"routine", "soon", "urgent"}
    assert consensus["referable"] == (consensus["top_label"] in REFERABLE_LABELS)
    assert consensus["recommendation"]


def test_analyze_is_deterministic(client, data_dir: Path) -> None:
    save_fundus(data_dir, seed=5)
    body = {"image_path": "uploads/case.png", "modality": "fundus"}
    first = client.post("/v1/analyze", json=body).json()
    second = client.post("/v1/analyze", json=body).json()
    strip = [
        {k: v for k, v in r.items() if k not in {"latency_ms", "heatmap_path"}}
        for r in first["results"]
    ]
    strip_second = [
        {k: v for k, v in r.items() if k not in {"latency_ms", "heatmap_path"}}
        for r in second["results"]
    ]
    assert strip == strip_second
    assert first["consensus"] == second["consensus"]


def test_analyze_accepts_absolute_path(client, data_dir: Path) -> None:
    path = save_fundus(data_dir, name="abs.png", seed=2)
    response = client.post(
        "/v1/analyze", json={"image_path": str(path), "modality": "fundus"}
    )
    assert response.status_code == 200
    assert len(response.json()["results"]) == 3


def test_black_image_abstains(client, data_dir: Path) -> None:
    uploads = data_dir / "uploads"
    uploads.mkdir(exist_ok=True)
    Image.new("RGB", (512, 512), (0, 0, 0)).save(uploads / "black.png")
    payload = client.post(
        "/v1/analyze", json={"image_path": "uploads/black.png", "modality": "fundus"}
    ).json()
    assert payload["quality"]["gradeable"] is False
    assert payload["results"] == []
    consensus = payload["consensus"]
    assert consensus["verdict"] == "abstain"
    assert consensus["referable"] is False
    assert "retake" in consensus["recommendation"].lower()


def test_missing_file_is_404(client) -> None:
    response = client.post(
        "/v1/analyze", json={"image_path": "uploads/nope.png", "modality": "fundus"}
    )
    assert response.status_code == 404


def test_unknown_model_is_400(client, data_dir: Path) -> None:
    save_fundus(data_dir)
    response = client.post(
        "/v1/analyze",
        json={
            "image_path": "uploads/case.png",
            "modality": "fundus",
            "models": ["retfound_green", "nonexistent"],
        },
    )
    assert response.status_code == 400
    assert "nonexistent" in response.json()["detail"]


def test_model_subset(client, data_dir: Path) -> None:
    save_fundus(data_dir)
    payload = client.post(
        "/v1/analyze",
        json={
            "image_path": "uploads/case.png",
            "modality": "fundus",
            "models": ["visionfm"],
        },
    ).json()
    assert [r["model_id"] for r in payload["results"]] == ["visionfm"]
    assert payload["consensus"]["verdict"] == "unanimous"


def test_oct_modality_excludes_fundus_only_models(client, data_dir: Path) -> None:
    """Only VisionFM has OCT pretraining; the other two are colour-fundus only.

    RETFound-Green and HRVRL were both trained on colour fundus photographs
    exclusively, so registering them for OCT would have them opine on a
    modality they have never seen.
    """
    save_fundus(data_dir, name="oct.png", seed=9)
    payload = client.post(
        "/v1/analyze", json={"image_path": "uploads/oct.png", "modality": "oct"}
    ).json()
    model_ids = {r["model_id"] for r in payload["results"]}
    assert model_ids == {"visionfm"}


def test_invalid_modality_rejected(client) -> None:
    response = client.post(
        "/v1/analyze", json={"image_path": "x.png", "modality": "xray"}
    )
    assert response.status_code == 422


def test_empty_weights_dir_yields_pure_stub_mode(client, data_dir: Path) -> None:
    """With no checkpoints, every member must be a stub — the deployment path that
    runs on a clinic PC with no GPU and no weights."""
    save_fundus(data_dir, name="stub.png", seed=3)
    payload = client.post(
        "/v1/analyze", json={"image_path": "uploads/stub.png", "modality": "fundus"}
    ).json()
    assert all(result["stub"] is True for result in payload["results"])
    for model in client.get("/v1/models").json()["models"]:
        assert model["stub"] is True
        assert model["head_id"] is None


def test_real_weights_serve_real_predictions(real_weights_client) -> None:
    """A member with an encoder AND a trained head must serve stub=false, and a
    member with an encoder but no head must fall back honestly rather than guess."""
    client, data_dir = real_weights_client
    models = client.get("/v1/models").json()["models"]

    real = [m for m in models if not m["stub"]]
    assert real, "a head exists in ml/weights but no member reported stub=false"
    for model in real:
        assert model["loaded"] is True
        assert model["head_id"], "a real member must name the head it loaded"

    # Encoder present, head missing -> mock seat, flagged as encoder_only.
    for model in models:
        if model["stub"] and model["encoder_only"]:
            assert model["head_id"] is None

    save_fundus(data_dir, name="real.png", seed=11)
    payload = client.post(
        "/v1/analyze", json={"image_path": "uploads/real.png", "modality": "fundus"}
    ).json()
    real_results = [r for r in payload["results"] if not r["stub"]]
    assert real_results, "no real result came back from /v1/analyze"
    for result in real_results:
        probs = result["probabilities"]
        assert sum(probs.values()) == pytest.approx(1.0, abs=1e-3)
        assert result["top_label"] == max(probs, key=probs.__getitem__)
        assert (data_dir / result["heatmap_path"]).is_file()
