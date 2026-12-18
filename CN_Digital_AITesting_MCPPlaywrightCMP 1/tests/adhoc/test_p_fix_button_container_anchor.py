"""P-Fix-ButtonContainerAnchor (2026-07-23): Unit tests for container-scoped button search.

Root cause: centrifuge_pricing page_template's button else branch (target_type="button")
ignored container_anchor, so _locate_shadcn_button("pencil") searched the whole page
and returned the FIRST matching button — which belonged to a different card.

Evidence: runGuid=9635e646 Step4 — "Click 'pencil' button in [Adversarial Probing] container"
→ clicked wrong pencil → wrong modal opened → Step5 "Add Service" click failed.

Fix: Added _locate_button_in_container(heading_text, button_text) helper that scopes
the button search to the container identified by heading text. The else branch now
calls this helper BEFORE falling back to whole-page _locate_shadcn_button.
"""
import re
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_TPL_PATH = (_PROJECT_ROOT /
             "src/mcp_server/projects/centrifuge_pricing/templates/page_template.py.tpl")


def _extract_helper_source(func_name: str) -> str:
    """Extract a helper function's source from the .tpl file for static analysis."""
    code = _TPL_PATH.read_text(encoding="utf-8")
    # Strip template placeholders for parsing
    code_clean = re.sub(r"\{[A-Z_]+\}", "1000", code)
    lines = code_clean.split("\n")
    start = None
    for i, line in enumerate(lines):
        if line.startswith(f"async def {func_name}(") or line.startswith(f"def {func_name}("):
            start = i
            break
    if start is None:
        return ""
    # Collect until next top-level def/class or end of file
    collected = [lines[start]]
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if (line.startswith("async def ") or line.startswith("def ") or
                line.startswith("class ")):
            break
        collected.append(line)
    return "\n".join(collected)


class TestLocateButtonInContainerSource:
    """Static analysis of _locate_button_in_container helper."""

    def test_helper_exists(self):
        src = _extract_helper_source("_locate_button_in_container")
        assert src, "_locate_button_in_container must be defined in page_template.py.tpl"

    def test_helper_returns_none_for_empty_inputs(self):
        src = _extract_helper_source("_locate_button_in_container")
        # Must guard against empty heading_text or button_text
        assert "if not heading_text or not button_text:" in src
        assert "return None" in src

    def test_helper_builds_container_selectors_with_heading(self):
        src = _extract_helper_source("_locate_button_in_container")
        # Must build container selectors using heading text
        assert "has-text" in src
        assert "_heading_safe" in src

    def test_helper_uses_multiple_heading_tags(self):
        src = _extract_helper_source("_locate_button_in_container")
        # Must try multiple heading tags (h1-h6) for robustness
        for tag in ("h2", "h3", "h4"):
            assert tag in src, f"Must try heading tag {tag}"

    def test_helper_uses_multiple_container_classes(self):
        src = _extract_helper_source("_locate_button_in_container")
        # Must try multiple container classes (div.border, div.bg-card, etc.)
        assert "div.border" in src
        assert "div.bg-card" in src

    def test_helper_has_multiple_button_strategies(self):
        src = _extract_helper_source("_locate_button_in_container")
        # Must try multiple button location strategies
        assert "get_by_role" in src, "Strategy 1: by role name"
        assert "has-text" in src, "Strategy 2: by button text"
        assert "lucide" in src, "Strategy 3: by icon class"
        assert "aria-label" in src, "Strategy 4: by aria-label"


class TestElseBranchCallsContainerScopedSearch:
    """Verify the else branch calls _locate_button_in_container before _locate_shadcn_button."""

    def _get_else_branch(self) -> str:
        code = _TPL_PATH.read_text(encoding="utf-8")
        lines = code.split("\n")
        # Find the else: that precedes _locate_by_recorded_locator (not other else: blocks)
        start = None
        for i, line in enumerate(lines):
            if line.strip() == "else:" and i + 2 < len(lines):
                # Look ahead 5 lines for _locate_by_recorded_locator
                window = "\n".join(lines[i:i+5])
                if "_locate_by_recorded_locator" in window:
                    start = i
                    break
        if start is None:
            return ""
        collected = []
        for i in range(start, len(lines)):
            line = lines[i]
            if i > start and line and not line[0].isspace() and not line.startswith("#"):
                break
            collected.append(line)
            if "return _json.dumps" in line and "clicked" in line.lower():
                break
        return "\n".join(collected[:30])

    def test_else_branch_has_container_anchor_call(self):
        branch = self._get_else_branch()
        assert "_locate_button_in_container" in branch, (
            "else branch must call _locate_button_in_container when _heading_text is present"
        )

    def test_container_call_before_shadcn_button(self):
        code = _TPL_PATH.read_text(encoding="utf-8")
        lines = code.split("\n")
        # Find else branch start (the one preceding _locate_by_recorded_locator)
        else_start = None
        for i, line in enumerate(lines):
            if line.strip() == "else:" and i + 2 < len(lines):
                window = "\n".join(lines[i:i+5])
                if "_locate_by_recorded_locator" in window:
                    else_start = i
                    break
        assert else_start is not None, "else branch with _locate_by_recorded_locator not found"
        # Find line indices of container call and shadcn call WITHIN else branch
        container_line = None
        shadcn_line = None
        for i in range(else_start, min(else_start + 30, len(lines))):
            line = lines[i]
            # Match actual call (not comment): starts with optional whitespace + _el
            stripped = line.lstrip()
            if stripped.startswith("_el = await _locate_button_in_container"):
                container_line = i
            if stripped.startswith("_el = await _locate_shadcn_button"):
                shadcn_line = i
        assert container_line is not None, "else branch must call _locate_button_in_container"
        assert shadcn_line is not None, "else branch must call _locate_shadcn_button (as fallback)"
        assert container_line < shadcn_line, (
            f"_locate_button_in_container (line {container_line}) must be called BEFORE "
            f"_locate_shadcn_button (line {shadcn_line}) so container-scoped search "
            f"takes priority over whole-page search"
        )

    def test_container_call_gated_by_heading_text(self):
        branch = self._get_else_branch()
        assert "_heading_text" in branch, (
            "container-scoped search must be gated by _heading_text "
            "(from container_anchor.heading)"
        )


class TestTemplateSyntaxValid:
    """Verify the template still parses after edits."""

    def test_template_syntax_valid(self):
        code = _TPL_PATH.read_text(encoding="utf-8")
        code_clean = re.sub(r"\{[A-Z_]+\}", "1000", code)
        import ast
        ast.parse(code_clean)
