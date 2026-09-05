# Model weights — provenance & license status

> ⚠️ **DEV / RESEARCH USE ONLY.** None of these weights may be used in a paid or
> production deployment yet. See `docs/RESEARCH.md` §1 and
> `docs/licensing/license-request-emails.md` for the licensing plan and status.
> This directory is gitignored — weights never go into the repo.

| File | Model | Source | License | Commercial |
|---|---|---|---|---|
| `retfoundgreen_statedict.pth` | RETFound-Green encoder (ViT-S/14+reg4, 392px, norm 0.5/0.5, 384-d) | github.com/justinengelmann/RETFound_Green release v0.1 | Custom CNCRL (non-commercial research) | ❌ until written permission |
| `hrvrl_G_pretrain.pkl` | HRVRL encoder (truncated ConvNeXt-T `features[:6]`, 512px, ImageNet norm, 384-d) | github.com/sulab-wmu/HRVRL → Google Drive | Code MIT; weights unlicensed | ❓ ask authors |
| `visionfm_fundus_weights.pth` | VisionFM fundus encoder (ViT-B/16, 224px, fundus-specific norm, key `visionfm_state_dict`) | github.com/ABILab-CUHK/VisionFM → Google Drive | CC BY-NC 4.0 + explicit no-commercial | ❌ until agreement |
| `visionfm_oct_weights.pth` | VisionFM OCT encoder (ViT-B/16) | same | same | ❌ |
| `visionfm_head_idrid.pth` | Fine-tuned 5-class DR grading head (IDRiD) — key `classifier_state_dict`, consumes concat CLS of last 4 blocks (3072-d) | same (Fine-tuning/README.md) | same | ❌ |
| `visionfm_head_messidor2.pth` | Fine-tuned DR grading head (Messidor-2) | same | same | ❌ |
| `visionfm_head_aptos2019.pth` | Fine-tuned DR grading head (APTOS 2019) | same | same | ❌ |
| `visionfm_head_papila.pth` | Fine-tuned glaucoma head (PAPILA) | same | same | ❌ |
| `visionfm_head_glaucoma_fundus.pth` | Fine-tuned glaucoma head (Glaucoma Fundus) | same | same | ❌ |
| `visionfm_head_jsiec.pth` | Fine-tuned 39-class head (JSIEC) | same | same | ❌ |
| `visionfm_head_retina.pth` | Fine-tuned 4-class head (Retina) | same | same | ❌ |
| `visionfm_head_octid.pth` | Fine-tuned OCT head (OCTID) | same | same | ❌ |

Notes:
- RETFound-Green and HRVRL publish **no fine-tuned heads**; their encoders produce embeddings
  and need heads trained via `ml/scripts/finetune.py`.
- Google Drive links can rot — these local copies are our mirror; keep them backed up.
- `checksums.sha256` in this directory records integrity hashes (`sha256sum -c checksums.sha256`).
