"""Baseline strategies (baseline_runner)."""
from pathlib import Path

import pytest

import baseline_runner as br
from main import compute_reward
from policy_menu import load_menu

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def menu():
    return load_menu(str(ROOT / "policy-menu.yml"))


def ids(menu, strategy, n):
    return [menu[strategy.select(None, len(menu))[0]].id for _ in range(n)]


def test_static_by_id(menu):
    assert set(ids(menu, br._build_strategy("static:p24", menu), 5)) == {"p24"}
    assert set(ids(menu, br._build_strategy("static-p01", menu), 5)) == {"p01"}


def test_sweep_visits_every_policy_in_order(menu):
    s = br._build_strategy("sweep", menu, sweep_per_policy=2)
    order = ids(menu, s, 2 * len(menu))
    assert order[:4] == ["p01", "p01", "p02", "p02"]
    assert len(set(order)) == len(menu)


def test_ucb1_tries_each_arm_once_first(menu):
    s = br._build_strategy("ucb1", menu)
    first = []
    for _ in range(len(menu)):
        a, _ = s.select(None, len(menu))
        s.update(a, 0.0)
        first.append(a)
    assert sorted(first) == list(range(len(menu)))


def test_rule_escalates_and_relaxes(menu):
    s = br._build_strategy("rule", menu)
    bad = {"p99_ms": 1300, "error_rate": 0.04, "raf": 0.6}
    calm = {"p99_ms": 100, "error_rate": 0.001, "raf": 0.0}
    seq = []
    for obs in [bad, bad, calm, calm, calm]:
        s.observe(obs)
        seq.append(menu[s.select(None, 0)[0]].id)
    assert seq == ["p04", "p12", "p12", "p12", "p04"]


def test_baselines_use_the_engine_reward():
    metrics = {"p99_ms": 120, "error_rate": 0.01, "raf": 0.0}
    assert br._compute_reward(metrics) == pytest.approx(round(compute_reward(metrics), 4))


def test_unknown_strategy_rejected(menu):
    with pytest.raises(ValueError):
        br._build_strategy("does-not-exist", menu)
