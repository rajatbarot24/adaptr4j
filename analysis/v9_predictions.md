# Network-fault scenarios N1 and N2: predictions stated before any run (27 December 2026)

The safe-menu rule (CB failure-rate threshold >= 45 % and slow-call duration > 500 ms) was derived from
the S1-S5 sweeps and tested on S9-S11, which share S1-S5's fault mechanism (Service B sleeps or returns
HTTP 500). N1 and N2 inject faults in the network between Service A and Service B with Toxiproxy, so
the failures reach Resilience4j as I/O exceptions and client timeouts instead of HTTP 500 responses.

- N1 dropped connections: 20 +- 10 ms latency; 10 % of connections cut mid-response (fast I/O error).
- N2 stalled requests: 50 +- 25 ms latency; 7 % of requests never reach Service B (200 ms client
  timeout). The first N2 calibration (100 +- 50 ms, 2 s timeout) gave every tested policy a p99 of
  2.5-2.8 s, because no menu setting can shorten a stalled attempt. The second (50 +- 25 ms, 250 ms
  timeout) gave p01 a p99 of 889 ms and p24 a p99 of 463-510 ms, on the 500 ms step of the reward, so
  the comparison would have measured noise around the step. Both changes were made for these reasons
  only, before any sweep or AdaptR4j run; the earlier calibration logs are kept in
  logs/v9cal/first_N2_2s_timeout and logs/v9cal/second_N2_250ms_timeout.

Predictions, to be checked with the full-menu sweeps and runs of `run_v2_queue.ps1 -variant v9`:

- **P1** No policy kept by the safe-menu rule is catastrophic (> 50 % user-visible errors over its
  sweep windows) in N1 or N2.
- **P2** The best fixed policy of each scenario (highest mean sweep reward) is in the safe menu.
- **P3** AdaptR4j's safe design beats the default p01 by mean reward in both scenarios (block bootstrap,
  p < 0.05 for each run).

The calibration runs (`-variant v9cal`) use only p01 and p24 and serve to check the injected fault
rates; they are not used to choose between policies.
