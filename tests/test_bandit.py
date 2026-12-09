"""LinUCB bandit, safe exploration and rollback target (bandit.LinUCBBandit)."""
import json

import numpy as np

from bandit import LinUCBBandit

X = np.array([0.5, 0.2, 0.0, 0.0, 0.0, 0.3])


def test_pulled_arm_loses_exploration_bonus():
    # With no reward signal, pulling an arm shrinks its confidence width, so LinUCB
    # moves on to an untried arm. (With a high reward it may legitimately stay.)
    b = LinUCBBandit(n_actions=3, n_features=6)
    seen = set()
    for _ in range(3):
        a, _ = b.select_action(X)
        seen.add(a)
        b.update(a, X, 0.0)
    assert seen == {0, 1, 2}


def test_converges_to_best_arm():
    rng = np.random.default_rng(0)
    means = [0.1, 0.8, 0.3]
    b = LinUCBBandit(n_actions=3, n_features=6, alpha=0.5)
    picks = []
    for _ in range(200):
        a, _ = b.select_action(X)
        b.update(a, X, means[a] + rng.normal(0, 0.05))
        picks.append(a)
    assert picks[-50:].count(1) > 40


def test_safe_exploration_excludes_far_worse_arm():
    b = LinUCBBandit(n_actions=4, n_features=6, safe_explore=True)
    for a, r in [(0, 0.5), (1, -2.0), (2, 0.4), (3, -0.3)]:
        b.update(a, X, r)
    assert 1 not in b.eligible()
    assert {0, 2, 3} <= set(b.eligible())
    a, scores = b.select_action(X)
    assert a != 1


def test_excluded_arm_is_readmitted_after_rest():
    b = LinUCBBandit(n_actions=2, n_features=6, safe_explore=True, readmit_after=30)
    b.update(0, X, 0.5)
    b.update(1, X, -2.0)
    assert 1 not in b.eligible()
    for _ in range(30):
        b.update(0, X, 0.5)
    assert 1 in b.eligible()


def test_without_safe_exploration_all_arms_are_eligible():
    b = LinUCBBandit(n_actions=3, n_features=6)
    b.update(0, X, -2.0)
    assert b.eligible() == [0, 1, 2]


def test_best_known_is_rollback_target():
    b = LinUCBBandit(n_actions=4, n_features=6, safe_explore=True)
    assert b.best_known() is None
    for a, r in [(0, -2.0), (1, 0.3), (2, 0.15), (3, -2.0)]:
        b.update(a, X, r)
    assert b.best_known() == 1


def test_scores_are_json_serialisable():
    # Excluded arms must not get -inf: the decision log is strict JSON.
    b = LinUCBBandit(n_actions=3, n_features=6, safe_explore=True)
    b.update(0, X, 0.5)
    b.update(1, X, -2.0)
    _, scores = b.select_action(X)
    json.dumps(scores.tolist(), allow_nan=False)
    assert np.isfinite(scores).all()


def test_state_dict_round_trip():
    b = LinUCBBandit(n_actions=2, n_features=6)
    b.update(1, X, 0.7)
    c = LinUCBBandit(n_actions=2, n_features=6)
    c.load_state_dict(b.state_dict())
    assert np.allclose(b.select_action(X)[1], c.select_action(X)[1])
