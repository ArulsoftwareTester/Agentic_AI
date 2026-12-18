"""P-Fix-ColumnAwareTableBind: `_locate_table` must prefer the table whose
thead carries the step's target column label.

Context (batch 713f5d4b, guid 6b1fff99, R16 rerun, row case
1022378341086400512): create-project dialog holds 3 ant-tables —
idx0 TM (0 rows, head "#TM Name ...") / idx1 TB (0 rows, head "#TB
Name ...") / idx2 SG (1 row, head "# SG Name ..."). `.first` bound idx0
and the step failed with "No row found (row_spec=first)" while the SG
table — the one whose thead contains the target column "SG Name" — held
the data row. Fix: when semantic_locator.column is set, scan candidate
tables (modal scope first, then page scope) and bind the first whose
thead inner_text contains the column label; the .first cascade stays as
the fallback for every other case.
"""
from pathlib import Path

TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/projects/flow/templates/table_template.py.tpl"
)

MARKER = "P-Fix-ColumnAwareTableBind"


def _src() -> str:
    return TPL.read_text(encoding="utf-8")


def _fn() -> str:
    src = _src()
    start = src.index("async def _locate_table")
    end = src.index("return (None, None)", start)
    return src[start:end]


def _block() -> str:
    fn = _fn()
    start = fn.index(MARKER)
    # block ends where the pre-existing modal .first attempt resumes
    return fn[start:fn.index("if _modal_scope:", fn.index("# 优先在模态框内找", start))]


class TestSourceContract:
    def test_marker_present(self):
        assert MARKER in _fn()

    def test_column_label_from_semantic(self):
        block = _block()
        assert '_semantic.get("column")' in block
        assert 'str(_semantic.get("column") or "").strip()' in block

    def test_noop_without_column_label(self):
        fn = _fn()
        i_gate = fn.index("if _col_label:")
        assert i_gate > fn.index(MARKER), (
            "binding override must be gated on a non-empty column label — "
            "no label means the .first cascade behaves exactly as before"
        )

    def test_modal_scope_first_then_page(self):
        block = _block()
        assert '([_modal_scope] if _modal_scope else []) + [""]' in block, (
            "scan order must be modal scope first (modal-first principle), "
            "then whole page"
        )

    def test_table_type_priority_order(self):
        block = _block()
        i_plt = block.index('".pro-list-table"')
        i_ant = block.index('".ant-table"')
        i_el = block.index('".el-table"')
        i_vxe = block.index('".vxe-table"')
        assert i_plt < i_ant < i_el < i_vxe, (
            "type priority must mirror the existing cascade order"
        )

    def test_thead_contains_column_label(self):
        block = _block()
        assert '"thead"' in block
        assert "_col_label in _c_head" in block

    def test_table_scan_bounded(self):
        block = _block()
        assert "min(_tn, 8)" in block, (
            "per-scope table scan must be capped"
        )

    def test_returns_type_and_element(self):
        block = _block()
        assert '(_t_sel_.lstrip("."), _c_el)' in block

    def test_block_before_first_table_attempt(self):
        fn = _fn()
        i_fix = fn.index(MARKER)
        i_modal_first = fn.index("_mplt = page.locator", i_fix)
        assert i_fix < i_modal_first, (
            "column-aware pass must run before the .first attempts"
        )

    def test_exception_guards(self):
        block = _block()
        assert block.count("try:") >= 2
        assert block.count("except Exception:") >= 2

    def test_thead_read_guarded(self):
        block = _block()
        assert "inner_text(timeout=" in block, (
            "thead read must be time-boxed so non-matching candidates "
            "fail fast"
        )
        assert "except Exception:\n                        continue" in block
