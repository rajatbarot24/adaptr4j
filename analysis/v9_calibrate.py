"""Calibration check for the network-fault scenarios (logs/v9cal).

For each calibration run (fixed policy, 10 windows, first 5 are shadow windows with p01):
per-window p99, controller error rate, RAF, and the Locust failure rate of the whole run.
Targets: N1 ~10 % failed attempts (connections cut mid-response), N2 ~6 % stalled attempts
(2 s timeouts). With retries, the user-visible failure rate should be well below these.

python analysis/v9_calibrate.py [logs-dir, default logs/v9cal]
"""
import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from action_logger import load_decisions  # noqa: E402
from main import compute_reward           # noqa: E402

D = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "logs" / "v9cal"


def locust(tag):
    p = D / f"locust-{tag}_stats.csv"
    if not p.exists():
        return None
    for r in csv.DictReader(open(p, newline="")):
        if r["Name"] == "Aggregated" and int(r["Request Count"]):
            return (100 * int(r["Failure Count"]) / int(r["Request Count"]), int(r["Request Count"]),
                    r.get("99%"), r.get("Median Response Time"))


for f in sorted(D.glob("decisions-cal-*.jsonl")):
    tag = f.stem.replace("decisions-", "")
    R = load_decisions(str(f))
    print(f"\n== {tag}: {len(R)} windows")
    for r in R:
        m = r["metrics_after"]
        print(f"  w{r['window']:>2} {r['policy_id']:<4} {'shadow' if r.get('block_reason') == 'SHADOW_MODE' else '      '}"
              f" p99 {m['p99_ms']:7.0f} ms  p50 {m['p50_ms']:6.0f} ms  err {100 * m['error_rate']:5.1f} %"
              f"  raf {m['raf']:.2f}  cb_open {m['cb_open']:.0f}  rps {m['throughput_rps']:5.1f}  reward {compute_reward(m):+.2f}")
    live = [r["metrics_after"] for r in R if r.get("block_reason") != "SHADOW_MODE"]
    if live:
        print(f"  fixed-policy windows: median p99 {np.median([m['p99_ms'] for m in live]):.0f} ms, "
              f"mean err {100 * np.mean([m['error_rate'] for m in live]):.1f} %")
    lc = locust(tag)
    if lc:
        print(f"  Locust (whole run): {lc[0]:.1f} % of {lc[1]} requests failed; median {lc[3]} ms, p99 {lc[2]} ms")
    err = D / f"toxi-{tag}.err"
    if err.exists() and err.stat().st_size:
        print("  toxiproxy log tail:", err.read_text(errors="replace").strip().splitlines()[-1][:160])
