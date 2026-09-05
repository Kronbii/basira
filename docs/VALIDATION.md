# Basira — Model Validation Record

> **Status: DEVELOPMENT. Not clinically validated. Not a medical device.**
> Everything here is retrospective benchmarking on public datasets, produced to guide
> engineering — not evidence of clinical performance, and not usable in marketing.
> The study that would support clinical claims is specified in §6 and has not been run.

Last updated: 2026-09-05 (session 2).

---

## 1. What is actually running

Three ophthalmology foundation models act as a council. Each is an **encoder** that turns a
retinal image into an embedding; a **head** turns that embedding into a diagnosis. Encoders
are pretrained by their original authors; heads are trained by us (§3).

A council member serves real predictions only when its encoder **and** a trained head load.
Otherwise the deterministic mock takes its seat and the API reports `stub: true` /
`encoder_only: true`. **An untrained head never produces a diagnosis** — this is enforced in
`ml/service/adapters/torch_backbone.py::load()` (all-or-nothing) and covered by tests.

### Encoder integration (verified against the real checkpoints)

| Member | Architecture | Input | Embedding | Key match | CPU latency¹ |
|---|---|---|---|---|---|
| `retfound_green` — "Dr. R. Green" | ViT-S/14 + 4 reg tokens (DINOv2 lineage) | 392 px, norm 0.5/0.5 | 384-d | **175/175, 0 missing** | 176 ms |
| `visionfm` — "Dr. V. Fam" | ViT-B/16 (iBOT lineage) | 224 px, fundus-specific norm | 3072-d (CLS×4) | **150/150, 0 missing** | 102 ms |
| `hrvrl` — "Dr. H. Vessel" | ConvNeXt-T truncated at `features[:6]` | 512 px, ImageNet norm | 384-d | **147/147, 0 missing** | — |

¹ Bare encoder forward pass. End-to-end service latency is 700–900 ms/model because the
serving path also computes explainability heatmaps. The whole council still runs in ~2 s per
eye on a plain CPU with **no GPU** — which is what makes an on-prem clinic box viable in
Lebanon (docs/RESEARCH.md §4).

**Provenance note:** the VisionFM encoder in use was extracted from the authors' published
PAPILA fine-tune (`visionfm_head_papila.pth` → `visionfm_state_dict`), because the standalone
encoder download kept failing on Google Drive rate limits. It has therefore drifted from the
released pretrained encoder toward glaucoma. Re-download the clean encoder before any result
is treated as a VisionFM benchmark.

### ⚠️ Licence status (blocks commercial use, not development)

RETFound-Green is non-commercial (CNCRL), VisionFM is CC BY-NC 4.0 with an explicit
no-commercial clause, HRVRL's weights carry no licence at all. Heads trained on these
encoders inherit the restriction. See docs/RESEARCH.md §1 and docs/licensing/.

---

## 2. Data

Only datasets whose licences permit commercial use are used for training
(docs/RESEARCH.md §3, docs/DATASETS.md):

| Dataset | Task | Licence | Role |
|---|---|---|---|
| DDR | DR grading, ICDR 0–4 (+ungradable) | MIT / CC BY 4.0 | training bulk |
| IDRiD | DR grading, ICDR 0–4 | CC BY 4.0 | training + held-out |
| RFMiD | 45-label multi-disease | CC BY 4.0 | non-DR classes |
| PAPILA | glaucoma | CC BY 4.0 | glaucoma signal |

Deliberately **excluded** from anything shipped: EyePACS-Kaggle, APTOS-2019, Messidor-2,
AIROGS, ODIR-5K, REFUGE, ADAM, OCTID, Duke — all non-commercial or unclear.
Splits are deterministic (seed 1337), grouped per patient where an identifier exists.

---

## 3. Method

Frozen-encoder **linear probing**: encoders are not fine-tuned (CPU-only hardware, and
linear probing is the protocol RETFound-Green's own paper validates). Training extracts
embeddings once, caches them, then fits a single `nn.Linear` with class-weighted
cross-entropy, label smoothing 0.05, AdamW + cosine schedule, early stopping on balanced
validation accuracy. Feature standardization is folded into the saved weights so the serving
adapter still loads a plain linear layer.

Training reuses the **serving adapter** for encoder construction and preprocessing, so the
pixels a head is trained on are exactly the pixels it sees in production. Reproduce with:

```bash
cd ml
.venv-models/bin/python scripts/finetune.py --model retfound_green
.venv-models/bin/python scripts/eval.py --json /tmp/eval.json
```

---

## 4. Results

### 4.1 RETFound-Green — IDRiD only (413 train / 94 val)

First real head. Small-data baseline, superseded once the full DDR pool finishes downloading.

| Metric | Value |
|---|---|
| Referable DR sensitivity | **0.839** |
| Referable DR specificity | **0.816** |
| 5-class accuracy | 0.575 |
| 5-class balanced accuracy | 0.538 |

Per class (sensitivity / support): normal 0.64/33 · dr_mild 0.60/5 · dr_moderate 0.60/35 ·
dr_severe 0.40/10 · dr_proliferative 0.45/11.

**Read this honestly:** referable-vs-not is usable-ish; exact 5-class grading is weak, driven
by ~400 training images with 5 severe and 11 proliferative examples in validation. The
aspirational bar is IDx-DR's pivotal 87% sensitivity / 90% specificity — not yet met, on a
far easier retrospective setting.

### 4.2 Full-pool retraining — PENDING

Blocked on the DDR download completing (~8.4k images). Update this section with all three
members plus the council comparison.

### 4.3 Council analysis — PENDING

`scripts/eval.py` computes the claim the product is sold on: **does agreement predict
correctness?** It reports accuracy split by verdict (unanimous / majority / split) and mean
agreement when right vs wrong. If accuracy is flat across verdict types, the agreement score
carries no information and the UI must stop implying that it does. With one member trained,
every case is trivially "unanimous" and the number is meaningless — this section is only
valid once ≥2 members have heads.

---

## 5. Quality gate

The gate scores resolution, brightness, contrast, blur and fundus field-of-view; only a total
score below 0.35 makes an image ungradeable (`abstain`).

**Fixed defect (session 2):** the blur threshold (variance of Laplacian ≥ 40 on native pixels)
flagged **91.7% of real clinical fundus images** as blurred, and the metric scaled with image
size, so it meant different things for different cameras. Now measured on a
resolution-normalized copy (short side 512) with a data-calibrated threshold of 4.0:

| Class (n=150 real images + blurred copies) | min | p5 | median |
|---|---|---|---|
| real, sharp | 4.32 | 12.25 | 31.39 |
| mild blur | 1.88 | 2.27 | 4.30 |
| heavy blur | 0.81 | 0.87 | 1.22 |

At 4.0: **0% of real images flagged**, 100% of heavy blur caught. Re-derive per camera with
`ml/scripts/calibrate_quality.py`. Synthetic Gaussian blur approximates defocus only — motion
blur and media opacity still need genuine poor-quality clinic captures to validate.

---

## 6. What would make this clinically credible (not yet done)

1. **Prospective Lebanese pilot** — 2–3 clinics, silent mode ≥3 months, 500–1,000 consecutive
   exams double-graded by local ophthalmologists with adjudication, pre-registered endpoints.
   No public dataset covers Levantine populations or the cameras these clinics actually own.
2. **External validation** on never-trained sets (IDRiD test, DeepDRiD external, RFMiD test),
   with the expected 5–15 point AUROC drop reported, not hidden.
3. **Acceptance gate before any accuracy claim**: referable-DR sensitivity ≥85% at
   specificity ≥80% on *every* external set.
4. **Calibration**: reliability diagrams and ECE per dataset after temperature scaling.
5. **Subgroup robustness**: by camera model, image quality, age and sex where available.
6. **Drift monitoring**: quarterly grade distribution and disagreement-rate tracking;
   re-validation after any model or camera change.

Until then the product is positioned as **decision support with a physician signing every
result** — which is also what keeps it outside Lebanon's (currently absent) SaMD regime and
leaves clinical responsibility where the law already puts it.
