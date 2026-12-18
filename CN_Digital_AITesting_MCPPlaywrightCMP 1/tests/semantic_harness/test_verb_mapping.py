"""Unit tests for P2 verb mapping fix (spec §5 — Task 5).

Verifies that ``intent_validator.py`` includes ``search → fill`` and
``hover → navigate`` in both ``_ACTION_VERB_MAP`` and ``_VERB_REWRITE_MAP``,
eliminating the "verb 'search' is non-standard" and "verb 'hover' is not in
the standard verb set" warnings.

Background:
    - ``scenario_templates.py`` produces steps like "Search for 'X' and
      verify no results" (search is a fill operation on a search box).
    - ``case_generator_v2.py`` produces "Hover 'Docs' header menu then
      click 'Y'" (dropdown cascade navigation — unified format per spec
      harness-ontology-driven-breakthrough §1.3 P2).
    - Before the fix, ``search`` mapped to ``None`` (non-standard) and
      ``hover`` was absent from ``_ACTION_VERB_MAP`` entirely → both
      triggered validation warnings, and "Search..." steps without a
      concrete signal were dropped.
    - After the fix, both verbs map to standard ``ActionLiteral`` values
      (search → fill, hover → navigate), so validation passes without
      warnings, and the regenerator can rewrite the action text to the
      canonical verb.
"""
from __future__ import annotations

import pytest

from semantic_harness._60_generator.intent_validator import (
    _ACTION_VERB_MAP,
    _VERB_REWRITE_MAP,
    assess_confidence,
    filter_and_regen_steps,
    regenerate_action_description,
    validate_action_against_intent_hint,
)


# ── _ACTION_VERB_MAP: search/hover mapped to standard actions ──────────────

class TestActionVerbMapEntries:
    """P2: search/hover are present in _ACTION_VERB_MAP with standard mappings."""

    def test_search_mapped_to_fill(self):
        """``search`` verb maps to ``fill`` (search box is a fill operation).

        Before fix: ``search`` mapped to ``None`` (non-standard) →
        "verb 'search' is non-standard" warning.
        After fix: ``search`` maps to ``fill`` → no warning.
        """
        assert "search" in _ACTION_VERB_MAP
        assert _ACTION_VERB_MAP["search"] == "fill"

    def test_hover_mapped_to_navigate(self):
        """``hover`` verb maps to ``navigate`` (header menu dropdown trigger).

        Before fix: ``hover`` absent from ``_ACTION_VERB_MAP`` →
        "verb 'hover' is not in the standard verb set" warning.
        After fix: ``hover`` maps to ``navigate`` → no warning.
        """
        assert "hover" in _ACTION_VERB_MAP
        assert _ACTION_VERB_MAP["hover"] == "navigate"

    def test_search_not_mapped_to_none(self):
        """``search`` must NOT map to None (would trigger 'non-standard' warning)."""
        assert _ACTION_VERB_MAP["search"] is not None

    def test_hover_not_mapped_to_none(self):
        """``hover`` must NOT map to None (would trigger 'non-standard' warning)."""
        assert _ACTION_VERB_MAP["hover"] is not None


# ── _VERB_REWRITE_MAP: search/hover have rewrite entries ───────────────────

class TestVerbRewriteMapEntries:
    """P2: search/hover are present in _VERB_REWRITE_MAP for regeneration."""

    def test_search_rewrite_to_fill(self):
        """``search`` rewrites to ``Fill`` (canonical verb for search box)."""
        assert "search" in _VERB_REWRITE_MAP
        assert _VERB_REWRITE_MAP["search"] == "Fill"

    def test_hover_rewrite_to_navigate(self):
        """``hover`` rewrites to ``Navigate`` (canonical verb for nav dropdown)."""
        assert "hover" in _VERB_REWRITE_MAP
        assert _VERB_REWRITE_MAP["hover"] == "Navigate"


# ── validate_action_against_intent_hint: no 'non-standard' warnings ────────

class TestValidationNoWarnings:
    """P2: validation does NOT log 'non-standard' / 'not in standard verb set'."""

    def test_search_verb_no_non_standard_warning(self):
        """Steps starting with 'Search' must NOT report 'non-standard' reason.

        Spec §5: "消除 'verb 'search' is non-standard' 警告".
        The step may still fail for other reasons (missing target_type),
        but the reason must NOT contain 'non-standard'.
        """
        result = validate_action_against_intent_hint(
            "Search for 'deleted' and verify no results"
        )
        # search maps to fill (standard) → reason must not say non-standard
        assert "non-standard" not in result.reason
        assert "not in the standard verb set" not in result.reason
        # mapped_action is fill (the standard ActionLiteral)
        assert result.mapped_action == "fill"

    def test_hover_verb_no_not_in_standard_set_warning(self):
        """Steps starting with 'Hover' must NOT report 'not in the standard verb set'.

        Spec §5: "消除 'verb 'hover' is not in the standard verb set' 警告".
        """
        result = validate_action_against_intent_hint(
            "Hover 'Docs' header menu then click 'Coach Once'"
        )
        # hover maps to navigate (standard) → reason must not say
        # 'not in the standard verb set' or 'non-standard'
        assert "not in the standard verb set" not in result.reason
        assert "non-standard" not in result.reason
        # mapped_action is navigate (the standard ActionLiteral)
        assert result.mapped_action == "navigate"

    def test_hover_step_passes_validation(self):
        """'Hover ... header menu ...' passes validation (navigate + target).

        The 'header menu' keyword maps to menu_item target_type, and 'Docs'
        is a quoted value. With hover → navigate, all three confidence
        signals are present → ok=True, confidence=1.0.
        """
        result = validate_action_against_intent_hint(
            "Hover 'Docs' header menu then click 'Coach Once'"
        )
        assert result.ok is True
        assert result.mapped_action == "navigate"
        assert result.mapped_target_type == "menu_item"
        assert result.quoted_value == "Docs"


# ── assess_confidence: hover has normal confidence (not 0.60) ──────────────

class TestHoverConfidence:
    """P2: 'Hover ... header menu ...' has normal confidence (not 0.60).

    Before fix: hover not in _ACTION_VERB_MAP → verb score 0.0 →
    confidence = 0.0 + 0.3 (target) + 0.3 (quote) = 0.60.
    After fix: hover → navigate → verb score 0.4 →
    confidence = 0.4 + 0.3 + 0.3 = 1.0.
    """

    def test_hover_header_menu_confidence_is_normal(self):
        """'Hover 'Docs' header menu then click 'Coach Once'' → 1.0 (not 0.60)."""
        score = assess_confidence(
            "Hover 'Docs' header menu then click 'Coach Once'"
        )
        # Normal confidence = 1.0 (verb + target + quote), NOT 0.60
        assert score == pytest.approx(1.0)
        assert score != pytest.approx(0.60)

    def test_hover_confidence_above_threshold(self):
        """Hover step confidence >= 0.7 threshold (not flagged for regen)."""
        score = assess_confidence(
            "Hover 'Docs' header menu then click 'Coach Once'"
        )
        assert score >= 0.7

    def test_hover_confidence_not_low(self):
        """Hover step confidence is NOT the pre-fix low value of 0.60."""
        score = assess_confidence(
            "Hover 'Docs' header menu then click 'Coach Once'"
        )
        # Before fix: 0.60 (below threshold). After fix: 1.0.
        # Explicitly assert it's NOT 0.60 to guard against regression.
        assert score > 0.60


# ── filter_and_regen_steps: Search step NOT dropped ────────────────────────

class TestSearchStepNotDropped:
    """P2: 'Search for ...' step is NOT dropped by filter_and_regen_steps.

    Spec §5: "之前被丢弃的 'Search for the deleted entity name' step 不再被 drop".

    Before fix: ``search`` mapped to None → no concrete signal when the
    step lacked a quoted value → DROPPED.
    After fix: ``search`` maps to ``fill`` → steps with a quoted value
    have a concrete signal → KEPT (lenient drop policy).
    """

    def test_search_step_with_quoted_value_not_dropped(self):
        """'Search for 'deleted' and verify no results' is KEPT (spec scenario).

        Spec scenario: "Search for 'deleted' and verify no results" →
        the step is NOT dropped by IntentValidator.
        """
        steps = [
            {"action": "Click 'Add' button", "step_no": 1},
            {"action": "Search for 'deleted' and verify no results", "step_no": 2},
        ]
        result = filter_and_regen_steps(steps)
        # Both steps survive — the Search step has a quoted value ('deleted')
        # which is a concrete signal → KEPT by lenient drop policy.
        assert len(result) == 2
        # The Search step is present (either original or regenerated)
        search_step = result[1]
        assert "deleted" in search_step["action"]
        assert search_step["step_no"] == 2

    def test_search_for_deleted_entity_name_not_dropped(self):
        """'Search for 'deleted entity name'' step is NOT dropped.

        This mirrors the real scenario_templates.py pattern (line 1920):
        ``f"Search for '{unique_value}' and verify no results are returned"``.
        """
        steps = [
            {"action": "Search for 'deleted entity name' and verify no results",
             "step_no": 1},
        ]
        result = filter_and_regen_steps(steps)
        # The step has a quoted value → concrete signal → KEPT
        assert len(result) == 1
        assert "deleted entity name" in result[0]["action"]

    def test_search_step_survives_in_multi_step_case(self):
        """A multi-step case with a Search step keeps all steps."""
        steps = [
            {"action": "Click 'Add User' button", "step_no": 1},
            {"action": "Fill 'Alice' into the input field with label 'Name'",
             "step_no": 2},
            {"action": "Click 'Save' button", "step_no": 3},
            {"action": "Search for 'Alice' and verify results", "step_no": 4},
        ]
        result = filter_and_regen_steps(steps)
        # All 4 steps survive — the Search step has a quoted value
        assert len(result) == 4
        # Step 4 is the Search step (kept)
        assert "Alice" in result[3]["action"]
        assert result[3]["step_no"] == 4


# ── regenerate_action_description: search/hover rewrite ────────────────────

class TestRegenerateSearchHover:
    """P2: regenerator rewrites search/hover to canonical verbs."""

    def test_search_rewritten_to_fill(self):
        """'Search for ...' → 'Fill for ...' (canonical fill verb)."""
        regen = regenerate_action_description(
            "Search for 'deleted' and verify no results"
        )
        assert regen is not None
        assert regen.startswith("Fill")
        # The rest of the text is preserved
        assert "'deleted'" in regen
        assert "verify no results" in regen

    def test_hover_rewritten_to_navigate(self):
        """'Hover ... header menu ...' → 'Navigate ... header menu ...'."""
        regen = regenerate_action_description(
            "Hover 'Docs' header menu then click 'Coach Once'"
        )
        assert regen is not None
        assert regen.startswith("Navigate")
        # The rest of the text is preserved
        assert "'Docs'" in regen
        assert "header menu" in regen
        assert "'Coach Once'" in regen

    def test_search_rewrite_case_insensitive(self):
        """Verb rewrite is case-insensitive (lowercase 'search')."""
        regen = regenerate_action_description(
            "search for 'deleted' and verify"
        )
        assert regen is not None
        assert regen.startswith("Fill")

    def test_hover_rewrite_case_insensitive(self):
        """Verb rewrite is case-insensitive (uppercase 'HOVER')."""
        regen = regenerate_action_description(
            "HOVER 'Docs' header menu then click 'X'"
        )
        assert regen is not None
        assert regen.startswith("Navigate")


# ── Regression: existing meta-verbs (locate/find) still non-standard ───────

class TestMetaVerbsUnchanged:
    """P2 fix only adds search/hover — locate/find remain meta-verbs (None)."""

    def test_locate_still_meta_verb(self):
        """'locate' is still a meta-verb (maps to None, no rewrite)."""
        assert _ACTION_VERB_MAP["locate"] is None
        assert "locate" not in _VERB_REWRITE_MAP

    def test_find_still_meta_verb(self):
        """'find' is still a meta-verb (maps to None, no rewrite)."""
        assert _ACTION_VERB_MAP["find"] is None
        assert "find" not in _VERB_REWRITE_MAP

    def test_locate_step_kept_with_quoted_value(self):
        """'Locate the row containing 'X'' is KEPT (meta-verb with concrete signal)."""
        steps = [
            {"action": "Locate the row containing 'Alice'", "step_no": 1},
        ]
        result = filter_and_regen_steps(steps)
        # Meta-verb with quoted value → KEPT by lenient drop policy
        assert len(result) == 1
