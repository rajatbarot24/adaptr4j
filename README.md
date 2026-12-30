# AdaptR4j — safe online adaptation of Resilience4j policies

[![arXiv](https://img.shields.io/badge/arXiv-2611.32015-b31b1b.svg)](https://arxiv.org/abs/2611.32015)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24991196.svg)](https://doi.org/10.5281/zenodo.24991196)

AdaptR4j changes **Resilience4j** CircuitBreaker / Retry / Bulkhead settings **at runtime** in a
Spring Boot 3 service and lets a **bandit** pick among complete policies from live Prometheus
metrics. This repository contains the code, the experiment harness, **all raw experiment data**,
and the scripts that produce every number in the accompanying paper.

> **Paper (preprint):** R. M. Barot and A. S. Borkhatariya, *When Online Adaptation of Resilience
> Policies Hurts: Safe Exploration and Measurement Pitfalls in Resilience4j*,
> [arXiv:2611.32015](https://arxiv.org/abs/2611.32015), 2026.

## Key findings

1. **Naive online adaptation can be worse than doing nothing.** A LinUCB bandit over a 30-policy
   menu lost to the production-default policy in three of four winnable fault scenarios, because
   exploration kept applying circuit breakers that rejected almost all traffic.
2. **Two simple safeguards fix it.** A *safe policy menu* (no breaker stricter than the latency SLO)
   plus *safe exploration* with a bounded reward beat the default in every winnable scenario
   (p < 0.05, 3 runs each, SD ≤ 0.023). The safe design also improves a 3-service fan-out and,
   after a fault-regime shift, beats the policy tuned for the earlier regime.
3. **The safe menu matters more than the learner.** With the same safe menu, a context-free UCB1
   bandit *without* safe exploration loses to AdaptR4j in every run of three scenarios, but
   AdaptR4j *without its context features* does not lose consistently. A plain
   **explore-then-commit** controller (try each safe policy once, keep the best) does as well or
   better under steady faults, but after a fault shift it keeps a policy that misses the latency
   SLO in every window, while AdaptR4j adapts.
4. **Measurement can invert conclusions.** Our first harness reported p99 ≈ 140 ms and 0.1 % errors
   while **94.5 % of user requests failed**. See [How measurement fooled us](#how-measurement-fooled-us).

| Scenario | AdaptR4j (safe), 3 runs | Default p01, 3 runs | Best fixed policy, 3 runs | UCB1, safe menu, 3 runs | Explore-then-commit, 3 runs | Naive design |
|---|---|---|---|---|---|---|
| S1 moderate (50 ms, 4 %) | **+0.257 ± 0.003** | −2.000 | +0.518 | +0.045 | +0.226 | +0.441 |
| S2 severe (200 ms, 10 %) | **−1.712 ± 0.021** | −2.000 | −1.447 | −1.833 | −1.546 | −1.906 |
| S3 pure latency (500 ms) | −2.000 | −2.000 | −2.000 | – | – | −2.000 |
| S4 error storm (30 %) | **−0.365 ± 0.008** | −2.000 | +0.246 | −0.531 | −0.125 | −1.048 |
| S5 latency spikes (0↔500 ms) | **−0.616 ± 0.023** | −0.803 | −0.790 | −0.789 | −0.669 | −0.802 |
| N1 dropped connections (Toxiproxy) | **+0.171 ± 0.028** | −2.000 (1 run) | +0.468 (1 run) | – | +0.143 (1 run) | – |
| N2 stalled requests (Toxiproxy) | **−0.334 ± 0.073** | −2.000 (1 run) | +0.120 (1 run) | – | −0.229 (1 run) | – |

Mean reward per one-minute window, windows 6–80 (higher is better; −2 = latency SLO missed in every
window). S3 cannot be won by any policy. Full tables with user-visible failure rates in the paper.

> **Correction (Dec 2026).** Earlier versions of the analysis scripts (v1.0.0 of this repository and
> arXiv v1) excluded every window flagged `blocked`. That also dropped AdaptR4j's rollback windows
> (`ROLLBACK_TRIGGERED`, e.g. 24 of 80 windows in S2), which the baselines never have, and so
> favored AdaptR4j. The scripts now exclude only the five shadow-mode windows
> (`block_reason == "SHADOW_MODE"`); all numbers above use the corrected rule.

![Reward over time in S4 and S5](paper/figures/fig_timeline_preview.png)

## How measurement fooled us

| Harness | Scenario | p99 the controller saw | errors it saw | users who failed |
|---|---|---|---|---|
| original | S1 | 138 ms | 0.10 % | **94.5 %** |
| original | S2 | 106 ms | 0.06 % | **97.4 %** |
| fixed | S1 | 280 ms | 0.12 % | 0.1 % |

Two bugs combined:

1. **Unit mismatch.** The policy menu expresses circuit-breaker thresholds as fractions (`0.50`);
   Resilience4j expects percent (`50`). Every breaker ran with a 0.2–0.8 % threshold and opened on
   the first error. (Fixed in `PolicyReferenceHolder.asPercent`.)
2. **Invisible rejections.** Latency and errors were measured inside the resilience chain, so calls
   rejected by an open breaker were never counted as errors and their ~0 ms durations pulled p99
   down. Now latency is measured at the edge and every exception the caller sees counts as an error
   (`DownstreamClient`, `adaptr4j_downstream_rejected_total{reason}`).

Smaller defects: non-standard decorator order (bulkhead held through retry back-off), retries of
the library's own rejections, a Locust `LoadTestShape` that silently overrode `--users`, and a
rollback that counted shadow-mode windows.

**Checks we recommend:** measure at the outermost layer the user sees; cross-check controller
metrics against the load generator every run; read back the live configuration
(`/actuator/circuitbreakers`) after each change; treat results that look too good as a bug.

## Repository layout

| Path | Contents |
|---|---|
| `service-a/` | Edge service: `PolicyReferenceHolder` (atomic policy swap), `DownstreamClient`, `POST /policy` |
| `service-b/`, `service-c/` | Fault-injectable downstream services (`POST /api/fault?latencyMs=&errorRate=`) |
| `main.py`, `bandit.py`, `guardrails.py`, `metrics_client.py` | Policy engine (LinUCB, `--safe-explore`, guardrails, Prometheus queries) |
| `baseline_runner.py` | Baselines: `static-p01`, `static:<id>`, `sweep`, `random`, `ucb1`, `rule`, `etc` (explore-then-commit) |
| `policy-menu.yml`, `policy-menu-safe.yml` | Full 30-policy menu and the 14-policy safe menu |
| `locust/workloads.py` | Load profiles (W1 = 10 users, W2 = 50 users, W3 = 200 users) |
| `scripts/run_v2_queue.ps1` | Runs every experiment (`-variant v2` naive, `v3` safe design, `v4`–`v9` journal runs); resumable |
| `scripts/configure-toxiproxy.py` | Creates the Toxiproxy proxy between Service A and B and sets its toxics (`--toxic type:stream:toxicity[:k=v,...]`) for the network-fault scenarios N1/N2 |
| `scripts/watchdog_v2.ps1` | Optional health checks and backups during long runs |
| `scripts/host_monitor.ps1` | Logs machine CPU and memory every 10 s during a queue (started automatically by `-variant v5`) |
| `bench/` | Micro-benchmark of the per-call and per-swap overhead of `PolicyReferenceHolder` (`run_bench.ps1`) |
| `logs/v2/` … `logs/v6/` | **Raw data**: per-window decision logs (`decisions-*.jsonl`) and Locust results. `v4`: held-out scenarios S9–S11, W1/W3 load levels, sensitivity runs. `v5`: fan-out, drift and W3 replications, explore-then-commit in S1/S2/S4/S5, host CPU/memory (`host.csv`). `v6`: explore-then-commit under the drift. `v7`: replications 2 and 3 of the default p01 and the best fixed policy in S1/S2/S4/S5. `v9`: network-fault scenarios N1 (dropped connections) and N2 (stalled requests) injected with Toxiproxy; `v9cal`: their calibration runs, including the two discarded N2 calibrations (`first_N2_2s_timeout/`, `second_N2_250ms_timeout/`) |
| `analysis/` | Scripts that produce every number and figure in the paper |
| `paper/` | Paper sources |

## Reproducing the numbers from the published data

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows; use .venv/bin on Linux/macOS
python analysis/v3_final.py      # main results table, block-bootstrap p-values
python analysis/v3_extra.py      # convergence, latency, user-visible failure rates
python analysis/sweep_table.py   # per-policy outcomes per scenario (safe-menu rule)
python analysis/v3_strengthen.py # AdaptR4j vs UCB1 (3 runs each), fan-out, drift
python analysis/v4_results.py    # held-out scenarios, load levels W1/W3, sensitivity (journal version)
python analysis/v5_results.py    # fan-out/drift/W3 replications, explore-then-commit, host resources
python analysis/v7_results.py    # default and best fixed policy, three runs each, vs AdaptR4j
python analysis/v7_robustness.py # all S1/S2/S4/S5 runs re-scored with two alternative rewards
python analysis/v9_results.py    # network faults N1/N2: predictions P1-P3 (analysis/v9_predictions.md)
python analysis/v9_calibrate.py logs/v9cal   # N1/N2 calibration windows
python analysis/fig_v3.py        # timeline figure
python analysis/fig_sweep.py     # sweep heatmap figure
```

Overhead benchmark (needs JDK 21 and the Resilience4j jars, i.e. one `mvn package` first):
`powershell -ExecutionPolicy Bypass -File bench\run_bench.ps1`.

## Re-running the experiments

Requirements: Java 21 + Maven, Python 3.12, Prometheus 2.52 (on `PATH` or `PROMETHEUS_EXE`),
optionally Toxiproxy (`TOXIPROXY_EXE`). Scripts are PowerShell (Windows); each job starts fresh
services, so allow about 85 minutes per 80-window run.

```powershell
mvn -q package -DskipTests                       # builds service-a/b/c
python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\run_v2_queue.ps1 -variant v3   # safe design
powershell -ExecutionPolicy Bypass -File scripts\run_v2_queue.ps1 -variant v4   # validation runs (~37 h)
powershell -ExecutionPolicy Bypass -File scripts\run_v2_queue.ps1 -variant v5   # replications, explore-then-commit (~31 h)
powershell -ExecutionPolicy Bypass -File scripts\run_v2_queue.ps1 -variant v6   # explore-then-commit under drift (~8 h)
powershell -ExecutionPolicy Bypass -File scripts\run_v2_queue.ps1 -variant v7   # baseline replications (~22 h)
powershell -ExecutionPolicy Bypass -File scripts\run_v2_queue.ps1 -variant v9   # network faults N1/N2, needs Toxiproxy 2.9 (~19 h)
powershell -ExecutionPolicy Bypass -File scripts\watchdog_v2.ps1 -dir v3        # optional, 2nd window
```

Notes from our own runs: keep the machine on AC power and prevent sleep/updates; on an 8 GB laptop,
close browsers (the services and Locust need about 2 GB of free memory).

## Limitations

Single machine, synthetic faults, two- or three-service topology, at most 200 simulated users;
the default and the best fixed policy run three times in S1/S2/S4/S5, other fixed-policy baselines
once. The safe-menu rule was derived from the S1–S5 sweeps; the v4 runs test it on three held-out
scenarios (S9–S11) and the v9 runs on two network-level faults (N1, N2). Toxiproxy runs on the same
machine, so N1/N2 change how faults reach Resilience4j, not the network itself; they also use a
per-attempt client timeout in Service A (`--downstream.timeout-ms`, off by default) and set Service B
to close each connection after one request. In our sweeps one fixed policy (p24) was best or nearly
best in nine of ten scenarios, and AdaptR4j does not beat the best fixed policy chosen in hindsight. The host was far from saturated (mean CPU 5.7 % at 50 users, 21.9 % at 200 users;
`logs/v5/host.csv`). See the paper's discussion and threats to validity.

## Citation

If you use AdaptR4j, its data, or the measurement checklist, please cite:

```bibtex
@misc{barot2026adaptr4j,
  title         = {When Online Adaptation of Resilience Policies Hurts: Safe Exploration
                   and Measurement Pitfalls in Resilience4j},
  author        = {Barot, Rajat M. and Borkhatariya, Arjun S.},
  year          = {2026},
  eprint        = {2611.32015},
  archivePrefix = {arXiv},
  doi           = {10.48550/arXiv.2611.32015},
  url           = {https://arxiv.org/abs/2611.32015}
}
```

## License

MIT — see [LICENSE](LICENSE).
