"""P-Fix-RowDiagTablesDetail: the row-failure `_diag_tables` payload must
carry per-table identity, not just counts.

Context (batch 713f5d4b, guid 6b1fff99, R15): Step12 "No row found
(row_spec=first)" — `_diag_tables` showed the bound table was
"ant-table ant-table-empty" (0 data rows) among 3 modal / 4 page
ant-tables. Count-only inventory cannot tell whether one of the UNBOUND
tables holds the data row (harness bound the wrong table) or the real
table is genuinely empty (SUT state). This fix dumps per-table class,
data-row count and header text for up to 6 ant-tables per scope.
"""
from pathlib import Path

TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/projects/flow/templates/table_template.py.tpl"
)


def _src() -> str:
    return TPL.read_text(encoding="utf-8")


def _block() -> str:
    src = _src()
    anchor = src.index("P-Fix-RowDiagTablesDetail")
    start = src.index("try:", anchor)
    end = src.index("return _json.dumps({", start)
    return src[start:end]


class TestSourceContract:
    def test_marker_present(self):
        assert "P-Fix-RowDiagTablesDetail" in _src()

    def test_detail_computed_before_return_payload(self):
        src = _src()
        anchor = src.index("P-Fix-RowDiagTablesDetail")
        i_build = src.index("_row_diag[\"ant_tables_\"", anchor)
        i_ret = src.index('"_diag_tables": _row_diag', anchor)
        assert i_build < i_ret, (
            "per-table detail must be computed before the failure payload "
            "is serialized"
        )

    def test_both_scopes_covered(self):
        block = _block()
        assert '("modal", ".ant-modal-content:visible")' in block
        assert '("page", "body")' in block
        assert '"ant_tables_" + _scope_name' in block

    def test_per_table_identity_keys(self):
        block = _block()
        assert '"cls"' in block and "el.className" in block
        assert '"rows"' in block
        assert "tr:not(.ant-table-placeholder)" in block
        assert '"head"' in block and "thead" in block

    def test_table_scan_bounded(self):
        block = _block()
        assert "min(_tn, 6)" in block, (
            "per-scope table scan must be capped at 6 tables"
        )

    def test_thead_guarded_against_missing(self):
        block = _block()
        assert block.count("if await _thead.count() > 0") == 1

    def test_exception_guards(self):
        block = _block()
        assert block.count("try:") >= 4
        assert block.count("except Exception:") >= 4
