"""Heatmap of the full-menu sweep (S1-S5): user-visible error rate per policy and scenario, policies
grouped by the safe-menu rule.  Same data as Table 4 (analysis/sweep_table.py).

python analysis/fig_sweep.py -> paper/figures/fig_sweep.pdf (+ _preview.png)
"""
# shadow windows only (rollback windows are real service time and count)
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, PowerNorm

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from action_logger import load_decisions  # noqa: E402

V2 = ROOT / "logs" / "v2"
OUT = ROOT / "paper" / "figures"
SC = ["S1", "S2", "S3", "S4", "S5"]
SAFE = ["p01", "p02", "p03", "p04", "p06", "p08", "p09", "p10", "p18", "p19", "p21", "p22", "p24", "p28"]


def sweep(sc):
    d = defaultdict(list)
    for r in load_decisions(str(V2 / f"decisions-sweep-{sc}.jsonl")):
        if r.get("block_reason") != "SHADOW_MODE":
            d[r["policy_id"]].append((r["metrics_after"]["p99_ms"], r["metrics_after"]["error_rate"]))
    return {k: (np.mean([x[0] for x in v]), np.mean([x[1] for x in v])) for k, v in d.items()}


S = {sc: sweep(sc) for sc in SC}
allp = sorted(set().union(*[s.keys() for s in S.values()]))
assert len(allp) == 30 and set(SAFE) <= set(allp)
removed = [p for p in allp if p not in SAFE]
assert len(removed) == 16

cmap = LinearSegmentedColormap.from_list("seq", ["#f4f4f2", "#f2b8a2", "#d9603b", "#8c1d0e"])
norm = PowerNorm(gamma=0.5, vmin=0, vmax=100)

fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.0), gridspec_kw={"width_ratios": [14, 16], "wspace": 0.06})
fig.subplots_adjust(left=0.04, right=0.895, top=0.88, bottom=0.27)
for ax, pols, title in [(axes[0], SAFE, "Kept by the safe-menu rule (14 policies)"),
                        (axes[1], removed, "Removed by the rule (16 policies)")]:
    err = np.array([[100 * S[sc][p][1] for p in pols] for sc in SC])
    p99 = np.array([[S[sc][p][0] for p in pols] for sc in SC])
    im = ax.imshow(err, cmap=cmap, norm=norm, aspect="auto")
    for i in range(len(SC)):
        for j in range(len(pols)):
            if err[i, j] > 50:      # catastrophic: outlined, so it does not rely on color alone
                ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False, ec="#1a1a1a", lw=1.2, zorder=5))
            elif p99[i, j] <= 500 and err[i, j] <= 5:
                ax.text(j, i, "★", ha="center", va="center", fontsize=6.5, color="#1a1a1a")
    ax.set_xticks(range(len(pols)), pols, rotation=90, fontsize=6)
    ax.set_yticks(range(len(SC)), SC if ax is axes[0] else [""] * len(SC), fontsize=6.5)
    ax.tick_params(length=0)
    ax.set_xticks(np.arange(-0.5, len(pols)), minor=True)
    ax.set_yticks(np.arange(-0.5, len(SC)), minor=True)
    ax.grid(which="minor", color="white", lw=1.0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title(title, fontsize=7)
cb = fig.colorbar(im, cax=fig.add_axes([0.915, 0.27, 0.012, 0.61]), ticks=[0, 5, 25, 50, 100])
cb.set_label("user-visible errors (%)", fontsize=6.5)
cb.ax.tick_params(labelsize=6)
cb.outline.set_visible(False)
fig.text(0.01, 0.005, "★ meets both SLOs (p99 ≤ 500 ms, errors ≤ 5 %)     "
         "outlined: catastrophic (> 50 % errors)", fontsize=6)

OUT.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT / "fig_sweep.pdf")
fig.savefig(OUT / "fig_sweep_preview.png", dpi=200)
print("wrote", OUT / "fig_sweep.pdf")
cat_safe = sum(100 * S[sc][p][1] > 50 for sc in SC for p in SAFE)
cat_rem = [p for p in removed if any(100 * S[sc][p][1] > 50 for sc in SC)]
print(f"catastrophic cells among safe policies: {cat_safe}; removed policies catastrophic somewhere: {len(cat_rem)}/16")
