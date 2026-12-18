"""Unit tests for hover action support (SOP Step 6).

Bug: Step "Hover 'Docs' header menu" failed with "Unsupported action for page
context: scroll" because:
  1. Backend Standardize prompt (01-StandardizeTestSteps-System.txt) lacked a
     "hover -> action=hover" mapping, so the LLM misclassified "Hover" as
     "scroll".
  2. MCP page_template.py.tpl for all 4 projects (testing_coworker/oneforma/
     flow/ups) lacked an `elif _action == "hover":` branch, so even a correct
     intent_hint.action="hover" would hit the "Unsupported action" else branch.

Fix (2026-08-02):
  - Added "hover/悬停 -> action=hover" mapping to Standardize prompt L173.
  - Added `elif _action == "hover":` branch to all 4 project page_template
    files (reuses click's locator resolution, calls .hover() instead of .click()).

These tests are source-contract tests (like B8/B9/B10 tests) — they verify the
fix stays in place and prevent regression.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

# ── Paths ────────────────────────────────────────────────────────────────
CMP_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = CMP_ROOT.parent / "cn_digital_aitesting_mcpplaywright"

PROJECT_TPL_DIR = CMP_ROOT / "src" / "mcp_server" / "projects"
PROMPT_FILE = (
    BACKEND_ROOT
    / "YiSha.Business" / "YiSha.Business" / "AIMCPPlaywright"
    / "Orchestrator" / "Prompts" / "01-StandardizeTestSteps-System.txt"
)
INTENT_MODELS_FILE = CMP_ROOT / "src" / "mcp_server" / "intent_models.py"
STEP_ACTION_SEMANTICS_FILE = (
    BACKEND_ROOT
    / "YiSha.Business" / "YiSha.Business" / "AIMCPPlaywright"
    / "Orchestrator" / "StepActionSemantics.cs"
)

PROJECTS_WITH_PAGE_TEMPLATE = ["testing_coworker", "oneforma", "flow", "ups"]


def _page_template_path(project: str) -> Path:
    return PROJECT_TPL_DIR / project / "templates" / "page_template.py.tpl"


# ── 1. MCP page_template: hover action branch exists ────────────────────

class TestHoverActionInPageTemplate:
    """Verify all 4 projects have `elif _action == "hover":` branch."""

    @pytest.mark.parametrize("project", PROJECTS_WITH_PAGE_TEMPLATE)
    def test_hover_action_branch_exists(self, project: str):
        """Each project's page_template must have a hover action dispatch branch."""
        tpl = _page_template_path(project)
        assert tpl.exists(), f"page_template.py.tpl not found for {project}"
        content = tpl.read_text(encoding="utf-8")
        assert 'elif _action == "hover":' in content, (
            f"{project}/page_template.py.tpl missing 'elif _action == \"hover\":' "
            f"branch — hover action will hit 'Unsupported action' else branch"
        )

    @pytest.mark.parametrize("project", PROJECTS_WITH_PAGE_TEMPLATE)
    def test_hover_branch_calls_hover_method(self, project: str):
        """The hover branch must call .hover() (not .click())."""
        tpl = _page_template_path(project)
        content = tpl.read_text(encoding="utf-8")
        # Find the hover branch and check it contains .hover(
        hover_match = re.search(
            r'elif _action == "hover":.*?(?=\nelse:|\nelif _action)',
            content,
            re.DOTALL,
        )
        assert hover_match, f"hover branch not found in {project}"
        hover_block = hover_match.group(0)
        assert ".hover(" in hover_block, (
            f"{project}/page_template hover branch does not call .hover() — "
            f"it may be clicking instead of hovering"
        )

    @pytest.mark.parametrize("project", PROJECTS_WITH_PAGE_TEMPLATE)
    def test_hover_branch_returns_status_json(self, project: str):
        """The hover branch must return JSON with status passed/failed."""
        tpl = _page_template_path(project)
        content = tpl.read_text(encoding="utf-8")
        hover_match = re.search(
            r'elif _action == "hover":.*?(?=\nelse:|\nelif _action)',
            content,
            re.DOTALL,
        )
        assert hover_match, f"hover branch not found in {project}"
        hover_block = hover_match.group(0)
        assert '"passed"' in hover_block or "'passed'" in hover_block, (
            f"{project}/page_template hover branch missing 'passed' status return"
        )
        assert '"failed"' in hover_block or "'failed'" in hover_block, (
            f"{project}/page_template hover branch missing 'failed' status return"
        )

    @pytest.mark.parametrize("project", PROJECTS_WITH_PAGE_TEMPLATE)
    def test_hover_branch_handles_menu_item(self, project: str):
        """The hover branch must handle menu_item/menu target_type (dropdown hover)."""
        tpl = _page_template_path(project)
        content = tpl.read_text(encoding="utf-8")
        hover_match = re.search(
            r'elif _action == "hover":.*?(?=\nelse:|\nelif _action)',
            content,
            re.DOTALL,
        )
        assert hover_match, f"hover branch not found in {project}"
        hover_block = hover_match.group(0)
        assert "menu_item" in hover_block or '"menu"' in hover_block, (
            f"{project}/page_template hover branch does not handle menu_item/menu "
            f"target_type — header dropdown hover will fail"
        )


# ── 2. Standardize prompt: hover mapping exists ─────────────────────────

class TestStandardizePromptHoverMapping:
    """Verify Standardize prompt maps 'hover' to action=hover."""

    def test_prompt_file_exists(self):
        assert PROMPT_FILE.exists(), "01-StandardizeTestSteps-System.txt not found"

    def test_prompt_contains_hover_mapping(self):
        """Prompt must have 'hover -> action=hover' mapping (not just scroll)."""
        content = PROMPT_FILE.read_text(encoding="utf-8")
        # Must contain hover mapping
        assert re.search(r'含\s*"hover', content), (
            "Standardize prompt missing 'hover' keyword in action mapping — "
            "LLM will misclassify 'Hover' as 'scroll'"
        )
        assert 'action="hover"' in content, (
            "Standardize prompt missing action=\"hover\" mapping — "
            "LLM has no hover action to assign"
        )

    def test_prompt_hover_mapping_after_scroll(self):
        """hover mapping should exist (order doesn't matter, but both must be present)."""
        content = PROMPT_FILE.read_text(encoding="utf-8")
        assert 'action="scroll"' in content, "scroll mapping should still exist"
        assert 'action="hover"' in content, "hover mapping must be added"


# ── 3. intent_models.py: ActionLiteral includes hover ───────────────────

class TestIntentModelsHoverAction:
    """Verify schema (ActionLiteral) includes 'hover'."""

    def test_action_literal_includes_hover(self):
        content = INTENT_MODELS_FILE.read_text(encoding="utf-8")
        assert '"hover"' in content, (
            "intent_models.py ActionLiteral missing 'hover' — "
            "STRICT_SCHEMA=1 would reject valid hover intents"
        )


# ── 4. StepActionSemantics.cs: rule-based hover detection ───────────────

class TestStepActionSemanticsHover:
    """Verify C# rule-based action detection includes hover."""

    def test_step_action_semantics_has_hover(self):
        content = STEP_ACTION_SEMANTICS_FILE.read_text(encoding="utf-8")
        assert '"hover"' in content, (
            "StepActionSemantics.cs missing 'hover' return — "
            "rule-based action detection won't recognize 'Hover' prefix"
        )
        # Must detect "hover " prefix (English) or "悬停" (Chinese)
        assert 'hover ' in content.lower() or 'StartsWith("hover' in content, (
            "StepActionSemantics.cs missing hover prefix detection"
        )


# ── 5. Regression guard: scroll mapping still exists (not removed) ──────

class TestScrollMappingNotRemoved:
    """Ensure scroll mapping was not accidentally removed when adding hover."""

    def test_prompt_still_has_scroll_mapping(self):
        content = PROMPT_FILE.read_text(encoding="utf-8")
        assert 'action="scroll"' in content, (
            "Standardize prompt lost scroll mapping — "
            "scroll steps would be misclassified"
        )

    def test_all_projects_still_have_scroll_in_unsupported_else(self):
        """The else branch (unsupported action) must still exist for truly
        unsupported actions."""
        for project in PROJECTS_WITH_PAGE_TEMPLATE:
            tpl = _page_template_path(project)
            content = tpl.read_text(encoding="utf-8")
            assert "Unsupported action for page context" in content, (
                f"{project}/page_template lost 'Unsupported action' else branch"
            )
