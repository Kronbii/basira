#!/usr/bin/env python3
"""Fetch / verify the council's real model weights.

    python scripts/download_weights.py                  # status of everything
    python scripts/download_weights.py --all            # download everything
    python scripts/download_weights.py retfound_green   # one target
    python scripts/download_weights.py --heads          # VisionFM fine-tuned heads too

⚠️  LICENSING — READ BEFORE SHIPPING (see docs/RESEARCH.md §1)
    These checkpoints are openly *downloadable* but NOT openly *licensed*:
      * RETFound-Green — custom non-commercial research licence (CNCRL); commercial
        use needs prior written permission from the author.
      * VisionFM      — CC BY-NC 4.0 + "Commercial use of this model is not allowed";
        the NonCommercial term also binds anything fine-tuned from it.
      * HRVRL         — MIT *code*, but the weights carry no explicit licence at all,
        and were pretrained partly on UK Biobank images (extra diligence needed).
    They are therefore fine for development, research and benchmarking, and NOT
    fine for a paid clinic deployment until written permission exists. Licence
    request drafts live in docs/licensing/license-request-emails.md.

Google-Drive-hosted files need `gdown` (pip install gdown); GitHub release assets
download with the stdlib. Fine-tuned heads over Basira's canonical label space are
produced locally by scripts/finetune.py — the VisionFM heads fetched by --heads use
their own public-benchmark label spaces and are mapped in registry.yaml.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_ROOT))

from service.config import get_settings  # noqa: E402


@dataclass(frozen=True)
class Source:
    """One downloadable artifact."""

    filename: str
    what: str
    licence: str
    url: str | None = None
    drive_id: str | None = None
    sha256: str | None = None
    notes: str = ""
    group: str = "encoder"
    aliases: tuple[str, ...] = field(default_factory=tuple)


SOURCES: dict[str, Source] = {
    # ---------------------------------------------------------------- encoders
    "retfound_green": Source(
        filename="retfoundgreen_statedict.pth",
        what="RETFound-Green encoder — ViT-S/14 + 4 register tokens, 392px, 384-d",
        licence="CNCRL (non-commercial research; written permission required)",
        url=(
            "https://github.com/justinengelmann/RETFound_Green/releases/download/"
            "v0.1/retfoundgreen_statedict.pth"
        ),
        notes=(
            "timm.create_model('vit_small_patch14_reg4_dinov2', img_size=392, "
            "num_classes=0); normalize mean=std=0.5 (NOT ImageNet). Raw state dict."
        ),
        aliases=("retfound_green_encoder.pth",),
    ),
    "visionfm_fundus": Source(
        filename="visionfm_fundus_weights.pth",
        what="VisionFM fundus encoder — ViT-B/16, 224px, 768-d (CLS×4 → 3072-d)",
        licence="CC BY-NC 4.0 + explicit no-commercial",
        drive_id="13uWm0a02dCWyARUcrCdHZIcEgRfBmVA4",
        notes=(
            "state dict under key 'visionfm_state_dict'; fundus normalization "
            "mean=(0.42374,0.26095,0.12840) std=(0.29483,0.20167,0.13668)."
        ),
        aliases=("visionfm_fundus_encoder.pth",),
    ),
    "visionfm_oct": Source(
        filename="visionfm_oct_weights.pth",
        what="VisionFM OCT encoder — ViT-B/16, 224px",
        licence="CC BY-NC 4.0 + explicit no-commercial",
        drive_id="1o6E-ine2QLx2pxap-c77u-SU0FjxwypA",
        notes="OCT normalization mean=0.21092 std=0.17599 (replicated over 3 channels).",
    ),
    "hrvrl": Source(
        filename="hrvrl_G_pretrain.pkl",
        what="HRVRL encoder — truncated ConvNeXt-T (features[:6]), 512px, 384-d",
        licence="code MIT; WEIGHTS UNLICENSED (ask the authors)",
        drive_id="1_78kbhkQlnYUvackqnCt0efnFVtXbGOc",
        notes=(
            "RIP-AV generator checkpoint: the classifier encoder is the 'sn_unet.*' "
            "subtree (verified: stem 4x4→96, blocks@96/192/384 = convnext_tiny "
            "features[:6]); ImageNet normalization, square-crop then 512px."
        ),
        aliases=("hrvrl_encoder.pth",),
    ),
    # ------------------------------------------- VisionFM fine-tuned heads (--heads)
    "visionfm_head_idrid": Source(
        filename="visionfm_head_idrid.pth",
        what="VisionFM head — IDRiD 5-class DR grading",
        licence="CC BY-NC 4.0",
        drive_id="1_svIZnnnVJAJSBltutzGA_qE-tWEnLig",
        group="head",
        notes="key 'classifier_state_dict'; input = concat CLS of last 4 blocks (3072-d).",
    ),
    "visionfm_head_messidor2": Source(
        filename="visionfm_head_messidor2.pth",
        what="VisionFM head — Messidor-2 DR grading",
        licence="CC BY-NC 4.0",
        drive_id="1wo7MW5dSLLcbhmOhGvB8J1rZ-uC4f7jY",
        group="head",
    ),
    "visionfm_head_aptos2019": Source(
        filename="visionfm_head_aptos2019.pth",
        what="VisionFM head — APTOS-2019 DR grading",
        licence="CC BY-NC 4.0",
        drive_id="1jRDJyFNaw_NoXZtROU2KTiJI458sk3S8",
        group="head",
    ),
    "visionfm_head_papila": Source(
        filename="visionfm_head_papila.pth",
        what="VisionFM head — PAPILA glaucoma",
        licence="CC BY-NC 4.0",
        drive_id="1eI77YhiWbgnxOR35pmqaGD70rsJawz3d",
        group="head",
    ),
    "visionfm_head_glaucoma_fundus": Source(
        filename="visionfm_head_glaucoma_fundus.pth",
        what="VisionFM head — Glaucoma Fundus",
        licence="CC BY-NC 4.0",
        drive_id="1RYEI2cZF4mnJ9os9KZYi4-jwpgrBy20g",
        group="head",
    ),
    "visionfm_head_jsiec": Source(
        filename="visionfm_head_jsiec.pth",
        what="VisionFM head — JSIEC 39-class multi-disease",
        licence="CC BY-NC 4.0",
        drive_id="1I2Fy7a22BRcBahql6ML3EdCR7bLLeb4u",
        group="head",
    ),
    "visionfm_head_retina": Source(
        filename="visionfm_head_retina.pth",
        what="VisionFM head — Retina 4-class",
        licence="CC BY-NC 4.0",
        drive_id="1oSwjhD6hwASGPNam_x7X0Wx2V9nahw6U",
        group="head",
    ),
    "visionfm_head_octid": Source(
        filename="visionfm_head_octid.pth",
        what="VisionFM head — OCTID (OCT 5-class)",
        licence="CC BY-NC 4.0",
        drive_id="16SZjt_DBWemDgJid_9uTCSUIYhYGHZI8",
        group="head",
    ),
}

CHECKSUM_FILE = "checksums.sha256"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_http(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "basira-weights/1.0"})
    with urllib.request.urlopen(request) as response, tmp.open("wb") as out:
        shutil.copyfileobj(response, out, length=1 << 20)
    tmp.rename(dest)


def download_drive(drive_id: str, dest: Path) -> None:
    """Google Drive needs gdown to clear the confirmation interstitial."""
    gdown = shutil.which("gdown")
    if gdown is None:
        raise RuntimeError(
            "gdown is required for Google-Drive-hosted weights: pip install gdown"
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([gdown, drive_id, "-O", str(dest)], check=True)


def fetch(key: str, weights_dir: Path, *, do_download: bool) -> bool:
    source = SOURCES[key]
    dest = weights_dir / source.filename

    print(f"\n[{key}] {source.what}")
    print(f"  licence: {source.licence}")

    if not dest.exists():
        # Accept a file the older naming convention put in place.
        for alias in source.aliases:
            legacy = weights_dir / alias
            if legacy.exists():
                print(f"  found under legacy name {alias} — using it")
                dest = legacy
                break

    if dest.exists():
        size_mb = dest.stat().st_size / 1e6
        actual = sha256_of(dest)
        print(f"  present: {dest.name} ({size_mb:.1f} MB, sha256 {actual[:16]}…)")
        if source.sha256 and actual != source.sha256:
            print("  WARNING: sha256 mismatch — delete and re-download.")
            return False
        if source.notes:
            print(f"  note: {source.notes}")
        return True

    if not do_download:
        where = source.url or f"google-drive:{source.drive_id}"
        print(f"  MISSING — run with --all (or `{key}`) to fetch from {where}")
        print("  (until then this council member is served by the deterministic mock)")
        return False

    print(f"  downloading → {dest}")
    try:
        if source.url:
            download_http(source.url, dest)
        elif source.drive_id:
            download_drive(source.drive_id, dest)
        else:
            print("  no source URL recorded")
            return False
    except Exception as exc:  # noqa: BLE001 — report and continue with other targets
        print(f"  FAILED: {type(exc).__name__}: {exc}")
        return False

    print(f"  done ({dest.stat().st_size / 1e6:.1f} MB, sha256 {sha256_of(dest)[:16]}…)")
    return True


def write_checksums(weights_dir: Path) -> None:
    lines = [
        f"{sha256_of(path)}  {path.name}"
        for key in SOURCES
        if (path := weights_dir / SOURCES[key].filename).exists()
    ]
    if not lines:
        return
    (weights_dir / CHECKSUM_FILE).write_text("\n".join(lines) + "\n")
    print(f"\nwrote {weights_dir / CHECKSUM_FILE} ({len(lines)} files)")
    print(f"verify later with: cd {weights_dir} && sha256sum -c {CHECKSUM_FILE}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").strip().split("\n")[0],
        epilog="Licences are non-commercial: development use only. See docs/RESEARCH.md.",
    )
    parser.add_argument(
        "targets",
        nargs="*",
        choices=[*SOURCES, []],
        help="specific artifacts to fetch (default: report status of encoders)",
    )
    parser.add_argument("--all", action="store_true", help="download every encoder")
    parser.add_argument(
        "--heads",
        action="store_true",
        help="include VisionFM's published fine-tuned heads",
    )
    parser.add_argument(
        "--weights-dir",
        type=Path,
        default=get_settings().weights_dir,
        help="destination directory (default: WEIGHTS_DIR, i.e. ml/weights)",
    )
    args = parser.parse_args()

    if args.targets:
        keys = args.targets
    else:
        keys = [k for k, s in SOURCES.items() if s.group == "encoder" or args.heads]

    do_download = bool(args.all or args.targets or args.heads)
    args.weights_dir.mkdir(parents=True, exist_ok=True)

    results = {key: fetch(key, args.weights_dir, do_download=do_download) for key in keys}
    write_checksums(args.weights_dir)

    have = sum(results.values())
    print(f"\n{have}/{len(results)} artifacts present in {args.weights_dir}")
    if have:
        print(
            "REMINDER: non-commercial / unlicensed weights — development and research "
            "only until written permission exists (docs/licensing/)."
        )
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
