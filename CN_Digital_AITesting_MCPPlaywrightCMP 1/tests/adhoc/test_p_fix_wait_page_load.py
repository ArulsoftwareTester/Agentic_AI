"""P-Fix-WaitPageLoad unit tests (R18, 2026-09-27).

Evidence (batch 8b1c117c): navigation-entry cases failed at step1 with
    "Wait failed: Locator.wait_for: Timeout 10000ms exceeded.
     waiting for get_by_text(\"主页面\").first to be visible"
Steps like "等待主页面加载完成" standardize to
    {"action": "wait", "context": "page", "target_type": "page",
     "label": "主页面"}            (or no label at all → text from prose)
The wait branch treated _target_text ("主页面" / "页面加载完成") as LITERAL
page text and waited for get_by_text(...) — never visible → timeout.
4+ rows in the E2_wait family.

Fix under test (flow page_template.py.tpl): when _target_type == "page" the
wait branch performs SPA readiness (domcontentloaded + best-effort
networkidle + short settle) and reports passed with waited.page_load=True,
instead of the element-text wait. Duration waits and element-state waits are
unchanged.
"""
import ast
import re
import textwrap
from pathlib import Path

FLOW_PAGE_TPL = (
    Path(__file__).resolve().parents[2]
    / "src" / "mcp_server" / "projects" / "flow" / "templates" / "page_template.py.tpl"
)


def _render_tpl() -> str:
    """Render {CONSTANTS} so the template parses like executor output."""
    src = FLOW_PAGE_TPL.read_text(encoding="utf-8")
    return re.sub(r"\{[A-Z_]+\}", "10000", src)


def _wait_block() -> str:
    src = _render_tpl()
    start = src.index('elif _action == "wait":')
    end = src.index('elif _action == "hover":', start)
    return src[start:end]


def _compiled(block: str) -> str:
    """The block must compile as executor code does (indent + parse)."""
    block = block.replace('elif _action == "wait":', 'if _action == "wait":', 1)
    wrapped = "async def __exec__():\n" + textwrap.indent(block, "    ")
    ast.parse(wrapped)  # SyntaxError on failure
    return block


class TestWaitPageLoadBranch:
    def test_raw_tpl_documents_p_fix_marker(self):
        raw = FLOW_PAGE_TPL.read_text(encoding="utf-8")
        assert "P-Fix-WaitPageLoad" in raw

    def test_wait_block_compiles(self):
        _compiled(_wait_block())

    def test_page_target_branch_precedes_element_wait(self):
        """The page-load early-exit must run BEFORE the element-text wait —
        otherwise get_by_text('主页面') still times out first."""
        block = _compiled(_wait_block())
        page_idx = block.index('if _target_type == "page":')
        el_idx = block.index("Element state wait")
        assert page_idx < el_idx

    def test_page_branch_reports_page_load(self):
        block = _compiled(_wait_block())
        seg = block[block.index('if _target_type == "page":'):]
        assert '"page_load": True' in seg
        assert 'wait_for_load_state("domcontentloaded"' in seg
        assert 'wait_for_load_state("networkidle"' in seg

    def test_duration_branch_still_first(self):
        """Duration waits ("2 s" / "500ms") must keep priority over the
        page-load branch — a timed wait is explicit user intent."""
        block = _compiled(_wait_block())
        assert block.index("if _duration_seconds is not None:") < block.index(
            'if _target_type == "page":'
        )

    def test_element_wait_branch_untouched_for_non_page_targets(self):
        """Non-page targets (e.g. wait for a toast text) keep the element
        wait path — the page branch is gated on target_type only."""
        block = _compiled(_wait_block())
        seg = block[block.index("Element state wait"):]
        assert 'page.get_by_text(_wait_for, exact=False)' in seg
        assert 'state="visible"' in seg
