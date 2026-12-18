"""Unit tests for the A-E canonical letter alias on FailureClassification.

Verifies Task 4 from harness-quality-gate-closure-and-rule-sync spec:
``classification_letter`` (A-E) is populated on every classification and
matches the ``_ID_TO_LETTER`` mapping. The numeric ``classification_id``
(1-8) remains for backward compatibility.

Letter mapping rationale (spec §2.5):
    A (case description)  → 3 (case_too_short), 8 (chinese_text)         → generator
    B (semantic layer)    → 2 (validation_not_triggered), 6 (element_not_in_snapshot) → ast/regenerate
    C (locator strategy)  → 1 (button_not_found), 7 (timeout_waiting)    → template
    D (variable system)   → NONE in current 8 classes (auto-retry, not classified here)
    E (unknown / env)     → 4 (wrong_project_routing), 5 (page_didnt_load) → mcp_config/environment
"""
from __future__ import annotations

import pytest

from semantic_harness._70_supervision.feedback_classifier import (
    FailureClassification,
    _ID_TO_LETTER,
    _build_classification,
    classify_failure,
)


# ── Test fixtures ────────────────────────────────────────────────────────────


def _step(step_no: int, action: str) -> dict:
    """Build a minimal step dict for tests."""
    return {
        "step_no": step_no,
        "action": action,
        "expected": "",
        "scenario_id": "P1",
        "scenario_name": "Test",
        "covers_rules": [],
    }


def _case(steps: list | None = None, *, page: str = "TestPage") -> dict:
    """Build a minimal case dict for tests."""
    if steps is None:
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Verify the form appears"),
            _step(4, "Verify the row appears"),
        ]
    return {
        "case_name": "Test Case",
        "scenario_id": "P1",
        "scenario_name": "Test",
        "steps": steps,
        "page": page,
        "covers_rules": [],
        "module": "",
    }


# Error messages that reliably trigger each classification_id 1-8.
# Classification 8 requires a case with CJK characters (special detector).
_ERROR_BY_ID: dict[int, str] = {
    1: "button not found on the page",
    2: "validation not triggered after submitting",
    3: "degenerate case: only 2 steps generated",
    4: "project mismatch: expected testing_coworker, got oneforma",
    5: "page did not load after navigation",
    6: "element not in snapshot: button 'FooBar' missing",
    7: "timeout waiting for selector 'button'",
    8: "Step 2 failed",  # paired with CJK case below
}


def _trigger_classification(classification_id: int) -> FailureClassification:
    """Trigger the given classification_id via classify_failure().

    Classification 8 (chinese_text) requires a case with CJK characters
    in the action text — its special detector runs separately from the
    regex pattern matching.
    """
    if classification_id == 8:
        case = _case(steps=[_step(1, "点击 '保存' 按钮")])  # CJK action text
        return classify_failure(_ERROR_BY_ID[8], case=case)
    return classify_failure(_ERROR_BY_ID[classification_id])


# ── _ID_TO_LETTER mapping tests ──────────────────────────────────────────────


class TestIdToLetterMapping:
    """Verify the _ID_TO_LETTER constant has the correct shape and values."""

    def test_mapping_values_are_a_through_e(self):
        """Letters are drawn from the canonical A-E set only."""
        assert set(_ID_TO_LETTER.values()) <= {"A", "B", "C", "D", "E"}

    def test_mapping_does_not_use_d(self):
        """D (variable system) has NO classification in the current 8 classes.

        Variable errors are handled by auto-retry, not by
        feedback_classifier. This guard prevents accidentally adding a
        spurious D mapping.
        """
        assert "D" not in _ID_TO_LETTER.values()

    @pytest.mark.parametrize(
        "classification_id,expected_letter",
        [
            (1, "C"),  # button_not_found     → locator strategy
            (2, "B"),  # validation_not_triggered → semantic layer
            (3, "A"),  # case_too_short       → case description
            (4, "E"),  # wrong_project_routing → unknown / env
            (5, "E"),  # page_didnt_load      → unknown / env
            (6, "B"),  # element_not_in_snapshot → semantic layer
            (7, "C"),  # timeout_waiting      → locator strategy
            (8, "A"),  # chinese_text         → case description
        ],
    )
    def test_each_id_maps_to_expected_letter(
        self, classification_id: int, expected_letter: str
    ):
        """Each classification_id 1-8 maps to its canonical letter."""
        assert _ID_TO_LETTER[classification_id] == expected_letter


# ── Per-classification letter tests (Tests each of the 8 paths) ──────────────


class TestClassificationLetterPerId:
    """Verify each of the 8 classification paths sets the correct letter.

    Each classification_id 1-8 is triggered via ``classify_failure()`` with
    an error message (and case, for classification 8) that matches its
    pattern. The returned ``FailureClassification`` must carry:
        - ``classification_letter`` == ``_ID_TO_LETTER[id]``
        - ``classification_id``     == id (backward-compat guard)
    """

    @pytest.mark.parametrize("classification_id", [1, 2, 3, 4, 5, 6, 7, 8])
    def test_letter_matches_id_to_letter_mapping(self, classification_id: int):
        """classification_letter == _ID_TO_LETTER[classification_id]."""
        result = _trigger_classification(classification_id)
        assert result.classification_id == classification_id, (
            f"Expected classification_id={classification_id} but got "
            f"{result.classification_id} (backward-compat regression)"
        )
        assert result.classification_letter == _ID_TO_LETTER[classification_id], (
            f"Expected letter {_ID_TO_LETTER[classification_id]!r} for id "
            f"{classification_id} but got {result.classification_letter!r}"
        )

    @pytest.mark.parametrize(
        "classification_id,expected_letter",
        [
            (1, "C"),
            (2, "B"),
            (3, "A"),
            (4, "E"),
            (5, "E"),
            (6, "B"),
            (7, "C"),
            (8, "A"),
        ],
    )
    def test_each_classification_returns_expected_letter(
        self, classification_id: int, expected_letter: str
    ):
        """Direct letter assertion per classification (no indirection)."""
        result = _trigger_classification(classification_id)
        assert result.classification_letter == expected_letter

    def test_classification_1_button_not_found_letter(self):
        """Classification 1 (button_not_found) → letter 'C'."""
        result = classify_failure("Save button not found on the page")
        assert result.classification_id == 1
        assert result.classification_letter == "C"

    def test_classification_2_validation_not_triggered_letter(self):
        """Classification 2 (validation_not_triggered) → letter 'B'."""
        result = classify_failure("Validation not triggered after submitting")
        assert result.classification_id == 2
        assert result.classification_letter == "B"

    def test_classification_3_case_too_short_letter(self):
        """Classification 3 (case_too_short) → letter 'A'."""
        result = classify_failure("Degenerate case: only 2 steps generated")
        assert result.classification_id == 3
        assert result.classification_letter == "A"

    def test_classification_4_wrong_project_routing_letter(self):
        """Classification 4 (wrong_project_routing) → letter 'E'."""
        result = classify_failure("project mismatch: expected testing_coworker")
        assert result.classification_id == 4
        assert result.classification_letter == "E"

    def test_classification_5_page_didnt_load_letter(self):
        """Classification 5 (page_didnt_load) → letter 'E'."""
        result = classify_failure("page did not load after navigation")
        assert result.classification_id == 5
        assert result.classification_letter == "E"

    def test_classification_6_element_not_in_snapshot_letter(self):
        """Classification 6 (element_not_in_snapshot) → letter 'B'."""
        result = classify_failure("element not in snapshot: button missing")
        assert result.classification_id == 6
        assert result.classification_letter == "B"

    def test_classification_7_timeout_waiting_letter(self):
        """Classification 7 (timeout_waiting) → letter 'C'."""
        result = classify_failure("timeout waiting for selector")
        assert result.classification_id == 7
        assert result.classification_letter == "C"

    def test_classification_8_chinese_text_letter(self):
        """Classification 8 (chinese_text) → letter 'A'.

        Uses the CJK detector — requires a case with Chinese action text.
        """
        case = _case(steps=[_step(1, "点击 '保存' 按钮")])
        result = classify_failure("Step 1 failed", case=case)
        assert result.classification_id == 8
        assert result.classification_letter == "A"


# ── _build_classification direct tests ───────────────────────────────────────


class TestBuildClassificationSetsLetter:
    """Verify _build_classification (the single point where the dataclass
    is constructed) populates classification_letter for all 8 IDs.
    """

    @pytest.mark.parametrize("classification_id", [1, 2, 3, 4, 5, 6, 7, 8])
    def test_build_classification_populates_letter(self, classification_id: int):
        """_build_classification sets letter from _ID_TO_LETTER."""
        result = _build_classification(classification_id, "test evidence")
        assert result.classification_letter == _ID_TO_LETTER[classification_id]
        assert result.classification_id == classification_id
        assert result.evidence == "test evidence"


# ── Serialization / backward-compat tests ────────────────────────────────────


class TestSerializationWithLetter:
    """Verify to_dict() includes classification_letter and preserves
    classification_id for backward compatibility.
    """

    def test_to_dict_includes_classification_letter(self):
        """to_dict() must include classification_letter (new field)."""
        result = classify_failure("button not found")
        d = result.to_dict()
        assert "classification_letter" in d
        assert d["classification_letter"] == "C"

    def test_to_dict_still_includes_classification_id(self):
        """to_dict() must still include classification_id (backward compat)."""
        result = classify_failure("button not found")
        d = result.to_dict()
        assert "classification_id" in d
        assert d["classification_id"] == 1

    def test_to_dict_has_both_id_and_letter(self):
        """to_dict() must carry both ID (1-8) and Letter (A-E)."""
        result = classify_failure("page did not load")
        d = result.to_dict()
        assert d["classification_id"] == 5
        assert d["classification_letter"] == "E"

    @pytest.mark.parametrize("classification_id", [1, 2, 3, 4, 5, 6, 7, 8])
    def test_to_dict_letter_matches_mapping_for_all_ids(
        self, classification_id: int
    ):
        """to_dict()['classification_letter'] == _ID_TO_LETTER[id] for all 8."""
        result = _trigger_classification(classification_id)
        d = result.to_dict()
        assert d["classification_letter"] == _ID_TO_LETTER[classification_id]


# ── Fallback path letter test ────────────────────────────────────────────────


class TestFallbackLetter:
    """Verify the fallback path (unknown error → classification 1) also
    populates the letter correctly.
    """

    def test_unknown_error_fallback_has_letter_c(self):
        """Unknown error → fallback classification 1 → letter 'C'."""
        result = classify_failure("an unknown error with no matching pattern")
        assert result.classification_id == 1
        assert result.classification_letter == "C"

    def test_empty_error_message_fallback_has_letter_c(self):
        """Empty error message → fallback classification 1 → letter 'C'."""
        result = classify_failure("")
        assert result.classification_id == 1
        assert result.classification_letter == "C"
