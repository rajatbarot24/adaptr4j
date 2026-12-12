"""v5 strengthening runs (JSS, Dec 2026):
  A. fan-out S7 and drift: safe design runs 1-3 (run 1 from logs/v3) vs naive design and fixed p24
  B. explore-then-commit (try each safe policy once, keep the best) vs AdaptR4j, 3 runs each
  C. AdaptR4j at W3 (200 users), runs 1-3 (run 1 from logs/v4) vs default p01
  D. host CPU / memory during W2 and W3 (logs/v5/host.csv)
Same rules as the other scripts: shadow windows excluded, everything else (incl. rollback) counted;
users failed = Locust; p(block) = moving-block bootstrap; p(t) = Welch on run means.

python analysis/v5_results.py [logs-dir-for-v5, default logs/v5]  -> analysis/v5_results.json
"""
# shadow windows only (rollback windows are real service time and count)
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from action_logger import load_decisions  # noqa: E402
from main import compute_reward           # noqa: E402

L = ROOT / "logs"
V5 = Path(sys.argv[1]) if len(sys.argv) > 1 else L / "v5"
NB, BLOCK, SEED = 5000, 10, 42


def locust_fail(path):
    if not path.exists():
        return None
    for r in csv.DictReader(open(path, newline="")):
        if r["Name"] == "Aggregated" and int(r["Request Count"]):
            return 100 * int(r["Failure Count"]) / int(r["Request Count"])


def run(d, tag, lo=0, hi=10 ** 9):
    p = d / f"decisions-{tag}.jsonl"
    if not p.exists():
        return None
    R = [r for r in load_decisions(str(p)) if r.get("block_reason") != "SHADOW_MODE" and lo <= r["window"] <= hi]
    if not R:
        return None
    rew = np.array([compute_reward(r["metrics_after"]) for r in R])
    pols = [r["policy_id"] for r in R]
    return {"rew": rew, "mean": float(rew.mean()),
            "late": float(rew[[r["window"] >= 40 for r in R]].mean()) if any(r["window"] >= 40 for r in R) else None,
            "fail": locust_fail(d / f"locust-{tag}_stats.csv"),
            "p99_med": float(np.median([r["metrics_after"]["p99_ms"] for r in R])),
            "last_policy": pols[-1], "dominant": Counter(pols).most_common(1)[0][0], "n": len(R)}


def block_p(a, b):
    rng = np.random.default_rng(SEED)

    def rs(x):
        bl = BLOCK if len(x) >= 2 * BLOCK else max(1, len(x) // 4)
        nb = int(np.ceil(len(x) / bl))
        s = rng.integers(0, len(x) - bl + 1, size=(NB, nb))
        return x[(s[..., None] + np.arange(bl)).reshape(NB, -1)[:, :len(x)]].mean(1)

    d = rs(a) - rs(b)
    return min(1.0, max(2 * min((d <= 0).mean(), (d >= 0).mean()), 1 / NB))


def welch(a, b):
    return float(stats.ttest_ind(a, b, equal_var=False).pvalue) if len(a) > 1 and len(b) > 1 else None


def msd(x):
    return f"{np.mean(x):+.3f} ± {np.std(x, ddof=1):.3f}" if len(x) > 1 else f"{np.mean(x):+.3f}"


out = {}

# ---- A. fan-out ------------------------------------------------------------------------------
print("A1) Fan-out S7: safe design (3 runs) vs naive design (1 run)")
safe = [x for x in [run(L / "v3", "fanout-S7")] + [run(V5, f"fanout-S7-r{i}") for i in (2, 3)] if x]
naive = run(L / "v2", "fanout-S7")
if safe:
    ps = [block_p(s["rew"], naive["rew"]) for s in safe]
    print(f"  safe  {msd([s['mean'] for s in safe])} (n={len(safe)})  runs {[round(s['mean'], 3) for s in safe]}"
          f"  users failed {np.mean([s['fail'] for s in safe]):.1f}%  p99 med {np.mean([s['p99_med'] for s in safe]):.0f} ms")
    print(f"  naive {naive['mean']:+.3f}  users failed {naive['fail']:.1f}%  p99 med {naive['p99_med']:.0f} ms")
    print(f"  p(block) safe run vs naive: {[round(p, 4) for p in ps]}")
    out["fanout"] = {"safe_runs": [s["mean"] for s in safe], "safe_fail": [s["fail"] for s in safe],
                     "safe_p99": [s["p99_med"] for s in safe], "naive": naive["mean"], "naive_fail": naive["fail"],
                     "naive_p99": naive["p99_med"], "p_block": ps}

# ---- A. drift --------------------------------------------------------------------------------
print("\nA2) Drift S1 -> S2 after window 80: safe design (3 runs) vs naive (1) vs fixed p24 (1)")
tags = [(L / "v3", "drift-adaptr4j")] + [(V5, f"drift-adaptr4j-r{i}") for i in (2, 3)]
phases = {"S1 phase (6-80)": (0, 80), "S2 phase (81-160)": (81, 10 ** 9), "whole run": (0, 10 ** 9)}
drift = {}
for name, (lo, hi) in phases.items():
    s = [x for x in (run(d, t, lo, hi) for d, t in tags) if x]
    nv, fx = run(L / "v2", "drift-adaptr4j", lo, hi), run(L / "v2", "drift-b3", lo, hi)
    if not s:
        continue
    pf = [block_p(x["rew"], fx["rew"]) for x in s]
    pn = [block_p(x["rew"], nv["rew"]) for x in s]
    print(f"  {name:<18} safe {msd([x['mean'] for x in s])} runs {[round(x['mean'], 3) for x in s]} | "
          f"naive {nv['mean']:+.3f} | fixed p24 {fx['mean']:+.3f} | p vs fixed {[round(p, 4) for p in pf]}"
          f" | p vs naive {[round(p, 4) for p in pn]}")
    drift[name] = {"safe_runs": [x["mean"] for x in s], "naive": nv["mean"], "fixed": fx["mean"],
                   "p_vs_fixed": pf, "p_vs_naive": pn}
out["drift"] = drift

# ---- v6: explore-then-commit under the same drift (logs/v6) -----------------------------------
V6 = L / "v6"
if (V6 / "decisions-drift-etc-r1.jsonl").exists():
    print("\nA3) Drift: ETC (3 runs, logs/v6) vs safe design (3 runs)")
    detc = {}
    for name, (lo, hi) in phases.items():
        e = [x for x in (run(V6, f"drift-etc-r{i}", lo, hi) for i in (1, 2, 3)) if x]
        s = [x for x in (run(d, t, lo, hi) for d, t in tags) if x]
        if not e:
            continue
        em, sm = [x["mean"] for x in e], [x["mean"] for x in s]
        pt = welch(sm, em)
        pb = block_p(np.concatenate([x["rew"] for x in s]), np.concatenate([x["rew"] for x in e]))
        print(f"  {name:<18} ETC {msd(em)} runs {[round(v, 3) for v in em]} fail "
              f"{[None if x['fail'] is None else round(x['fail'], 1) for x in e]} last {[x['last_policy'] for x in e]} | "
              f"safe {msd(sm)} | p(t) {pt if pt is None else round(pt, 4)}  p(block, pooled) {pb:.4f}")
        detc[name] = {"etc_runs": em, "safe_runs": sm, "etc_last": [x["last_policy"] for x in e], "p_t": pt, "p_block": pb}
    out["drift_etc"] = detc

# ---- B. explore-then-commit ------------------------------------------------------------------
print("\nB) Explore-then-commit (ETC) vs AdaptR4j, safe menu, 3 runs each")
etc_out = {}
for sc in ("S1", "S2", "S4", "S5"):
    a = [x for x in (run(L / "v3", f"adaptr4j-{sc}-r{i}") for i in (1, 2, 3)) if x]
    e = [x for x in (run(V5, f"etc-{sc}-r{i}") for i in (1, 2, 3)) if x]
    if not e:
        continue
    am, em = [x["mean"] for x in a], [x["mean"] for x in e]
    pt, pb = welch(am, em), block_p(np.concatenate([x["rew"] for x in a]), np.concatenate([x["rew"] for x in e]))
    print(f"  {sc}: AdaptR4j {msd(am)} late {np.mean([x['late'] for x in a]):+.3f} fail {np.mean([x['fail'] for x in a]):.1f}% | "
          f"ETC {msd(em)} late {np.mean([x['late'] for x in e if x['late'] is not None] or [np.nan]):+.3f} "
          f"fail {np.mean([x['fail'] for x in e if x['fail'] is not None] or [np.nan]):.1f}% committed {[x['last_policy'] for x in e]} | "
          f"diff {np.mean(am) - np.mean(em):+.3f}  p(t) {pt if pt is None else round(pt, 4)}  p(block, pooled) {pb:.4f}")
    etc_out[sc] = {"adaptr4j_runs": am, "etc_runs": em, "etc_late": [x["late"] for x in e],
                   "etc_fail": [x["fail"] for x in e], "etc_committed": [x["last_policy"] for x in e],
                   "p_t": pt, "p_block": pb}
out["etc"] = etc_out

# ---- C. W3 replications ------------------------------------------------------------------------
print("\nC) AdaptR4j at W3 (200 users), 3 runs vs default p01 (1 run)")
w3 = {}
for sc in ("S1", "S4"):
    a = [x for x in [run(L / "v4", f"adaptr4j-{sc}-W3")] + [run(V5, f"adaptr4j-{sc}-r{i}-W3") for i in (2, 3)] if x]
    p = run(L / "v4", f"static-p01-{sc}-W3")
    print(f"  {sc}: AdaptR4j {msd([x['mean'] for x in a])} runs {[round(x['mean'], 3) for x in a]} "
          f"fail {[round(x['fail'], 1) for x in a]}% | p01 {p['mean']:+.3f} fail {p['fail']:.1f}% | "
          f"p(block) per run {[round(block_p(x['rew'], p['rew']), 4) for x in a]}")
    w3[sc] = {"runs": [x["mean"] for x in a], "fail": [x["fail"] for x in a], "p01": p["mean"], "p01_fail": p["fail"]}
out["w3"] = w3

# ---- D. host resources -------------------------------------------------------------------------
hc = V5 / "host.csv"
if hc.exists():
    print("\nD) Host resources (10-s samples while a job ran)")
    rows = list(csv.DictReader(open(hc, newline="")))
    groups = defaultdict(list)
    for r in rows:
        if r["job"]:
            groups["W3 (200 users)" if r["job"].endswith("-W3") else "W2 (50 users)"].append(r)
    host = {}
    for g, rs in groups.items():
        cpu = np.array([float(r["cpu_pct"]) for r in rs]); avail = np.array([float(r["avail_mb"]) for r in rs])
        comp = {c: (float(np.mean([float(r[f"{c}_cpu_pct"]) for r in rs])), float(np.mean([float(r[f"{c}_mb"]) for r in rs])))
                for c in ("java", "python", "locust", "prometheus")}
        print(f"  {g}: n={len(rs)}  CPU mean {cpu.mean():.1f}%  p95 {np.percentile(cpu, 95):.1f}%  max {cpu.max():.1f}%  "
              f"available memory min {avail.min():.0f} MB of {rs[0]['total_mb']} MB")
        print("     components (mean CPU %, mean MB): " + ", ".join(f"{c} {v[0]:.1f}% {v[1]:.0f} MB" for c, v in comp.items()))
        host[g] = {"n": len(rs), "cpu_mean": float(cpu.mean()), "cpu_p95": float(np.percentile(cpu, 95)),
                   "cpu_max": float(cpu.max()), "avail_min_mb": float(avail.min()), "components": comp}
    out["host"] = host

(ROOT / "analysis" / "v5_results.json").write_text(json.dumps(out, indent=2))
print("\nwrote analysis/v5_results.json")
