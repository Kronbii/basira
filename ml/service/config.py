"""Runtime configuration for the Basira ML council service.

All settings come from environment variables (DATA_DIR, WEIGHTS_DIR,
ENABLED_MODELS) with development-friendly defaults rooted at the monorepo.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ML_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ML_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # Shared data volume (uploads/, heatmaps/, reports/, basira.db live here).
    data_dir: Path = REPO_ROOT / "data"
    # Where real model checkpoints are expected (see scripts/download_weights.py).
    weights_dir: Path = ML_ROOT / "weights"
    # Comma-separated model ids to enable; empty enables every registered model.
    enabled_models: str = ""
    # Per-model classification-head selection, e.g.
    #   HEAD_OVERRIDES="visionfm=papila"
    # picks VisionFM's PAPILA glaucoma head instead of the registry default
    # (idrid). Names must be head ids declared in registry.yaml; an unknown or
    # wrong-modality id is ignored with a warning rather than silently serving
    # the wrong label space.
    head_overrides: str = ""

    @property
    def enabled_model_ids(self) -> list[str] | None:
        ids = [item.strip() for item in self.enabled_models.split(",") if item.strip()]
        return ids or None

    @property
    def head_override_map(self) -> dict[str, str]:
        overrides: dict[str, str] = {}
        for item in self.head_overrides.split(","):
            item = item.strip()
            if not item or "=" not in item:
                continue
            model_id, _, head_id = item.partition("=")
            model_id, head_id = model_id.strip(), head_id.strip()
            if model_id and head_id:
                overrides[model_id] = head_id
        return overrides

    def ensure_dirs(self) -> None:
        (self.data_dir / "heatmaps").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "uploads").mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
