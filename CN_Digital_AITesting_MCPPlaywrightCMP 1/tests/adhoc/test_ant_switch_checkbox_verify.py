"""P-Fix-AntSwitchVerify: AntD switch must be locatable by sibling/form-item
label text in the checked/unchecked verify chain.

Regression evidence (batch 713f5d4b, guid fd0f28fd, 2026-09-26):
  - Case 987406833729675264 Step10: verify target_type=switch label
    "QA Low Risk" failed with "Checkbox not found: QA Low Risk"
    (_root_cause=ELEMENT_NOT_FOUND). _is_choice_checked already reads
    ant-switch-checked / [role=switch] state, but _find_checkbox_by_label's
    selector tuples had no .ant-switch — so a switch labelled by sibling text
    (not its accessible name) could never be located. Locate/state capability
    mismatch.

Fix: add ".ant-switch" to the three selector tuples in
_find_checkbox_by_label (form-item label path, form-item row path, nearby
plain-text path) and add an AntD form-item-label-keyed .ant-switch candidate
to _checkbox_candidates.

Source-contract tests (the tuples live inside async template code with
playwright locators — not exec-able without a page).
"""
from __future__ import annotations

from pathlib import Path

TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl"
)


def _read_tpl_source() -> str:
    return TPL.read_text(encoding="utf-8")


def _find_checkbox_by_label_slice() -> str:
    src = _read_tpl_source()
    start = src.index("async def _find_checkbox_by_label")
    end = src.index("\nasync def ", start + 10)
    return src[start:end]


def _checkbox_candidates_slice() -> str:
    src = _read_tpl_source()
    start = src.index("def _checkbox_candidates")
    end = src.index("async def _pick_checkbox", start)
    return src[start:end]


def _sel_tuple_lines(block: str) -> list:
    """Extract each 'for _sel in (...)' tuple, merging multi-line continuations."""
    out, buf = [], None
    for ln in block.splitlines():
        if buf is None:
            if "for _sel in (" in ln:
                buf = ln
                if ln.rstrip().endswith("):"):
                    out.append(buf)
                    buf = None
        else:
            buf += " " + ln.strip()
            if ln.rstrip().endswith("):"):
                out.append(buf)
                buf = None
    return out


class TestSourceContract:
    def test_marker_present(self):
        assert "P-Fix-AntSwitchVerify" in _read_tpl_source(), (
            "P-Fix-AntSwitchVerify fix comment missing from verify_runtime"
        )

    def test_all_selector_tuples_contain_ant_switch(self):
        tuples = _sel_tuple_lines(_find_checkbox_by_label_slice())
        assert len(tuples) == 4, (
            "expected exactly 4 'for _sel in (...)' tuples in "
            "_find_checkbox_by_label, got %d" % len(tuples)
        )
        for i, ln in enumerate(tuples):
            assert '".ant-switch"' in ln, (
                "selector tuple #%d lost .ant-switch — switch labelled by "
                "sibling text becomes unlocatable again (guid fd0f28fd Step10). "
                "Tuple 4 is the pre-existing P-Fix-AudioAccel last resort; "
                "tuples 1-3 are the earlier strategies this fix covered."
                % (i + 1)
            )

    def test_checkbox_candidates_has_ant_switch_paths(self):
        block = _checkbox_candidates_slice()
        assert (
            '.locator("label.el-checkbox, .el-checkbox, .ant-checkbox-wrapper, .ant-switch")'
            in block
        ), "form-item filtered locator list must include .ant-switch"
        assert (
            '".ant-form-item:has(.ant-form-item-label:has-text(\'" + esc + "\')) .ant-switch"'
            in block
        ), (
            "AntD form-item-label-keyed .ant-switch candidate missing — this is "
            "the most likely DOM shape for a settings switch"
        )

    def test_state_reader_still_supports_ant_switch(self):
        """Capability pairing: locate support (this fix) must match state-read
        support (_is_choice_checked) — if state reading loses ant-switch, the
        located element would report state mismatch."""
        src = _read_tpl_source()
        assert "ant-switch-checked" in src
        assert '[role="switch"]' in src

    def test_switch_candidates_kept_before_fix_scope(self):
        """Pre-existing accessible-name candidates must remain (regression
        guard for get_by_role('switch') and inner-text filter)."""
        block = _checkbox_candidates_slice()
        assert 'ctx.get_by_role("switch", name=label)' in block
        assert 'ctx.locator(".ant-switch").filter(has=ctx.get_by_text(label' in block
