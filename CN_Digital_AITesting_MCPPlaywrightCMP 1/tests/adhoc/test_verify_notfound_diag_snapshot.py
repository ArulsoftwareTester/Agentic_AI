"""P-Fix-VerifyNotFoundDiag: the checked/unchecked verify "not found"
branch must snapshot page truth before failing.

Context (batch 713f5d4b, guid fd0f28fd, R15): Step10 "Checkbox not
found: QA Low Risk" — the .ant-switch locator fix was live but the
document/edit page was in an empty state (DOM audit: no form items, no
switch anywhere), so the locator chain never had a target. A bare
"not found" cannot distinguish locator gap from absent element; this
fix injects a `_verify_diag` dict (url, body text head, switch/checkbox
inventories, collapse panel headers/active state, frame count) into the
failure payload so the next rerun classifies without guessing.
"""
from pathlib import Path

TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl"
)


def _src() -> str:
    return TPL.read_text(encoding="utf-8")


def _diag_block() -> str:
    src = _src()
    anchor = src.index("P-Fix-VerifyNotFoundDiag")
    start = src.index("_verify_diag = {}", anchor)
    end = src.index("return _json.dumps", start)
    return src[start:end]


class TestSourceContract:
    def test_marker_present(self):
        assert "P-Fix-VerifyNotFoundDiag" in _src()

    def test_diag_computed_before_failed_return(self):
        src = _src()
        anchor = src.index("P-Fix-VerifyNotFoundDiag")
        i_build = src.index("_verify_diag = {}", anchor)
        i_ret = src.index('"_verify_diag": _verify_diag', anchor)
        assert i_build < i_ret, (
            "_verify_diag must be built before the failure payload that "
            "carries it"
        )

    def test_negation_path_untouched(self):
        """expected_exists=False must pass without paying for the diag."""
        src = _src()
        i_neg = src.index("universal_verify_engine_negation")
        i_diag = src.index("P-Fix-VerifyNotFoundDiag")
        assert i_neg < i_diag, (
            "the early-pass negation return must come before the diag block"
        )

    def test_body_text_capped(self):
        block = _diag_block()
        assert '_body_txt[:1500]' in block
        assert '"body_text_len"' in block

    def test_switch_inventory_selectors(self):
        block = _diag_block()
        for sel in ("[role=switch]", ".ant-switch", ".el-switch",
                    "input[type=checkbox]", ".recommended-item",
                    ".ant-form-item"):
            assert sel in block, f"switch inventory missing {sel!r}"

    def test_panel_state_captured(self):
        block = _diag_block()
        assert '"panel_headers"' in block
        assert ".of-collapse-panel-header-title" in block
        assert '"collapse_active"' in block
        assert ".ant-collapse-item-active" in block

    def test_every_capture_exception_guarded(self):
        """A diag helper must never be the reason a verify fails."""
        block = _diag_block()
        assert block.count("try:") >= 6
        assert block.count("except Exception:") >= 6

    def test_frames_counted(self):
        block = _diag_block()
        assert '"frames"' in block
        assert "page.frames" in block
