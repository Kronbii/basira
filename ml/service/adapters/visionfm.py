"""VisionFM adapter — "Dr. V. Fam — multimodal specialist".

VisionFM (NEJM AI 2024) is a multimodal ophthalmic foundation model: one
ViT-B/16 encoder **per modality**, iBOT-pretrained on 3.4M images. It is the
council's only OCT-capable member, and — crucially — the only member whose
authors published *trained* classification heads, so today it is the only one
that can serve a real diagnosis rather than an embedding.

Checkpoint facts
----------------
* Encoders: tensors nest under the top-level key ``visionfm_state_dict``.
  One file per modality (``visionfm_fundus_weights.pth`` /
  ``visionfm_oct_weights.pth``), selected by ``spec.encoder_files``.
* Heads: tensors nest under ``classifier_state_dict``. Each is a single
  linear layer over the concatenated CLS tokens.
* Classification protocol: concatenate the CLS token of the **last 4 blocks**
  after the final norm -> 3072-d head input. This is the DINO/iBOT
  linear-evaluation recipe the published heads were trained against, so
  getting it wrong (e.g. using the pooled 768-d embedding) would feed the
  head vectors it has never seen.
* Normalization is modality-specific and NOT ImageNet:
  fundus mean=(0.42374,0.26095,0.12840) std=(0.29483,0.20167,0.13668);
  OCT mean=std=(0.21092,)x3 / (0.17599,)x3.

VisionFM's own ViT code is DINO/iBOT-lineage rather than timm, so its
checkpoints carry pretraining-only tensors (projection heads, iBOT mask
tokens) that timm's ViT has no slot for. Those are dropped explicitly here so
they show up as a deliberate exclusion rather than as noise in the
"unexpected keys" log; the transformer blocks themselves use the same names
in both lineages (``blocks.N.attn.qkv``, ``blocks.N.mlp.fc1``, ...).

Head selection
--------------
The default fundus head is **IDRiD** (5-class ICDR DR grading, grade 0..4 ->
normal / dr_mild / dr_moderate / dr_severe / dr_proliferative) because it is
the published head that yields real DR grades on the canonical scale. The
default OCT head is OCTID. Either can be swapped without a code change:

    HEAD_OVERRIDES="visionfm=papila"

picks the PAPILA glaucoma head instead (see ``heads:`` in registry.yaml for
the full roster). An override naming an unknown head, or one trained for a
different modality, is ignored with a warning rather than served.
"""

from __future__ import annotations

import logging
from typing import Any

from .vit_backbone import TimmViTAdapter

logger = logging.getLogger(__name__)

# Tensor subtrees that belong to iBOT/DINO *pretraining*, not to the encoder
# timm reconstructs. Dropped explicitly so the key-match log stays meaningful.
PRETRAINING_ONLY_PREFIXES: tuple[str, ...] = (
    "head.",              # DINO projection head
    "ibot_head.",
    "projection_head.",
    "student.",
    "teacher.",
)
PRETRAINING_ONLY_KEYS: frozenset[str] = frozenset({"mask_token", "masked_embed"})


class VisionFMAdapter(TimmViTAdapter):
    """ViT-B/16 @224, per-modality encoder, CLS-of-last-4-blocks concat."""

    def _extract_encoder_state(self, raw: Any) -> dict[str, Any]:
        if isinstance(raw, dict):
            logger.debug(
                "%s: checkpoint top-level keys: %s", self.model_id, sorted(raw)[:10]
            )
        state = super()._extract_encoder_state(raw)
        kept: dict[str, Any] = {}
        dropped: list[str] = []
        for name, tensor in state.items():
            if name in PRETRAINING_ONLY_KEYS or name.startswith(
                PRETRAINING_ONLY_PREFIXES
            ):
                dropped.append(name)
                continue
            kept[name] = tensor
        if dropped:
            logger.info(
                "%s: dropped %d pretraining-only tensors (e.g. %s).",
                self.model_id,
                len(dropped),
                dropped[:5],
            )
        return kept
