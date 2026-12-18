"""P-Fix-CompositeLabelSwitch: `_find_checkbox_by_label` must handle
composite labels rendered from separate elements.

Context (batch 713f5d4b, R16 rerun, switch case 987406833729675264):
label "QA Low Risk" is composited from a "QA" chip + "Low Risk" text on
separate lines — no single text node matches get_by_text(label), and the
row sits outside any .ant-form-item container (cnt_.ant-form-item=0) —
so every pre-existing path missed while 10 [role=switch] elements were
on page. Fix: row-scoped composite match — find the innermost element
containing ALL whitespace fragments of the label, then take the sibling
switch/checkbox/radio, only when it is the UNIQUE selector match inside
the scope (or an ancestor up to 2 levels up).
"""
from pathlib import Path

TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl"
)

MARKER = "P-Fix-CompositeLabelSwitch"
NEXT_PATH = "for _cand in _checkbox_candidates(_root, label):"


def _src() -> str:
    return TPL.read_text(encoding="utf-8")


def _fn() -> str:
    src = _src()
    start = src.index("async def _find_checkbox_by_label")
    end = src.index("async def _find_radio_option_in_container", start)
    return src[start:end]


def _block() -> str:
    fn = _fn()
    start = fn.index(MARKER)
    return fn[start:fn.index(NEXT_PATH, start)]


class TestSourceContract:
    def test_marker_present(self):
        assert MARKER in _fn()

    def test_composite_path_before_candidates_fallback(self):
        fn = _fn()
        i_fix = fn.index(MARKER)
        i_cand = fn.index(NEXT_PATH, i_fix)
        assert i_fix < i_cand, (
            "composite path must run before the _checkbox_candidates "
            "fallback loop inside _find_checkbox_by_label"
        )

    def test_gate_on_multiword_label(self):
        block = _block()
        assert "len(_parts) >= 2" in block, (
            "composite match must only fire for multi-word labels; "
            "single-word labels stay on the pre-existing paths"
        )

    def test_fragments_split_on_whitespace(self):
        block = _block()
        assert "str(label).split()" in block
        assert '" ".join(_parts[:_i])' in block
        assert '" ".join(_parts[_i:])' in block

    def test_fragments_punctuation_stripped(self):
        block = _block()
        assert ".strip(" in block, (
            "parts should shed surrounding punctuation so e.g. "
            "'QA (Low Risk)' still splits into QA / Low Risk"
        )

    def test_innermost_match_xpath(self):
        block = _block()
        assert "contains(normalize-space(.), '" in block
        assert "and not(.//*[contains(normalize-space(.), '" in block, (
            "xpath must select the innermost element containing both "
            "fragments (no matching descendant)"
        )

    def test_unique_match_constraint(self):
        block = _block()
        assert "count() != 1" in block, (
            "a control is only usable when it is the UNIQUE match of its "
            "selector inside the scope — prevents grabbing a sibling "
            "row's switch when fragments split across rows"
        )

    def test_ancestor_ascent_bounded(self):
        block = _block()
        assert 'xpath=.."' in block or 'xpath=..' in block
        assert "range(3)" in block, (
            "ascent must be capped (scope itself + 2 ancestors)"
        )

    def test_selector_tuple_covers_switch_and_checkbox(self):
        block = _block()
        assert '".ant-switch"' in block
        assert '"[role=switch]"' in block
        assert '".el-switch"' in block
        assert '".ant-checkbox-wrapper"' in block
        assert '"input[type=checkbox]"' in block

    def test_row_scan_bounded(self):
        block = _block()
        assert "min(_rn, 5)" in block

    def test_exception_guards(self):
        block = _block()
        assert block.count("try:") >= 2
        assert block.count("except Exception:") >= 2

    def test_uses_pick_checkbox(self):
        block = _block()
        assert "await _pick_checkbox(" in block
