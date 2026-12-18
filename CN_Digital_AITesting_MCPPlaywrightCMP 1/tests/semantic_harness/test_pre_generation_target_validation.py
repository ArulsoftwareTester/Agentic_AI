"""Unit tests for Pre-Generation Target Validation Gate.

Tests cover:
  1. _validate_target_in_test_points — True for labels in test_points,
     False for labels not in test_points
  2. Common action button allowlist — New/Save/Edit/Delete/Cancel/OK/...
     bypass validation (universal UI patterns that exist on every form page
     but may be labeled differently in test_points.json)
  3. Fail-open behavior — True for empty page/label, missing test_points,
     page not in test_points
  4. _load_test_points_label_index — caching, case-insensitive labels
  5. flush_re_probe_queue — writes queue to JSON file, no-op when empty
  6. RE_PROBE_QUEUE — shared module-level queue accumulates entries

Context: 18 false cases were polluting the DB because their step targets
(Site Name, Type Filter, Trend, Drill Down, Library Name, TestCase Name)
don't exist in test_points.json. This gate skips them before generation
and logs them to re-probe-queue.json for future census improvement.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Set
from unittest.mock import patch

import pytest

# Ensure scripts/ is on sys.path so semantic_harness can be imported
_CMP_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_CMP_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_CMP_ROOT / "scripts"))

from semantic_harness._60_generator.element_case_builder import (
    _COMMON_ACTION_BUTTONS,
    _load_test_points_label_index,
    _TEST_POINTS_LABEL_INDEX_CACHE,
    _validate_target_in_test_points,
    flush_re_probe_queue,
    RE_PROBE_QUEUE,
)


# ── Test Fixtures ───────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_caches_and_queue():
    """Reset module-level caches and queue before each test for isolation."""
    # Clear the label index cache so each test gets a fresh load
    _TEST_POINTS_LABEL_INDEX_CACHE.clear()
    # Clear the re-probe queue
    RE_PROBE_QUEUE.clear()
    yield
    # Cleanup after test
    _TEST_POINTS_LABEL_INDEX_CACHE.clear()
    RE_PROBE_QUEUE.clear()


def _build_fake_index(index: Dict[str, Set[str]]) -> Any:
    """Patch _load_test_points_label_index to return a fake index."""
    return patch(
        "semantic_harness._60_generator.element_case_builder."
        "_load_test_points_label_index",
        return_value=index,
    )


# ── 1. _validate_target_in_test_points — basic True/False ──────────────────


class TestValidateTargetInTestPoints:
    """Test the core validation helper."""

    def test_label_exists_returns_true(self):
        """Label that exists in test_points (case-insensitive) → True."""
        with _build_fake_index({"Library": {"test case name", "search"}}):
            assert _validate_target_in_test_points("Library", "Test Case Name") is True
            assert _validate_target_in_test_points("Library", "SEARCH") is True
            assert _validate_target_in_test_points("Library", "search") is True

    def test_label_does_not_exist_returns_false(self):
        """Label NOT in test_points for a page that IS in test_points → False."""
        with _build_fake_index({"Library": {"test case name", "search"}}):
            assert _validate_target_in_test_points("Library", "Site Name") is False
            assert _validate_target_in_test_points("Library", "Library Name") is False
            assert _validate_target_in_test_points("Library", "TestCase Name") is False

    def test_case_insensitive_comparison(self):
        """Validation is case-insensitive."""
        with _build_fake_index({"Site": {"create", "edit"}}):
            assert _validate_target_in_test_points("Site", "CREATE") is True
            assert _validate_target_in_test_points("Site", "Edit") is True
            assert _validate_target_in_test_points("Site", "EDIT") is True


# ── 2. Common action button allowlist ───────────────────────────────────────


class TestCommonActionButtonsAllowlist:
    """Common action buttons (New/Save/Edit/...) bypass validation.

    These are universal UI patterns that exist on every form page but may
    be captured in test_points.json with page-specific labels (e.g.,
    "New Library" instead of "New", "Create" instead of "New").
    """

    @pytest.mark.parametrize(
        "label",
        [
            "New", "NEW", "new",
            "Save", "SAVE", "save",
            "Edit", "EDIT", "edit",
            "Delete", "DELETE", "delete",
            "OK", "ok", "Ok",
            "Cancel", "CANCEL", "cancel",
            "Run", "RUN", "run",
            "Abort", "ABORT", "abort",
            "Configure", "CONFIGURE", "configure",
            "Submit", "SUBMIT", "submit",
            "Apply", "APPLY", "apply",
            "Reset", "RESET", "reset",
            "Search", "SEARCH", "search",
            "Refresh", "REFRESH", "refresh",
            "Close", "CLOSE", "close",
            "Confirm", "CONFIRM", "confirm",
            "Add", "ADD", "add",
            "Remove", "REMOVE", "remove",
            "Yes", "YES", "yes",
            "No", "NO", "no",
            "Back", "BACK", "back",
            "Next", "NEXT", "next",
            "Previous", "PREVIOUS", "previous",
            "Finish", "FINISH", "finish",
            "Clear", "CLEAR", "clear",
            "Export", "EXPORT", "export",
            "Import", "IMPORT", "import",
            "Retry", "RETRY", "retry",
            "Retry Failed", "RETRY FAILED", "retry failed",
            "View Report", "VIEW REPORT", "view report",
            "Parallel Run", "PARALLEL RUN", "parallel run",
        ],
    )
    def test_common_action_button_returns_true_even_if_not_in_test_points(
        self, label: str
    ):
        """Common action buttons return True even when NOT in test_points.

        This is the critical fix: without the allowlist, "New" and "Save"
        would return False (because test_points has "New Library"/"Create"
        instead), incorrectly skipping ALL P1/P2/P3 cases.
        """
        # Page IS in test_points, but label is NOT among its labels
        with _build_fake_index({"Library": {"test case name", "search"}}):
            assert _validate_target_in_test_points("Library", label) is True

    def test_common_action_button_returns_true_when_page_not_in_test_points(self):
        """Common action buttons return True even when page not in test_points."""
        with _build_fake_index({"OtherPage": {"some label"}}):
            assert _validate_target_in_test_points("Library", "Save") is True

    def test_non_common_label_still_validated_strictly(self):
        """Labels NOT in the allowlist are still validated strictly."""
        # "Site Name" is NOT a common action button → should be False
        with _build_fake_index({"Site": {"create", "edit"}}):
            assert _validate_target_in_test_points("Site", "Site Name") is False
            assert _validate_target_in_test_points("Site", "Trend") is False
            assert _validate_target_in_test_points("Site", "Drill Down") is False

    def test_allowlist_does_not_cover_specific_form_field_labels(self):
        """The 18 failing labels are NOT in the allowlist (they're form fields)."""
        failing_labels = [
            "Site Name", "Type Filter", "Trend", "Drill Down",
            "Library Name", "TestCase Name",
        ]
        for label in failing_labels:
            assert label.lower().strip() not in _COMMON_ACTION_BUTTONS, (
                f"{label!r} should NOT be in _COMMON_ACTION_BUTTONS — "
                f"it's a specific form field/chart element, not a generic button"
            )


# ── 3. Fail-open behavior ───────────────────────────────────────────────────


class TestFailOpenBehavior:
    """The helper fails open (returns True) when validation can't be performed."""

    def test_empty_page_returns_true(self):
        """Empty page → True (can't validate without page)."""
        with _build_fake_index({"Library": {"test case name"}}):
            assert _validate_target_in_test_points("", "Some Label") is True
            assert _validate_target_in_test_points(None, "Some Label") is True

    def test_empty_label_returns_true(self):
        """Empty label → True (can't validate without label)."""
        with _build_fake_index({"Library": {"test case name"}}):
            assert _validate_target_in_test_points("Library", "") is True
            assert _validate_target_in_test_points("Library", None) is True

    def test_empty_page_and_label_returns_true(self):
        """Both empty → True."""
        with _build_fake_index({"Library": {"test case name"}}):
            assert _validate_target_in_test_points("", "") is True

    def test_test_points_unavailable_returns_true(self):
        """Empty index (test_points.json missing) → True for all labels."""
        with _build_fake_index({}):
            assert _validate_target_in_test_points("Library", "Site Name") is True
            assert _validate_target_in_test_points("AnyPage", "AnyLabel") is True

    def test_page_not_in_test_points_returns_true(self):
        """Page not in test_points → True if label exists on ANY page (global check).
        Updated: validation now checks ALL pages (consistent with mock_runner's
        global element_registry), not just the case's page."""
        with _build_fake_index({"Library": {"test case name"}}):
            # "Site Name" NOT on any page → False (correctly skipped)
            assert _validate_target_in_test_points("Site", "Site Name") is False
            # "Test Case Name" IS on Library page → True (found on another page)
            assert _validate_target_in_test_points("Site", "Test Case Name") is True
            # "UnknownPage" with label not on any page → False
            assert _validate_target_in_test_points("UnknownPage", "Anything") is False


# ── 4. _load_test_points_label_index — caching ──────────────────────────────


class TestLoadTestPointsLabelIndex:
    """Test the label index loader and cache."""

    def test_returns_dict(self):
        """Loader returns a dict (may be empty if test_points.json missing)."""
        _TEST_POINTS_LABEL_INDEX_CACHE.clear()
        index = _load_test_points_label_index("testing_coworker")
        assert isinstance(index, dict)
        # If test_points.json exists, Library should be in the index
        # (testing_coworker project has Library page with 39 labels)
        if index:
            assert "Library" in index
            assert isinstance(index["Library"], set)
            assert len(index["Library"]) > 0

    def test_cache_returns_same_object(self):
        """Second call returns the cached object (same identity)."""
        _TEST_POINTS_LABEL_INDEX_CACHE.clear()
        idx1 = _load_test_points_label_index("testing_coworker")
        idx2 = _load_test_points_label_index("testing_coworker")
        assert idx1 is idx2  # same object from cache

    def test_labels_are_lowercase(self):
        """Labels in the index are lowercase (case-insensitive comparison)."""
        _TEST_POINTS_LABEL_INDEX_CACHE.clear()
        index = _load_test_points_label_index("testing_coworker")
        if index:
            for page, labels in index.items():
                for label in labels:
                    assert label == label.lower().strip(), (
                        f"Label {label!r} on page {page!r} should be lowercase"
                    )


# ── 5. flush_re_probe_queue ─────────────────────────────────────────────────


class TestFlushReProbeQueue:
    """Test the queue flush function."""

    def test_empty_queue_is_noop(self, tmp_path: Path):
        """Empty queue → no file written."""
        output = tmp_path / "re-probe-queue.json"
        assert not RE_PROBE_QUEUE
        flush_re_probe_queue(output)
        assert not output.exists()  # no file written when queue is empty

    def test_writes_queue_to_json(self, tmp_path: Path):
        """Non-empty queue → writes pretty-printed JSON."""
        output = tmp_path / "re-probe-queue.json"
        RE_PROBE_QUEUE.append({
            "page": "Site",
            "label": "Site Name",
            "scenario_id": "P1",
            "reason": "target_not_in_test_points",
        })
        RE_PROBE_QUEUE.append({
            "page": "Library",
            "label": "Library Name",
            "scenario_id": "N-Library-TestCase-P50",
            "reason": "target_not_in_test_points",
        })
        flush_re_probe_queue(output)
        assert output.exists()
        data = json.loads(output.read_text(encoding="utf-8"))
        assert len(data) == 2
        assert data[0]["page"] == "Site"
        assert data[0]["label"] == "Site Name"
        assert data[0]["reason"] == "target_not_in_test_points"
        assert data[1]["page"] == "Library"
        assert data[1]["label"] == "Library Name"

    def test_queue_not_cleared_after_flush(self, tmp_path: Path):
        """Queue is NOT cleared after flush (accumulates across generators)."""
        output = tmp_path / "re-probe-queue.json"
        RE_PROBE_QUEUE.append({
            "page": "Site", "label": "Site Name",
            "scenario_id": "P1", "reason": "target_not_in_test_points",
        })
        flush_re_probe_queue(output)
        assert len(RE_PROBE_QUEUE) == 1  # still there

    def test_creates_parent_directory(self, tmp_path: Path):
        """Creates parent directory if it doesn't exist."""
        output = tmp_path / "deeply" / "nested" / "re-probe-queue.json"
        RE_PROBE_QUEUE.append({
            "page": "Site", "label": "Site Name",
            "scenario_id": "P1", "reason": "target_not_in_test_points",
        })
        flush_re_probe_queue(output)
        assert output.exists()

    def test_json_is_pretty_printed(self, tmp_path: Path):
        """Output JSON is pretty-printed (indent=2, ensure_ascii=False)."""
        output = tmp_path / "re-probe-queue.json"
        RE_PROBE_QUEUE.append({
            "page": "Site", "label": "Site Name",
            "scenario_id": "P1", "reason": "target_not_in_test_points",
        })
        flush_re_probe_queue(output)
        content = output.read_text(encoding="utf-8")
        # Pretty-printed JSON has newlines and indentation
        assert "\n" in content
        assert '  "' in content  # 2-space indent


# ── 6. RE_PROBE_QUEUE — shared module-level queue ───────────────────────────


class TestReProbeQueue:
    """Test the shared module-level queue."""

    def test_queue_is_list(self):
        """RE_PROBE_QUEUE is a list."""
        assert isinstance(RE_PROBE_QUEUE, list)

    def test_queue_accumulates_entries(self):
        """Queue accumulates entries from multiple appends."""
        RE_PROBE_QUEUE.append({"page": "A", "label": "X", "scenario_id": "1"})
        RE_PROBE_QUEUE.append({"page": "B", "label": "Y", "scenario_id": "2"})
        assert len(RE_PROBE_QUEUE) == 2

    def test_queue_entry_format(self):
        """Each entry has the required {page, label, scenario_id, reason} format."""
        RE_PROBE_QUEUE.append({
            "page": "Site",
            "label": "Site Name",
            "scenario_id": "P1",
            "reason": "target_not_in_test_points",
        })
        entry = RE_PROBE_QUEUE[0]
        assert "page" in entry
        assert "label" in entry
        assert "scenario_id" in entry
        assert "reason" in entry


# ── 7. Integration: 18 failing labels from spec ─────────────────────────────


class TestKnownFailingLabels:
    """Integration test: the 18 labels mentioned in the spec are detected.

    These labels are known to NOT exist in test_points.json and should be
    caught by the validation gate. They are specific form field labels or
    chart elements — NOT common action buttons.
    """

    KNOWN_FAILING_LABELS = [
        ("Site", "Site Name"),
        ("CapabilityInsights", "Trend"),
        ("CapabilityInsights", "Drill Down"),
        ("Library", "Library Name"),
        ("Library", "TestCase Name"),
        ("Site", "Type Filter"),
    ]

    def test_all_failing_labels_not_in_common_buttons(self):
        """None of the 18 failing labels are common action buttons."""
        for _page, label in self.KNOWN_FAILING_LABELS:
            assert label.lower().strip() not in _COMMON_ACTION_BUTTONS, (
                f"{label!r} should NOT be a common action button"
            )

    def test_failing_labels_return_false_with_real_test_points(self):
        """Failing labels return False when validated against real test_points.

        Uses the actual test_points.json from the testing_coworker project.
        If test_points.json is not available, this test is skipped (fail-open).
        """
        _TEST_POINTS_LABEL_INDEX_CACHE.clear()
        index = _load_test_points_label_index("testing_coworker")
        if not index:
            pytest.skip("test_points.json not available — skipping integration test")

        for page, label in self.KNOWN_FAILING_LABELS:
            result = _validate_target_in_test_points(page, label)
            # If the page is in test_points, the label should return False
            if page in index:
                assert result is False, (
                    f"Expected False for ({page!r}, {label!r}) — "
                    f"this is a known failing label that should be caught by the gate"
                )


# ── 8. Regression guard: common buttons don't break strict validation ──────


class TestRegressionGuard:
    """Regression guard: the allowlist fix doesn't weaken strict validation.

    After adding the common action button allowlist, we must verify that:
    1. Common buttons (New/Save/Edit) → True (the fix)
    2. Specific form fields (Site Name/Trend) → still False (no regression)
    3. Real test_points labels (Test Case Name/Search) → still True
    """

    def test_common_buttons_true_and_specific_labels_false(self):
        """Both conditions hold simultaneously in the same index."""
        with _build_fake_index({
            "Library": {"test case name", "search", "reset"},
            "Site": {"create", "edit", "refresh"},
        }):
            # Common buttons → True (allowlist)
            assert _validate_target_in_test_points("Library", "New") is True
            assert _validate_target_in_test_points("Library", "Save") is True
            assert _validate_target_in_test_points("Site", "New") is True
            assert _validate_target_in_test_points("Site", "Save") is True

            # Specific form fields NOT in test_points → False (strict)
            assert _validate_target_in_test_points("Library", "Library Name") is False
            assert _validate_target_in_test_points("Library", "TestCase Name") is False
            assert _validate_target_in_test_points("Site", "Site Name") is False
            assert _validate_target_in_test_points("Site", "Trend") is False

            # Real test_points labels → True
            assert _validate_target_in_test_points("Library", "Test Case Name") is True
            assert _validate_target_in_test_points("Library", "Search") is True
            assert _validate_target_in_test_points("Site", "Create") is True
            assert _validate_target_in_test_points("Site", "Refresh") is True
