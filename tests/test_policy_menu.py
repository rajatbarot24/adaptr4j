"""Policy menus and the engine <-> Service A wire format."""
import re
from pathlib import Path

import pytest

from policy_menu import load_menu

ROOT = Path(__file__).resolve().parent.parent
JAVA_POLICY = ROOT / "service-a/src/main/java/com/adaptr4j/servicea/resilience/PolicyConfig.java"


@pytest.fixture(scope="module")
def full():
    return load_menu(str(ROOT / "policy-menu.yml"))


@pytest.fixture(scope="module")
def safe():
    return load_menu(str(ROOT / "policy-menu-safe.yml"))


def test_menu_sizes(full, safe):
    assert len(full) == 30
    assert len(safe) == 14


def test_ids_unique(full):
    assert len({p.id for p in full}) == len(full)


def test_safe_menu_follows_rule(safe):
    for p in safe:
        assert p.cb_failure_rate_threshold >= 0.45, p.id
        assert p.cb_slow_call_duration_ms > 500, p.id


def test_safe_menu_is_exactly_the_rule_applied_to_full_menu(full, safe):
    expected = [p.id for p in full
                if p.cb_failure_rate_threshold >= 0.45 and p.cb_slow_call_duration_ms > 500]
    assert [p.id for p in safe] == expected


def test_default_policy_first(full, safe):
    # Rollback falls back to index 0 before anything has been tried.
    assert full[0].id == "p01" and safe[0].id == "p01"


def test_thresholds_are_fractions(full):
    # Service A converts fractions to the percent Resilience4j expects (asPercent);
    # the menu must therefore stay in (0, 1].
    for p in full:
        assert 0 < p.cb_failure_rate_threshold <= 1.0
        assert 0 < p.cb_slow_call_rate_threshold <= 1.0


def test_payload_matches_java_policy_record(full):
    """Every JSON field sent to POST /policy must exist in Service A's PolicyConfig record."""
    src = JAVA_POLICY.read_text(encoding="utf-8")
    record = src[src.index("record PolicyConfig("): src.index(") {")]
    java_fields = set(re.findall(r"\b(?:String|int|float|double|boolean)\s+(\w+)", record))
    assert set(full[0].to_api_payload()) == java_fields
