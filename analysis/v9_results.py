"""v9 network-fault scenarios N1/N2 (Toxiproxy), checked against analysis/v9_predictions.md.

Same definitions as v4_results.py:
  reward       = main.compute_reward over non-shadow windows (rollback windows count)
  late         = mean reward over windows >= 40
  catastrophic = sweep policy with mean error rate > 50 %
  best fixed   = highest mean sweep reward (b3)
  p            = moving-block bootstrap (block 10, 5000 resamples)
Users failed is counted from the Locust stats history over the scored (non-shadow) windows only:
a breaker trip during warm-up can fail most requests of a shadow window, which the whole-run
Locust figure would include.

python analysis/v9_results.py   -> prints tables, writes analysis/v9_results.json
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from action_logger import load_decisions  # noqa: E402
from main import compute_reward           # noqa: E402

V9 = ROOT / "logs" / "v9"
SAFE = {"p01", "p02", "p03", "p04", "p06", "p08", "p09", "p10", "p18", "p19", "p21", "p22", "p24", "p28"}
BLOCK, NB, SEED = 10, 5000, 42


def users_failed(tag, records):
    """Locust failure % over the scored windows (after the last shadow window's decision)."""
    p = V9 / f"locust-{tag}_stats_history.csv"
    if not p.exists():
        return None
    shadow = [r for r in records if r.get("block_reason") == "SHADOW_MODE"]
    t0 = datetime.fromisoformat(shadow[-1]["ts"]).timestamp() if shadow else 0
    rows = [r for r in csv.DictReader(open(p, newline="")) if r["Name"] == "Aggregated"]
    rows = [(int(r["Timestamp"]), int(r["Total Request Count"]), int(r["Total Failure Count"])) for r in rows]
    before = [r for r in rows if r[0] <= t0]
    start = before[-1] if before else (0, 0, 0)
    end = rows[-1]
    n = end[1] - start[1]
    return 100 * (end[2] - start[2]) / n if n else None


def run(tag):
    p = V9 / f"decisions-{tag}.jsonl"
    if not p.exists():
        return None
    allr = load_decisions(str(p))
    if len(allr) < 80:
        return None                      # still running
    R = [r for r in allr if r.get("block_reason") != "SHADOW_MODE"]
    rew = np.array([compute_reward(r["metrics_after"]) for r in R])
    late = rew[[r["window"] >= 40 for r in R]]
    pols = Counter(r["policy_id"] for r in R)
    return {"rew": rew, "mean": float(rew.mean()), "late": float(late.mean()),
            "fail": users_failed(tag, allr),
            "p99_med": float(np.median([r["metrics_after"]["p99_ms"] for r in R])),
            "slo_share": float(np.mean([r["metrics_after"]["p99_ms"] <= 500 for r in R])),
            "top_policies": pols.most_common(3)}


def block_diff_p(a, b):
    rng = np.random.default_rng(SEED)

    def rs(x):
        nb = int(np.ceil(len(x) / BLOCK))
        s = rng.integers(0, len(x) - BLOCK + 1, size=(NB, nb))
        return x[(s[..., None] + np.arange(BLOCK)).reshape(NB, -1)[:, :len(x)]].mean(1)

    d = rs(a) - rs(b)
    return min(1.0, max(2 * min((d <= 0).mean(), (d >= 0).mean()), 1 / NB))


def sweep(sc):
    E, R = defaultdict(list), defaultdict(list)
    for r in load_decisions(str(V9 / f"decisions-sweep-{sc}.jsonl")):
        if r.get("block_reason") == "SHADOW_MODE":
            continue
        E[r["policy_id"]].append(r["metrics_after"]["error_rate"])
        R[r["policy_id"]].append(compute_reward(r["metrics_after"]))
    cat = sorted(p for p in E if np.mean(E[p]) > 0.5)
    ranked = sorted(R, key=lambda p: -np.mean(R[p]))
    return {"n_policies": len(E), "catastrophic": cat, "catastrophic_safe": sorted(set(cat) & SAFE),
            "catastrophic_removed": len(set(cat) - SAFE), "best": ranked[0], "best_in_safe": ranked[0] in SAFE,
            "safe_meeting_slo": sorted(p for p in SAFE if np.mean(R[p]) > -2),
            "top5": [(p, round(float(np.mean(R[p])), 3)) for p in ranked[:5]]}


def fmt(x):
    if not x:
        return "-"
    f = f"{x['fail']:.2f}%" if x["fail"] is not None else "?"
    return f"{x['mean']:+.3f} (late {x['late']:+.3f}, p99 med {x['p99_med']:.0f}, SLO {100 * x['slo_share']:.0f}%, users failed {f})"


out = {}
for sc in ("N1", "N2"):
    sw = sweep(sc)
    print(f"\n=== {sc} ===")
    print(f"P1 catastrophic: {sw['catastrophic']}  (in safe menu: {sw['catastrophic_safe'] or 'none'})"
          f"  -> {'HOLDS' if not sw['catastrophic_safe'] else 'FAILS'}")
    print(f"P2 best fixed {sw['best']} in safe menu: {sw['best_in_safe']}  -> {'HOLDS' if sw['best_in_safe'] else 'FAILS'}")
    print(f"   top 5 {sw['top5']}; safe policies with mean sweep reward > -2: {sw['safe_meeting_slo']}")
    p01, b3, etc = run(f"static-p01-{sc}"), run(f"b3-{sc}"), run(f"etc-{sc}-r1")
    print(f"p01 default : {fmt(p01)}")
    print(f"b3 ({sw['best']})  : {fmt(b3)}")
    print(f"ETC r1      : {fmt(etc)}")
    res = {"sweep": sw, "runs": {}}
    for name, x in (("p01", p01), ("b3", b3), ("etc_r1", etc)):
        if x:
            res["runs"][name] = {k: v for k, v in x.items() if k != "rew"}
    wins = []
    for i in (1, 2, 3):
        a = run(f"adaptr4j-{sc}-r{i}")
        if not a:
            print(f"AdaptR4j r{i} : (not finished)")
            continue
        pv = block_diff_p(a["rew"], p01["rew"]) if p01 else None
        pb = block_diff_p(a["rew"], b3["rew"]) if b3 else None
        win = p01 is not None and a["mean"] > p01["mean"] and pv < 0.05
        wins.append(win)
        print(f"AdaptR4j r{i} : {fmt(a)}  top {a['top_policies']}")
        print(f"             vs p01 diff {a['mean'] - p01['mean']:+.3f} p={pv:.4f} {'WIN' if win else 'no win'}"
              f";  vs b3 diff {a['mean'] - b3['mean']:+.3f} p={pb:.4f}")
        res["runs"][f"adaptr4j_r{i}"] = {**{k: v for k, v in a.items() if k != "rew"}, "p_vs_p01": pv, "p_vs_b3": pb}
    if wins:
        print(f"P3 AdaptR4j beats p01 (p<0.05) in {sum(wins)}/{len(wins)} finished runs"
              f"  -> {'HOLDS so far' if all(wins) else 'FAILS'}")
    out[sc] = res

json.dump(out, open(ROOT / "analysis" / "v9_results.json", "w"), indent=1, default=str)
print("\nwrote analysis/v9_results.json")
