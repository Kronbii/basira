"""Attention rollout for timm Vision Transformers (Abnar & Zuidema, 2020).

Used by the real adapters after a ViT forward pass. torch is imported lazily
so this module can be imported in stub mode; the function is only called when
a real ViT actually ran, and returns None whenever the architecture does not
expose the pieces the rollout needs.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def attention_rollout(
    model: Any,
    input_tensor: Any,
    discard_ratio: float = 0.1,
) -> np.ndarray | None:
    """Compute an attention-rollout saliency map for one image.

    Recomputes each block's softmax attention from its qkv projection via
    forward pre-hooks (timm's fused attention does not retain the matrices),
    multiplies the head-averaged, residual-augmented attention across layers,
    and reads off how much the CLS token attends to each patch.

    Returns an (input_size, input_size) float32 map normalized to [0, 1],
    or None when the model is not a hookable ViT.
    """
    import torch

    blocks = getattr(model, "blocks", None)
    patch_embed = getattr(model, "patch_embed", None)
    if blocks is None or patch_embed is None or not hasattr(patch_embed, "grid_size"):
        return None

    attention_maps: list[Any] = []
    hooks = []

    def make_hook(attn_module: Any):
        def pre_hook(module: Any, args: tuple) -> None:
            x = args[0]
            batch, tokens, channels = x.shape
            qkv = (
                module.qkv(x)
                .reshape(batch, tokens, 3, module.num_heads, channels // module.num_heads)
                .permute(2, 0, 3, 1, 4)
            )
            q, k = qkv[0], qkv[1]
            attn = (q @ k.transpose(-2, -1)) * module.scale
            attention_maps.append(attn.softmax(dim=-1).detach())

        return pre_hook

    for block in blocks:
        attn = getattr(block, "attn", None)
        if attn is None or not hasattr(attn, "qkv") or not hasattr(attn, "num_heads"):
            return None
        hooks.append(attn.register_forward_pre_hook(make_hook(attn)))

    try:
        with torch.inference_mode():
            model(input_tensor)
    finally:
        for hook in hooks:
            hook.remove()

    if not attention_maps:
        return None

    tokens = attention_maps[0].shape[-1]
    rollout = torch.eye(tokens)
    for layer_attn in attention_maps:
        fused = layer_attn.mean(dim=1)[0]  # average heads -> (tokens, tokens)
        if discard_ratio > 0:
            # Drop the weakest attention links, keeping the diagonal intact.
            flat = fused.flatten()
            n_discard = int(flat.numel() * discard_ratio)
            if n_discard > 0:
                _, indices = flat.topk(n_discard, largest=False)
                mask = torch.ones_like(flat)
                mask[indices] = 0.0
                fused = fused * mask.reshape(fused.shape)
                fused.fill_diagonal_(1.0)
        fused = fused + torch.eye(tokens)
        fused = fused / fused.sum(dim=-1, keepdim=True)
        rollout = fused @ rollout

    num_prefix = int(getattr(model, "num_prefix_tokens", 1))
    cls_to_patches = rollout[0, num_prefix:]
    grid_h, grid_w = patch_embed.grid_size
    if cls_to_patches.numel() != grid_h * grid_w:
        return None

    heat = cls_to_patches.reshape(grid_h, grid_w).cpu().numpy().astype(np.float32)
    heat -= heat.min()
    peak = heat.max()
    if peak > 0:
        heat /= peak

    input_size = int(input_tensor.shape[-1])
    heat = cv2.resize(heat, (input_size, input_size), interpolation=cv2.INTER_CUBIC)
    return np.clip(heat, 0.0, 1.0)
