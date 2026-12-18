"""Case quality gate deprecated-marker tests (P-Fix-QGate-Deprecated).

Regression guards for the 2026-08-29 generation run bug:
- The LLM generator emitted 83 cases whose names carried
  "[Deprecated: preprocess flow removed from product]" /
  "[Deprecated: create form not present on /capability-insights]".
- The generator KNEW the feature was removed and annotated the name
  instead of skipping the case.
- All structural gates passed them (pages still exist in
  route_inventory); they were imported and went
  0 Success / 18 Failure / 82 Blocked before being hard-deleted
  on 2026-08-31.

Fix: case_quality_gate.py Check 7 (not_deprecated) — rejects any case
whose case_name carries "[Deprecated:" so such cases never reach import.

Test coverage:
1. Real deprecated names (both variants from the incident) → rejected
2. Normal case name → not rejected for this reason
3. Marker anywhere in the name (not just prefix) → rejected
4. Rejection short-circuits (no other reasons reported)
5. validate_cases_inline registers the breakdown counter
6. CoverageCheck cases with the marker are rejected too
"""
# NOTE: no sys.path hack here — tests/semantic_harness/conftest.py already
# inserts scripts/ into sys.path. Adding another insert of tests/ here would
# shadow the real semantic_harness package with tests/semantic_harness
# (which has an __init__.py) and break the import.
from semantic_harness._99_audit.case_quality_gate import (
    _validate_case,
    validate_cases_inline,
    REASON_DEPRECATED,
    REASON_MIN_STEPS,
)


def _make_case(name, page="Library", is_coverage_check=False):
    return {
        "page_name": page,
        "case_name": name,
        # 4 steps — meets the unified >=4 structural floor (Check 1) so the
        # assertions below isolate the deprecated-marker behavior.
        "steps": [
            {"step_no": 1, "action": "Navigate to Library page"},
            {"step_no": 2, "action": "Click 'Add' button"},
            {"step_no": 3, "action": "Verify 'Success' is visible"},
            {"step_no": 4, "action": "Click 'Save' button"},
        ],
        "is_coverage_check": is_coverage_check,
    }


def _route_pages():
    return {"Library", "Home"}


class TestDeprecatedMarkerRejected:

    def test_preprocess_variant_rejected(self):
        """Exact name pattern from the 2026-08-29 incident (preprocess)."""
        case = _make_case(
            "[Deprecated: preprocess flow removed from product] "
            "Validate preprocess boundary when allmcptool=0"
        )
        reasons, _ = _validate_case(case, _route_pages(), {}, skip_tp=True)
        assert REASON_DEPRECATED in reasons, (
            f"Case with '[Deprecated:' marker must be rejected. Reasons: {reasons}"
        )

    def test_readonly_page_variant_rejected(self):
        """Exact name pattern from the 2026-08-29 incident (read-only page)."""
        case = _make_case(
            "[Deprecated: create form not present on /capability-insights "
            "(read-only page)] Validate create capability insights"
        )
        reasons, _ = _validate_case(case, _route_pages(), {}, skip_tp=True)
        assert REASON_DEPRECATED in reasons, (
            f"Case with '[Deprecated:' marker must be rejected. Reasons: {reasons}"
        )

    def test_marker_mid_name_rejected(self):
        """Marker anywhere in the name (not only as a prefix) → rejected."""
        case = _make_case(
            "Validate boundary [Deprecated: flow removed] extra context"
        )
        reasons, _ = _validate_case(case, _route_pages(), {}, skip_tp=True)
        assert REASON_DEPRECATED in reasons, (
            f"Marker mid-name must still be caught. Reasons: {reasons}"
        )

    def test_rejection_short_circuits(self):
        """A retired case reports ONLY the deprecated reason — no point
        running structural checks on a case that will never import."""
        # This case ALSO lacks steps (<3) but must report only Check 7.
        case = {
            "page_name": "Library",
            "case_name": "[Deprecated: removed] probe",
            "steps": [{"step_no": 1, "action": "Click 'Add'"}],
        }
        reasons, _ = _validate_case(case, _route_pages(), {}, skip_tp=True)
        assert reasons == [REASON_DEPRECATED], (
            f"Expected short-circuit to only report deprecated, got: {reasons}"
        )

    def test_coverage_check_with_marker_rejected(self):
        """Check 7 applies to CoverageCheck cases too — the marker means
        the underlying feature is gone regardless of case shape."""
        case = _make_case(
            "[Deprecated: preprocess flow removed from product] probe",
            is_coverage_check=True,
        )
        reasons, _ = _validate_case(case, _route_pages(), {}, skip_tp=True)
        assert REASON_DEPRECATED in reasons, (
            f"CoverageCheck with deprecated marker must be rejected. "
            f"Reasons: {reasons}"
        )


class TestNormalCasesNotAffected:

    def test_normal_name_passes_check7(self):
        case = _make_case("Create Entity (P1) — happy path")
        reasons, _ = _validate_case(case, _route_pages(), {}, skip_tp=True)
        assert REASON_DEPRECATED not in reasons, (
            f"Normal case name must not trigger Check 7. Reasons: {reasons}"
        )

    def test_word_deprecated_without_bracket_marker_passes(self):
        """The plain word 'deprecated' (no bracket marker) must NOT reject —
        only the explicit '[Deprecated:' annotation is a retirement signal."""
        case = _make_case("Verify deprecated banner is hidden")
        reasons, _ = _validate_case(case, _route_pages(), {}, skip_tp=True)
        assert REASON_DEPRECATED not in reasons, (
            f"Plain word 'deprecated' in descriptive text must not reject. "
            f"Reasons: {reasons}"
        )


class TestInlineBreakdownRegistration:

    def test_validate_cases_inline_counts_deprecated(self):
        """validate_cases_inline (dry_run_engine path) must register the
        not_deprecated counter in rejection_breakdown."""
        cases = [
            _make_case("[Deprecated: removed] case A"),
            _make_case("Normal case B"),
        ]
        route_inventory = [{"page_name": "Library"}]
        result = validate_cases_inline(cases, route_inventory)
        assert result.rejected == 1
        breakdown = result.summary["rejection_breakdown"]
        assert breakdown.get(REASON_DEPRECATED) == 1, (
            f"Breakdown must count the deprecated rejection. Got: {breakdown}"
        )
        # The normal case must not be rejected.
        assert result.passed == 1
