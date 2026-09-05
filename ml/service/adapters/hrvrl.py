"""HRVRL adapter — "Dr. H. Vessel — vascular specialist".

HRVRL ("Hierarchical Retinal Vascular Representation Learning", Su Lab,
Wenzhou Medical University) pretrains on artery/vein segmentation plus
contrastive objectives, so its features are vessel-anatomical rather than
texture-statistical — a genuinely different inductive bias from the council's
two transformers, which is what makes the ensemble's disagreement
informative. Colour-fundus only.

Checkpoint facts (verified against the actual file)
---------------------------------------------------
``hrvrl_G_pretrain.pkl`` is a RAW ``OrderedDict`` of 383 tensors — the whole
generator of their segmentation GAN, not just a classifier encoder. Top-level
subtrees:

    sn_unet.*                       147  <- the classifier encoder
    base_layers_global_momentum.*   147  <- momentum twin, not used
    up2/up3/up4, pg_fusion, cenBlockMid, cenBlockFinal, bn_out, seg_head

The classifier encoder is the ``sn_unet.`` subtree, which is a **truncated
ConvNeXt-Tiny**: ``torchvision.models.convnext_tiny().features[:6]``, stopping
at the 384-channel stage. HRVRL's key names line up with torchvision's
exactly — ``0.0.weight`` (96,3,4,4) stem, ``1.N.block.0/2/3/5`` +
``1.N.layer_scale`` blocks, downsample stages at indices 2 and 4 — so the
subtree loads with **0 missing and 0 unexpected keys** once the ``sn_unet.``
prefix is stripped. No key remapping function is needed; this was checked
empirically rather than assumed.

Do NOT wire this as a stock ConvNeXt-Tiny: the full model pools to 768-d,
while HRVRL's encoder is the truncated 384-d one.

Input is 512px with ImageNet normalization and square-pad framing. Embedding
is 384-d after global average pooling the (1,384,16,16) feature map.

No head is published with HRVRL. Until ``scripts/finetune.py`` produces
``hrvrl_head.pt``, this adapter is **encoder-only**: it declines to serve,
the deterministic mock takes the council seat, and /v1/models reports
``encoder_only: true``.

Explainability: attention rollout is meaningless for a convnet, so this
adapter routes to Grad-CAM on the last stage when a trained head supplies a
class score, and to the class-agnostic activation CAM otherwise
(see service/explain/cam.py).
"""

from __future__ import annotations

import logging
from typing import Any

from .torch_backbone import TorchEncoderAdapter

logger = logging.getLogger(__name__)


class HRVRLAdapter(TorchEncoderAdapter):
    """Truncated torchvision ConvNeXt-Tiny encoder + GAP."""

    def _build_encoder(self, modality: str) -> Any:
        import torchvision

        factory = getattr(torchvision.models, self.spec.arch, None)
        if factory is None:
            raise ValueError(
                f"{self.model_id}: torchvision has no model '{self.spec.arch}'"
            )
        full = factory(weights=None)
        features = getattr(full, "features", None)
        if features is None:
            raise ValueError(
                f"{self.model_id}: torchvision model '{self.spec.arch}' has no "
                f".features to truncate"
            )
        truncate = self.spec.encoder_truncate
        if truncate is None or truncate <= 0 or truncate > len(features):
            raise ValueError(
                f"{self.model_id}: encoder_truncate={truncate} is out of range for "
                f"'{self.spec.arch}' (.features has {len(features)} stages)"
            )
        return features[:truncate]

    def _embed(self, encoder: Any, tensor: Any) -> Any:
        if self.spec.feature_mode != "gap":
            raise ValueError(
                f"{self.model_id}: unsupported feature_mode "
                f"{self.spec.feature_mode!r} for a convnet"
            )
        feature_map = encoder(tensor)
        return feature_map.mean(dim=(2, 3))

    def _feature_map(self, encoder: Any, tensor: Any) -> Any | None:
        """The last-stage (1, 384, H, W) map that the CAMs explain."""
        feature_map = encoder(tensor)
        if feature_map.ndim != 4:
            return None
        return feature_map
