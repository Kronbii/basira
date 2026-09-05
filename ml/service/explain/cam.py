"""Class-activation saliency for convolutional encoders (HRVRL / ConvNeXt).

Attention rollout needs per-block attention matrices, which a ConvNeXt simply
does not have, so the convolutional council members get a CAM instead. Two
methods live here because the two situations are genuinely different:

* :func:`grad_cam` — the standard Grad-CAM (Selvaraju et al., 2017): weight
  each channel of the last-stage feature map by the mean gradient of a class
  score w.r.t. that channel, sum, and ReLU. This is *class-specific* and
  requires a trained head to produce a score worth differentiating.

* :func:`activation_cam` — a head-free fallback: the per-position L2 norm of
  the last-stage feature map, i.e. "where does this encoder respond
  strongly". It is NOT class-specific and must never be presented as
  evidence for a particular diagnosis; it is the honest option for an
  encoder-only model.

torch is imported lazily so this module can be imported in stub mode.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def _to_heatmap(cam: Any, output_size: int) -> np.ndarray | None:
    """Normalize a 2-D CAM tensor to [0, 1] and resize to output_size square."""
    heat = cam.detach().to("cpu").float().numpy()
    heat = np.squeeze(heat)
    if heat.ndim != 2 or heat.size == 0:
        return None

    heat = heat - heat.min()
    peak = float(heat.max())
    if peak > 0:
        heat = heat / peak
    heat = cv2.resize(
        heat.astype(np.float32),
        (output_size, output_size),
        interpolation=cv2.INTER_CUBIC,
    )
    return np.clip(heat, 0.0, 1.0)


def grad_cam(
    feature_map: Any,
    score: Any,
    output_size: int,
) -> np.ndarray | None:
    """Grad-CAM over a captured (1, C, H, W) feature map w.r.t. a scalar score.

    ``feature_map`` must be a tensor that participated in the graph producing
    ``score`` and that has ``requires_grad`` (capture it with a forward hook
    inside a grad-enabled forward pass, not under ``inference_mode``).

    Returns an (output_size, output_size) float32 map in [0, 1], or None when
    the gradient cannot be taken.
    """
    import torch

    if feature_map.ndim != 4:
        return None
    grads = torch.autograd.grad(
        outputs=score,
        inputs=feature_map,
        retain_graph=False,
        allow_unused=True,
    )[0]
    if grads is None:
        return None

    # One weight per channel: the spatial mean of its gradient.
    weights = grads.mean(dim=(2, 3), keepdim=True)
    cam = (weights * feature_map).sum(dim=1)  # (1, H, W)
    cam = torch.relu(cam)
    if float(cam.max()) <= 0.0:
        # Every channel voted against this class; a flat map is more honest
        # than rescaling numerical noise into a confident-looking blob.
        return None
    return _to_heatmap(cam[0], output_size)


def activation_cam(feature_map: Any, output_size: int) -> np.ndarray | None:
    """Head-free activation magnitude map over a (1, C, H, W) feature map.

    Per-position L2 norm across channels. Class-agnostic: it shows where the
    encoder responds, not what it concluded.
    """
    if feature_map.ndim != 4:
        return None
    cam = feature_map.detach().float().norm(dim=1)  # (1, H, W)
    return _to_heatmap(cam[0], output_size)
