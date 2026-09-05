"""Basira ML council inference service (FastAPI, port 8001).

Endpoints per the shared API contract:

* ``GET  /health``     -> {"status": "ok"}
* ``GET  /v1/models``  -> registered council members with loaded/stub flags
* ``POST /v1/analyze`` -> quality gate + per-model results + consensus

Runs fully in stub mode (deterministic mocks, no torch) when real weights are
absent; real adapters take their council seat automatically once torch is
installed and checkpoints are present in WEIGHTS_DIR.
"""

from __future__ import annotations

import io
import logging
import time
import uuid
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from .adapters.base import BaseAdapter
from .config import Settings, get_settings
from .consensus.council import Consensus, build_abstain_consensus, build_consensus
from .explain.heatmap import save_heatmap
from .preprocessing.quality import QualityResult, evaluate_quality
from .registry import Registry

logger = logging.getLogger("basira.ml")

MODALITIES = ("fundus", "oct")


# -- API schemas (shared contract shapes) ------------------------------------


class AnalyzeRequest(BaseModel):
    image_path: str = Field(min_length=1, description="Absolute path or DATA_DIR-relative")
    modality: Literal["fundus", "oct"]
    models: list[str] | None = None


class ModelResult(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_id: str
    display_name: str
    version: str
    stub: bool
    probabilities: dict[str, float]
    top_label: str
    heatmap_path: str | None
    latency_ms: int


class AnalyzeResponse(BaseModel):
    quality: QualityResult
    results: list[ModelResult]
    consensus: Consensus


class ModelInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_id: str
    display_name: str
    version: str
    modalities: list[str]
    loaded: bool
    stub: bool
    # True when the real encoder weights loaded but no TRAINED head exists, so
    # the model is serving the deterministic mock rather than a diagnosis.
    # Lets the UI/ops distinguish "weights missing entirely" from
    # "encoder loaded, head missing" — the latter needs a fine-tune, not a
    # download.
    encoder_only: bool = False
    # Identifier of the trained head being served, when one is.
    head_id: str | None = None


class ModelsResponse(BaseModel):
    models: list[ModelInfo]


# -- app factory --------------------------------------------------------------


def create_app() -> FastAPI:
    settings = get_settings()
    settings.ensure_dirs()
    registry = Registry.load()
    adapters = registry.build_adapters(settings)
    logger.info(
        "council ready: %s",
        ", ".join(_describe_adapter(a) for a in adapters.values()),
    )

    app = FastAPI(
        title="Basira ML Council Service",
        version="1.0.0",
        description="Multi-model retinal screening council with consensus engine.",
    )
    app.state.settings = settings
    app.state.registry = registry
    app.state.adapters = adapters

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/models", response_model=ModelsResponse)
    def list_models() -> ModelsResponse:
        return ModelsResponse(
            models=[
                ModelInfo(
                    model_id=adapter.model_id,
                    display_name=adapter.display_name,
                    version=adapter.version,
                    modalities=adapter.modalities,
                    loaded=not adapter.stub,
                    stub=adapter.stub,
                    encoder_only=adapter.encoder_only,
                    head_id=adapter.head_id,
                )
                for adapter in adapters.values()
            ]
        )

    @app.post("/v1/analyze", response_model=AnalyzeResponse)
    def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
        image_path = _resolve_image_path(request.image_path, settings)
        image_bytes = image_path.read_bytes()

        quality = evaluate_quality(image_bytes, request.modality)
        if not quality.gradeable:
            return AnalyzeResponse(
                quality=quality,
                results=[],
                consensus=build_abstain_consensus(quality),
            )

        selected = _select_adapters(request, adapters)
        try:
            image = Image.open(io.BytesIO(image_bytes))
            image.load()
        except Exception:
            # cv2 decoded it but PIL cannot: treat as ungradeable input.
            failed = QualityResult(
                gradeable=False, score=0.0, issues=["file could not be decoded as an image"]
            )
            return AnalyzeResponse(
                quality=failed, results=[], consensus=build_abstain_consensus(failed)
            )

        analysis_id = uuid.uuid4().hex
        results: list[ModelResult] = []
        for adapter in selected:
            started = time.perf_counter()
            stub = adapter.stub
            try:
                outcome = adapter.predict(image, request.modality)
            except Exception:
                # A real adapter failing at runtime degrades to the mock so a
                # single broken checkpoint never takes down the council.
                logger.exception(
                    "%s: real inference failed; degrading to mock.", adapter.model_id
                )
                outcome = registry.make_mock(adapter.model_id).predict(
                    image, request.modality
                )
                stub = True
            latency_ms = int((time.perf_counter() - started) * 1000)

            heatmap_path: str | None = None
            if outcome.heatmap is not None:
                heatmap_path = save_heatmap(
                    outcome.heatmap, settings.data_dir, analysis_id, adapter.model_id
                )

            results.append(
                ModelResult(
                    model_id=adapter.model_id,
                    display_name=adapter.display_name,
                    version=adapter.version,
                    stub=stub,
                    probabilities={
                        label: round(value, 6)
                        for label, value in outcome.probabilities.items()
                    },
                    top_label=max(
                        outcome.probabilities, key=outcome.probabilities.__getitem__
                    ),
                    heatmap_path=heatmap_path,
                    latency_ms=latency_ms,
                )
            )

        consensus = build_consensus([result.probabilities for result in results])
        return AnalyzeResponse(quality=quality, results=results, consensus=consensus)

    return app


def _describe_adapter(adapter: BaseAdapter) -> str:
    """One-word status per council member for the startup log."""
    if not adapter.stub:
        return f"{adapter.model_id}(real head={adapter.head_id})"
    if adapter.encoder_only:
        return f"{adapter.model_id}(stub: encoder loaded, head missing)"
    return f"{adapter.model_id}(stub)"


def _resolve_image_path(image_path: str, settings: Settings) -> Path:
    candidate = Path(image_path)
    if not candidate.is_absolute():
        candidate = settings.data_dir / candidate
    resolved = candidate.resolve()
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail=f"image not found: {image_path}")
    return resolved


def _select_adapters(
    request: AnalyzeRequest, adapters: dict[str, BaseAdapter]
) -> list[BaseAdapter]:
    if request.models:
        unknown = [m for m in request.models if m not in adapters]
        if unknown:
            raise HTTPException(
                status_code=400,
                detail=f"unknown or disabled model(s): {', '.join(sorted(unknown))}",
            )
        candidates = [adapters[m] for m in request.models]
    else:
        candidates = list(adapters.values())

    selected = [a for a in candidates if request.modality in a.modalities]
    if not selected:
        raise HTTPException(
            status_code=400,
            detail=f"no enabled model supports modality '{request.modality}'",
        )
    return selected


app = create_app()

if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("service.main:app", host="0.0.0.0", port=8001)
