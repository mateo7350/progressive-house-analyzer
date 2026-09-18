"""Download the single official YourMT3 POC checkpoint with Xet disabled."""

import os
from pathlib import Path

os.environ["HF_HUB_DISABLE_XET"] = "1"

from huggingface_hub import hf_hub_download


REPO_ID = "mimbres/YourMT3"
FILENAME = (
    "logs/2024/mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops/"
    "checkpoints/last.ckpt"
)
LOCAL_DIR = Path("experiments/yourmt3_poc/checkpoint")

print(hf_hub_download(repo_id=REPO_ID, filename=FILENAME, local_dir=LOCAL_DIR))
