"""Tests for fix_duplicate_out_vars.plan_renames — the pure rename-planning
logic of the one-off remediation for duplicate Out-variable UserVarNames
(P-Fix-ContractTypeDirection, 2026-09-03).

Scenario evidence: suite 1013451009919295488 had 13 duplicate groups
(client_quote ×81, strategic_context ×35, …) which made
ValidateSuiteOutVariableUniquenessAsync reject every CreateTestCaseRunBatch.
"""
from semantic_harness._99_audit.fix_duplicate_out_vars import (
    case_variant_token,
    plan_renames,
    sanitize_var_name,
)


def _row(var_id, suite_id, name, case_id, step_no, case_name):
    return {
        "var_id": var_id, "suite_id": suite_id, "name": name,
        "test_case_id": case_id, "step_no": step_no, "case_name": case_name,
    }


class TestSanitizeVarName:
    def test_spaces_and_asterisks_replaced(self):
        # 'P1_Client quote' / 'P10_Project Name *' contain chars invalid per
        # TestCaseVariableManager.IsValidVariableName
        assert sanitize_var_name("P1_Client quote") == "p1_client_quote"
        assert sanitize_var_name("P10_Project Name *") == "p10_project_name"

    def test_empty_becomes_var(self):
        assert sanitize_var_name("") == "var"
        assert sanitize_var_name("   ") == "var"


class TestCaseVariantToken:
    def test_last_segment_of_case_name(self):
        assert case_variant_token(
            "Quote Analyzer - Create Entity (P1) - Client quote"
        ) == "client_quote"

    def test_no_separator_falls_back_to_var(self):
        # Mirrors case_importer._case_variant_token: sanitize("") == "var"
        assert case_variant_token("SingleNameCase") == "var"


class TestPlanRenames:
    def test_first_row_keeps_name_others_renamed(self):
        rows = [
            _row(1, 7, "client_quote", 100, 3, "Page - Create Entity (P1) - Internal cost"),
            _row(2, 7, "client_quote", 200, 2, "Page - Create Entity (P1) - Client quote"),
        ]
        plans = plan_renames(rows, {"client_quote"})
        # Row 1 (lower TestCaseId) keeps name; row 2 renamed with variant token
        assert len(plans) == 1
        assert plans[0]["var_id"] == 2
        assert plans[0]["new"] == "client_quote_client_quote"

    def test_same_case_two_steps_renamed_with_step_no(self):
        # Evidence: case 1015342857738915840 had client_quote at step 3 AND 7
        rows = [
            _row(1, 7, "client_quote", 100, 3, "Page - Create Entity (P1) - Client quote"),
            _row(2, 7, "client_quote", 100, 7, "Page - Create Entity (P1) - Client quote"),
        ]
        plans = plan_renames(rows, {"client_quote"})
        assert len(plans) == 1
        assert plans[0]["var_id"] == 2
        # Same-case duplicate: step_no suffix is the clearest disambiguator
        assert plans[0]["new"] == "client_quote_7"

    def test_new_names_never_collide_with_existing_suite_names(self):
        rows = [
            _row(1, 7, "search", 100, 2, "Page - Search (P10) - Basic"),
            _row(2, 7, "search", 200, 2, "Page - Search (P10) - Basic"),
        ]
        # Both cases share variant 'basic'; 'search_basic' is already used by
        # an In variable in the same suite → falls through to step_no suffix
        plans = plan_renames(rows, {"search", "search_basic"})
        assert plans[0]["new"] == "search_basic_2"

    def test_unique_names_untouched(self):
        rows = [
            _row(1, 7, "alpha", 100, 1, "A"),
            _row(2, 7, "beta", 200, 1, "B"),
        ]
        assert plan_renames(rows, {"alpha", "beta"}) == []

    def test_result_names_all_unique_and_valid(self):
        rows = [
            _row(i, 7, "client_quote", 100 + i, 3,
                 f"Page - Create Entity (P1) - Client quote {i}")
            for i in range(1, 6)
        ]
        plans = plan_renames(rows, {"client_quote"})
        news = [p["new"] for p in plans]
        assert len(news) == len(set(news)) == 4  # all unique, first kept original
        for n in news:
            assert n[0].isalpha() or n[0] == "_"
            assert all(c.isalnum() or c == "_" for c in n)
            assert len(n) <= 64
