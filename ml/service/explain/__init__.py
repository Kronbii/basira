"""Explainability: attention rollout (ViT), CAM (convnets), heatmap rendering.

``routing`` is import-safe without torch/cv2; ``attention`` and ``cam`` import
cv2 at module level and torch lazily inside their functions.
"""

from .routing import saliency_method_for  # noqa: F401
