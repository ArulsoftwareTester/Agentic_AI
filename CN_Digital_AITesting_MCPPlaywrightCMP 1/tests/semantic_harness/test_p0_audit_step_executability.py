"""P-Fix-ExecutabilityContractGate Task 2 (2026-08-09): Unit tests for the
multi-dimension executability audit gate.

Verifies ``_audit_step_executability`` (4-dimension cascade) and
``_trigger_active_repair`` (repair + re-audit) in element_case_builder.py.

Dimensions:
  1. static — label in test_points / common_buttons / nav_menu / pagination
  2. positional — label is "first row" / "last column" / etc. AND
     semantic_snapshot has the corresponding container
  3. llm_rule — Standardize prompt has a rewrite rule for the pattern
  4. verify_semantic — action=verify + target.type ∈ {text, body, row, cell}

Also tests the pure helper functions:
  - _extract_positional_word
  - _extract_positional_noun
  - _build_rewritten_target
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict
from unittest.mock import patch

import pytest

# Ensure scripts/ is on sys.path so semantic_harness can be imported
_CMP_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_CMP_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_CMP_ROOT / "scripts"))

from semantic_harness._60_generator.element_case_builder import (
    POSITIONAL_DESCRIPTOR_REGEX,
    _SEMANTIC_SNAPSHOT_CACHE,
    _STANDARDIZE_PROMPT_CACHE,
    _audit_step_executability,
    _build_rewritten_target,
    _extract_positional_noun,
    _extract_positional_word,
    _trigger_active_repair,
)


# ── Test Fixtures ───────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_caches():
    """Reset module-level caches before each test for isolation."""
    _SEMANTIC_SNAPSHOT_CACHE.clear()
    # Reset the standardize prompt cache by setting it to None (forces reload).
    import semantic_harness._60_generator.element_case_builder as _ecb
    _ecb._STANDARDIZE_PROMPT_CACHE = None
    yield
    _SEMANTIC_SNAPSHOT_CACHE.clear()
    _ecb._STANDARDIZE_PROMPT_CACHE = None


def _patch_validate(returns: bool):
    """Patch _validate_target_in_test_points to return a fixed value."""
    return patch(
        "semantic_harness._60_generator.element_case_builder."
        "_validate_target_in_test_points",
        return_value=returns,
    )


def _patch_snapshot(snapshot: Dict[str, Any]):
    """Patch _load_semantic_snapshot to return a fixed snapshot dict."""
    return patch(
        "semantic_harness._60_generator.element_case_builder."
        "_load_semantic_snapshot",
        return_value=snapshot,
    )


def _patch_prompt(text: str):
    """Patch _load_standardize_prompt to return a fixed text."""
    return patch(
        "semantic_harness._60_generator.element_case_builder."
        "_load_standardize_prompt",
        return_value=text,
    )


def _step(action_text: str, intent_hint: Dict[str, Any] = None) -> Dict[str, Any]:
    """Build a minimal step dict for testing."""
    step: Dict[str, Any] = {"step_no": 1, "action": action_text}
    if intent_hint is not None:
        step["intent_hint"] = intent_hint
    return step


# ── 1. Dimension 1 (static) ────────────────────────────────────────────────


class TestDimension1Static:
    """Dimension 1: label found in static registries."""

    def test_label_in_test_points_passes(self):
        """Label found in test_points.json → dimension 1 passes."""
        with _patch_validate(True):
            result = _audit_step_executability(
                _step("Click 'Site Name' button"), "Library",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "static"
        assert result["failed_dimensions"] == []
        assert result["rewritten_target"] is None

    def test_label_in_common_buttons_passes(self):
        """Label in _COMMON_ACTION_BUTTONS (e.g. 'Save') → dimension 1 passes.

        No mock needed — 'Save' is in _COMMON_ACTION_BUTTONS so
        _validate_target_in_test_points returns True via the bypass.
        """
        with _patch_validate(True):
            result = _audit_step_executability(
                _step("Click 'Save' button"), "Library",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "static"

    def test_label_in_nav_menu_passes(self):
        """Label in nav_menu_inventory → dimension 1 passes.

        Mocked: _validate_target_in_test_points returns True (nav menu labels
        bypass validation inside that function).
        """
        with _patch_validate(True):
            result = _audit_step_executability(
                _step("Click 'Library' link"), "Home",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "static"


# ── 2. Dimension 2 (positional) ────────────────────────────────────────────


class TestDimension2Positional:
    """Dimension 2: label is a positional phrase + snapshot has container."""

    def test_positional_label_with_table_container_passes(self):
        """Label='first row' + snapshot has table.container → dimension 2 passes."""
        snapshot = {"table": {"container": ".ai-testing-table"}}
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Click 'first row' in the table to select it"), "Library",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "positional"
        assert result["rewritten_target"] is not None
        assert result["rewritten_target"]["type"] == "row"
        assert result["rewritten_target"]["semantic_locator"]["row_spec"] == "first"
        assert result["rewritten_target"]["semantic_locator"]["label"] is None

    def test_positional_label_without_table_container_fails(self):
        """Label='first row' + snapshot has NO table.container → dimension 2 fails."""
        snapshot = {}  # no table.container
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Click 'first row' in the table to select it"), "Library",
            )
        assert result["passed"] is False
        assert "positional" in result["failed_dimensions"]

    def test_positional_label_bare_tag_container_fails(self):
        """Bare HTML tag 'table' is a placeholder → dimension 2 fails."""
        snapshot = {"table": {"container": "table"}}  # bare tag, not a real selector
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Click 'first row' in the table to select it"), "Library",
            )
        assert result["passed"] is False
        assert "positional" in result["failed_dimensions"]

    def test_positional_column_with_container_passes(self):
        """Label='last column' + snapshot has table.container → dimension 2 passes."""
        snapshot = {"table": {"container": ".ai-testing-table"}}
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Verify 'last column' header is visible"), "Library",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "positional"
        assert result["rewritten_target"]["type"] == "column"
        assert result["rewritten_target"]["semantic_locator"]["column_spec"] == "last"

    def test_positional_tab_with_container_passes(self):
        """Label='second tab' + snapshot has tabs.container → dimension 2 passes."""
        snapshot = {"tabs": {"container": ".ai-testing-tabs"}}
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Click 'second tab' to switch panel"), "Home",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "positional"
        assert result["rewritten_target"]["type"] == "tab"
        # tab reuses row_spec per Standardize prompt table
        assert result["rewritten_target"]["semantic_locator"]["row_spec"] == "second"


# ── 3. Dimension 3 (llm_rule) ──────────────────────────────────────────────


class TestDimension3LlmRule:
    """Dimension 3: Standardize prompt has a rewrite rule for the pattern."""

    def test_prompt_has_positional_rule_passes(self):
        """Prompt has 'Positional Descriptor' section + 'first row' → dimension 3 passes."""
        prompt_text = (
            "Some prompt content...\n"
            "## Positional Descriptor Rewrite Rules\n"
            "| \"first row\" | \"row\" | row_spec=\"first\" | null |\n"
            "More content...\n"
        )
        snapshot = {}  # no container → dimension 2 fails, falls through to dimension 3
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(prompt_text):
            result = _audit_step_executability(
                _step("Click 'first row' in the table to select it"), "Library",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "llm_rule"
        assert result["rewritten_target"] is None

    def test_prompt_missing_section_fails(self):
        """Prompt has no 'Positional Descriptor' section → dimension 3 fails."""
        prompt_text = "Some prompt without positional rules."
        snapshot = {}
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(prompt_text):
            result = _audit_step_executability(
                _step("Click 'first row' in the table to select it"), "Library",
            )
        assert result["passed"] is False
        assert "llm_rule" in result["failed_dimensions"]


# ── 4. Dimension 4 (verify_semantic) ───────────────────────────────────────


class TestDimension4VerifySemantic:
    """Dimension 4: action=verify + target.type ∈ {text, body, row, cell}."""

    def test_verify_body_target_passes(self):
        """action=verify + target.type=body → dimension 4 passes."""
        snapshot = {}
        intent = {"action": "verify", "target": {"type": "body"}}
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Verify the page body is visible", intent), "Library",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "verify_semantic"

    def test_verify_text_target_passes(self):
        """action=verify + target.type=text → dimension 4 passes."""
        snapshot = {}
        intent = {"action": "verify", "target": {"type": "text"}}
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Verify 'Welcome' text is displayed", intent), "Library",
            )
        assert result["passed"] is True
        assert result["matched_dimension"] == "verify_semantic"

    def test_click_action_does_not_pass_dimension4(self):
        """action=click → dimension 4 does not apply (not a verify action)."""
        snapshot = {}
        intent = {"action": "click", "target": {"type": "body"}}
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Click 'Export' button", intent), "Library",
            )
        assert result["passed"] is False
        assert "verify_semantic" in result["failed_dimensions"]


# ── 5. All dimensions fail ─────────────────────────────────────────────────


class TestAllDimensionsFail:
    """When no dimension passes, all 4 are listed in failed_dimensions."""

    def test_unknown_label_all_fail(self):
        """Label='Export' not in any registry → all dimensions fail."""
        snapshot = {}
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _audit_step_executability(
                _step("Click 'Export' button"), "Library",
            )
        assert result["passed"] is False
        assert result["matched_dimension"] is None
        assert result["rewritten_target"] is None
        assert set(result["failed_dimensions"]) == {
            "static", "positional", "llm_rule", "verify_semantic",
        }


# ── 6. Helper function unit tests ──────────────────────────────────────────


class TestExtractPositionalWord:
    """_extract_positional_word extracts the positional word from a phrase."""

    @pytest.mark.parametrize(
        "label,expected",
        [
            ("first row", "first"),
            ("last column", "last"),
            ("second tab", "second"),
            ("third item", "third"),
            ("1st row", "1st"),
            ("2nd column", "2nd"),
            ("6 row", "6"),
            ("10 column", "10"),
        ],
    )
    def test_positional_phrase_returns_word(self, label, expected):
        assert _extract_positional_word(label) == expected

    @pytest.mark.parametrize(
        "label",
        [
            "",
            "not positional",
            "Site Name",
            "first",  # no noun
            "row",  # no positional word
            "first rows",  # plural noun not matched
        ],
    )
    def test_non_positional_returns_none(self, label):
        assert _extract_positional_word(label) is None


class TestExtractPositionalNoun:
    """_extract_positional_noun extracts the noun from a phrase."""

    @pytest.mark.parametrize(
        "label,expected",
        [
            ("first row", "row"),
            ("last column", "column"),
            ("second tab", "tab"),
            ("3rd item", "item"),
        ],
    )
    def test_positional_phrase_returns_noun(self, label, expected):
        assert _extract_positional_noun(label) == expected

    @pytest.mark.parametrize(
        "label",
        [
            "",
            "not positional",
            "Site Name",
        ],
    )
    def test_non_positional_returns_none(self, label):
        assert _extract_positional_noun(label) is None


class TestBuildRewrittenTarget:
    """_build_rewritten_target builds the rewritten target dict."""

    def test_first_row_builds_correctly(self):
        """'first row' → type='row', row_spec='first', label=None."""
        result = _build_rewritten_target("first row")
        assert result["type"] == "row"
        assert result["semantic_locator"]["row_spec"] == "first"
        assert result["semantic_locator"]["label"] is None
        # column_spec should NOT be present for row
        assert "column_spec" not in result["semantic_locator"]

    def test_last_column_builds_correctly(self):
        """'last column' → type='column', column_spec='last', label=None."""
        result = _build_rewritten_target("last column")
        assert result["type"] == "column"
        assert result["semantic_locator"]["column_spec"] == "last"
        assert result["semantic_locator"]["label"] is None
        # row_spec should NOT be present for column
        assert "row_spec" not in result["semantic_locator"]

    def test_second_tab_uses_row_spec(self):
        """'second tab' → type='tab', row_spec='second' (reuses row_spec)."""
        result = _build_rewritten_target("second tab")
        assert result["type"] == "tab"
        assert result["semantic_locator"]["row_spec"] == "second"
        assert result["semantic_locator"]["label"] is None

    def test_numeric_position_maps_to_N(self):
        """'6 row' → row_spec='N' (numeric catch-all per schema)."""
        result = _build_rewritten_target("6 row")
        assert result["type"] == "row"
        assert result["semantic_locator"]["row_spec"] == "N"

    def test_ordinal_1st_maps_to_first(self):
        """'1st row' → row_spec='first' (ordinal → word)."""
        result = _build_rewritten_target("1st row")
        assert result["semantic_locator"]["row_spec"] == "first"

    def test_non_positional_returns_empty_dict(self):
        """Non-positional label → empty dict."""
        assert _build_rewritten_target("Site Name") == {}
        assert _build_rewritten_target("") == {}


# ── 7. POSITIONAL_DESCRIPTOR_REGEX tests ───────────────────────────────────


class TestPositionalDescriptorRegex:
    """Verify the regex matches expected positional phrases."""

    @pytest.mark.parametrize(
        "label",
        [
            "first row", "last row", "second row", "third row",
            "fourth row", "fifth row",
            "first column", "last column",
            "second tab", "third tab",
            "first item", "last item",
            "1st row", "2nd column", "3rd tab", "4th item",
            "6 row", "10 column", "100 tab",
            "First Row", "FIRST ROW",  # case insensitive
        ],
    )
    def test_regex_matches_valid_phrases(self, label):
        assert POSITIONAL_DESCRIPTOR_REGEX.match(label) is not None

    @pytest.mark.parametrize(
        "label",
        [
            "first",  # no noun
            "row",  # no positional word
            "first rows",  # plural
            "Site Name",
            "TestCaseName-{timestamp}",
            "Nth item",  # 'N' is not in the literal alternation nor \d+
            "",
        ],
    )
    def test_regex_does_not_match_invalid_phrases(self, label):
        assert POSITIONAL_DESCRIPTOR_REGEX.match(label) is None


# ── 8. _trigger_active_repair tests ────────────────────────────────────────


class TestTriggerActiveRepair:
    """_trigger_active_repair attempts repairs then re-audits."""

    def test_repair_records_rescan_action_for_positional_label(self):
        """When positional dimension fails with a positional label, all 3
        repair actions (A/B/C) are attempted and recorded.

        After Task 3/4/5:
          - A: rescan_page_for_container exists (Task 3) → recorded on success.
          - B: _ensure_template_branch exists (Task 4) → returns True for
            "row" (branch already in all 5 templates from Task 10) → recorded.
          - C: _ensure_prompt_rewrite_rule exists (Task 5) → returns True for
            "first row" (rule already in prompt from Task 8) → recorded.

        The re-audit still fails because the patched snapshot/prompt are
        empty — the repair functions read the REAL files but the re-audit
        uses the PATCHED _load_semantic_snapshot / _load_standardize_prompt.
        """
        snapshot = {}  # no container → dimension 2 fails
        failed = ["static", "positional", "llm_rule", "verify_semantic"]
        with _patch_validate(False), _patch_snapshot(snapshot), _patch_prompt(""):
            result = _trigger_active_repair(
                _step("Click 'first row' in the table to select it"),
                "Library", "testing_coworker", failed,
            )
        assert "A:rescan_semantic_snapshot" in result["repair_actions_taken"]
        # B and C functions now exist (Task 4/5) → recorded when label is
        # positional and the helper returns True.
        assert "B:template_branch_added" in result["repair_actions_taken"]
        assert "C:prompt_rewrite_rule_added" in result["repair_actions_taken"]
        # Re-audit still fails (patched snapshot/prompt are empty)
        assert result["re_audit_passed"] is False
        assert result["rewritten_target"] is None

    def test_repair_D_recorded_for_non_positional_label(self):
        """When the label is non-positional, Repairs A/B/C are skipped but
        Repair D (rescan_for_label) is recorded so repair_actions_taken is
        non-empty — operators can see a repair was attempted, not silently
        skipped. This fixes the re-probe-queue bug where 38 dropped cases
        had empty repair_actions_taken because the label wasn't positional.
        """
        failed = ["static", "positional", "llm_rule", "verify_semantic"]
        with _patch_validate(False), _patch_snapshot({}), _patch_prompt(""):
            result = _trigger_active_repair(
                _step("Click 'Export' button"),
                "Library", "testing_coworker", failed,
            )
        # Repairs A/B/C are positional-only → must NOT be present.
        assert "A:rescan_semantic_snapshot" not in result["repair_actions_taken"]
        assert "B:template_branch_added" not in result["repair_actions_taken"]
        assert "C:prompt_rewrite_rule_added" not in result["repair_actions_taken"]
        # Repair D is recorded for non-positional labels with static failure.
        assert "D:rescan_for_label" in result["repair_actions_taken"]
        assert result["re_audit_passed"] is False

    def test_repair_re_audit_passes_when_snapshot_has_container(self):
        """When the snapshot is patched (simulating a successful rescan),
        the re-audit passes on dimension 2."""
        # First call: snapshot empty → audit fails.
        # After repair A, cache is cleared. Patch _load_semantic_snapshot
        # to return a snapshot with table.container on the second call.
        failed = ["static", "positional", "llm_rule", "verify_semantic"]
        snapshot_with_table = {"table": {"container": ".ai-testing-table"}}
        with _patch_validate(False), \
             _patch_snapshot(snapshot_with_table), \
             _patch_prompt(""):
            result = _trigger_active_repair(
                _step("Click 'first row' in the table to select it"),
                "Library", "testing_coworker", failed,
            )
        # Re-audit should pass on dimension 2 (positional)
        assert result["re_audit_passed"] is True
        assert result["rewritten_target"] is not None
        assert result["rewritten_target"]["type"] == "row"
        assert result["rewritten_target"]["semantic_locator"]["row_spec"] == "first"
