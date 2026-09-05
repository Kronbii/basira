#!/usr/bin/env python3
"""Download and organize labeled fundus datasets for Basira head training.

Produces an imagefolder layout that ``scripts/finetune.py`` can consume, with
one folder per *canonical* Basira label (see ``service/labels.py``)::

    data/datasets/<dataset>/
        train/<canonical_label>/*.jpg
        val/<canonical_label>/*.jpg
        DATASET_LICENSE.txt        # true license of the ORIGINAL dataset
        manifest.json              # provenance + per-label counts + split

``finetune.py`` takes a single imagefolder root, so point it at the ``train``
directory (its own ``--val-split`` then carves a nested val set), or at a
merged root built with ``--merge-into``.

Dependencies: standard library + pillow only (pillow is already in
``requirements.txt``). Nothing here imports torch, so it is safe to run in the
torch-free service venv::

    ml/.venv/bin/python scripts/download_datasets.py --all

Usage::

    python scripts/download_datasets.py --list
    python scripts/download_datasets.py --dataset idrid rfmid
    python scripts/download_datasets.py --all --max-dim 1024
    python scripts/download_datasets.py --all --skip-download   # re-organize only

Everything is resumable: HTTP downloads use Range-based resume, and already
extracted / already organized files are left alone unless ``--force``.

LICENSING — read before shipping anything trained on this data. Each dataset
carries its own license, recorded in ``DATASET_LICENSE.txt`` and in
``docs/DATASETS.md``. Datasets whose ``commercial_ok`` is False are for
internal research/dev only and must never back a shipped model.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator, Sequence

ML_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ML_ROOT.parent
sys.path.insert(0, str(ML_ROOT))

from service.labels import CANONICAL_LABELS  # noqa: E402

DEFAULT_DATA_ROOT = REPO_ROOT / "data" / "datasets"
USER_AGENT = "basira-dataset-fetcher/1.0"
HF = "https://huggingface.co"


# --------------------------------------------------------------------------
# dataset registry
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class DatasetSpec:
    """Everything we need to fetch a dataset and to tell the truth about it."""

    name: str
    modality: str
    task: str
    size: str
    license: str
    commercial_ok: bool
    url: str  # canonical/original home of the dataset
    obtained_via: str  # how THIS script actually gets the bytes
    label_mapping: str  # native -> canonical, in prose
    citation: str
    fetch: Callable[["Context"], None] = field(repr=False, default=None)  # type: ignore[assignment]
    collect: Callable[["Context"], list["Record"]] = field(repr=False, default=None)  # type: ignore[assignment]
    notes: str = ""


@dataclass(frozen=True)
class Record:
    """One image destined for the organized imagefolder tree."""

    source: Path  # file on disk (raw cache) OR a bytes-producing callable
    label: str  # canonical label
    group: str  # split key — patient id when known, else image id
    stem: str  # output filename stem (unique within the dataset)


class Context:
    def __init__(self, spec: DatasetSpec, args: argparse.Namespace) -> None:
        self.spec = spec
        self.args = args
        self.data_root: Path = args.data_root
        self.raw_dir: Path = self.data_root / "_raw" / spec.name
        self.out_dir: Path = self.data_root / spec.name
        self.raw_dir.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------
# http helpers (stdlib only, resumable)
# --------------------------------------------------------------------------


def _open(url: str, offset: int = 0, timeout: int = 120):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if offset:
        req.add_header("Range", f"bytes={offset}-")
    return urllib.request.urlopen(req, timeout=timeout)


def download(url: str, dest: Path, *, expect_size: int | None = None,
             retries: int = 4, quiet: bool = False) -> Path:
    """Download ``url`` to ``dest``, resuming a partial ``.part`` file."""
    if dest.exists() and (expect_size is None or dest.stat().st_size == expect_size):
        return dest
    part = dest.with_suffix(dest.suffix + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, retries + 1):
        offset = part.stat().st_size if part.exists() else 0
        try:
            with _open(url, offset=offset) as resp:
                # A server that ignores Range restarts the body at 0.
                mode = "ab" if offset and resp.status == 206 else "wb"
                if mode == "wb":
                    offset = 0
                total = resp.headers.get("Content-Length")
                total = int(total) + offset if total else None
                with open(part, mode) as fh:
                    done = offset
                    last = 0.0
                    while True:
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        fh.write(chunk)
                        done += len(chunk)
                        if not quiet and total and time.time() - last > 5:
                            last = time.time()
                            pct = 100 * done / total
                            print(f"    {dest.name}: {done/1e6:.0f}/{total/1e6:.0f} MB "
                                  f"({pct:.0f}%)", flush=True)
            part.replace(dest)
            return dest
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, TimeoutError) as exc:
            if attempt == retries:
                raise
            wait = 2 ** attempt
            print(f"    retry {attempt}/{retries} after {exc} (sleep {wait}s)", flush=True)
            time.sleep(wait)
    raise RuntimeError("unreachable")


def download_many(jobs: Iterable[tuple[str, Path, int | None]], *,
                  workers: int, label: str = "") -> list[str]:
    """Download (url, dest, expect_size) triples in parallel. Returns errors."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    jobs = list(jobs)
    if not jobs:
        return []
    errors: list[str] = []
    done = 0
    step = max(1, len(jobs) // 20)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(download, url, dest, expect_size=size, quiet=True): dest
            for url, dest, size in jobs
        }
        for fut in as_completed(futures):
            done += 1
            try:
                fut.result()
            except Exception as exc:
                errors.append(f"{futures[fut].name}: {type(exc).__name__}: {exc}")
            if done % step == 0 or done == len(jobs):
                print(f"    {label}{done}/{len(jobs)}"
                      + (f" ({len(errors)} errors)" if errors else ""), flush=True)
    return errors


def get_json(url: str, retries: int = 4):
    for attempt in range(1, retries + 1):
        try:
            with _open(url, timeout=60) as resp:
                return json.loads(resp.read().decode())
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, TimeoutError):
            if attempt == retries:
                raise
            time.sleep(2 ** attempt)


def hf_tree(repo: str, path: str = "") -> list[dict]:
    """List one directory of a HF dataset repo (non-recursive, paginated)."""
    out: list[dict] = []
    cursor = f"{HF}/api/datasets/{repo}/tree/main/{path}".rstrip("/")
    url = cursor + "?limit=1000"
    while url:
        with _open(url, timeout=60) as resp:
            page = json.loads(resp.read().decode())
            link = resp.headers.get("Link", "")
        out.extend(page)
        url = ""
        if 'rel="next"' in link:
            url = link.split("<", 1)[1].split(">", 1)[0]
    return out


def hf_file(repo: str, path: str) -> str:
    return f"{HF}/datasets/{repo}/resolve/main/{path}"


# --------------------------------------------------------------------------
# DDR — MIT (original). Fetched from a Roboflow re-export mirrored on HF.
# --------------------------------------------------------------------------

DDR_REPO = "ZerXXX/DDR-Dataset"
# DDR grade -> canonical. Grade 5 is DDR's "ungradable" class, which is exactly
# what Basira calls media_opacity.
DDR_CLASS_MAP = {
    "class_0": "normal",
    "class_1": "dr_mild",
    "class_2": "dr_moderate",
    "class_3": "dr_severe",
    "class_4": "dr_proliferative",
    "class_5": "media_opacity",
}


def fetch_ddr(ctx: Context) -> None:
    """Pull every class folder of the HF-mirrored DDR export.

    The upstream Google Drive (nkicsl/DDR-dataset, 10-part zip) is permanently
    rate-limited ("Too many users have viewed or downloaded this file
    recently") so this mirror is the only credential-free route we found.
    """
    jobs: list[tuple[str, Path, int | None]] = []
    for split in ("train", "valid", "test"):
        for cls in DDR_CLASS_MAP:
            rel = f"DDR-1/{split}/{cls}"
            local = ctx.raw_dir / rel
            try:
                entries = hf_tree(DDR_REPO, rel)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    continue
                raise
            files = [e for e in entries if e["type"] == "file"]
            print(f"  {rel}: {len(files)} images", flush=True)
            local.mkdir(parents=True, exist_ok=True)
            for entry in files:
                name = entry["path"].rsplit("/", 1)[-1]
                dest = local / name
                if dest.exists() and not ctx.args.force:
                    continue
                jobs.append((hf_file(DDR_REPO, entry["path"]), dest, entry.get("size")))
    print(f"  {len(jobs)} files to fetch", flush=True)
    errors = download_many(jobs, workers=ctx.args.workers)
    if errors:
        print(f"  WARNING {len(errors)} download errors, e.g. {errors[:3]}")


def collect_ddr(ctx: Context) -> list[Record]:
    records: list[Record] = []
    for split_dir in sorted((ctx.raw_dir / "DDR-1").glob("*")):
        if not split_dir.is_dir():
            continue
        for cls, label in DDR_CLASS_MAP.items():
            for img in sorted((split_dir / cls).glob("*.jpg")):
                # Roboflow appends ".rf.<hash>" — strip it to recover the
                # original DDR id "<camera>-<patient>-<eye>" so the split can
                # be grouped per patient.
                stem = img.stem.split("_jpg.rf.")[0]
                parts = stem.split("-")
                group = "-".join(parts[:2]) if len(parts) >= 2 else stem
                records.append(Record(img, label, group, stem))
    return records


# --------------------------------------------------------------------------
# IDRiD — CC BY 4.0. HF mirror ships the disease-grading subset as parquet.
# --------------------------------------------------------------------------

IDRID_REPO = "amin-nejad/idrid-disease-grading"
IDRID_CLASS_MAP = {
    "a_noDR": "normal",
    "b_mildDR": "dr_mild",
    "c_moderateDR": "dr_moderate",
    "d_severeDR": "dr_severe",
    "e_proDR": "dr_proliferative",
}
IDRID_LABEL_ORDER = list(IDRID_CLASS_MAP.values())  # class_label index -> canonical


def fetch_idrid(ctx: Context) -> None:
    for entry in hf_tree(IDRID_REPO, "data"):
        if entry["type"] != "file" or not entry["path"].endswith(".parquet"):
            continue
        name = entry["path"].rsplit("/", 1)[-1]
        print(f"  {name}", flush=True)
        download(hf_file(IDRID_REPO, entry["path"]), ctx.raw_dir / name,
                 expect_size=entry.get("size"))
    for extra in ("LICENSE.txt", "README.md"):
        try:
            download(hf_file(IDRID_REPO, extra), ctx.raw_dir / extra, quiet=True)
        except urllib.error.HTTPError:
            pass


def collect_idrid(ctx: Context) -> list[Record]:
    """Explode the parquet shards into raw image files, then index them."""
    staged = ctx.raw_dir / "images"
    shards = sorted(ctx.raw_dir.glob("*.parquet"))
    if not shards:
        return []
    if not staged.exists() or ctx.args.force:
        staged.mkdir(parents=True, exist_ok=True)
        for shard in shards:
            split = "test" if "test" in shard.name else "train"
            for i, (blob, label_idx) in enumerate(_read_parquet_image_label(shard)):
                label = IDRID_LABEL_ORDER[label_idx]
                out = staged / f"{split}_{i:04d}__{label}.png"
                out.write_bytes(blob)
    records = []
    for img in sorted(staged.glob("*.png")):
        label = img.stem.split("__")[-1]
        records.append(Record(img, label, img.stem, img.stem))
    return records


def _read_parquet_image_label(path: Path) -> Iterator[tuple[bytes, int]]:
    """Minimal parquet reader for the (image struct, int label) schema.

    HF image parquet stores ``{bytes, path}`` structs. Rather than depend on
    pyarrow we let pyarrow do it when present and otherwise fall back to a
    byte-scan for embedded PNG/JPEG blobs paired with the label column.
    """
    try:
        import pyarrow.parquet as pq  # type: ignore
    except ImportError:
        yield from _scan_parquet_images(path)
        return
    table = pq.read_table(path)
    images = table.column("image").to_pylist()
    labels = table.column("label").to_pylist()
    for img, label in zip(images, labels):
        blob = img["bytes"] if isinstance(img, dict) else img
        if blob:
            yield blob, int(label)


def _scan_parquet_images(path: Path) -> Iterator[tuple[bytes, int]]:
    raise RuntimeError(
        f"reading {path.name} needs pyarrow. Install it into the models venv:\n"
        "  ml/.venv-models/bin/pip install pyarrow\n"
        "then re-run with --skip-download."
    )


# --------------------------------------------------------------------------
# RFMiD — CC BY 4.0. 45 multi-labels; we take only the ones DDR/IDRiD lack.
# --------------------------------------------------------------------------

RFMID_REPO = "ctmedtech/RFMID"
RFMID_SPLITS = {
    "train": ("Training_Set/Training_Set/RFMiD_Training_Labels.csv",
              "Training_Set/Training_Set/Training"),
    "val": ("Evaluation_Set/Evaluation_Set/RFMiD_Validation_Labels.csv",
            "Evaluation_Set/Evaluation_Set/Validation"),
    "test": ("Test_Set/Test_Set/RFMiD_Testing_Labels.csv",
             "Test_Set/Test_Set/Test"),
}
# Only these three RFMiD columns map cleanly onto Basira's non-DR labels.
RFMID_COLUMN_MAP = {"ARMD": "amd", "ODC": "glaucoma_suspect", "MH": "media_opacity"}


def _rfmid_label(row: dict[str, str]) -> str | None:
    """Reduce RFMiD's 45 multi-labels to ONE canonical label, or skip.

    Rules (deliberately conservative — ambiguous rows are dropped, not guessed):
      * ``DR==1`` is skipped entirely: RFMiD gives no ICDR grade, so keeping it
        would inject ungraded DR that conflicts with DDR/IDRiD's graded DR.
      * exactly one of {ARMD, ODC, MH} positive -> that canonical label.
      * ``Disease_Risk==0`` (no finding at all) -> normal.
      * anything else (multi-finding, or a finding outside our label space)
        -> dropped.
    """
    if row.get("DR") == "1":
        return None
    positive = [c for c in RFMID_COLUMN_MAP if row.get(c) == "1"]
    if len(positive) == 1:
        return RFMID_COLUMN_MAP[positive[0]]
    if not positive and row.get("Disease_Risk") == "0":
        return "normal"
    return None


def _rfmid_plan(ctx: Context) -> list[tuple[str, str, str, str]]:
    """-> [(split, image_id, canonical_label, remote_png_path)] for wanted images."""
    plan: list[tuple[str, str, str, str]] = []
    normals = 0
    cap = ctx.args.rfmid_normal_cap
    for split, (csv_path, img_dir) in RFMID_SPLITS.items():
        local_csv = ctx.raw_dir / f"labels_{split}.csv"
        download(hf_file(RFMID_REPO, csv_path), local_csv, quiet=True)
        with open(local_csv, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                label = _rfmid_label(row)
                if label is None:
                    continue
                if label == "normal":
                    if normals >= cap:
                        continue
                    normals += 1
                image_id = row["ID"]
                plan.append((split, image_id, label, f"{img_dir}/{image_id}.png"))
    return plan


def fetch_rfmid(ctx: Context) -> None:
    """Selectively download only the images we can label.

    RFMiD is 3,200 full-resolution PNGs (~1.6 MB each, ~5 GB). We only need
    the ~840 rows that map to amd / glaucoma_suspect / media_opacity plus a
    capped handful of normals, so we fetch per-file instead of cloning.
    """
    plan = _rfmid_plan(ctx)
    print(f"  {len(plan)} images selected of 3200 "
          f"(skipping ungraded-DR and multi-finding rows)", flush=True)
    jobs = []
    for split, image_id, label, remote in plan:
        dest = ctx.raw_dir / "images" / split / f"{image_id}__{label}.png"
        if dest.exists() and not ctx.args.force:
            continue
        jobs.append((hf_file(RFMID_REPO, remote), dest, None))
    errors = download_many(jobs, workers=ctx.args.workers)
    if errors:
        print(f"  WARNING {len(errors)} download errors, e.g. {errors[:3]}")


def collect_rfmid(ctx: Context) -> list[Record]:
    records = []
    for img in sorted((ctx.raw_dir / "images").rglob("*.png")):
        image_id, label = img.stem.split("__")
        split = img.parent.name
        stem = f"{split}_{image_id}"
        records.append(Record(img, label, stem, stem))
    return records


# --------------------------------------------------------------------------
# PAPILA — glaucoma. figshare, direct download, no credentials.
# --------------------------------------------------------------------------

PAPILA_ARTICLE = "14798004"
# PAPILA diagnosis codes. Basira has no "confirmed glaucoma" label, so both
# glaucoma and suspect collapse into glaucoma_suspect.
PAPILA_DIAGNOSIS_MAP = {0: "normal", 1: "glaucoma_suspect", 2: "glaucoma_suspect"}


def fetch_papila(ctx: Context) -> None:
    meta = get_json(f"https://api.figshare.com/v2/articles/{PAPILA_ARTICLE}")
    license_name = (meta.get("license") or {}).get("name", "?")
    (ctx.raw_dir / "figshare_license.txt").write_text(
        f"figshare record {PAPILA_ARTICLE} license field: {license_name}\n"
        f"{(meta.get('license') or {}).get('url','')}\n"
    )
    for f in meta.get("files", []):
        if not f["name"].lower().endswith(".zip"):
            continue
        print(f"  {f['name']} ({f['size']/1e6:.0f} MB)", flush=True)
        zpath = ctx.raw_dir / f["name"]
        download(f["download_url"], zpath, expect_size=f["size"])
        marker = ctx.raw_dir / ".extracted"
        if not marker.exists() or ctx.args.force:
            print("  extracting...", flush=True)
            with zipfile.ZipFile(zpath) as zf:
                zf.extractall(ctx.raw_dir / "extracted")
            marker.touch()


def collect_papila(ctx: Context) -> list[Record]:
    root = ctx.raw_dir / "extracted"
    if not root.exists():
        return []
    images = {p.stem: p for ext in ("*.jpg", "*.jpeg", "*.png")
              for p in root.rglob(ext)
              if "FundusImages" in str(p) or "Fundus" in p.parent.name}
    if not images:
        images = {p.stem: p for p in root.rglob("*.jpg")}
    diagnosis = _papila_diagnoses(root)
    records = []
    for stem, path in sorted(images.items()):
        # RET###OS / RET###OD  -> patient RET###, eye OS/OD
        key = stem.upper()
        if key not in diagnosis:
            continue
        label = PAPILA_DIAGNOSIS_MAP.get(diagnosis[key])
        if label is None:
            continue
        group = key[:-2] if key[-2:] in ("OS", "OD") else key
        records.append(Record(path, label, group, stem))
    return records


def _papila_diagnoses(root: Path) -> dict[str, int]:
    """Read PAPILA's per-eye clinical spreadsheets -> {RET###OS: diagnosis}."""
    out: dict[str, int] = {}
    for xlsx in root.rglob("*.xlsx"):
        eye = "OD" if "_od" in xlsx.name.lower() else ("OS" if "_os" in xlsx.name.lower() else None)
        if eye is None:
            continue
        for row in _read_xlsx_rows(xlsx):
            if not row or not isinstance(row[0], str):
                continue
            ident = row[0].strip().upper()
            if not ident.startswith("RET"):
                continue
            # 'Diagnosis' is the first integer-valued column after the id.
            for cell in row[1:]:
                try:
                    val = int(float(cell))
                except (TypeError, ValueError):
                    continue
                if val in PAPILA_DIAGNOSIS_MAP:
                    out[f"{ident}{eye}"] = val
                break
    return out


def _read_xlsx_rows(path: Path) -> Iterator[list]:
    """Read an .xlsx with the stdlib (xlsx = zip of XML). Values only."""
    import re
    import xml.etree.ElementTree as ET

    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            tree = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in tree.findall(f"{ns}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
        sheets = [n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml", n)]
        for sheet in sorted(sheets):
            tree = ET.fromstring(zf.read(sheet))
            for row in tree.iter(f"{ns}row"):
                values = []
                for cell in row.findall(f"{ns}c"):
                    v = cell.find(f"{ns}v")
                    text = v.text if v is not None else None
                    if cell.get("t") == "s" and text is not None:
                        text = shared[int(text)]
                    values.append(text)
                yield values


# --------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------

DATASETS: dict[str, DatasetSpec] = {
    "ddr": DatasetSpec(
        name="ddr",
        modality="Color fundus",
        task="DR grading, ICDR 0-4 + grade 5 = ungradable",
        size="13,573 images (of 13,673 original)",
        license="MIT (original nkicsl/DDR-dataset LICENSE); the HF/Roboflow "
                "re-export additionally states CC BY 4.0",
        commercial_ok=True,
        url="https://github.com/nkicsl/DDR-dataset",
        obtained_via=f"HF dataset {DDR_REPO} (Roboflow re-export, per-file HTTP). "
                     "Upstream Google Drive is permanently quota-blocked.",
        label_mapping="class_0..class_4 -> normal/dr_mild/dr_moderate/dr_severe/"
                      "dr_proliferative; class_5 (ungradable) -> media_opacity",
        citation="Li et al., 'Diagnostic assessment of deep learning algorithms "
                 "for diabetic retinopathy screening', Information Sciences 2019.",
        fetch=fetch_ddr,
        collect=collect_ddr,
        notes="Images were resized to 640x640 with ASPECT RATIO STRETCHED by the "
              "Roboflow export. Fine for training linear heads, but re-fetch from "
              "the original source if you need undistorted geometry.",
    ),
    "idrid": DatasetSpec(
        name="idrid",
        modality="Color fundus",
        task="DR grading, ICDR 0-4 (disease-grading subset)",
        size="516 images (413 train / 103 test upstream)",
        license="CC BY 4.0",
        commercial_ok=True,
        url="https://ieee-dataport.org/open-access/indian-diabetic-retinopathy-image-dataset-idrid",
        obtained_via=f"HF dataset {IDRID_REPO} (parquet mirror; IEEE DataPort "
                     "itself needs an account)",
        label_mapping="a_noDR/b_mildDR/c_moderateDR/d_severeDR/e_proDR -> "
                      "normal/dr_mild/dr_moderate/dr_severe/dr_proliferative",
        citation="Porwal et al., 'IDRiD: Diabetic Retinopathy - Segmentation and "
                 "Grading Challenge', Medical Image Analysis 2020.",
        fetch=fetch_idrid,
        collect=collect_idrid,
        notes="Cleanest DR-graded set we have; full original resolution. Small, so "
              "best used as a held-out sanity check rather than the training bulk.",
    ),
    "rfmid": DatasetSpec(
        name="rfmid",
        modality="Color fundus",
        task="Multi-label, 45 conditions + disease-risk flag",
        size="3,200 images upstream; ~840 selectively downloaded here",
        license="CC BY 4.0",
        commercial_ok=True,
        url="https://ieee-dataport.org/open-access/retinal-fundus-multi-disease-image-dataset-rfmid",
        obtained_via=f"HF dataset {RFMID_REPO} (raw PNGs + label CSVs, per-file "
                     "HTTP so we fetch only the rows we can label)",
        label_mapping="ARMD -> amd; ODC (optic disc cupping) -> glaucoma_suspect; "
                      "MH (media haze) -> media_opacity; Disease_Risk==0 -> normal. "
                      "Rows with DR==1 or >1 of the above are DROPPED.",
        citation="Pachade et al., 'RFMiD: Retinal Fundus Multi-Disease Image "
                 "Dataset', Data 2021.",
        fetch=fetch_rfmid,
        collect=collect_rfmid,
        notes="Our only source for amd. ODC is an anatomical glaucoma proxy, NOT a "
              "clinical glaucoma diagnosis — treat glaucoma_suspect from RFMiD as "
              "weakly labeled.",
    ),
    "papila": DatasetSpec(
        name="papila",
        modality="Color fundus (+ disc/cup masks, clinical data)",
        task="Glaucoma / suspect / healthy",
        size="488 images, 244 patients",
        license="figshare record states GPL 3.0+; the Scientific Data paper "
                "describes CC BY 4.0. Both permit commercial use — but confirm "
                "with the authors before shipping.",
        commercial_ok=True,
        url="https://doi.org/10.6084/m9.figshare.14798004",
        obtained_via="figshare API -> direct PAPILA.zip download (no credentials)",
        label_mapping="diagnosis 0 -> normal; 1 (glaucoma) and 2 (suspect) -> "
                      "glaucoma_suspect (Basira has no confirmed-glaucoma label)",
        citation="Kovalyk et al., 'PAPILA: Dataset with fundus images and clinical "
                 "data of both eyes of the same patient', Scientific Data 2022.",
        fetch=fetch_papila,
        collect=collect_papila,
        notes="Split is grouped per PATIENT (both eyes of a patient stay on the "
              "same side) because PAPILA images both eyes of everyone.",
    ),
}


# --------------------------------------------------------------------------
# organizing: deterministic split + image normalization
# --------------------------------------------------------------------------


def assign_split(group: str, seed: int, val_frac: float) -> str:
    """Stable per-group split. Same (group, seed) always lands the same side."""
    digest = hashlib.sha256(f"{seed}:{group}".encode()).digest()
    bucket = int.from_bytes(digest[:8], "big") / float(1 << 64)
    return "val" if bucket < val_frac else "train"


def write_image(src: Path, dest: Path, max_dim: int) -> tuple[int, int]:
    """Convert to RGB JPEG, downscaling the long edge to ``max_dim``."""
    from PIL import Image

    with Image.open(src) as im:
        im.load()
        if im.mode != "RGB":
            im = im.convert("RGB")
        w, h = im.size
        if max_dim and max(w, h) > max_dim:
            scale = max_dim / max(w, h)
            im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))),
                           Image.LANCZOS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=92, optimize=True)
        return im.size


def organize(spec: DatasetSpec, ctx: Context) -> dict:
    records = spec.collect(ctx)
    if not records:
        raise RuntimeError(f"{spec.name}: no labeled records found in {ctx.raw_dir}")
    bad_labels = {r.label for r in records} - set(CANONICAL_LABELS)
    if bad_labels:
        raise RuntimeError(f"{spec.name}: non-canonical labels {sorted(bad_labels)}")

    cap = ctx.args.max_per_label
    counts: dict[str, dict[str, int]] = {}
    per_label_seen: dict[str, int] = {}
    failures: list[str] = []
    written = 0

    for rec in sorted(records, key=lambda r: (r.label, r.stem)):
        if cap and per_label_seen.get(rec.label, 0) >= cap:
            continue
        split = assign_split(rec.group, ctx.args.seed, ctx.args.val_frac)
        dest = ctx.out_dir / split / rec.label / f"{rec.stem}.jpg"
        if dest.exists() and not ctx.args.force:
            per_label_seen[rec.label] = per_label_seen.get(rec.label, 0) + 1
            counts.setdefault(rec.label, {}).setdefault(split, 0)
            counts[rec.label][split] += 1
            continue
        try:
            write_image(rec.source, dest, ctx.args.max_dim)
        except Exception as exc:  # unreadable/truncated source image
            failures.append(f"{rec.source.name}: {exc}")
            continue
        per_label_seen[rec.label] = per_label_seen.get(rec.label, 0) + 1
        counts.setdefault(rec.label, {}).setdefault(split, 0)
        counts[rec.label][split] += 1
        written += 1

    if failures:
        print(f"  WARNING {len(failures)} images failed to open, e.g. {failures[:3]}")

    (ctx.out_dir / "DATASET_LICENSE.txt").write_text(
        f"""{spec.name.upper()} — license of the ORIGINAL dataset
{'=' * 60}

License:        {spec.license}
Commercial OK:  {'YES' if spec.commercial_ok else 'NO — INTERNAL RESEARCH/DEV ONLY'}
Original home:  {spec.url}
Obtained via:   {spec.obtained_via}

Cite: {spec.citation}

A mirror does NOT change the license of the original dataset. Attribution is
required for every CC BY / MIT dataset here; keep this file alongside the
images and reproduce the citation in any publication or model card.

Notes: {spec.notes}
"""
    )

    manifest = {
        "dataset": spec.name,
        "modality": spec.modality,
        "task": spec.task,
        "upstream_size": spec.size,
        "license": spec.license,
        "commercial_ok": spec.commercial_ok,
        "url": spec.url,
        "obtained_via": spec.obtained_via,
        "label_mapping": spec.label_mapping,
        "citation": spec.citation,
        "notes": spec.notes,
        "split": {"val_frac": ctx.args.val_frac, "seed": ctx.args.seed,
                  "grouping": "per-group hash (patient id where available)"},
        "max_dim": ctx.args.max_dim,
        "images_written_this_run": written,
        "open_failures": failures,
        "counts": {lab: dict(sorted(v.items())) for lab, v in sorted(counts.items())},
        "total": sum(sum(v.values()) for v in counts.values()),
    }
    (ctx.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def merge_into(data_root: Path, target: Path, names: Sequence[str]) -> dict:
    """Hard-link every organized dataset into one combined imagefolder tree."""
    counts: dict[str, dict[str, int]] = {}
    for name in names:
        src = data_root / name
        for split in ("train", "val"):
            for label_dir in sorted((src / split).glob("*")):
                if not label_dir.is_dir():
                    continue
                for img in label_dir.glob("*.jpg"):
                    dest = target / split / label_dir.name / f"{name}__{img.name}"
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if not dest.exists():
                        try:
                            dest.hardlink_to(img)
                        except OSError:
                            shutil.copy2(img, dest)
                    counts.setdefault(label_dir.name, {}).setdefault(split, 0)
                    counts[label_dir.name][split] += 1
    summary = {
        "merged_from": list(names),
        "counts": {k: dict(sorted(v.items())) for k, v in sorted(counts.items())},
        "total": sum(sum(v.values()) for v in counts.values()),
        "warning": "Mixed licenses. Check each source's DATASET_LICENSE.txt; the "
                   "combined set is only as permissive as its most restrictive part.",
    }
    target.mkdir(parents=True, exist_ok=True)
    (target / "manifest.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


# --------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Download + organize labeled fundus datasets for Basira.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Canonical labels: " + ", ".join(CANONICAL_LABELS),
    )
    p.add_argument("--dataset", nargs="+", choices=sorted(DATASETS),
                   help="datasets to fetch (default: none; use --all)")
    p.add_argument("--all", action="store_true", help="fetch every registered dataset")
    p.add_argument("--list", action="store_true", help="print the registry and exit")
    p.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT,
                   help=f"output root (default {DEFAULT_DATA_ROOT})")
    p.add_argument("--val-frac", type=float, default=0.2, help="val fraction (default 0.2)")
    p.add_argument("--seed", type=int, default=1337, help="split seed (default 1337)")
    p.add_argument("--max-dim", type=int, default=1024,
                   help="downscale long edge to this many px, 0 to keep original "
                        "(default 1024)")
    p.add_argument("--max-per-label", type=int, default=0,
                   help="cap images per canonical label, 0 = no cap")
    p.add_argument("--rfmid-normal-cap", type=int, default=200,
                   help="how many RFMiD normals to keep (DDR already supplies "
                        "thousands; default 200)")
    p.add_argument("--workers", type=int, default=16,
                   help="parallel HTTP downloads for per-file datasets "
                        "(ddr, rfmid); default 16")
    p.add_argument("--skip-download", action="store_true",
                   help="organize from the existing raw cache only")
    p.add_argument("--skip-organize", action="store_true", help="download only")
    p.add_argument("--merge-into", type=Path,
                   help="also hard-link all selected datasets into one imagefolder "
                        "root at this path")
    p.add_argument("--force", action="store_true", help="rewrite existing outputs")
    return p.parse_args(argv)


def print_registry() -> None:
    for spec in DATASETS.values():
        flag = "commercial OK" if spec.commercial_ok else "NON-COMMERCIAL"
        print(f"\n{spec.name}  [{flag}]")
        print(f"  modality : {spec.modality}")
        print(f"  task     : {spec.task}")
        print(f"  size     : {spec.size}")
        print(f"  license  : {spec.license}")
        print(f"  url      : {spec.url}")
        print(f"  via      : {spec.obtained_via}")
        print(f"  mapping  : {spec.label_mapping}")
        if spec.notes:
            print(f"  notes    : {spec.notes}")


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.list:
        print_registry()
        return 0
    names = sorted(DATASETS) if args.all else (args.dataset or [])
    if not names:
        print("nothing to do: pass --dataset <name> ... or --all (or --list)")
        return 1

    args.data_root.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict] = {}
    failed: dict[str, str] = {}

    for name in names:
        spec = DATASETS[name]
        ctx = Context(spec, args)
        print(f"\n=== {name} ===", flush=True)
        try:
            if not args.skip_download:
                spec.fetch(ctx)
            if not args.skip_organize:
                manifest = organize(spec, ctx)
                results[name] = manifest
                print(f"  organized {manifest['total']} images -> {ctx.out_dir}")
                for lab, per in manifest["counts"].items():
                    print(f"    {lab:20s} {per}")
        except Exception as exc:
            failed[name] = f"{type(exc).__name__}: {exc}"
            print(f"  FAILED: {failed[name]}", flush=True)

    if args.merge_into and results:
        print(f"\n=== merging into {args.merge_into} ===")
        summary = merge_into(args.data_root, args.merge_into, list(results))
        print(f"  {summary['total']} images")
        for lab, per in summary["counts"].items():
            print(f"    {lab:20s} {per}")

    summary_path = args.data_root / "DATASETS_SUMMARY.json"
    existing = {}
    if summary_path.exists():
        try:
            existing = json.loads(summary_path.read_text())
        except json.JSONDecodeError:
            existing = {}
    existing.update(results)
    if failed:
        existing["_failed"] = {**existing.get("_failed", {}), **failed}
    summary_path.write_text(json.dumps(existing, indent=2) + "\n")
    print(f"\nsummary -> {summary_path}")
    return 1 if failed and not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
