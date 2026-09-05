"""Pick the saliency method that actually applies to a given architecture.

Attention rollout is only meaningful for transformers; convolutional encoders
need a CAM. This module is deliberately dependency-free (no torch, no cv2) so
the routing decision is unit-testable in the torch-free suite.
"""

from __future__ import annotations

from typing import Literal

SaliencyMethod = Literal["attention_rollout", "grad_cam", "activation_cam", "none"]

# Substrings that identify a transformer encoder by its arch identifier.
_TRANSFORMER_MARKERS: tuple[str, ...] = ("vit", "deit", "beit", "swin", "eva")
# Substrings that identify a convolutional encoder.
_CONVNET_MARKERS: tuple[str, ...] = ("convnext", "resnet", "efficientnet", "densenet")


def is_transformer(arch: str) -> bool:
    name = arch.lower()
    return any(marker in name for marker in _TRANSFORMER_MARKERS)


def is_convnet(arch: str) -> bool:
    name = arch.lower()
    return any(marker in name for marker in _CONVNET_MARKERS)


def saliency_method_for(arch: str, has_head: bool = True) -> SaliencyMethod:
    """The explanation method to use for ``arch``.

    A transformer gets attention rollout, which needs no head. A convnet gets
    Grad-CAM when a trained head can supply a class score, and the
    class-agnostic activation CAM when it cannot. An unrecognized
    architecture gets "none" — better no heatmap than a heatmap computed by a
    method that does not apply to the model.
    """
    if is_transformer(arch):
        return "attention_rollout"
    if is_convnet(arch):
        return "grad_cam" if has_head else "activation_cam"
    return "none"
