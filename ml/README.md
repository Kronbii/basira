# Basira ML — the council inference service

FastAPI service (`:8001`) that turns a retinal image into a diagnosis proposal:

```
image ─► quality gate ─► [ retfound_green | visionfm | hrvrl ] ─► consensus ─► verdict
                              each: encoder ─► head ─► probabilities + heatmap
```

Contract: `docs/ARCHITECTURE.md` (authoritative). Model facts and licences:
`docs/RESEARCH.md`. Measured performance: `docs/VALIDATION.md`.

## Two virtualenvs, on purpose

| venv | Contains | Used for |
|---|---|---|
| `.venv` | `requirements.txt` — **no torch** | the service in stub mode, and the test suite |
| `.venv-models` | `+ requirements-models.txt` (torch, torchvision, timm) | real models, training, eval |

The split is a feature, not clutter: the stub-mode suite passing with **no torch installed**
is what proves the lightweight deployment path still works. Never add torch to `.venv`.

```bash
python3 -m venv .venv        && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest                       # 88 tests, no torch, no weights
.venv/bin/python -m uvicorn service.main:app --port 8001    # stub mode

# real models (see requirements-models.txt for the exact recreate steps)
.venv-models/bin/python -m uvicorn service.main:app --port 8001
```

## Real vs stub — the rule that matters

A council member serves **real** predictions only when its encoder *and* a trained head
load. Otherwise the deterministic mock takes its seat. This is all-or-nothing by design
(`adapters/torch_backbone.py::load()`): an encoder without a head can produce embeddings but
**must never produce a diagnosis**. The API is honest about which is which:

- `stub: true` on a result → simulated output (the UI shows a demo banner).
- `/v1/models` → `loaded`, `stub`, `encoder_only`, `head_id` per member.

The mock is deterministic (seeded from the image bytes), so demos are reproducible and the
council still shows realistic agreement/dissent behaviour.

## Scripts

| Script | What it does | venv |
|---|---|---|
| `scripts/verify_weights.py` | **Run this first.** Per member: encoder loads? key match? embedding shape, latency, head present? | models |
| `scripts/download_weights.py` | Fetch encoders + VisionFM's published heads (prints licence warnings) | either |
| `scripts/download_datasets.py` | Fetch + organize labeled fundus data into canonical label folders | `.venv` |
| `scripts/finetune.py` | Train a head (frozen-encoder linear probe) using the *serving* preprocessing | models |
| `scripts/eval.py` | Per-member + council metrics, and whether agreement predicts correctness | models |
| `scripts/calibrate_quality.py` | Re-derive the blur threshold from real images (per camera) | models |

Typical path from nothing to a real council:

```bash
.venv-models/bin/python scripts/download_weights.py --all
.venv/bin/python        scripts/download_datasets.py --dataset ddr idrid rfmid
.venv-models/bin/python scripts/finetune.py --model retfound_green
.venv-models/bin/python scripts/finetune.py --model visionfm
.venv-models/bin/python scripts/finetune.py --model hrvrl
.venv-models/bin/python scripts/verify_weights.py     # expect 3/3 REAL
.venv-models/bin/python scripts/eval.py --json /tmp/eval.json
```

## Adding or swapping a council member

The council is config-driven, which is deliberate — the current encoders are non-commercially
licensed, so being able to swap them out is a business requirement, not a nicety.

1. Add an entry to `service/registry.yaml` (arch, input size, normalization, embedding dim,
   feature mode, encoder/head filenames, label map, temperature). **Verify every architectural
   field against the actual checkpoint tensors** — not against a README. A silently partial
   `load_state_dict` produces confident nonsense; `verify_weights.py` prints the key counts.
2. Add an adapter subclass in `service/adapters/` implementing `_build_encoder` and `_embed`
   (and a `_feature_map` if it is a convnet, so CAM saliency works).
3. Register it in `REAL_ADAPTER_CLASSES`, train a head, re-run `verify_weights.py`.

## Layout

```
service/
  main.py                FastAPI: /health, /v1/models, /v1/analyze
  registry.py|.yaml      council roster + per-model specs (verified against checkpoints)
  labels.py              canonical label space, referable set, urgency mapping
  adapters/              base, mock (deterministic), torch_backbone, per-model adapters
  preprocessing/         quality gate (calibrated), fundus framing
  consensus/council.py   voting, agreement score, urgency, recommendation
  explain/               attention rollout (ViT), CAM (convnet), heatmap rendering
weights/                 checkpoints — gitignored, NON-COMMERCIAL (see WEIGHTS_NOTICE.md)
tests/                   88 tests, all torch-free
```
