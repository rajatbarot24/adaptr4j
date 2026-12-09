"""Prometheus client (no network) and the JSONL decision logger."""
import numpy as np

from action_logger import ActionLogger, load_decisions
from guardrails import BlockReason
from metrics_client import MetricsClient, _build_queries


def test_queries_measure_at_the_edge():
    # Latency must come from the edge request the user made, not the downstream call:
    # downstream timers cannot see queueing or rejections inside Service A.
    q = _build_queries("/api/checkout")
    assert 'http_server_requests_seconds_bucket{uri="/api/checkout"}' in q["p99_ms"]
    assert "adaptr4j_downstream_error_total" in q["error_rate"]


def test_fetch_uses_safe_defaults_when_prometheus_is_down(monkeypatch):
    c = MetricsClient("http://127.0.0.1:1")
    monkeypatch.setattr(c, "_query", lambda _q: None)
    m = c.fetch()
    assert m == {"p99_ms": 0.0, "p50_ms": 0.0, "error_rate": 0.0, "raf": 1.0,
                 "cb_open": 0.0, "throughput_rps": 0.0}


def test_context_vector_is_normalised():
    c = MetricsClient()
    v = c.to_context_vector({"p99_ms": 250, "p50_ms": 50, "error_rate": 0.1, "raf": 9.0,
                             "cb_open": 1.0, "throughput_rps": 500})
    assert v.shape == (6,)
    assert np.allclose(v, [0.5, 0.1, 0.1, 1.0, 1.0, 1.0])


def test_logger_round_trip_and_nan_sanitising(tmp_path):
    path = tmp_path / "d.jsonl"
    with ActionLogger(str(path)) as lg:
        lg.log_decision(window=1, context=np.zeros(6), action=2, policy_id="p03",
                        metrics_before={"p99_ms": float("nan")}, metrics_after={"p99_ms": 12.0},
                        reward=0.5, blocked=True, block_reason=BlockReason.SHADOW_MODE,
                        rollback=False, ucb_scores=np.array([0.1, -1e9, 0.3]))
    rec = load_decisions(str(path))[0]
    assert rec["policy_id"] == "p03"
    assert rec["metrics_before"]["p99_ms"] is None
    assert rec["block_reason"] == "SHADOW_MODE"
    assert rec["ucb_scores"][1] == -1e9
