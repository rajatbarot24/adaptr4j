"""Analysis of the strengthening runs (Nov 24-25 2026):
  1. AdaptR4j vs UCB1 on the safe menu, 3 runs each (run-level Welch t-test + pooled block bootstrap)
  2. Fan-out S7: safe design vs naive design
  3. Drift S1->S2 (switch after window 80): safe design vs naive design vs fixed oracle p24

python analysis/v3_strengthen.py
"""
# shadow windows only (rollback windows are real service time and count)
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

V2, V3 = ROOT / "logs" / "v2", ROOT / "logs" / "v3"
NB, BLOCK, SEED = 5000, 10, 42


def rewards(path, lo=0, hi=10 ** 9):
    R = [r for r in load_decisions(str(path)) if r.get("block_reason") != "SHADOW_MODE" and lo <= r["window"] <= hi]
    return np.array([compute_reward(r["metrics_after"]) for r in R]), R


def block_p(a, b):
    rng = np.random.default_rng(SEED)

    def rs(x):
        bl = BLOCK if len(x) >= 2 * BLOCK else max(1, len(x) // 4)
        nb = int(np.ceil(len(x) / bl))
        s = rng.integers(0, len(x) - bl + 1, size=(NB, nb))
        return x[(s[..., None] + np.arange(bl)).reshape(NB, -1)[:, :len(x)]].mean(1)

    d = rs(a) - rs(b)
    return min(1.0, max(2 * min((d <= 0).mean(), (d >= 0).mean()), 1 / NB))


out = {}
print("1) AdaptR4j vs UCB1 (safe menu), 3 runs each")
print(f"{'sc':<4}{'AdaptR4j runs':<28}{'UCB1 runs':<28}{'diff':>7}{'p(t, runs)':>12}{'p(block, pooled)':>18}")
for sc in ["S1", "S2", "S4", "S5"]:
    a_runs = [rewards(V3 / f"decisions-adaptr4j-{sc}-r{i}.jsonl")[0] for i in (1, 2, 3)]
    u_files = [V3 / f"decisions-ucb1-{sc}.jsonl"] + [V3 / f"decisions-ucb1-{sc}-r{i}.jsonl" for i in (2, 3)]
    u_runs = [rewards(f)[0] for f in u_files if f.exists()]
    am, um = [x.mean() for x in a_runs], [x.mean() for x in u_runs]
    t_p = stats.ttest_ind(am, um, equal_var=False).pvalue if len(um) > 1 else float("nan")
    b_p = block_p(np.concatenate(a_runs), np.concatenate(u_runs))
    print(f"{sc:<4}{' '.join(f'{x:+.3f}' for x in am):<28}{' '.join(f'{x:+.3f}' for x in um):<28}"
          f"{np.mean(am) - np.mean(um):+7.3f}{t_p:12.4f}{b_p:18.4f}")
    out[f"ucb1_{sc}"] = {"adaptr4j": am, "ucb1": um, "diff": float(np.mean(am) - np.mean(um)),
                         "p_t": float(t_p), "p_block": float(b_p)}

print("\n2) Fan-out S7 (B at S1-level fault, C at S2-level fault)")
for label, f in [("safe design", V3 / "decisions-fanout-S7.jsonl"), ("naive design", V2 / "decisions-fanout-S7.jsonl")]:
    r, R = rewards(f)
    late = r[[x["window"] >= 40 for x in R]]
    top = Counter(x["policy_id"] for x in R).most_common(1)[0]
    err = np.mean([x["metrics_after"]["error_rate"] for x in R])
    p99 = np.median([x["metrics_after"]["p99_ms"] for x in R])
    print(f"  {label:<13} mean {r.mean():+.3f}  late {late.mean():+.3f}  err {100 * err:.1f}%  "
          f"p99(med) {p99:.0f} ms  dominant {top[0]} {100 * top[1] / len(R):.0f}%")
    out[f"fanout_{label}"] = {"mean": float(r.mean()), "late": float(late.mean()), "err": float(err)}
a, _ = rewards(V3 / "decisions-fanout-S7.jsonl")
b, _ = rewards(V2 / "decisions-fanout-S7.jsonl")
print(f"  safe vs naive: diff {a.mean() - b.mean():+.3f}, p(block) {block_p(a, b):.4f}")

print("\n3) Drift: S1 for windows 1-80, S2 from window 81")
phases = [("S1 phase (6-80)", 6, 80), ("S2 early (81-110)", 81, 110), ("S2 late (111-160)", 111, 160)]
runs = {"safe design": V3 / "decisions-drift-adaptr4j.jsonl", "naive design": V2 / "decisions-drift-adaptr4j.jsonl",
        "fixed oracle p24": V2 / "decisions-drift-b3.jsonl"}
print(f"  {'':<18}" + "".join(f"{n:>20}" for n, _, _ in phases) + f"{'whole run':>12}")
for label, f in runs.items():
    cells = []
    for _, lo, hi in phases:
        r, R = rewards(f, lo, hi)
        top = Counter(x["policy_id"] for x in R).most_common(1)[0][0] if R else "-"
        cells.append(f"{r.mean():+.3f} ({top})")
    whole = rewards(f, 6)[0].mean()
    print(f"  {label:<18}" + "".join(f"{c:>20}" for c in cells) + f"{whole:+12.3f}")
    out[f"drift_{label}"] = {"whole": float(whole)}
s2s, _ = rewards(runs["safe design"], 81, 160)
s2o, _ = rewards(runs["fixed oracle p24"], 81, 160)
print(f"  S2 phase, safe vs fixed oracle: diff {s2s.mean() - s2o.mean():+.3f}, p(block) {block_p(s2s, s2o):.4f}")
(ROOT / "analysis" / "v3_strengthen.json").write_text(json.dumps(out, indent=2, default=float))
