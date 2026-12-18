"""P-Fix-UploadModalInnerHTML: upload-not-found diagnostics must dump the
bound form's and the modal's innerHTML head.

Regression evidence (batch 713f5d4b, guid 6db89e8c / 7cba38f9, 2026-09-26):
  - Both cases Step10 (upload, label "Select / drag TM file to upload") on
    /tms/termBase: form_type=modal-form correctly bound FORM.ant-form
    ant-form-vertical, but page-wide input[type=file]=0, [class*='upload']=0,
    ant_upload=0, el_upload=0 while visible_modal_count=1. The Import modal's
    dropzone is a custom shape no class heuristic can name, and the existing
    dom_snapshot had nothing that reveals what the modal actually contains.

Fix: the P-Fix-UploadDomSnapshot block now also captures
form_inner_html_head / form_inner_html_len and modal_inner_html_head /
modal_inner_html_len (guarded, first 1500 chars) so the next forensics round
can classify the real dropzone element.

Source-contract tests (block lives inside async template code — not exec-able
without a page).
"""
from __future__ import annotations

from pathlib import Path

TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/projects/flow/templates/form_template.py.tpl"
)


def _read_tpl_source() -> str:
    return TPL.read_text(encoding="utf-8")


def _snapshot_slice() -> str:
    src = _read_tpl_source()
    anchor = src.index("P-Fix-UploadDomSnapshot")
    end = src.index('"error": "Upload input not found"', anchor)
    return src[anchor:end]


class TestSourceContract:
    def test_marker_present(self):
        assert "P-Fix-UploadModalInnerHTML" in _read_tpl_source(), (
            "P-Fix-UploadModalInnerHTML fix comment missing from flow form_template"
        )

    def test_form_and_modal_innerhtml_captured(self):
        block = _snapshot_slice()
        for key in ("form_inner_html_head", "form_inner_html_len",
                    "modal_inner_html_head", "modal_inner_html_len"):
            assert '_dom_snapshot["%s"]' % key in block, (
                "dom_snapshot must capture %s" % key
            )

    def test_captured_before_failure_result(self):
        src = _read_tpl_source()
        i_html = src.index('modal_inner_html_head', src.index("P-Fix-UploadModalInnerHTML"))
        i_result = src.index('"error": "Upload input not found"', i_html)
        assert i_html < i_result, (
            "innerHTML capture must run before the failure result is built"
        )

    def test_exception_guarded(self):
        block = _snapshot_slice()
        assert block.count("except Exception:") >= 2, (
            "innerHTML capture must be try/except-guarded — diagnostics must "
            "never replace the original failure"
        )

    def test_modal_scope_is_visible_ant_modal(self):
        block = _snapshot_slice()
        assert '.ant-modal-content:visible' in block, (
            "modal innerHTML must come from the visible AntD modal content"
        )

    def test_head_truncated(self):
        block = _snapshot_slice()
        assert block.count("[:1500]") >= 2, (
            "innerHTML heads must be truncated — full modal HTML can carry "
            "megabytes of inline styles/svg"
        )
