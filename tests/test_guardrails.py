"""Shadow mode, RAF hard stop and rollback (guardrails.Guardrails)."""
from guardrails import BlockReason, Guardrails


def test_shadow_mode_blocks_first_windows():
    g = Guardrails(shadow_mode_windows=3)
    reasons = [g.check({"raf": 0.0})[1] for _ in range(4)]
    assert reasons[:3] == [BlockReason.SHADOW_MODE] * 3
    assert reasons[3] is None


def test_shadow_windows_do_not_trigger_rollback():
    g = Guardrails(shadow_mode_windows=5)
    for _ in range(5):
        g.check({"raf": 0.0})
        assert g.record_reward(-2.0) is False
    blocked, reason = g.check({"raf": 0.0})
    assert not blocked and reason is None


def test_rollback_after_three_bad_windows():
    g = Guardrails(shadow_mode_windows=0)
    triggered = []
    for _ in range(3):
        g.check({"raf": 0.0})
        triggered.append(g.record_reward(-2.0))
    assert triggered == [False, False, True]
    assert g.check({"raf": 0.0}) == (True, BlockReason.ROLLBACK_TRIGGERED)
    assert g.check({"raf": 0.0}) == (False, None)


def test_good_window_resets_rollback_counter():
    g = Guardrails(shadow_mode_windows=0)
    for r in (-2.0, -2.0, 0.5, -2.0, -2.0):
        g.check({"raf": 0.0})
        assert g.record_reward(r) is False


def test_raf_hard_stop():
    g = Guardrails(shadow_mode_windows=0)
    assert g.check({"raf": 2.5}) == (True, BlockReason.RAF_EXCEEDED)
    assert g.check({"raf": 1.5}) == (False, None)


def test_no_guardrails_keeps_only_shadow_mode():
    g = Guardrails(shadow_mode_windows=1, no_guardrails=True)
    assert g.check({"raf": 9.0})[1] == BlockReason.SHADOW_MODE
    assert g.check({"raf": 9.0}) == (False, None)
