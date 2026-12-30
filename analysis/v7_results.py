"""v7 baseline replications: default p01 and best fixed policy (b3) in S1, S2, S4, S5, three runs each
(run 1 = logs/v2, runs 2-3 = logs/v7), compared with AdaptR4j's three runs (logs/v3).

Same definitions as v3_final.py / v5_results.py:
  reward = main.compute_reward over non-shadow windows (rollback windows count)
  fail   = Locust aggregated failure count / request count (whole run)
  p      = Welch's t-test on run means / moving-block bootstrap on pooled windows (block 10, 5000)

python analysis/v7_results.py   -> prints table, writes analysis/v7_results.json
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from action_logger import load_decisions  # noqa: E402
from main import compute_reward           # noqa: E402

L = ROOT / "logs"
BLOCK, NB, SEED = 10, 5000, 42


def locust_fail(d, tag):
    p = d / f"locust-{tag}_stats.csv"
    if not p.exists():
        return None
    for r in csv.DictReader(open(p, newline="")):
        if r["Name"] == "Aggregated" and int(r["Request Count"]):
            return 100 * int(r["Failure Count"]) / int(r["Request Count"])


def run(d, tag):
    p = d / f"decisions-{tag}.jsonl"
    if not p.exists():
        return None
    R = [r for r in load_decisions(str(p)) if r.get("block_reason") != "SHADOW_MODE"]
    rew = np.array([compute_reward(r["metrics_after"]) for r in R])
    late = rew[[r["window"] >= 40 for r in R]]
    return {"rew": rew, "mean": float(rew.mean()), "late": float(late.mean()), "fail": locust_fail(d, tag),
            "policy": Counter(r["policy_id"] for r in R).most_common(1)[0][0],
            "bad_windows": int((rew == -2).sum())}


def block_p(a, b):
    rng = np.random.default_rng(SEED)

    def rs(x):
        nb = int(np.ceil(len(x) / BLOCK))
        s = rng.integers(0, len(x) - BLOCK + 1, size=(NB, nb))
        return x[(s[..., None] + np.arange(BLOCK)).reshape(NB, -1)[:, :len(x)]].mean(1)

    d = rs(a) - rs(b)
    return min(1.0, max(2 * min((d <= 0).mean(), (d >= 0).mean()), 1 / NB))


def welch(a, b):
    if np.allclose(a, a[0]) and np.allclose(b, b[0]):     # both constant (e.g. -2.000 in every run)
        return 0.0 if not np.isclose(a[0], b[0]) else 1.0
    return float(stats.ttest_ind(a, b, equal_var=False).pvalue)


out = {}
for sc in ("S1", "S2", "S4", "S5"):
    A = [run(L / "v3", f"adaptr4j-{sc}-r{i}") for i in (1, 2, 3)]
    am = np.array([x["mean"] for x in A])
    print(f"\n=== {sc}: AdaptR4j {am.mean():+.3f} +- {am.std(ddof=1):.3f} runs {np.round(am, 3).tolist()}")
    out[sc] = {"adaptr4j_runs": am.tolist()}
    for base in ("static-p01", "b3"):
        B = [run(L / "v2", f"{base}-{sc}"), run(L / "v7", f"{base}-{sc}-r2"), run(L / "v7", f"{base}-{sc}-r3")]
        bm = np.array([x["mean"] for x in B])
        pt = welch(am, bm)
        pb = block_p(np.concatenate([x["rew"] for x in A]), np.concatenate([x["rew"] for x in B]))
        fails = [x["fail"] for x in B]
        print(f"  {base:<10} {bm.mean():+.3f} +- {bm.std(ddof=1):.3f} runs {np.round(bm, 3).tolist()}"
              f" policy {[x['policy'] for x in B]} bad windows {[x['bad_windows'] for x in B]}"
              f" fail {[round(f, 2) for f in fails]} (mean {np.mean(fails):.1f}%)"
              f" | AdaptR4j - base {am.mean() - bm.mean():+.3f}  p(Welch) {pt:.4f}  p(block, pooled) {pb:.4f}")
        out[sc][base] = {"runs": bm.tolist(), "mean": float(bm.mean()), "sd": float(bm.std(ddof=1)),
                         "late": [x["late"] for x in B], "fail": fails, "policy": [x["policy"] for x in B],
                         "bad_windows": [x["bad_windows"] for x in B], "p_welch": pt, "p_block_pooled": pb}

json.dump(out, open(ROOT / "analysis" / "v7_results.json", "w"), indent=1)
print("\nwrote analysis/v7_results.json")
