"""RETFound-Green adapter — "Dr. R. Green — retinal generalist".

RETFound-Green is the compute-efficient successor of RETFound: a ViT-S/14
with 4 register tokens (DINOv2 lineage), pretrained on ~75k colour fundus
photographs. Colour-fundus only — it has no OCT pretraining, so it is
registered for the fundus modality alone.

Checkpoint facts (verified against the actual file, not the paper)
------------------------------------------------------------------
``retfoundgreen_statedict.pth`` is a RAW ``OrderedDict`` of 175 tensors — no
wrapper key, no head:

* ``cls_token`` (1,1,384), ``reg_token`` (1,4,384), ``pos_embed`` (1,784,384)
* ``patch_embed.proj.weight`` (384,3,14,14)
* ``blocks.0..11`` with ``ls1.gamma``/``ls2.gamma`` (LayerScale)
* ``norm.weight``/``norm.bias``

784 patch positions = (392/14)^2, confirming the 392px input. It loads into
timm ``vit_small_patch14_reg4_dinov2`` at img_size=392 with **0 missing and 0
unexpected keys**. Embedding is 384-d after average pooling over patch tokens
(the 5 prefix tokens are excluded by timm's pooling). Normalization is
mean=std=0.5, NOT ImageNet.

No head is published with RETFound-Green. Until ``scripts/finetune.py``
produces ``retfound_green_head.pt``, this adapter is **encoder-only**: it
declines to serve, the deterministic mock takes the council seat, and
/v1/models reports ``encoder_only: true``.
"""

from __future__ import annotations

from .vit_backbone import TimmViTAdapter


class RetFoundGreenAdapter(TimmViTAdapter):
    """Registry-driven; needs no per-model overrides beyond the spec."""
