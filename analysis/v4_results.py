"""v4 validation runs (JSS revision, Dec 2026): held-out scenarios S9-S11, load levels W1/W3,
safe-exploration sensitivity in S4. Same definitions as v3_final.py / v3_extra.py:
  reward    = main.compute_reward (bounded) over non-shadow windows
  late      = mean reward over windows >= 40
  users failed = Locust aggregated failure count / request count
  catastrophic = sweep policy with mean user-visible error rate > 50 %
  best fixed  = analysis/pick_b3.py choice (highest mean sweep reward)
p = moving-block bootstrap (block 10, 5000 resamples), as for single runs elsewhere in the paper.
Replications r2/r3 of the held-out runs are used automatically when present.

python analysis/v4_results.py      -> prints tables, writes analysis/v4_results.json
"""
# shadow windows only (rollback windows are real service time and count)
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "analysis"))
from action_logger import load_decisions  # noqa: E402
from main import compute_reward           # noqa: E402

V4 = ROOT / "logs" / "v4"
SAFE = {"p01", "p02", "p03", "p04", "p06", "p08", "p09", "p10", "p18", "p19", "p21", "p22", "p24", "p28"}
BLOCK, NB, SEED = 10, 5000, 42


def locust_fail(tag):
    p = V4 / f"locust-{tag}_stats.csv"
    if not p.exists():
        return None
    for r in csv.DictReader(open(p, newline="")):
        if r["Name"] == "Aggregated" and int(r["Request Count"]):
            return 100 * int(r["Failure Count"]) / int(r["Request Count"])


def run(tag):
    p = V4 / f"decisions-{tag}.jsonl"
    if not p.exists():
        return None
    R = [r for r in load_decisions(str(p)) if r.get("block_reason") != "SHADOW_MODE"]
    rew = np.array([compute_reward(r["metrics_after"]) for r in R])
    late = rew[[r["window"] >= 40 for r in R]]
    return {"rew": rew, "mean": float(rew.mean()), "late": float(late.mean()), "fail": locust_fail(tag)}


def block_diff_p(a, b):
    rng = np.random.default_rng(SEED)

    def rs(x):
        nb = int(np.ceil(len(x) / BLOCK))
        s = rng.integers(0, len(x) - BLOCK + 1, size=(NB, nb))
        return x[(s[..., None] + np.arange(BLOCK)).reshape(NB, -1)[:, :len(x)]].mean(1)

    d = rs(a) - rs(b)
    return min(1.0, max(2 * min((d <= 0).mean(), (d >= 0).mean()), 1 / NB))


def sweep(sc):
    by_err, by_rew = defaultdict(list), defaultdict(list)
    for r in load_decisions(str(V4 / f"decisions-sweep-{sc}.jsonl")):
        if r.get("block_reason") == "SHADOW_MODE":
            continue
        by_err[r["policy_id"]].append(r["metrics_after"]["error_rate"])
        by_rew[r["policy_id"]].append(compute_reward(r["metrics_after"]))
    cat = sorted(p for p, v in by_err.items() if np.mean(v) > 0.5)
    ranked = sorted(by_rew, key=lambda p: -np.mean(by_rew[p]))
    return {"n_policies": len(by_err), "catastrophic": cat, "catastrophic_safe": sorted(set(cat) & SAFE),
            "best": ranked[0], "best_in_safe": ranked[0] in SAFE,
            "best_sweep_mean": float(np.mean(by_rew[ranked[0]])), "best_sweep_windows": len(by_rew[ranked[0]]),
            "best_safe": next(p for p in ranked if p in SAFE),
            "top5": [(p, round(float(np.mean(by_rew[p])), 3), len(by_rew[p])) for p in ranked[:5]]}


def fmt(x):
    return f"{x['mean']:+.3f} ({x['fail']:.1f}%)" if x else "-"


out = {"heldout": {}, "load": {}, "sens": {}}
print("=== Held-out scenarios ===")
for sc in ("S9", "S10", "S11"):
    sw = sweep(sc)
    runs = [x for x in (run(f"adaptr4j-{sc}-r{i}") for i in (1, 2, 3)) if x]
    p01, b3 = run(f"static-p01-{sc}"), run(f"b3-{sc}")
    m = [r["mean"] for r in runs]
    rec = {**sw, "adaptr4j_runs": m, "adaptr4j_mean": float(np.mean(m)),
           "adaptr4j_sd": float(np.std(m, ddof=1)) if len(m) > 1 else None,
           "adaptr4j_late": float(np.mean([r["late"] for r in runs])),
           "adaptr4j_fail": float(np.mean([r["fail"] for r in runs])),
           "p01": p01["mean"], "p01_fail": p01["fail"], "b3": b3["mean"], "b3_fail": b3["fail"],
           "adaptr4j_late_runs": [r["late"] for r in runs],
           "p_vs_p01_runs": [block_diff_p(r["rew"], p01["rew"]) for r in runs],
           "p_vs_b3_runs": [block_diff_p(r["rew"], b3["rew"]) for r in runs]}
    rec["p_vs_p01_r1"], rec["p_vs_b3_r1"] = rec["p_vs_p01_runs"][0], rec["p_vs_b3_runs"][0]
    out["heldout"][sc] = rec
    print(f"{sc}: sweep {sw['n_policies']} pol; catastrophic {sw['catastrophic']} (safe: {sw['catastrophic_safe']}); "
          f"best {sw['best']} (safe menu: {sw['best_in_safe']}; sweep {sw['best_sweep_mean']:+.3f} over "
          f"{sw['best_sweep_windows']} win; best safe {sw['best_safe']})")
    print(f"     top5 {sw['top5']}")
    print(f"     AdaptR4j {rec['adaptr4j_mean']:+.3f} (n={len(m)}, late {rec['adaptr4j_late']:+.3f}, "
          f"{rec['adaptr4j_fail']:.1f}%) | p01 {fmt(p01)} | best fixed {fmt(b3)} | "
          f"SD {rec['adaptr4j_sd'] or 0:.3f}")
    print(f"     per run: mean {[round(x, 3) for x in m]}  late {[round(x, 3) for x in rec['adaptr4j_late_runs']]}")
    print(f"     per run: p vs p01 {[round(x, 4) for x in rec['p_vs_p01_runs']]}  "
          f"p vs best {[round(x, 4) for x in rec['p_vs_b3_runs']]}")

print("\n=== Load levels ===")
for sc, wl in (("S1", "W1"), ("S1", "W3"), ("S4", "W3")):
    a, s = run(f"adaptr4j-{sc}-{wl}"), run(f"static-p01-{sc}-{wl}")
    out["load"][f"{sc}-{wl}"] = {"adaptr4j": a["mean"], "adaptr4j_late": a["late"], "adaptr4j_fail": a["fail"],
                                 "p01": s["mean"], "p01_fail": s["fail"], "p": block_diff_p(a["rew"], s["rew"])}
    print(f"{sc}-{wl}: AdaptR4j {fmt(a)} late {a['late']:+.3f} | p01 {fmt(s)} | p {out['load'][f'{sc}-{wl}']['p']:.4f}")

print("\n=== Sensitivity (S4) ===")
for tag in ("margin0.5", "margin2.0", "readmit15", "readmit60"):
    x = run(f"sens-{tag}-S4")
    out["sens"][tag] = {"mean": x["mean"], "late": x["late"], "fail": x["fail"]}
    print(f"{tag:<10} reward {x['mean']:+.3f}  late {x['late']:+.3f}  users failed {x['fail']:.1f}%")

(ROOT / "analysis" / "v4_results.json").write_text(json.dumps(out, indent=2))
print("\nwrote analysis/v4_results.json")
