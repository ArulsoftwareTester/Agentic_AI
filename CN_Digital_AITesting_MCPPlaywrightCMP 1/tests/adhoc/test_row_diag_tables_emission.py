"""P-Fix-RowDiag: row-level locator failure must emit a table inventory so
"No row found (row_spec=first)" under an open modal can be classified.

Regression evidence (batch 713f5d4b, guid 6b1fff99, 2026-09-26):
  - Case 1022378341086400512 Step12: click table icon Delete (column SG Name,
    title 'flow_SGB.docx') inside the create-project dialog failed with
    "No row found (row_spec=first)". The row field in the stored intent is ""
    (empty) → upstream default "first" → _locate_row("first") returned None —
    meaning the BOUND table had no visible data rows. Two candidate causes are
    statically indistinguishable:
      (a) modal-scope .first bound the wrong (empty) table in the dialog,
      (b) the intended Style Guide table really had no data rows.
    The failure dict carried no DOM facts to tell them apart.

Fix: the P0+ row-failure branch now computes a guarded _diag_tables block —
bound table_type/class/data-row/list-item counts plus pro_list/ant/el/vxe
table counts for both the modal scope and the page scope.

Source-contract tests (block lives inside async template code — not exec-able
without a page).
"""
from __future__ import annotations

from pathlib import Path

TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/projects/flow/templates/table_template.py.tpl"
)


def _read_tpl_source() -> str:
    return TPL.read_text(encoding="utf-8")


def _diag_block() -> str:
    src = _read_tpl_source()
    anchor = src.index("P-Fix-RowDiag")
    end = src.index(")", src.index('"_diag_tables": _row_diag,', anchor)) + 1
    return src[src.rindex("if not _row_el:", 0, anchor):end]


class TestSourceContract:
    def test_marker_present(self):
        assert "P-Fix-RowDiag" in _read_tpl_source(), (
            "P-Fix-RowDiag fix comment missing from flow table_template"
        )

    def test_failure_dict_carries_diag_tables(self):
        block = _diag_block()
        assert '"_diag_tables": _row_diag' in block, (
            "row-failure dict must carry _diag_tables"
        )

    def test_diag_computed_before_return(self):
        block = _diag_block()
        i_bound = block.index("bound_data_rows")
        i_ret = block.index("return _json.dumps")
        assert i_bound < i_ret, (
            "_row_diag must be computed before the failure return — otherwise "
            "the dict stays empty"
        )

    def test_diag_covers_both_scopes(self):
        block = _diag_block()
        for scope in ("modal", "page"):
            assert '"%s"' % scope in block, "scope %s missing from _row_diag" % scope
        for kind in ("pro_list", "ant", "el", "vxe"):
            assert '"%s"' % kind in block, "table kind %s missing" % kind

    def test_diag_is_exception_guarded(self):
        block = _diag_block()
        assert block.count("except Exception:") >= 2, (
            "each _row_diag computation must be try/except-guarded — diagnostics "
            "must never replace the original failure"
        )

    def test_existing_locator_failed_flags_kept(self):
        block = _diag_block()
        for key in ('"_locator_failed": True', '"_locator_icon_name": "row"',
                    '"_locator_target_text": str(_row)'):
            assert key in block, "P0+ flag %s must be preserved" % key
