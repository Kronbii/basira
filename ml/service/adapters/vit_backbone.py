"""timm Vision-Transformer council adapters.

This module holds the ViT-specific half of the real adapter stack: encoder
construction via ``timm.create_model`` and the two pooling protocols the
council's transformers use.

``TimmViTAdapter`` keeps its historical name and ``(spec, settings)``
constructor because ``scripts/finetune.py`` imports it for
``_extract_encoder_state``; the shared loading/serving logic (and the rule
that an untrained head never predicts) lives in
:mod:`service.adapters.torch_backbone`.
"""

from __future__ import annotations

import logging
from typing import Any

from .torch_backbone import TorchEncoderAdapter

logger = logging.getLogger(__name__)

# Number of trailing blocks whose CLS tokens are concatenated for the
# "cls_last4_concat" protocol (VisionFM's published classification recipe).
CLS_CONCAT_BLOCKS = 4


class TimmViTAdapter(TorchEncoderAdapter):
    """A timm ViT encoder + a trained head."""

    def _build_encoder(self, modality: str) -> Any:
        import timm

        encoder = timm.create_model(
            self.spec.arch,
            pretrained=False,
            num_classes=0,
            img_size=self.spec.input_size,
        )
        if self.spec.feature_mode == "avg_pool":
            # NOTE: passing global_pool="avg" to create_model would make timm
            # move the final LayerNorm from `norm` to `fc_norm`, so the
            # checkpoint's pretrained `norm.weight/bias` would land nowhere
            # and be silently replaced by a fresh LayerNorm. Building with the
            # default token pooling and flipping the attribute afterwards
            # keeps `norm` intact — timm's pool() reads self.global_pool at
            # call time — and yields a 0-missing/0-unexpected load.
            encoder.global_pool = "avg"
        return encoder

    def _embed(self, encoder: Any, tensor: Any) -> Any:
        mode = self.spec.feature_mode
        if mode == "avg_pool":
            return encoder(tensor)
        if mode == "cls_last4_concat":
            return self._cls_last_n_concat(encoder, tensor, CLS_CONCAT_BLOCKS)
        raise ValueError(f"{self.model_id}: unsupported feature_mode {mode!r} for a ViT")

    def _cls_last_n_concat(self, encoder: Any, tensor: Any, n_blocks: int) -> Any:
        """Concatenate the CLS token of the last ``n_blocks`` transformer blocks.

        This is the DINO/iBOT linear-evaluation protocol VisionFM's published
        classifiers were trained against: each captured block output gets the
        encoder's final norm applied, then token 0 is taken, then the vectors
        are concatenated (4 x 768 = 3072-d).

        Implemented with forward hooks over ``encoder.blocks`` plus
        ``forward_features``, so it depends only on attributes every timm ViT
        exposes rather than on a particular timm version's
        ``get_intermediate_layers`` signature.
        """
        torch = self._torch
        blocks = getattr(encoder, "blocks", None)
        norm = getattr(encoder, "norm", None)
        if blocks is None or norm is None:
            raise ValueError(f"{self.model_id}: encoder is not a hookable timm ViT")
        if len(blocks) < n_blocks:
            raise ValueError(
                f"{self.model_id}: encoder has {len(blocks)} blocks, need {n_blocks}"
            )

        captured: list[Any] = []
        hooks = [
            block.register_forward_hook(
                lambda _module, _inputs, output: captured.append(output)
            )
            for block in blocks[-n_blocks:]
        ]
        try:
            encoder.forward_features(tensor)
        finally:
            for hook in hooks:
                hook.remove()

        if len(captured) != n_blocks:
            raise ValueError(
                f"{self.model_id}: captured {len(captured)} block outputs, "
                f"expected {n_blocks}"
            )
        return torch.cat([norm(output)[:, 0] for output in captured], dim=-1)
