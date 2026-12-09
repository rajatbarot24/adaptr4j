"""Reward function (main.compute_reward)."""
import pytest

from main import compute_reward


def m(p99, err=0.0, raf=0.0):
    return {"p99_ms": p99, "error_rate": err, "raf": raf}


def test_slo_breach_scores_minus_two():
    assert compute_reward(m(501)) == -2.0
    assert compute_reward(m(5000, err=0.5)) == -2.0


def test_fast_and_error_free_is_close_to_one():
    assert compute_reward(m(5)) == pytest.approx(0.99)


def test_error_at_slo_costs_one_full_point():
    assert compute_reward(m(100, err=0.05)) == pytest.approx(0.8 - 1.0)


def test_reward_is_bounded_below_by_minus_two():
    # A breaker rejecting every request: fast (p99 ~ 1 ms) but 100 % errors.
    # Before the bounded reward this scored about -19.
    assert compute_reward(m(1, err=1.0)) == -2.0


def test_raf_penalty_only_above_one():
    base = compute_reward(m(100))
    assert compute_reward(m(100, raf=0.9)) == pytest.approx(base)
    assert compute_reward(m(100, raf=2.0)) == pytest.approx(base - 0.5)


def test_monotone_in_latency_and_errors():
    assert compute_reward(m(100)) > compute_reward(m(300))
    assert compute_reward(m(100, err=0.01)) > compute_reward(m(100, err=0.02))
