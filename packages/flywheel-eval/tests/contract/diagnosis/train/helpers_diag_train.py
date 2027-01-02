"""The shipped thresholds and one training record, for the `fw eval diag-train` tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

CONFIGS = Path(__file__).resolve().parents[6] / "configs" / "eval" / "diagnosis"
TRAIN_YAML = CONFIGS / "train.yaml"


def record(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "run_plan_id": "rp_example",
        "job_id": "job_example",
        "checkpoint_id": "ckpt_example",
        "release_id": "rel_example",
        "attempt": 0,
        "step": 0,
        "epoch": 0,
        "split": "train",
        "loss": 1.0,
        "lr": 1e-3,
        "vlm_frozen": True,
        "wall_time_s": 1.0,
    }
    return base | overrides
