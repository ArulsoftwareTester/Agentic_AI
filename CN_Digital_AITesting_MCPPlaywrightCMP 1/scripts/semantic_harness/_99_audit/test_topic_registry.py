"""Tests for the P-Fix-Topic registry catalog.

Asserts every TOPICS entry has valid, non-empty fields, that status/severity
are from the allowed enums, disabled entries carry a rationale, and topic_ids
are unique.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Ensure scripts/ is on sys.path so `semantic_harness` is importable
# (mirrors the sys.path trick used by sibling _run_check13_quick.py etc.).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_harness._99_audit.topic_registry import TOPICS, TopicEntry  # noqa: E402

VALID_STATUSES = {"active", "disabled"}
VALID_SEVERITIES = {"error", "warn", "info"}
REQUIRED_NONEMPTY_FIELDS = [
    "topic_id",
    "name",
    "severity",
    "status",
    "source_file",
    "line_range",
    "fix_summary",
]


def test_topics_list_nonempty():
    assert len(TOPICS) > 0, "TOPICS registry is empty"


def test_all_entries_are_topic_entry_instances():
    for t in TOPICS:
        assert isinstance(t, TopicEntry), f"{t!r} is not a TopicEntry"


def test_all_entries_have_nonempty_required_fields():
    for t in TOPICS:
        for field_name in REQUIRED_NONEMPTY_FIELDS:
            val = getattr(t, field_name)
            assert val is not None and val != "", (
                f"{t.topic_id}.{field_name} is empty/None"
            )


def test_status_values():
    for t in TOPICS:
        assert t.status in VALID_STATUSES, (
            f"{t.topic_id}: status={t.status!r} not in {VALID_STATUSES}"
        )


def test_severity_values():
    for t in TOPICS:
        assert t.severity in VALID_SEVERITIES, (
            f"{t.topic_id}: severity={t.severity!r} not in {VALID_SEVERITIES}"
        )


def test_disabled_entries_have_nonempty_rationale():
    for t in TOPICS:
        if t.status == "disabled":
            assert t.disabled_rationale is not None and t.disabled_rationale != "", (
                f"{t.topic_id}: status=disabled but disabled_rationale is empty"
            )


def test_active_entries_verification_test():
    """Active entries have a verification_test; may be None for newly-added."""
    for t in TOPICS:
        if t.status == "active":
            assert t.verification_test is None or t.verification_test != "", (
                f"{t.topic_id}: verification_test is an empty string"
            )


def test_topic_ids_unique():
    ids = [t.topic_id for t in TOPICS]
    assert len(ids) == len(set(ids)), f"Duplicate topic_ids: {ids}"


def test_at_least_one_disabled_entry_exists():
    """The audit confirmed Topic8-P2 is disabled — verify it is catalogued."""
    disabled = [t for t in TOPICS if t.status == "disabled"]
    assert len(disabled) >= 1, "Expected at least one disabled entry (Topic8-P2)"


def test_expected_topic_ids_present():
    """Verify all expected topic_ids from the spec are in the registry."""
    expected = {
        "TopicL",
        "Topic3",
        "Topic4",
        "Topic5",
        "Topic6",
        "Topic7",
        "Topic9",
        "Topic10",
        "Topic11",
        "Topic11-CacheCollision",
        "Topic8-P1",
        "Topic8-P2",
        "Topic8-P3",
        "Topic8-P16",
    }
    actual = {t.topic_id for t in TOPICS}
    missing = expected - actual
    assert not missing, f"Missing topic_ids: {missing}"


def test_topic8_p2_is_disabled():
    p2 = next((t for t in TOPICS if t.topic_id == "Topic8-P2"), None)
    assert p2 is not None, "Topic8-P2 entry not found"
    assert p2.status == "disabled", f"Topic8-P2 status={p2.status!r} (expected 'disabled')"


def test_topic8_p3_is_active():
    p3 = next((t for t in TOPICS if t.topic_id == "Topic8-P3"), None)
    assert p3 is not None, "Topic8-P3 entry not found"
    assert p3.status == "active", f"Topic8-P3 status={p3.status!r} (expected 'active')"
