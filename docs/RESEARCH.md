# Basira — Research Findings (2026-09-04)

Web-verified (LICENSE files, model cards, official texts read directly). Full structured
results with per-claim sources archived in the session workflow output; key sources inline.

---

## 1. The three council models — licensing & integration

### ⚠️ Headline: none of the three is commercially usable as-licensed

| Model | Code license | Weights license | Commercial use | Escape route |
|---|---|---|---|---|
| **RETFound-Green** | Custom "CNCRL" non-commercial | Same (release assets of same repo) | **No** — commercial entities need prior written permission (LICENSE §3) | License invites asking: contact Justin Engelmann (GitHub @justinengelmann, Univ. of Edinburgh / UCL IoO) |
| **VisionFM** | CC BY-NC 4.0 | Same + README: "Commercial use of this model is not allowed" | **No** — NC binds fine-tuned derivatives too | No published route; approach CUHK corresponding authors (Prof. Wu Yuan lab / Beijing Tongren) |
| **HRVRL** | **MIT** ✔ | **No explicit license** (Google Drive, no terms) | **Unclear** — leaning permissive but weights pretrained partly on UK Biobank (terms may constrain) | Written permission: sujz@wmu.edu.cn, qujia@eye.ac.cn |

Original RETFound (Moorfields) is equally closed: CC BY-NC 4.0, gated weights.

**Strategy (adopted in PLAN.md M5):**
1. Email all three groups for commercial licenses (HRVRL most likely to say yes; RETFound-Green's license explicitly names the path).
2. In parallel build at least one **clean council member**: DINOv2 ViT-S/L (Apache 2.0) or a
   self-pretrained encoder — RETFound-Green proved a competitive retinal FM can be pretrained
   on ~75k public images for <$100 of compute. Fine-tune on the commercially safe dataset pool (§3).
3. The adapter architecture keeps Basira model-agnostic — council members are swappable config.
4. Meanwhile, NC-licensed weights may be used **internally for research/benchmarking only**, never shipped to a paying clinic.

### Integration specs (for `ml/service/registry.yaml` and real adapters)

**RETFound-Green** — arXiv:2405.00117, Nat Commun 2025. ViT-Small/14 + 4 reg tokens,
DINOv2-style, ~22M params, **CFP only**.
- Weights: `https://github.com/justinengelmann/RETFound_Green/releases/download/v0.1/retfoundgreen_statedict.pth` (87 MB, open download; ONNX beta exists). No official fine-tuned heads — train our own.
- Load: `timm.create_model('vit_small_patch14_reg4_dinov2', img_size=(392,392), num_classes=0, checkpoint_path=...)`, then `global_pool='avg'` → **384-d embedding**.
- Input: **392×392 RGB, normalize mean=0.5 std=0.5 (NOT ImageNet)**. Runs fine on CPU.
- Deps: torch ≥2.2, timm ≥0.9.12. Lowest-friction of the three.

**VisionFM** — NEJM AI 2024 (DOI 10.1056/AIoa2300221). One ViT-B/16 encoder **per modality**
(8 modalities incl. fundus + OCT — our only OCT-capable pick), iBOT pretraining, 3.4M images.
- Weights: Google Drive links in `github.com/ABILab-CUHK/VisionFM` README (open download); fundus + OCT encoders relevant. **Fine-tuned classifier checkpoints exist** (IDRiD, MESSIDOR2, APTOS, PAPILA, Glaucoma Fundus, JSIEC, Retina, OCTID) — also NC.
- Input: **224×224**, **modality-specific normalization** (fundus mean=(0.42374,0.26095,0.12840) std=(0.29483,0.20167,0.13668); OCT mean=std≈0.211/0.176 grayscale×3) — NOT ImageNet.
- Checkpoint dict key `visionfm_state_dict` (heads: `classifier_state_dict`); classification protocol = **concat CLS of last 4 blocks → 3072-d**.
- Gotchas: repo pins torch 1.11/Python 3.8 (porting needed); custom ViT code (no timm); Drive links can rot — mirror.

**HRVRL** — "Hierarchical Retinal Vascular Representation Learning", Su Lab, Wenzhou Medical
Univ., medRxiv 2025 (10.1101/2025.02.19.25322447), preprint only. Vessel-knowledge-driven
pretraining (artery/vein segmentation + contrastive), interpretable, **CFP only**.
- Architecture: **truncated ConvNeXt-Tiny** (`convnext_tiny().features[:6]`, stops at 384-ch stage) + GAP + MLP head → **384-d embedding** (~10–13M params). Do NOT wire as stock convnext_tiny/768-d.
- Weights: `G_pretrain.pkl` (110 MB) via Google Drive folder in `github.com/sulab-wmu/HRVRL`; 35 reproduction fine-tunes (MESSIDOR-2 DR) also public.
- Input: **512×512 RGB, ImageNet normalization**, square-crop/pad preprocessing. MESSIDOR-2 DR AUROC 0.967; strong zero-shot lesion interpretability.
- Gotchas: torch 1.13 pinned (port unvalidated), 3-star repo (bus factor), .pkl loading via their `load_checkpoint()` (strips head keys).

Council synergy is real: three genuinely different architectures/pretraining philosophies
(DINOv2-distilled ViT-S vs iBOT ViT-B vs vessel-anatomical ConvNeXt) + different input
resolutions → decorrelated errors, which is what makes ensemble + agreement scoring meaningful.

### ✅ Integration verified locally (2026-09-04, weights downloaded to `ml/weights/`)

Loading was confirmed empirically against the real checkpoints, not just from docs:

| Model | Load result | Embedding | CPU latency |
|---|---|---|---|
| RETFound-Green | `timm.create_model('vit_small_patch14_reg4_dinov2', img_size=392, num_classes=0)` + `global_pool='avg'` → **0 missing, 0 unexpected** (175/175 tensors) | 384-d | **176 ms**/image |
| HRVRL | `torchvision.convnext_tiny().features[:6]` loaded from the `sn_unet.` subtree → **0 missing, 0 unexpected** (147/147 tensors) | 384-d | (see VALIDATION.md) |
| VisionFM | ViT-B/16, `visionfm_state_dict`; encoders are large (~1 GB, iBOT teacher+student+optimizer state) | 768-d (×4 CLS = 3072) | (see VALIDATION.md) |

**Product implication:** ~176 ms per model per image on a plain CPU means the whole council runs
in well under a second per eye **with no GPU**. That makes the Lebanon on-prem / offline-first
story (docs/FEATURES.md, PLAN.md M9) cheap and real — a clinic mini-PC suffices, no $10–20k
hardware bundle like the competition requires.

**Google Drive caveat:** parallel `gdown` requests get SSL/rate-limit errors. Download the
VisionFM artifacts sequentially with retries (`ml/scripts/download_weights.py` does this).

---

## 2. Competition — and Basira's opening

13 products mapped (LumineticsCore/IDx-DR $34/exam FDA-autonomous; EyeArt EU-MDR IIb
DR+AMD+glaucoma; Google ARDA licensing-only; RetCAD OEM white-label; AEYE handheld;
Optain/Mediwhale/Toku oculomics; Airdoc + Mediwhale already in **Dubai**; Remidio Medios —
the only **offline** player, CE-marked, not in MENA; Retmarker progression tracking
£0.86–3.02/patient with 50k-episode minimums; RetinaLyze £0.35–1.73/patient).

**No Lebanon- or Arab-native product exists.** Documented gaps that are Basira's exact plan:
- Cloud-only at scan time (fatal in Lebanon) — only Remidio does offline, and it's device-bundled.
- $10–20k hardware lock-in + multi-year contracts vs our camera-agnostic ingestion.
- No Arabic (RTL) or French patient reports anywhere; no WhatsApp/SMS rails.
- Screening result is a dead end: no referral loop, recall, or no-show recovery in any product.
- Single-model black boxes → documented clinician distrust (US AI-DR billing code used in only
  **2.2%** of eligible encounters 2021–23). The visible council + heatmaps is the trust answer.
- No campaign/screening-day tooling despite it being a real MENA channel.

**Positioning (validated):** assistive "council" triage + workflow platform, doctor signs —
NOT autonomous diagnosis (unwinnable regulatory fight, mismatched liability). Sell
referral-capture + recall ROI, not "AI accuracy". First-mover moat, not permanent — CE mark
then Gulf before an incumbent localizes.

---

## 3. Datasets — commercially safe fine-tuning pool

**Safe to train on (verified licenses):**

| Dataset | Task | Size | License |
|---|---|---|---|
| **DDR** | DR 0–4 + ungradable, lesions | 13,673 imgs, 42 cameras | MIT ✔ |
| **IDRiD** | DR + DME grading, lesions | 516 | CC BY 4.0 ✔ |
| **DeepDRiD** | DR + image quality | 2,000 + 256 UWF | CC BY-SA 4.0 ✔ |
| **RFMiD** | 45-label multi-disease | 3,200 | CC BY 4.0 ✔ |
| **PAPILA** | glaucoma/suspect/healthy | 488 | CC BY 4.0 ✔ (verify on figshare) |
| **OCT2017 (Kermany)** | CNV/DME/drusen/normal | 84,484 | CC BY 4.0 ✔ |
| **OCTDL** | 7-class OCT | 2,064 | CC BY 4.0 ✔ |

**NOT usable commercially** (train nothing shipped on these): EyePACS-Kaggle, APTOS 2019,
Messidor-2 (ADCIS sells commercial licenses), **AIROGS** (CC BY-NC-ND — the big loss for
glaucoma; 101k images), ODIR-5K, REFUGE, ADAM, OCTID, Duke OCT.

**Plan:** ~15.5k commercially-safe DR-graded images (DDR primary) for the ICDR head; RFMiD +
PAPILA for multi-disease/glaucoma (glaucoma signal is thin — budget for licensing AIROGS or
collecting local labels); OCT2017+OCTDL for the OCT member later. Validation: IDRiD test /
DeepDRiD external / RFMiD test / OCTDL holdout + a prospective Lebanese set (2–3 clinics,
500–1,000 images, double-graded, adjudicated) — the dataset buyers/regulators will credit.
Patient-level splits, perceptual-hash dedup across datasets.

**Expected performance** (published anchors): in-distribution DR AUROC 0.90–0.94 (QWK
0.80–0.88); external never-seen-camera 0.80–0.88; council + quality gate + local fine-tune to
close the gap. Aspirational bar: IDx-DR's 87% sens / 90% spec. Hardware: one 24GB GPU
(RTX 4090 class) ≈ 1 GPU-day per fundus head.

---

## 4. Lebanon — regulatory, market, pricing

**Regulatory (favorable, structure carefully):**
- **SaMD is effectively unregulated** — MoPH Decision 455/1 (2013) registers only implantables;
  a cloud AI platform involves no physical import. Fast entry; MoPH could formalize later
  (Digital Health Strategy 2025–2030 explicitly embraces AI — tailwind).
- **Law 81/2018** Art 91 prohibits processing health data EXCEPT (verified from gazette text):
  explicit consent, or processing "necessary to establish a medical diagnosis… by a healthcare
  professional". Structure: **clinic = controller under the medical-diagnosis exception with
  documented explicit patient consent; Basira = processor** with DPA, de-identified central
  storage. Art 97 MoPH license path exists but untested (2-month silence = denial) — avoid
  needing it. Penalties up to 3 years imprisonment (Art 106) — take it seriously.
- **Law 574/2004** (patients' rights): consent forms must cover AI analysis + off-site processing.
  No telemedicine law — physician retains full responsibility (fits our decision-support framing).
- CE marking not required locally but is the credibility bar + Gulf ticket: pursue ISO 13485 +
  CE-track once revenue justifies.

**Market:** ~250 ophthalmologists (~41.7/million — among MENA's highest densities), realistically
**100–200 addressable clinics**, concentrated Beirut/Mount Lebanon (AUBMC, Hôtel-Dieu, BESH…).
Diabetes 12.3% of adults (~440k), DR in 17–35% of diabetics, **only ~18% under regular fundus
surveillance** — a documented screening gap that is the sales story. Health sector fully
dollarized ("fresh" USD cash); NSSF insolvent — **assume 100% out-of-pocket**; no card rails
(collect cash USD / OMT / Whish).

**Pricing (calibrated to $30–56 consult fees):**
- Wholesale **$1–3/scan** to clinics; clinic bills patient $5–10 as screening add-on.
- Subscriptions: **$50–150/mo** solo/small clinic; **$200–400/mo** hospital tier; annual-prepay
  discount (~2 months free) for cash.
- Reality check: 30–40 paying accounts ≈ **$25–70k/year. Lebanon is the validation beachhead
  and reference market, not the profit pool** — price for adoption + evidence, then Gulf
  (willingness-to-pay 5–10×, Mediwhale/Airdoc already proved Dubai demand).

**GTM:** sell through Beirut ophthalmic-equipment distributors (e.g. Al Mourad, Antelias);
launch at the Lebanese Ophthalmological Society annual meeting (May, Beirut) with 2–3 KOL
champions running a local validation study; WhatsApp Business as the sales/support/report
channel (>75% penetration, 90% of physicians already use it clinically); target the referral
funnel (endocrinologists, diabetes clinics, MoPH PHC network) — free pilot 2–3 months at 5–10
reference clinics, then per-scan conversion.

**Infrastructure (product requirements):** EDL supplies ~⅔ of demand; clinics run on
generator/solar with power flickering between sources daily; median broadband ~13–16 Mbps with
outages. → offline-tolerant upload queue + client-side compression are **must-haves**;
on-prem/edge inference box for Bekaa/South/North + hospitals; cloud-first workable in Beirut.

---

## 5. Immediate action items derived from research

1. **Draft the three license-request emails** (RETFound-Green / VisionFM / HRVRL) — templates in `docs/licensing/` (M5).
2. Add **DINOv2 (Apache 2.0) clean council member** to the adapter roster (M5).
3. Registry input specs above → `ml/service/registry.yaml` (exact sizes/normalizations per model).
4. Download pool: DDR, IDRiD, DeepDRiD, RFMiD, PAPILA (+OCT2017/OCTDL later) in `ml/scripts/download_weights.py` companion `download_datasets.py` (M5).
5. Consent + DPA templates (AR/FR) per Law 81 Art 91 structure (M9).
6. Report footer disclaimer must state decision-support + physician responsibility (M1 — done in report gen spec).
