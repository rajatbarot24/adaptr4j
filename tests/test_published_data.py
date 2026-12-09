"""Integrity of the published experiment data and the paper's headline numbers."""
from pathlib import Path

import numpy as np
import pytest

from action_logger import load_decisions
from main import compute_reward

LOGS = Path(__file__).resolve().parent.parent / "logs"
FILES = sorted(LOGS.glob("v*/decisions-*.jsonl"))
KEYS = {"window", "policy_id", "metrics_after", "reward", "blocked"}


def mean_reward(path):
    recs = [r for r in load_decisions(str(path)) if not r.get("blocked")]
    return float(np.mean([compute_reward(r["metrics_after"]) for r in recs]))


@pytest.mark.skipif(not FILES, reason="published logs not present")
@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_decision_log_schema(path):
    recs = load_decisions(str(path))
    assert recs, "empty log"
    for r in recs:
        assert KEYS <= r.keys()
        assert {"p99_ms", "error_rate", "raf"} <= r["metrics_after"].keys()
    windows = [r["window"] for r in recs]
    assert windows == sorted(windows)


@pytest.mark.parametrize("scenario,expected", [
    ("S1", 0.257), ("S2", -1.821), ("S4", -0.315), ("S5", -0.451),
])
def test_headline_means_reproduce(scenario, expected):
    """Mean over the three safe-design runs matches the paper (Table 2)."""
    runs = [LOGS / "v3" / f"decisions-adaptr4j-{scenario}-r{i}.jsonl" for i in (1, 2, 3)]
    if not all(p.exists() for p in runs):
        pytest.skip("v3 logs not present")
    assert np.mean([mean_reward(p) for p in runs]) == pytest.approx(expected, abs=0.0015)
