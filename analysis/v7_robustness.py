"""Reward-robustness check (SPE revision, Dec 2026).

Re-scores the existing runs of S1, S2, S4, S5 with two alternative window rewards and reports the
median per-window p99 next to the paper's reward, so the comparison does not rest on the -2 step:
  paper   : main.compute_reward (-2 whenever p99 > 500 ms)
  smooth  : same linear formula without the step, clipped at -2:
            max(-2, 1 - p99/500 - err/0.05 - 0.5*max(0, raf-1))
  fail5x  : smooth, with failures weighted five times as heavily (err/0.01): a service that
            prefers slow success over fast failure
The learners were driven by the paper's reward; this re-scores what they did, it does not rerun them.
Same rules as the other scripts: shadow windows excluded, everything else (incl. rollback) counted;
p(block) = moving-block bootstrap on pooled windows.

python analysis/v7_robustness.py   -> analysis/v7_robustness.json
"""
# shadow windows only (rollback windows are real service time and count)
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from action_logger import load_decisions  # noqa: E402
from main import compute_reward           # noqa: E402

L = ROOT / "logs"
NB, BLOCK, SEED = 5000, 10, 42


def smooth(m, w_err=0.05):
    return max(-2.0, 1 - m["p99_ms"] / 500 - m["error_rate"] / w_err - 0.5 * max(0.0, m["raf"] - 1))


REWARDS = {"paper": compute_reward, "smooth": smooth, "fail5x": lambda m: smooth(m, 0.01)}


def load(p):
    R = [r for r in load_decisions(str(p)) if r.get("block_reason") != "SHADOW_MODE"]
    M = [r["metrics_after"] for r in R]
    return {"rew": {k: np.array([f(m) for m in M]) for k, f in REWARDS.items()},
            "p99_med": float(np.median([m["p99_ms"] for m in M]))}


def block_p(a, b):
    rng = np.random.default_rng(SEED)

    def rs(x):
        nb = int(np.ceil(len(x) / BLOCK))
        s = rng.integers(0, len(x) - BLOCK + 1, size=(NB, nb))
        return x[(s[..., None] + np.arange(BLOCK)).reshape(NB, -1)[:, :len(x)]].mean(1)

    d = rs(a) - rs(b)
    return min(1.0, max(2 * min((d <= 0).mean(), (d >= 0).mean()), 1 / NB))


def methods(sc):
    v2, v3, v5, v7 = L / "v2", L / "v3", L / "v5", L / "v7"
    ucb = [v3 / f"decisions-ucb1-{sc}.jsonl"] + [v3 / f"decisions-ucb1-{sc}-r{i}.jsonl" for i in (2, 3)]
    rep = lambda base: [p for p in [v2 / f"decisions-{base}-{sc}.jsonl"] +
                        [v7 / f"decisions-{base}-{sc}-r{i}.jsonl" for i in (2, 3)] if p.exists()]
    return {
        "AdaptR4j": [v3 / f"decisions-adaptr4j-{sc}-r{i}.jsonl" for i in (1, 2, 3)],
        "ETC": [v5 / f"decisions-etc-{sc}-r{i}.jsonl" for i in (1, 2, 3)],
        "UCB1": [p for p in ucb if p.exists()],
        "Default p01": rep("static-p01"),       # run 1 (v2) + replications r2, r3 (v7)
        "Best fixed": rep("b3"),
        "Naive": [v2 / f"decisions-adaptr4j-{sc}-r1.jsonl"],
    }


out = {}
for sc in ("S1", "S2", "S4", "S5"):
    print(f"\n== {sc}")
    print(f"  {'method':<12}{'n':>2}{'p99 med':>9} {'paper':>8}{'smooth':>8}{'fail5x':>8}")
    res = {}
    for name, paths in methods(sc).items():
        runs = [load(p) for p in paths]
        pooled = {k: np.concatenate([r["rew"][k] for r in runs]) for k in REWARDS}
        res[name] = {"n": len(runs), "p99_med": float(np.mean([r["p99_med"] for r in runs])),
                     **{k: float(np.mean([r["rew"][k].mean() for r in runs])) for k in REWARDS},
                     "_pooled": pooled}
        x = res[name]
        print(f"  {name:<12}{x['n']:>2}{x['p99_med']:>9.0f} {x['paper']:+8.3f}{x['smooth']:+8.3f}{x['fail5x']:+8.3f}")
    a = res["AdaptR4j"]["_pooled"]
    for k in REWARDS:
        order = sorted(res, key=lambda n: -res[n][k])
        print(f"  rank by {k:<7}: {' > '.join(order)}")
    pv = {f"{k}_vs_{ref}": block_p(a[k], res[ref]["_pooled"][k])
          for k in ("smooth", "fail5x") for ref in ("Default p01", "ETC", "UCB1", "Naive")}
    print("  p(block) AdaptR4j vs: " + ", ".join(f"{k} {v:.3f}" for k, v in pv.items()))
    out[sc] = {n: {k: v for k, v in x.items() if k != "_pooled"} for n, x in res.items()}
    out[sc]["p_block"] = pv

(ROOT / "analysis" / "v7_robustness.json").write_text(json.dumps(out, indent=2))
print("\nwrote analysis/v7_robustness.json")
