"""HTTP client for the ML inference service."""
from __future__ import annotations

from typing import Any

import httpx

from app.core.config import get_settings


class MLServiceError(Exception):
    """The ML service was unreachable or returned an error."""


def _request(payload: dict[str, Any], timeout: float = 180.0) -> dict[str, Any]:
    settings = get_settings()
    try:
        with httpx.Client(base_url=settings.ML_SERVICE_URL, timeout=timeout) as client:
            response = client.post("/v1/analyze", json=payload)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as exc:
        raise MLServiceError(f"ML service request failed: {exc}") from exc


def _map_heatmaps(data: dict[str, Any]) -> dict[str, Any]:
    """Replace DATA_DIR-relative heatmap_path with a backend asset URL."""
    for result in data.get("results") or []:
        heatmap_path = result.pop("heatmap_path", None)
        result["heatmap_url"] = f"/api/v1/assets/{heatmap_path}" if heatmap_path else None
    return data


def analyze(
    image_path: str, modality: str, models: list[str] | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {"image_path": image_path, "modality": modality}
    if models:
        payload["models"] = models
    return _map_heatmaps(_request(payload))
