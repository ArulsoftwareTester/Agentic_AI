"""Unit tests for whole_case_validator.py — framework-defect grading +
cases-only advisory gate.

Spec: repair-cases-only-pipeline-drop-gates Task 2 (subtasks 2.1-2.3).
Evidence #3 (2026-09-21 flow_tms run): 46 cases were rejected solely via
threshold gates — 89.9% of the warnings were Category D (the harness's own
IntentHint serialization gap, fixed by the Task 1 POCO/serializer sync) and
10.1% were Category C fill-before-form-open advisories. All 46 were actually
imported: the gates treated harness defects as case defects.

Covers:
  1. (2.1) Framework-defect-class warnings (Category D) NEVER count toward
     the WARNING_THRESHOLD=10 / CATEGORY_C_THRESHOLD=3 verdict, in either
     mode. A regression resurfaces as a warning in the report but does not
     fail the case.
  2. (2.2) cases-only advisory mode (validate_case(cases_only=True)): an
     over-threshold case gets verdict="flagged" + should_fail=False
     (still imported, queued for repair) instead of a blocking verdict.
  3. (2.3) Regression guard: source-driven mode (cases_only=False, the
     default) still fails over-threshold cases.

Check A/B are neutralized by pointing at a missing helper manifest and an
empty DNA registry path list (both checks skip silently when their data
sources are unavailable), so the tests exercise exactly the warnings under
test.
"""
from __future__ import annotations

import pytest

from semantic_harness._65_dryrun.whole_case_validator import (
    CATEGORY_C_THRESHOLD,
    FRAMEWORK_DEFECT_CATEGORIES,
    WARNING_THRESHOLD,
    validate_case,
)


# ── Helpers ─────────────────────────────────────────────────────────────────

# A field name that is NOT a POCO/serialized field and NOT in the Check D
# metadata skip-list — simulates a serialization-gap regression (the
# defensive fallback: Check D must still warn, but never fail the case).
_REGRESSION_FIELD = "harness_regression_field"


def _d_regression_step(step_no: int) -> dict:
    """A form_inline-stamped fill step carrying an unserializable field.

    Produces exactly ONE Category D warning (the unknown intent_hint field)
    and nothing else: the form_inline stamp suppresses the Category C
    fill-before-form-open warning.
    """
    return {
        "step_no": step_no,
        "form_inline": True,
        "intent_hint": {
            "action": "fill",
            "label": f"Field {step_no}",
            _REGRESSION_FIELD: "x",
        },
    }


def _fill_step(step_no: int, label: str = "Name") -> dict:
    """An UNSTAMPED fill step with no prior form-open click — triggers one
    Category C fill warning (a real case-content signal)."""
    return {
        "step_no": step_no,
        "intent_hint": {"action": "fill", "label": label},
    }


def _verify_step(step_no: int, label: str = "Name") -> dict:
    """A verify step with no prior form-open click — triggers one Category C
    warning that counts toward WARNING_THRESHOLD but NOT the fill-only
    Category C gate."""
    return {
        "step_no": step_no,
        "intent_hint": {"action": "verify", "label": label},
    }


# A manifest path that does not exist — Check A skips silently.
_MISSING_MANIFEST = "missing_manifest.json"


# ── 2.1: Framework-defect grading ──────────────────────────────────────────


class TestFrameworkDefectGrading:
    """Category D warnings are graded out of both threshold verdicts."""

    def test_over_threshold_d_warnings_do_not_fail(self, tmp_path):
        """> WARNING_THRESHOLD framework-class (D) warnings no longer fail a
        case: 12 unknown-field steps → 12 D warnings, previously
        total_warnings > 10 → should_fail=True; now gating excludes D →
        should_fail=False. The D warnings remain in the report (defensive
        fallback: a regression resurfaces as a warning)."""
        steps = [_d_regression_step(i) for i in range(1, 13)]
        result = validate_case(steps, _MISSING_MANIFEST, [], case_id="d_regression")

        d_warnings = [w for w in result["warnings"] if w["category"] == "D"]
        assert len(d_warnings) == 12
        assert len(d_warnings) > WARNING_THRESHOLD
        assert result["total_warnings"] == 12
        assert result["gating_warnings"] == 0
        assert result["should_fail"] is False

    @pytest.mark.parametrize("cases_only", [False, True])
    def test_d_warnings_never_count_in_either_mode(self, tmp_path, cases_only):
        """The D grading applies in BOTH modes: framework defects never
        count toward case fail, blocking or advisory."""
        steps = [_d_regression_step(i) for i in range(1, 13)]
        result = validate_case(
            steps, _MISSING_MANIFEST, [], case_id="d_both_modes",
            cases_only=cases_only,
        )
        assert result["should_fail"] is False
        assert result["gating_warnings"] == 0

    def test_d_grading_constant_covers_check_d(self):
        """The framework-defect class is exactly Check D — the grading is
        expressed via the shared constant, not an ad-hoc literal."""
        assert FRAMEWORK_DEFECT_CATEGORIES == frozenset({"D"})

    def test_content_warnings_still_gate_alongside_d(self, tmp_path):
        """D exclusion does not disarm the gates on real content signals:
        12 D-warning steps + 4 unstamped fills → 4 fill-only Cat C warnings
        (> CATEGORY_C_THRESHOLD) → still fails in blocking mode."""
        steps = [_d_regression_step(i) for i in range(1, 13)]
        steps += [_fill_step(i, f"Field {i}") for i in range(13, 17)]
        result = validate_case(steps, _MISSING_MANIFEST, [], case_id="mixed_d_c")

        assert result["total_warnings"] == 16
        assert result["gating_warnings"] == 4  # only the Cat C fills count
        assert result["should_fail"] is True


# ── 2.2: cases-only advisory mode ──────────────────────────────────────────


class TestCasesOnlyAdvisoryMode:
    """validate_case(cases_only=True): flag, don't block (stage contract A)."""

    def test_cat_c_over_threshold_flagged_not_failed(self, tmp_path):
        """An over-CATEGORY_C_THRESHOLD case in advisory mode: verdict
        "flagged", should_fail=False (imported, repair-queued) — the
        warnings stay in the report."""
        steps = [_fill_step(i, f"Field {i}") for i in range(1, 5)]
        result = validate_case(
            steps, _MISSING_MANIFEST, [], case_id="advisory_cat_c",
            cases_only=True,
        )

        cat_c_fill = [
            w for w in result["warnings"]
            if w["category"] == "C" and w["message"].startswith("fill ")
        ]
        assert len(cat_c_fill) == 4
        assert len(cat_c_fill) > CATEGORY_C_THRESHOLD
        assert result["should_fail"] is False
        assert result["verdict"] == "flagged"

    def test_warning_threshold_case_flagged_not_failed(self, tmp_path):
        """An over-WARNING_THRESHOLD case in advisory mode: 12 verify steps
        → 12 case-content warnings (> 10) → verdict "flagged",
        should_fail=False."""
        steps = [_verify_step(i, f"Field {i}") for i in range(1, 13)]
        result = validate_case(
            steps, _MISSING_MANIFEST, [], case_id="advisory_threshold",
            cases_only=True,
        )

        assert result["gating_warnings"] == 12
        assert result["gating_warnings"] > WARNING_THRESHOLD
        assert result["should_fail"] is False
        assert result["verdict"] == "flagged"

    def test_category_a_fail_flagged_in_advisory(self, tmp_path):
        """Advisory mode flags even a Category A FAIL (helper missing) —
        the whole stage contract is "A": nothing blocks the import."""
        manifest = tmp_path / "helper_manifest.json"
        manifest.write_text('{"helpers": [{"name": "_registered"}]}',
                            encoding="utf-8")
        steps = [
            {
                "step_no": 1,
                "intent_hint": {"action": "click", "label": "Search"},
                "script": "_missing_helper()",
            },
        ]
        result = validate_case(
            steps, str(manifest), [], case_id="advisory_cat_a",
            cases_only=True,
        )
        assert result["should_fail"] is False
        assert result["verdict"] == "flagged"

    def test_clean_case_verdict_pass(self, tmp_path):
        """A case with no warnings passes cleanly in both modes — advisory
        mode never stamps a false flag."""
        steps = [
            {
                "step_no": 1,
                "intent_hint": {"action": "click", "label": "New"},
            },
            {
                "step_no": 2,
                "form_inline": True,
                "intent_hint": {"action": "fill", "label": "Name"},
            },
        ]
        for cases_only in (False, True):
            result = validate_case(
                steps, _MISSING_MANIFEST, [], case_id="clean",
                cases_only=cases_only,
            )
            assert result["should_fail"] is False
            assert result["verdict"] == "pass"


# ── 2.3: source-driven regression guard ────────────────────────────────────


class TestSourceDrivenRegressionGuard:
    """cases_only=False (the default) keeps the blocking gate semantics."""

    def test_cat_c_over_threshold_still_blocks(self, tmp_path):
        """4 fill-only Cat C warnings (> 3) without cases_only → the
        dedicated gate still fails the case (verdict "fail")."""
        steps = [_fill_step(i, f"Field {i}") for i in range(1, 5)]
        result = validate_case(steps, _MISSING_MANIFEST, [], case_id="blocking_cat_c")

        assert result["should_fail"] is True
        assert result["verdict"] == "fail"

    def test_warning_threshold_still_blocks(self, tmp_path):
        """12 case-content warnings (> 10) without cases_only → the
        WARNING_THRESHOLD gate still fails the case."""
        steps = [_verify_step(i, f"Field {i}") for i in range(1, 13)]
        result = validate_case(steps, _MISSING_MANIFEST, [], case_id="blocking_threshold")

        assert result["gating_warnings"] > WARNING_THRESHOLD
        assert result["should_fail"] is True
        assert result["verdict"] == "fail"

    def test_category_a_fail_still_blocks(self, tmp_path):
        """A Category A FAIL (helper missing) still fails the case in
        blocking mode."""
        manifest = tmp_path / "helper_manifest.json"
        manifest.write_text('{"helpers": [{"name": "_registered"}]}',
                            encoding="utf-8")
        steps = [
            {
                "step_no": 1,
                "intent_hint": {"action": "click", "label": "Search"},
                "script": "_missing_helper()",
            },
        ]
        result = validate_case(steps, str(manifest), [], case_id="blocking_cat_a")
        assert result["should_fail"] is True
        assert result["verdict"] == "fail"
