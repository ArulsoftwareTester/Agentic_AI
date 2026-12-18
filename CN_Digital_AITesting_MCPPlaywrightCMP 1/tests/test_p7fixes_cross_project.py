"""Unit tests for P7-Fixes cross-project locator hardening.

Covers three fix classes applied to oneforma + flow form_template.py.tpl:
  - P7-Fix-B: aria-labelledby selector narrowed to input/textarea/select
  - P7-Fix-E3: ant-popconfirm input strategy added
  - P6-Fix + P7-Fix-C: _probe_actual_label wrapped with 5s timeout + confidence >= 0.85

Test strategy (no Playwright browser required):
  1. Template syntax validation (placeholders replaced → AST parse passes)
  2. Selector narrowing verification (broad selector absent in CODE, scoped selector present)
  3. Popconfirm strategy presence verification
  4. Probe hardening verification (all call sites wrapped in wait_for + confidence check)
  5. Regression tests (no unprotected probe calls remain)
  6. Cross-project parity check (oneforma matches flow patterns)
"""
import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent

ONEFORMA_TEMPLATE = (
    ROOT / "src" / "mcp_server" / "projects" / "oneforma" / "templates" / "form_template.py.tpl"
)
FLOW_TEMPLATE = (
    ROOT / "src" / "mcp_server" / "projects" / "flow" / "templates" / "form_template.py.tpl"
)


def _load_template(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _strip_comments(template: str) -> str:
    """Strip Python comment lines (lines starting with optional whitespace + #) for code-only checks."""
    lines = template.split("\n")
    code_lines = []
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        code_lines.append(line)
    return "\n".join(code_lines)


def _build_compilable_code(template: str) -> str:
    """Replace placeholders so the template can be AST-parsed."""
    code = template.replace("__INTENT_JSON__", "{}")
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
    code = code.replace("{FAST_TIMEOUT}", "5000")
    code = code.replace("{LOAD_TIMEOUT}", "10000")
    code = code.replace("{NAV_TIMEOUT}", "15000")
    return code


def _extract_function_body(template: str, func_name: str) -> str:
    """Extract async def func_name(...) up to the next top-level def / async def / comment marker."""
    pattern = rf'(async\s+def\s+{re.escape(func_name)}\s*\([^)]*\).*?)(?=\n(?:async\s+def\s|def\s|#\s*===|#\s*----))'
    match = re.search(pattern, template, re.MULTILINE | re.DOTALL)
    if not match:
        pytest.fail(f"Cannot extract function {func_name} from template")
    return match.group(1)


# ============================================================
# 1. Template Syntax Validation
# ============================================================

class TestTemplateSyntax:
    """Verify template is syntactically valid after placeholder replacement."""

    def test_oneforma_template_ast_compilable(self):
        code = _build_compilable_code(_load_template(ONEFORMA_TEMPLATE))
        try:
            ast.parse(code)
        except SyntaxError as e:
            pytest.fail(f"OneForma template syntax error: {e}\nLine {e.lineno}: {e.text}")

    def test_flow_template_ast_compilable(self):
        code = _build_compilable_code(_load_template(FLOW_TEMPLATE))
        try:
            ast.parse(code)
        except SyntaxError as e:
            pytest.fail(f"Flow template syntax error: {e}\nLine {e.lineno}: {e.text}")


# ============================================================
# 2. P7-Fix-B: aria-labelledby Selector Narrowing
# ============================================================

class TestAriaLabelledByNarrowing:
    """Verify [aria-labelledby]:has-text('{label}') is replaced with scoped selector in CODE."""

    def test_oneforma_no_broad_aria_labelledby_has_text_in_code(self):
        """Broad selector [aria-labelledby]:has-text('...') must be absent in CODE (comments excluded)."""
        template = _load_template(ONEFORMA_TEMPLATE)
        code_only = _strip_comments(template)
        # The broad pattern: [aria-labelledby]:has-text('...') — matches .locator("...[aria-labelledby]:has-text...")
        broad_pattern = r"\[aria-labelledby\]:has-text\("
        matches = re.findall(broad_pattern, code_only)
        assert not matches, (
            f"OneForma CODE still has {len(matches)} broad [aria-labelledby]:has-text() calls. "
            "Should be replaced with input[aria-labelledby], textarea[aria-labelledby], "
            "select[aria-labelledby]."
        )

    def test_oneforma_scoped_aria_labelledby_present(self):
        """Scoped selector input[aria-labelledby], textarea[aria-labelledby], select[aria-labelledby] must be present."""
        template = _load_template(ONEFORMA_TEMPLATE)
        assert "input[aria-labelledby]" in template, \
            "OneForma missing scoped input[aria-labelledby] selector"
        assert "textarea[aria-labelledby]" in template, \
            "OneForma missing scoped textarea[aria-labelledby] selector"
        assert "select[aria-labelledby]" in template, \
            "OneForma missing scoped select[aria-labelledby] selector"

    def test_flow_no_broad_aria_labelledby_has_text_in_code(self):
        """Flow should also have no broad selector in CODE (regression check)."""
        template = _load_template(FLOW_TEMPLATE)
        code_only = _strip_comments(template)
        broad_pattern = r"\[aria-labelledby\]:has-text\("
        matches = re.findall(broad_pattern, code_only)
        assert not matches, (
            f"Flow CODE still has {len(matches)} broad [aria-labelledby]:has-text() calls (regression)."
        )


# ============================================================
# 3. P7-Fix-E3: ant-popconfirm Input Strategy
# ============================================================

class TestPopconfirmStrategy:
    """Verify ant-popconfirm input strategy is present."""

    def test_oneforma_popconfirm_strategy_present(self):
        """OneForma should have a strategy for input inside .ant-popconfirm."""
        template = _load_template(ONEFORMA_TEMPLATE)
        assert ".ant-popconfirm" in template, \
            "OneForma missing .ant-popconfirm selector"
        assert ".ant-popconfirm-message-title" in template, \
            "OneForma missing .ant-popconfirm-message-title selector"
        # Verify the strategy uses has-text for label matching
        popconfirm_pattern = r"\.ant-popconfirm:has\(\.ant-popconfirm-message-title:has-text"
        assert re.search(popconfirm_pattern, template), \
            "OneForma popconfirm strategy not using has-text for label matching"

    def test_flow_popconfirm_strategy_present(self):
        """Flow should also have popconfirm strategy (regression check)."""
        template = _load_template(FLOW_TEMPLATE)
        assert ".ant-popconfirm" in template, \
            "Flow missing .ant-popconfirm selector (regression)"
        popconfirm_pattern = r"\.ant-popconfirm:has\(\.ant-popconfirm-message-title:has-text"
        assert re.search(popconfirm_pattern, template), \
            "Flow popconfirm strategy missing (regression)"


# ============================================================
# 4. P6-Fix + P7-Fix-C: Probe Hardening
# ============================================================

class TestProbeHardening:
    """Verify all _probe_actual_label calls are wrapped with timeout + confidence check."""

    def test_oneforma_no_unprotected_probe_calls(self):
        """All _probe_actual_label calls must be inside asyncio.wait_for(...).

        A protected call looks like:
            await _asyncio.wait_for(
                _probe_actual_label(_root, label, ...),
                timeout=5.0
            )

        An unprotected call looks like:
            await _probe_actual_label(_root, label, ...)

        We count total _probe_actual_label( occurrences and subtract those
        inside wait_for(...). The difference must be 0.
        """
        template = _load_template(ONEFORMA_TEMPLATE)
        code_only = _strip_comments(template)
        # Total calls (protected + unprotected)
        total_calls = len(re.findall(r'_probe_actual_label\s*\(', code_only))
        # Protected calls (inside wait_for)
        protected = len(re.findall(
            r'wait_for\(\s*_probe_actual_label\s*\(',
            code_only
        ))
        assert total_calls > 0, "No _probe_actual_label calls found (test setup issue)"
        unprotected = total_calls - protected
        assert unprotected == 0, (
            f"OneForma has {unprotected} unprotected _probe_actual_label call(s) "
            f"(not wrapped in asyncio.wait_for). Total: {total_calls}, "
            f"protected: {protected}."
        )

    def test_oneforma_probe_confidence_threshold(self):
        """All probe retry paths must check _probe_conf >= 0.85."""
        template = _load_template(ONEFORMA_TEMPLATE)
        code_only = _strip_comments(template)
        # Find unprotected retry checks (without confidence threshold)
        broad_pattern = r'if\s+_actual\s+and\s+_actual\s+!=\s+(label|button_text)\s*:'
        broad_matches = re.findall(broad_pattern, code_only)
        # Find the hardened version
        hardened_pattern = r'if\s+_actual\s+and\s+_actual\s+!=\s+(label|button_text)\s+and\s+_probe_conf\s*>=\s*0\.85'
        hardened_matches = re.findall(hardened_pattern, code_only)
        assert len(broad_matches) == 0, (
            f"OneForma CODE has {len(broad_matches)} probe retry check(s) without confidence threshold. "
            f"All must include `and _probe_conf >= 0.85` (P7-Fix-C)."
        )
        assert len(hardened_matches) >= 4, (
            f"OneForma CODE has only {len(hardened_matches)} hardened retry checks. "
            f"Expected >= 4 (input/select/button/radio_or_checkbox)."
        )

    def test_oneforma_probe_timeout_error_handling(self):
        """All wait_for blocks must handle TimeoutError gracefully."""
        template = _load_template(ONEFORMA_TEMPLATE)
        code_only = _strip_comments(template)
        wait_for_count = len(re.findall(
            r'wait_for\(\s*_probe_actual_label\s*\(',
            code_only
        ))
        timeout_handler_count = len(re.findall(
            r'except\s+_asyncio\.TimeoutError',
            code_only
        ))
        assert timeout_handler_count >= wait_for_count, (
            f"OneForma: {wait_for_count} wait_for calls but only "
            f"{timeout_handler_count} TimeoutError handlers. "
            f"Each must handle TimeoutError (set _probe_result to None)."
        )


# ============================================================
# 5. Regression Tests
# ============================================================

class TestRegression:
    """Verify no regression in flow template and shared probes.py."""

    def test_flow_no_unprotected_probe_calls(self):
        """Flow should also have no unprotected probe calls (regression check)."""
        template = _load_template(FLOW_TEMPLATE)
        code_only = _strip_comments(template)
        total_calls = len(re.findall(r'_probe_actual_label\s*\(', code_only))
        protected = len(re.findall(
            r'wait_for\(\s*_probe_actual_label\s*\(',
            code_only
        ))
        assert total_calls > 0, "Flow has no _probe_actual_label calls (test setup issue)"
        unprotected = total_calls - protected
        assert unprotected == 0, (
            f"Flow has {unprotected} unprotected _probe_actual_label call(s) (regression). "
            f"Total: {total_calls}, protected: {protected}."
        )

    def test_flow_probe_confidence_threshold(self):
        """Flow probe retry paths must also check _probe_conf >= 0.85."""
        template = _load_template(FLOW_TEMPLATE)
        code_only = _strip_comments(template)
        broad_pattern = r'if\s+_actual\s+and\s+_actual\s+!=\s+(label|button_text)\s*:'
        broad_matches = re.findall(broad_pattern, code_only)
        assert len(broad_matches) == 0, (
            f"Flow CODE has {len(broad_matches)} probe retry check(s) without confidence threshold (regression)."
        )

    def test_probes_py_prefix_match_first_word_length(self):
        """probes.py Strategy 3 prefix_match should require first word length >= 4."""
        from src.mcp_server.probes import PROBES_CODE
        assert "len(_first_word) >= 4" in PROBES_CODE, \
            "probes.py Strategy 3 should require first word length >= 4 (P7-Fix)"
        strategy3_block = re.search(
            r'Strategy 3.*?len\(_first_word\)\s*>=\s*(\d+)',
            PROBES_CODE,
            re.DOTALL
        )
        if strategy3_block:
            threshold = int(strategy3_block.group(1))
            assert threshold >= 4, \
                f"probes.py Strategy 3 prefix_match threshold is {threshold}, should be >= 4"

    def test_oneforma_template_still_has_core_strategies(self):
        """Regression: core strategies (label[for], ant-form-item-label, el-form-item__label) must still exist."""
        template = _load_template(ONEFORMA_TEMPLATE)
        assert "label:has-text" in template, "OneForma lost Priority 1 (label[for]) strategy"
        assert ".ant-form-item-label" in template, \
            "OneForma lost Priority 3 (ant-form-item-label) strategy"
        assert ".el-form-item__label" in template, \
            "OneForma lost Priority 4 (el-form-item__label) strategy"


# ============================================================
# 6. Cross-Project Parity Check
# ============================================================

class TestCrossProjectParity:
    """Verify oneforma now matches flow's hardening patterns."""

    @pytest.mark.parametrize("pattern_name, pattern", [
        ("scoped_aria_labelledby", r"input\[aria-labelledby\],\s*textarea\[aria-labelledby\],\s*select\[aria-labelledby\]"),
        ("popconfirm_strategy", r"\.ant-popconfirm:has\(\.ant-popconfirm-message-title:has-text"),
        ("probe_wait_for", r"wait_for\(\s*_probe_actual_label"),
        ("probe_confidence_check", r"_probe_conf\s*>=\s*0\.85"),
        ("probe_timeout_5s", r"timeout=5\.0"),
    ])
    def test_oneforma_has_same_hardening_as_flow(self, pattern_name, pattern):
        """OneForma should have the same hardening patterns as Flow."""
        oneforma = _load_template(ONEFORMA_TEMPLATE)
        flow = _load_template(FLOW_TEMPLATE)
        oneforma_matches = len(re.findall(pattern, oneforma))
        flow_matches = len(re.findall(pattern, flow))
        assert oneforma_matches > 0, (
            f"OneForma missing '{pattern_name}' pattern. "
            f"Flow has {flow_matches} matches, OneForma has 0."
        )

    def test_both_projects_have_protected_probe_calls(self):
        """Both OneForma and Flow should have protected probe calls."""
        oneforma = _load_template(ONEFORMA_TEMPLATE)
        flow = _load_template(FLOW_TEMPLATE)
        oneforma_count = len(re.findall(
            r'wait_for\(\s*_probe_actual_label\s*\(',
            oneforma
        ))
        flow_count = len(re.findall(
            r'wait_for\(\s*_probe_actual_label\s*\(',
            flow
        ))
        assert oneforma_count >= 5, (
            f"OneForma has {oneforma_count} protected probe calls, expected >= 5 "
            f"(input/select/button/radio_or_checkbox/upload)."
        )
        assert flow_count >= 4, (
            f"Flow has {flow_count} protected probe calls, expected >= 4 "
            f"(resolve_input/locate_button/radio_or_checkbox/upload)."
        )
