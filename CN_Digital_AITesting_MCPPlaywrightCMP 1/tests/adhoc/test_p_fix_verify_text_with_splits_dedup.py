"""Unit test for P-Fix-VerifyTextWithSplits + P-Fix-VerifyTabWithContent (2026-08-14).

Verifies that:
1. shared_ui_helpers.py.tpl contains both `_verify_text_with_splits` and
   `_verify_tab_with_content` async def helpers (lifted from project templates).
2. All 4 project page_template.py.tpl (testing_coworker/ups/oneforma/flow)
   no longer contain the lifted inline blocks (text-split strategies + tab logic).
3. All 4 project page_executor.py register both helpers in ACTION_HELPERS['verify'].
4. testing_coworker verify tuple sample_code renders under P2 budget (10240 bytes).
5. Rendered sample_code calls both helpers; lifted inline markers absent.

Pre-fix baseline: 13770 bytes (over budget by 3530 bytes).
Post-fix target:  < 10240 bytes.
"""
import ast
import json
import os
import sys
import textwrap
from pathlib import Path

import pytest

# Add project root to PYTHONPATH (matches test_p_fix_select_menu_item_route.py)
_PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))

# Force P2 mode (helpers externalized, NOT inlined in sample_code)
os.environ.pop("INLINE_HELPERS", None)


# ============================================================
# Paths
# ============================================================
_SHARED_HELPERS = _PROJECT_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"
_PROJECTS = {
    "testing_coworker": _PROJECT_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker",
    "ups":              _PROJECT_ROOT / "src" / "mcp_server" / "projects" / "ups",
    "oneforma":         _PROJECT_ROOT / "src" / "mcp_server" / "projects" / "oneforma",
    "flow":             _PROJECT_ROOT / "src" / "mcp_server" / "projects" / "flow",
}


# ============================================================
# Test 1: shared_ui_helpers.py.tpl contains both lifted helpers
# ============================================================
def test_shared_helpers_contains_verify_text_with_splits():
    """shared_ui_helpers.py.tpl must define _verify_text_with_splits (async def)."""
    src = _SHARED_HELPERS.read_text(encoding="utf-8")
    assert "async def _verify_text_with_splits(" in src, (
        "_verify_text_with_splits helper missing from shared_ui_helpers.py.tpl"
    )
    # Must call its 3 sub-strategy helpers (transitive deps)
    assert "await _verify_single_text(" in src, (
        "_verify_text_with_splits must call _verify_single_text"
    )
    assert "_split_respecting_parens(" in src, (
        "_verify_text_with_splits must call _split_respecting_parens"
    )
    assert "_extract_keywords(" in src, (
        "_verify_text_with_splits must call _extract_keywords"
    )


def test_shared_helpers_contains_verify_tab_with_content():
    """shared_ui_helpers.py.tpl must define _verify_tab_with_content (async def)."""
    src = _SHARED_HELPERS.read_text(encoding="utf-8")
    assert "async def _verify_tab_with_content(" in src, (
        "_verify_tab_with_content helper missing from shared_ui_helpers.py.tpl"
    )
    # Must depend on _search_all_frames (used for content verification)
    assert "_search_all_frames(" in src, (
        "_verify_tab_with_content must call _search_all_frames"
    )
    # Must use the project CSS prefix (framework-aware selectors)
    assert "_CSS_PREFIX" in src, (
        "_verify_tab_with_content must read _CSS_PREFIX global"
    )


def test_shared_helpers_verify_text_with_splits_parses():
    """shared_ui_helpers.py.tpl must be syntactically valid Python."""
    src = _SHARED_HELPERS.read_text(encoding="utf-8")
    # Wrap in async def to allow top-level await
    ast.parse(src)


# ============================================================
# Test 2: project page_template.py.tpl no longer contains lifted inline blocks
# ============================================================

# Markers that should NO LONGER appear in verify-text branch
_TEXT_LIFTED_MARKERS = [
    "Strategy 1: Try exact match first",
    "Strategy 2: Try comma-split",
    "Strategy 3: Try semicolon",
    "Strategy 4: Keyword extraction",
]

# Markers that should NO LONGER appear in verify-tab branch
_TAB_LIFTED_MARKERS = [
    "Verify tab exists and optionally check its content",
    "Tab found — optionally verify content",
    "终极 fallback: 用 JavaScript 正则模糊匹配",
]


@pytest.mark.parametrize("project_name,project_path", list(_PROJECTS.items()))
def test_page_template_verify_text_branch_uses_shared_helper(project_name, project_path):
    """page_template.py.tpl verify-text branch must call _verify_text_with_splits."""
    tpl = project_path / "templates" / "page_template.py.tpl"
    src = tpl.read_text(encoding="utf-8")

    # 1. Must call the shared helper
    assert "_verify_text_with_splits(" in src, (
        f"{project_name}/page_template.py.tpl must call _verify_text_with_splits"
    )

    # 2. Must NOT contain any of the lifted inline markers
    for marker in _TEXT_LIFTED_MARKERS:
        assert marker not in src, (
            f"{project_name}/page_template.py.tpl: lifted text marker still present: {marker}"
        )


@pytest.mark.parametrize("project_name,project_path", list(_PROJECTS.items()))
def test_page_template_verify_tab_branch_uses_shared_helper(project_name, project_path):
    """page_template.py.tpl verify-tab branch must call _verify_tab_with_content."""
    tpl = project_path / "templates" / "page_template.py.tpl"
    src = tpl.read_text(encoding="utf-8")

    # 1. Must call the shared helper
    assert "_verify_tab_with_content(" in src, (
        f"{project_name}/page_template.py.tpl must call _verify_tab_with_content"
    )

    # 2. Must NOT contain any of the lifted inline markers (verify section only)
    # Look at the verify branch only (between 'elif _action == "verify":' and
    # 'elif _action == "fill":')
    verify_start = src.find('elif _action == "verify":')
    fill_start = src.find('elif _action == "fill":', verify_start)
    assert verify_start != -1, f"{project_name}: verify branch start not found"
    assert fill_start != -1, f"{project_name}: fill branch start not found"
    verify_block = src[verify_start:fill_start]

    for marker in _TAB_LIFTED_MARKERS:
        assert marker not in verify_block, (
            f"{project_name}/page_template.py.tpl verify branch: lifted tab marker still present: {marker}"
        )


# ============================================================
# Test 3: project page_executor.py registers both helpers in ACTION_HELPERS['verify']
# ============================================================
@pytest.mark.parametrize("project_name,project_path", list(_PROJECTS.items()))
def test_page_executor_registers_both_helpers(project_name, project_path):
    """page_executor.py ACTION_HELPERS['verify'] must include both lifted helpers."""
    executor = project_path / "page_executor.py"
    src = executor.read_text(encoding="utf-8")

    # Locate the 'verify': [...] block
    verify_start = src.find("'verify':")
    assert verify_start != -1, f"{project_name}/page_executor.py: 'verify' key not found"
    # Find the closing ']' of the verify list
    list_start = src.find('[', verify_start)
    list_end = src.find(']', list_start)
    verify_block = src[list_start:list_end + 1]

    assert "'_verify_text_with_splits'" in verify_block, (
        f"{project_name}/page_executor.py ACTION_HELPERS['verify'] must include "
        "'_verify_text_with_splits'"
    )
    assert "'_verify_tab_with_content'" in verify_block, (
        f"{project_name}/page_executor.py ACTION_HELPERS['verify'] must include "
        "'_verify_tab_with_content'"
    )


# ============================================================
# Test 4: testing_coworker verify tuple sample_code renders under P2 budget
# ============================================================
def test_testing_coworker_verify_tuple_under_p2_budget():
    """verify tuple sample_code must render under 10240 bytes (P2 budget).

    Pre-fix baseline: 13770 bytes (over budget by 3530 bytes).
    Post-fix target:  < 10240 bytes (slack >= 1KB after fix).
    """
    # Clear any process-wide fallback flag set by previous fingerprint checks
    import src.mcp_server.helper_bundle as _hb
    _hb._FORCE_INLINE_FALLBACK = False

    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor

    intent_json = json.dumps({
        "action": "verify",
        "target": {"type": ""},
        "project": "testing_coworker",
        "semantic_locator": {"label": "Sample Text"},
    })

    code = TestingCoworkerPageExecutor.build("verify", intent_json)
    size = len(code.encode("utf-8"))

    assert size <= 10240, (
        f"verify tuple sample_code {size} bytes > 10240 byte P2 budget. "
        f"Pre-fix was 13770 bytes; expected <= 10240 after fix."
    )


# ============================================================
# Test 5: rendered sample_code calls both helpers; lifted markers absent
# ============================================================
def test_rendered_sample_code_calls_both_helpers():
    """Rendered verify sample_code must reference both shared helpers."""
    import src.mcp_server.helper_bundle as _hb
    _hb._FORCE_INLINE_FALLBACK = False

    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor

    intent_json = json.dumps({
        "action": "verify",
        "target": {"type": ""},
        "project": "testing_coworker",
        "semantic_locator": {"label": "Sample Text"},
    })
    code = TestingCoworkerPageExecutor.build("verify", intent_json)

    assert "_verify_text_with_splits(" in code, (
        "rendered verify sample_code must call _verify_text_with_splits"
    )
    assert "_verify_tab_with_content(" in code, (
        "rendered verify sample_code must call _verify_tab_with_content"
    )

    # Lifted inline markers must be absent from the rendered code
    for marker in _TEXT_LIFTED_MARKERS + _TAB_LIFTED_MARKERS:
        assert marker not in code, (
            f"rendered verify sample_code: lifted marker still present: {marker}"
        )


# ============================================================
# Test 6: rendered sample_code is syntactically valid Python
# ============================================================
def test_rendered_sample_code_parses():
    """Rendered verify sample_code must be syntactically valid Python.

    Trimmed code is an async function body (contains top-level await).
    Wrap in `async def __exec__():` before ast.parse().
    """
    import src.mcp_server.helper_bundle as _hb
    _hb._FORCE_INLINE_FALLBACK = False

    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor

    intent_json = json.dumps({
        "action": "verify",
        "target": {"type": ""},
        "project": "testing_coworker",
        "semantic_locator": {"label": "Sample Text"},
    })
    code = TestingCoworkerPageExecutor.build("verify", intent_json)

    wrapped = "async def __exec__():\n" + textwrap.indent(code, "    ")
    ast.parse(wrapped)  # raises SyntaxError on failure


# ============================================================
# Test 7: regression guard — shared helpers preserve 5 strategy dispatch
# ============================================================
def test_verify_text_with_splits_preserves_5_strategies():
    """_verify_text_with_splits must preserve all 5 self-healing strategies
    (exact / comma / semicolon-pipe-newline / space / keyword).
    """
    src = _SHARED_HELPERS.read_text(encoding="utf-8")

    # Extract _verify_text_with_splits body
    start = src.find("async def _verify_text_with_splits(")
    end = src.find("async def _verify_tab_with_content(", start)
    assert start != -1 and end != -1, "could not locate _verify_text_with_splits body"
    body = src[start:end]

    # Strategy markers preserved (by behavior, not by literal comment)
    assert 'await _verify_single_text(_target_text)' in body, "Strategy 1 (exact match) preserved"
    assert '"\\,"' not in body, "no stray escape"
    assert '","' in body or '"," in _target_text' in body, "Strategy 2 (comma-split) preserved"
    # Strategy 3: semicolon/pipe/newline split via for _delim in [...]
    assert 'for _delim in' in body, "Strategy 3 (multi-delim split loop) preserved"
    assert '";"' in body and '"|"' in body, "Strategy 3 (semicolon + pipe delims) preserved"
    assert '" " in _target_text' in body, "Strategy 3.5 (space-split) preserved"
    assert '_extract_keywords(_target_text)' in body, "Strategy 4 (keyword fuzzy) preserved"


def test_verify_tab_with_content_preserves_content_verification():
    """_verify_tab_with_content must preserve the tab-content verification path
    (including the JS regex fallback for ellipsis-truncated text).
    """
    src = _SHARED_HELPERS.read_text(encoding="utf-8")

    start = src.find("async def _verify_tab_with_content(")
    end = src.find("async def _locate_by_recorded_locator(", start)
    assert start != -1 and end != -1, "could not locate _verify_tab_with_content body"
    body = src[start:end]

    # Must preserve: 4 tab selectors + get_by_text fallback + content verification
    assert "_CSS_PREFIX" in body, "framework-aware prefix preserved"
    assert ".el-tabs__item" in body, "Element UI fallback preserved"
    assert "[role='tab']" in body, "ARIA fallback preserved"
    assert ".tab:has-text" in body, "generic .tab fallback preserved"
    assert "_search_all_frames(" in body, "content verification via _search_all_frames preserved"
    assert "RegExp(searchRegex" in body, "JS regex fallback preserved"
    assert "iframe.contentDocument" in body, "iframe fallback in JS preserved"


# ============================================================
# Test 8: ups/oneforma/flow verify tuple also under P2 budget (regression)
# ============================================================
@pytest.mark.parametrize("project_name", ["ups", "oneforma", "flow"])
def test_other_projects_verify_tuple_under_p2_budget(project_name):
    """Other 3 projects' verify tuple sample_code must also render under 10240 bytes.

    These projects were not in the original manifest report, but the dedup
    still benefits them — verifies no project regresses above P2 budget.
    """
    import src.mcp_server.helper_bundle as _hb
    _hb._FORCE_INLINE_FALLBACK = False

    # Import project executor dynamically
    module_name = {
        "ups": "src.mcp_server.projects.ups.page_executor",
        "oneforma": "src.mcp_server.projects.oneforma.page_executor",
        "flow": "src.mcp_server.projects.flow.page_executor",
    }[project_name]
    class_name = {
        "ups": "UpsPageExecutor",
        "oneforma": "OneFormaPageExecutor",
        "flow": "FlowPageExecutor",
    }[project_name]

    import importlib
    mod = importlib.import_module(module_name)
    ExecutorCls = getattr(mod, class_name)

    intent_json = json.dumps({
        "action": "verify",
        "target": {"type": ""},
        "project": project_name,
        "semantic_locator": {"label": "Sample Text"},
    })
    code = ExecutorCls.build("verify", intent_json)
    size = len(code.encode("utf-8"))

    assert size <= 10240, (
        f"{project_name} verify tuple sample_code {size} bytes > 10240 byte P2 budget"
    )
