"""P-Fix-ExecutabilityContractGate Task 4 + Task 5 (2026-08-09): Unit tests
for the "ensure exists" helpers used by the B and C repair tiers.

Verifies:
  - ``_ensure_template_branch`` (Task 4): idempotent verify/add of the
    ``_target_type == "row"`` / ``_target_type == "column"`` branches in
    all 5 project ``table_template.py.tpl`` files.
  - ``_ensure_prompt_rewrite_rule`` (Task 5): idempotent verify/add of the
    positional descriptor rewrite rules in the Standardize prompt's
    "Positional Descriptor Rewrite Rules" section.
  - Task 2's ``_trigger_active_repair`` can import both helpers (the
    ImportError fallback is no longer triggered for B and C tiers).

Preconditions (already satisfied by Task 8/10/11):
  - Task 10 added ``elif _target_type == "row":`` to all 5 templates.
  - Task 11 added ``elif _target_type == "column":`` to all 5 templates.
  - Task 8 added the "Positional Descriptor Rewrite Rules" section with
    4 pattern rows: "first row", "last column", "second tab", "Nth item".
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure scripts/ is on sys.path so semantic_harness can be imported.
_CMP_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_CMP_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_CMP_ROOT / "scripts"))

from semantic_harness._65_dryrun.template_auto_extender import (
    _ensure_template_branch,
    _TABLE_BRANCH_TEMPLATES,
    _TABLE_TEMPLATE_PROJECTS,
)
from semantic_harness._50_scenarios.scenario_templates import (
    _ensure_prompt_rewrite_rule,
    _build_positional_rule_line,
    _POSITIONAL_SECTION_HEADER,
)


# ── Task 4: _ensure_template_branch ────────────────────────────────────────


class TestEnsureTemplateBranch:
    """Verify _ensure_template_branch is idempotent and covers all 5 templates."""

    def test_row_branch_exists_returns_true(self):
        """Task 10 added `_target_type == "row"` to all 5 templates.

        _ensure_template_branch("row") must find the branch in every
        template and return True without modifying any file.
        """
        assert _ensure_template_branch("row") is True

    def test_column_branch_exists_returns_true(self):
        """Task 11 added `_target_type == "column"` to all 5 templates.

        _ensure_template_branch("column") must find the branch in every
        template and return True without modifying any file.
        """
        assert _ensure_template_branch("column") is True

    def test_invalid_target_type_returns_false(self):
        """Unsupported target_type (e.g. "tab") must return False.

        tab/menu_item live in page_template.py.tpl, not
        table_template.py.tpl — _ensure_template_branch only handles
        "row" and "column".
        """
        assert _ensure_template_branch("tab") is False
        assert _ensure_template_branch("menu_item") is False
        assert _ensure_template_branch("invalid") is False
        assert _ensure_template_branch("") is False

    def test_row_idempotent_double_call(self):
        """Calling _ensure_template_branch("row") twice must return True
        both times. The second call is a no-op (branch already exists)."""
        assert _ensure_template_branch("row") is True
        assert _ensure_template_branch("row") is True

    def test_column_idempotent_double_call(self):
        """Calling _ensure_template_branch("column") twice must return True
        both times. The second call is a no-op (branch already exists)."""
        assert _ensure_template_branch("column") is True
        assert _ensure_template_branch("column") is True

    def test_all_5_project_templates_covered(self):
        """The _TABLE_TEMPLATE_PROJECTS tuple must list exactly the 5
        projects that have table_template.py.tpl files (intune uses
        table_executor.py instead, so it's excluded)."""
        assert _TABLE_TEMPLATE_PROJECTS == (
            "centrifuge_pricing", "flow", "oneforma", "ups", "testing_coworker",
        )

    def test_branch_templates_defined_for_row_and_column(self):
        """_TABLE_BRANCH_TEMPLATES must have block templates for both
        supported target types."""
        assert "row" in _TABLE_BRANCH_TEMPLATES
        assert "column" in _TABLE_BRANCH_TEMPLATES
        # The block must contain the branch marker.
        assert '_target_type == "row"' in _TABLE_BRANCH_TEMPLATES["row"]
        assert '_target_type == "column"' in _TABLE_BRANCH_TEMPLATES["column"]

    def test_branch_marker_present_in_all_5_templates(self):
        """Directly verify that `_target_type == "row"` and
        `_target_type == "column"` substrings exist in all 5 project
        table_template.py.tpl files. This is the ground-truth check that
        Task 10/11 added the branches."""
        cmp_root = Path(__file__).resolve().parent.parent.parent
        for proj in _TABLE_TEMPLATE_PROJECTS:
            tpl_path = (
                cmp_root / "src" / "mcp_server" / "projects" / proj
                / "templates" / "table_template.py.tpl"
            )
            assert tpl_path.is_file(), f"Template not found: {tpl_path}"
            content = tpl_path.read_text(encoding="utf-8")
            assert '_target_type == "row"' in content, (
                f"Row branch missing in {tpl_path}"
            )
            assert '_target_type == "column"' in content, (
                f"Column branch missing in {tpl_path}"
            )


# ── Task 5: _ensure_prompt_rewrite_rule ────────────────────────────────────


class TestEnsurePromptRewriteRule:
    """Verify _ensure_prompt_rewrite_rule is idempotent and covers all 4
    positional patterns documented by Task 8."""

    def test_first_row_rule_exists_returns_true(self):
        """Task 8 documented "first row" in the rewrite rules table.

        _ensure_prompt_rewrite_rule("first row") must find the pattern
        in the section and return True without modifying the prompt.
        """
        assert _ensure_prompt_rewrite_rule("first row") is True

    def test_last_column_rule_exists_returns_true(self):
        """Task 8 documented "last column" in the rewrite rules table."""
        assert _ensure_prompt_rewrite_rule("last column") is True

    def test_second_tab_rule_exists_returns_true(self):
        """Task 8 documented "second tab" in the rewrite rules table."""
        assert _ensure_prompt_rewrite_rule("second tab") is True

    def test_nth_item_rule_exists_returns_true(self):
        """Task 8 documented "Nth item" in the rewrite rules table.

        Note: "Nth item" does not match POSITIONAL_DESCRIPTOR_REGEX
        (N is not \\d+ and not in the ordinal alternation), but it IS
        literally in the prompt section, so the substring check finds it.
        """
        assert _ensure_prompt_rewrite_rule("Nth item") is True

    def test_first_row_idempotent_double_call(self):
        """Calling _ensure_prompt_rewrite_rule("first row") twice must
        return True both times. The second call is a no-op."""
        assert _ensure_prompt_rewrite_rule("first row") is True
        assert _ensure_prompt_rewrite_rule("first row") is True

    def test_last_column_idempotent_double_call(self):
        """Calling _ensure_prompt_rewrite_rule("last column") twice must
        return True both times."""
        assert _ensure_prompt_rewrite_rule("last column") is True
        assert _ensure_prompt_rewrite_rule("last column") is True

    def test_section_header_exists_in_prompt(self):
        """The "Positional Descriptor Rewrite Rules" section header (added
        by Task 8) must exist in the Standardize prompt. This is the
        ground-truth check that the section is present."""
        cmp_root = Path(__file__).resolve().parent.parent.parent
        prompt_path = (
            cmp_root.parent
            / "cn_digital_aitesting_mcpplaywright"
            / "YiSha.Business"
            / "YiSha.Business"
            / "AIMCPPlaywright"
            / "Orchestrator"
            / "Prompts"
            / "01-StandardizeTestSteps-System.txt"
        )
        assert prompt_path.is_file(), f"Prompt not found: {prompt_path}"
        content = prompt_path.read_text(encoding="utf-8")
        assert _POSITIONAL_SECTION_HEADER in content, (
            "Positional Descriptor Rewrite Rules section missing from prompt"
        )

    def test_all_4_patterns_present_in_section(self):
        """Directly verify that all 4 positional patterns appear in the
        "Positional Descriptor Rewrite Rules" section of the prompt."""
        cmp_root = Path(__file__).resolve().parent.parent.parent
        prompt_path = (
            cmp_root.parent
            / "cn_digital_aitesting_mcpplaywright"
            / "YiSha.Business"
            / "YiSha.Business"
            / "AIMCPPlaywright"
            / "Orchestrator"
            / "Prompts"
            / "01-StandardizeTestSteps-System.txt"
        )
        content = prompt_path.read_text(encoding="utf-8")
        section_start = content.find(_POSITIONAL_SECTION_HEADER)
        assert section_start != -1
        next_header = content.find("\n## ", section_start + len(_POSITIONAL_SECTION_HEADER))
        section_body = (
            content[section_start:next_header] if next_header != -1
            else content[section_start:]
        )
        for pattern in ("first row", "last column", "second tab", "Nth item"):
            assert pattern in section_body, (
                f"Pattern '{pattern}' not found in Positional Descriptor section"
            )


# ── _build_positional_rule_line helper tests ───────────────────────────────


class TestBuildPositionalRuleLine:
    """Verify _build_positional_rule_line generates correct table rows."""

    def test_first_row_builds_correct_line(self):
        line = _build_positional_rule_line("first row")
        assert line.startswith("| ")
        assert '"first row"' in line
        assert '"row"' in line
        assert 'row_spec="first"' in line
        assert "| null |" in line
        assert line.endswith("\n")

    def test_last_column_builds_correct_line(self):
        line = _build_positional_rule_line("last column")
        assert '"last column"' in line
        assert '"column"' in line
        assert 'column_spec="last"' in line
        assert "| null |" in line

    def test_second_tab_uses_row_spec(self):
        line = _build_positional_rule_line("second tab")
        assert '"second tab"' in line
        assert '"tab"' in line
        assert 'row_spec="second"' in line
        assert "reuses row_spec" in line

    def test_numeric_position_maps_to_N(self):
        line = _build_positional_rule_line("6 row")
        assert '"6 row"' in line
        assert 'row_spec="N"' in line

    def test_unparseable_pattern_returns_empty(self):
        """Patterns that don't match the positional regex return empty
        string (e.g. "Nth item" — 'N' is not \\d+ and not an ordinal)."""
        assert _build_positional_rule_line("Nth item") == ""
        assert _build_positional_rule_line("not positional") == ""
        assert _build_positional_rule_line("") == ""


# ── Task 2 integration: _trigger_active_repair imports ─────────────────────


class TestTriggerActiveRepairIntegration:
    """Verify that Task 2's _trigger_active_repair can now import both
    helpers (the ImportError fallback is no longer triggered for B and C).

    Before Task 4/5: _ensure_template_branch and _ensure_prompt_rewrite_rule
    didn't exist → ImportError → B and C actions not recorded.

    After Task 4/5: both functions exist → imports succeed → B and C
    actions ARE recorded for positional labels.
    """

    def test_ensure_template_branch_importable_from_template_auto_extender(self):
        """Task 2 imports _ensure_template_branch from
        semantic_harness._65_dryrun.template_auto_extender. This must
        succeed (no ImportError)."""
        from semantic_harness._65_dryrun.template_auto_extender import (
            _ensure_template_branch as _imported_b,
        )
        assert callable(_imported_b)

    def test_ensure_prompt_rewrite_rule_importable_from_scenario_templates(self):
        """Task 2 imports _ensure_prompt_rewrite_rule from
        semantic_harness._50_scenarios.scenario_templates. This must
        succeed (no ImportError)."""
        from semantic_harness._50_scenarios.scenario_templates import (
            _ensure_prompt_rewrite_rule as _imported_c,
        )
        assert callable(_imported_c)

    def test_trigger_active_repair_records_b_and_c_for_positional_label(self):
        """When _trigger_active_repair is called with a positional label
        (e.g. "first row"), it must now record both B and C repair actions
        because the helper functions exist and return True."""
        from semantic_harness._60_generator.element_case_builder import (
            _trigger_active_repair,
        )

        # Build a step with a positional label.
        step = {
            "step_no": 1,
            "action": "Click 'first row' in the table to select it",
        }
        failed = ["static", "positional", "llm_rule", "verify_semantic"]
        result = _trigger_active_repair(
            step, "Library", "testing_coworker", failed,
        )
        # B: _ensure_template_branch("row") exists and returns True → recorded.
        assert "B:template_branch_added" in result["repair_actions_taken"], (
            f"B action not recorded. repair_actions={result['repair_actions_taken']}"
        )
        # C: _ensure_prompt_rewrite_rule("first row") exists and returns True → recorded.
        assert "C:prompt_rewrite_rule_added" in result["repair_actions_taken"], (
            f"C action not recorded. repair_actions={result['repair_actions_taken']}"
        )
