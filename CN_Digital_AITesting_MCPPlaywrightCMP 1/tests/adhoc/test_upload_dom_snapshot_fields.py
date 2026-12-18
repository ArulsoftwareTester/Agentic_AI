"""P-Fix-UploadDomSnapshot: upload-failure diagnostics must carry a DOM
snapshot so the next forensics round can classify the SUT without guessing.

Regression evidence (batch 713f5d4b, guids 6db89e8c / 7cba38f9, 2026-09-26):
  - Cases 994904799163981824 / 1022268582014357504 Step10: "Upload input not
    found" with file_input_count=0 — all discovery strategies exhausted, but
    the diagnostics said NOTHING about what the upload area actually is.
    AntD Upload always renders a (hidden) input[type=file], so page-wide
    input[type=file]=0 AND no .ant-upload match means either the modal bound
    the wrong element or the upload zone is not an AntD Upload — cannot be
    decided offline.

Fix: right before the "Upload input not found" return in the flow form
upload branch, snapshot DOM shapes into diagnostics.dom_snapshot:
  form_tag, ant_upload_count_root, ant_upload_count_page,
  upload_like_count_page, el_upload_count_page, visible_modal_count,
  first_uploadish_class, first_uploadish_text — every read wrapped in
try/except so diagnostics collection can never itself crash the step.

Source-contract test of the flow form_template.py.tpl upload branch.
"""
from __future__ import annotations

from pathlib import Path


FORM_TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/projects/flow/templates/form_template.py.tpl"
)


def _read_tpl_source() -> str:
    return FORM_TPL.read_text(encoding="utf-8")


def _snapshot_block() -> str:
    """Slice from the P-Fix-UploadDomSnapshot marker to the failed return."""
    src = _read_tpl_source()
    marker = "P-Fix-UploadDomSnapshot"
    assert marker in src, (
        "P-Fix-UploadDomSnapshot marker not found in flow form_template.py.tpl"
    )
    start = src.index(marker)
    end = src.index("return _json.dumps(_result)", start)
    return src[start:end]


class TestSourceContract:
    def test_marker_present(self):
        assert "P-Fix-UploadDomSnapshot" in _read_tpl_source()

    def test_snapshot_sits_before_failed_return(self):
        src = _read_tpl_source()
        anchor = src.index("P-Fix-UploadDomSnapshot")
        i_snap = src.index("_dom_snapshot = {}", anchor)
        i_err = src.index('"Upload input not found"', anchor)
        i_ret = src.index("return _json.dumps(_result)", anchor)
        assert i_snap < i_err < i_ret, (
            "Snapshot must be collected BEFORE the failed result dict is built "
            "and returned — diagnostics after return are unreachable."
        )

    def test_all_forensics_keys_present(self):
        block = _snapshot_block()
        required_keys = [
            "form_tag",
            "ant_upload_count_root",
            "ant_upload_count_page",
            "upload_like_count_page",
            "el_upload_count_page",
            "visible_modal_count",
            "first_uploadish_class",
            "first_uploadish_text",
        ]
        for key in required_keys:
            assert f'"{key}"' in block, (
                f"dom_snapshot key '{key}' missing — forensics blind spot"
            )

    def test_snapshot_attached_to_diagnostics(self):
        block = _snapshot_block()
        assert '"dom_snapshot": _dom_snapshot' in block, (
            "dom_snapshot must be attached to the failed result's diagnostics "
            "dict, or it never reaches the PostResult/DB evidence chain."
        )

    def test_every_read_wrapped_in_try_except(self):
        """Diagnostics collection must never crash the step itself."""
        block = _snapshot_block()
        assert block.count("try:") >= 3, (
            "expected >=3 try blocks (form_tag eval / counts / first-uploadish)"
        )
        assert block.count("except Exception:") == block.count("try:"), (
            "every try must have a bare except Exception: — a locator error "
            "here would turn a diagnostics miss into a step crash"
        )

    def test_uploadish_probe_uses_class_substring_and_capped_text(self):
        block = _snapshot_block()
        assert "[class*='upload']" in block, (
            "first-uploadish probe must sweep class-substring matches — the "
            "SUT may not use .ant-upload at all (that is the open question)"
        )
        assert "[:150]" in block, (
            "first_uploadish_text must be capped so a giant node cannot bloat "
            "the PostResult payload"
        )
