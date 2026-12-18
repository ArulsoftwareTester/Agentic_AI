"""P-Fix-VerifyPlaceholderTarget — 'verify <search-label> text' resolves the
control, not page text (2026-09-09).

Root cause (batch d41e06c4, spec activate-fixes-regen-stale-cases-bf9481e4):
P4/P27 search scenarios emit `verify '<search label>' text` where the label
is an INPUT's placeholder ('Search quote name', 'Filter by Opp ID, Opp Name,
Deal ID, Deal Name', 'Search title, account, CRM ID', ...). A placeholder is
never page text, so the text chain either failed with 'Text not found' or a
loose has_text filter grabbed the post-fill empty-state message
('Text mismatch' vs 'No deals match the current filters.').

Fix contract in verify_runtime.py.tpl:
  1. `_verify_candidates` puts `ctx.get_by_placeholder(_search_text)` FIRST —
     the control wins over text candidates.
  2. Before `_txt = await _el.text_content()`, a form-control branch
     (tagName input/textarea/select) treats the assertion as presence:
     pass via 'placeholder_control_visible' when visible, fail fast when not.

B10 compliance: the fix never READS input values (no filter_token harvest) —
it matches the placeholder ATTRIBUTE of the labeled control and checks
visibility. Search criteria stay out of record data.
"""
from __future__ import annotations

import py_compile
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
VERIFY_RUNTIME_TPL = (
    REPO / "src" / "mcp_server" / "verify_engine" / "templates"
    / "verify_runtime.py.tpl"
)

MARKER = "P-Fix-VerifyPlaceholderTarget"


def _read_tpl_source() -> str:
    return VERIFY_RUNTIME_TPL.read_text(encoding="utf-8")


def _rendered_source() -> str:
    """The way helper_bundle renders the template before exec."""
    src = _read_tpl_source()
    return (
        src.replace("{FAST_TIMEOUT}", "5000")
        .replace("{LOAD_TIMEOUT}", "10000")
        .replace("{NAV_TIMEOUT}", "15000")
    )


class TestPlaceholderTargetFixContract:
    def test_marker_present(self):
        assert MARKER in _read_tpl_source(), (
            f"{MARKER} comment must document the fix in verify_runtime.py.tpl"
        )

    def test_placeholder_candidate_precedes_text_candidates(self):
        src = _read_tpl_source()
        marker_idx = src.index("def _verify_candidates(ctx):", src.index(MARKER) - 4000)
        block_end = src.index("_el = await _find_in_context", marker_idx)
        block = src[marker_idx:block_end]
        ph_idx = block.index("ctx.get_by_placeholder(_search_text)")
        txt_idx = block.index("_text_candidates(ctx, _search_text)")
        assert ph_idx < txt_idx, (
            "get_by_placeholder must be tried BEFORE text candidates — the "
            "control wins and the loose has_text filter must not grab the "
            "empty-state message first"
        )

    def test_control_branch_precedes_text_comparison(self):
        src = _read_tpl_source()
        tag_idx = src.index('_ctrl_tag in ("input", "textarea", "select")')
        txt_idx = src.index("_txt = await _el.text_content()", tag_idx)
        via_idx = src.index('"via": "placeholder_control_visible"', tag_idx)
        assert via_idx < txt_idx, (
            "form-control presence check must run before the text comparison — "
            "text_content() of an input is empty → guaranteed mismatch"
        )

    def test_b10_compliance_no_value_harvest(self):
        """The fix must NOT read input values (B10: search criteria are not
        record data). Placeholder matching targets the labeled control's
        attribute; the branch only checks visibility."""
        marker_idx = _read_tpl_source().index(MARKER)
        branch_end = _read_tpl_source().index("_txt = await _el.text_content()", marker_idx)
        block = _read_tpl_source()[marker_idx:branch_end]
        for banned in ("input_value(", '.input_value', "_cross_step_values"):
            assert banned not in block, (
                f"'{banned}' must not appear in the placeholder-target block — "
                "reading input values would re-introduce the B10 bug"
            )

    def test_rendered_template_compiles(self):
        rendered = _rendered_source()
        # the dispatch block is bare top-level `await` — wrap for compile
        wrapped = "async def _compile_check():\n" + "\n".join(
            ("    " + ln if ln.strip() else ln) for ln in rendered.splitlines()
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix="_pfix_vpt.py", delete=False, encoding="utf-8"
        ) as f:
            f.write(wrapped)
            tmp = f.name
        try:
            py_compile.compile(tmp, doraise=True)
        finally:
            Path(tmp).unlink(missing_ok=True)
