"""Filesystem layout under DATA_DIR, safe filenames, traversal-proof resolution."""
from __future__ import annotations

import re
import uuid
from pathlib import Path, PurePosixPath

from app.core.config import get_settings

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


class AssetNotFound(Exception):
    """Raised when an asset path is invalid, escapes DATA_DIR, or does not exist."""


def data_dir() -> Path:
    return Path(get_settings().DATA_DIR)


def ensure_dirs() -> None:
    base = data_dir()
    for sub in ("uploads", "heatmaps", "reports", "branding"):
        (base / sub).mkdir(parents=True, exist_ok=True)


def safe_filename(name: str | None) -> str:
    base = PurePosixPath(name or "file").name
    cleaned = _UNSAFE.sub("_", base).strip("._")
    return (cleaned or "file")[:80]


def data_path(rel: str) -> Path:
    """Absolute path for a DATA_DIR-relative path (no existence check)."""
    return data_dir() / rel


def save_bytes(clinic_id: int, study_id: int, filename: str | None, content: bytes) -> str:
    """Store an upload under uploads/<clinic_id>/<study_id>/; returns DATA_DIR-relative path."""
    fname = f"{uuid.uuid4().hex[:8]}_{safe_filename(filename)}"
    rel = f"uploads/{clinic_id}/{study_id}/{fname}"
    target = data_dir() / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return rel


def save_branding_logo(clinic_id: int, suffix: str, content: bytes) -> str:
    """Store a clinic logo under branding/<clinic_id>/; returns the DATA_DIR-relative path.

    One logo per clinic: previous files are removed so an old logo can never be served
    after a replacement.
    """
    folder = data_dir() / "branding" / str(clinic_id)
    folder.mkdir(parents=True, exist_ok=True)
    for existing in folder.glob("logo.*"):
        existing.unlink(missing_ok=True)
    rel = f"branding/{clinic_id}/logo{suffix}"
    (data_dir() / rel).write_bytes(content)
    return rel


def delete_branding_logo(clinic_id: int) -> bool:
    """Remove a clinic's logo file(s). True when something was deleted.

    A clinic that uploaded the wrong mark must be able to take it off every future
    report, so the bytes go with the database column — not just the reference.
    """
    folder = data_dir() / "branding" / str(clinic_id)
    removed = False
    for existing in folder.glob("logo.*"):
        existing.unlink(missing_ok=True)
        removed = True
    return removed


def resolve_asset(rel: str) -> Path:
    """Resolve a DATA_DIR-relative path to an existing file, refusing traversal."""
    if not rel:
        raise AssetNotFound(rel)
    if rel.startswith(("/", "\\")) or Path(rel).is_absolute():
        raise AssetNotFound(rel)
    parts = PurePosixPath(rel).parts
    if any(part in ("..", ".") for part in parts):
        raise AssetNotFound(rel)
    base = data_dir().resolve()
    target = (base / rel).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise AssetNotFound(rel)
    return target
