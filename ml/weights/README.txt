Real model checkpoints go here (see scripts/download_weights.py for sources):

  retfound_green_encoder.pth   + retfound_green_head.pt
  visionfm_fundus_encoder.pth  + visionfm_head.pt
  hrvrl_encoder.pth            + hrvrl_head.pt

Encoders come from each model's release page; *_head.pt files are produced
locally by scripts/finetune.py. While a model's files are missing (or torch
is not installed), the service serves a deterministic mock for that model
and its results carry "stub": true.
