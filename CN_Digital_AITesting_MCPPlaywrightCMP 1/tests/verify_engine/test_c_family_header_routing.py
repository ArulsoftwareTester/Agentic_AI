"""R2 (C-family header routing) unit tests.

Root causes pinned by batch 8b1c117c evidence (see
notes/flow_tms/harness/phase2_batch2_case_repair_20260924.md Round 8):

C1 — header-list verify misrouted to row_filter_match.
    "verify 'File Name, Language, ...' text" carries no column/table keywords,
    so C# VerifyIntentBuilder emits target.type="text" and normalize routes it
    to row_filter_match with expected=["<whole string>"] — a single token no
    data row contains → "No data rows found in table for filter match".
    Fix: P-Fix-HeaderListNotRowFilter in verify_runtime.py.tpl — before row
    scanning, expand tokens on ASCII/CJK separators and if >=2 sub-tokens match
    >=60% of the LIVE thead, re-route to a header existence check.
    Evidence: case 1020274525641646080 Step5.

C2 — cell verify with degenerate expected == column name.
    "verify 'Action' cell" with no row/value → _infer_assertion_from_expectation
    falls back expected to the quoted text (= the column name) → runtime
    "Cell text mismatch, operator=equals, expected='Action', actual=''".
    Fix: P-Fix-CellExpectedDegenerate in verify_intent.py (normalize) + 
    P-Fix-CellExplicitEmptyIntent in verify_runtime.py.tpl.
    Evidence: case 1018101071492423680 Step3.

Counter-examples that MUST NOT be harmed:
- real filter intents ("AD1, test, 100") stay row_filter_match (normalize) and
  never re-route at runtime (0% thead match);
- explicit empty-value verifies ("验证表格'Action'列为空值") keep cell semantics
  (expected="") instead of becoming header existence checks;
- cells with a real expected value are untouched.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
import types
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TPL_PATH = (_PROJECT_ROOT /
             "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl")
_VI_PATH = (_PROJECT_ROOT /
            "src/mcp_server/verify_engine/verify_intent.py")

HEADERS = "File Name, Language, Parsing Status, Size, Creator, Created Time, Action"


# ============================================================
# Loader — importlib (avoids the src.mcp_server import cycle),
# mirroring tests/adhoc/test_p15_verify_project_passthrough.py
# ============================================================
def _load_verify_intent():
    src_pkg = types.ModuleType("src")
    src_pkg.__path__ = [str(_PROJECT_ROOT / "src")]
    sys.modules.setdefault("src", src_pkg)
    log_mod = types.ModuleType("src.log")
    log_mod.logger = type("L", (), {
        "info": lambda *a, **k: None, "debug": lambda *a, **k: None,
        "warning": lambda *a, **k: None, "error": lambda *a, **k: None,
    })()
    sys.modules.setdefault("src.log", log_mod)
    mcp_pkg = types.ModuleType("src.mcp_server")
    mcp_pkg.__path__ = [str(_PROJECT_ROOT / "src" / "mcp_server")]
    sys.modules.setdefault("src.mcp_server", mcp_pkg)
    ve_pkg = types.ModuleType("src.mcp_server.verify_engine")
    ve_pkg.__path__ = [str(_PROJECT_ROOT / "src" / "mcp_server" / "verify_engine")]
    sys.modules.setdefault("src.mcp_server.verify_engine", ve_pkg)
    spec = importlib.util.spec_from_file_location(
        "src.mcp_server.verify_engine.verify_intent", _VI_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def vi():
    return _load_verify_intent()


def _norm_out(out: dict) -> dict:
    a = out.get("assertion") or {}
    return {"type": a.get("type"), "operator": a.get("operator"),
            "expected": a.get("expected")}


# ============================================================
# C2 — normalize layer (P-Fix-CellExpectedDegenerate)
# ============================================================
class TestC2CellExpectedDegenerate:
    def test_runtime_dup_label_routes_to_header(self, vi):
        """DB seed 1018101071492423680 Step3 (C#-built runtime shape):
        cell + column=Action + label dup + no value → header existence."""
        out = vi.normalize_verify_intent({
            "action": "verify", "expectation": "verify 'Action' cell",
            "highlight": True, "expected": True,
            "target": {"type": "cell",
                       "semantic_locator": {"context": "table", "column": "Action",
                                            "label": "Action", "row": ""}},
        }, expectation="verify 'Action' cell")
        assert _norm_out(out) == {"type": "table_header",
                                  "operator": "contains_all", "expected": "Action"}

    def test_pool_hint_shape_routes_to_header(self, vi):
        """Pool-level hint shape (pre-C#-build) — same degeneracy, same fix."""
        out = vi.normalize_verify_intent({
            "action": "verify", "target_type": "cell", "context": "table",
            "column": "Action", "row": "", "label": "Action", "value": "",
            "expected": True,
        }, expectation="verify 'Action' cell")
        assert _norm_out(out)["type"] == "table_header"
        assert _norm_out(out)["expected"] == "Action"

    @pytest.mark.parametrize("expectation", [
        "验证表格'Action'列为空值",
        "验证表格“Action”列为空值",          # full-width quote variant
        "Verify the 'Action' cell is empty",
    ])
    def test_explicit_empty_intent_keeps_cell_empty_check(self, vi, expectation):
        """空值 semantics MUST NOT become a header existence check."""
        out = vi.normalize_verify_intent({
            "action": "verify", "target_type": "cell", "context": "table",
            "column": "Action", "row": "", "label": "Action", "value": "",
            "expected": True,
        }, expectation=expectation)
        assert _norm_out(out) == {"type": "table_cell",
                                  "operator": "equals", "expected": ""}

    def test_not_empty_intent_also_cell_semantics(self, vi):
        """非空 → expected="" → runtime legacy non-empty existence check."""
        out = vi.normalize_verify_intent({
            "action": "verify", "target_type": "cell", "context": "table",
            "column": "Action", "row": "", "label": "Action", "value": "",
            "expected": True,
        }, expectation="验证表格'Action'列非空")
        assert _norm_out(out) == {"type": "table_cell",
                                  "operator": "equals", "expected": ""}

    def test_real_value_cell_unaffected(self, vi):
        """A cell verify with a real expected value keeps literal comparison."""
        out = vi.normalize_verify_intent({
            "action": "verify", "target_type": "cell", "context": "table",
            "column": "Status", "row": "first", "label": "Status",
            "value": "Completed", "expected": True,
        }, expectation="验证表格'Status'列首行显示'Completed'")
        assert _norm_out(out) == {"type": "table_cell",
                                  "operator": "equals", "expected": "Completed"}

    def test_degenerate_requires_column_match(self, vi):
        """expected != column (real content) → no reroute."""
        out = vi.normalize_verify_intent({
            "action": "verify", "target_type": "cell", "context": "table",
            "column": "Status", "row": "", "label": "Remove", "value": "",
            "expected": True,
        }, expectation="verify 'Remove' cell")
        out_n = _norm_out(out)
        assert out_n["type"] == "table_cell"
        assert out_n["expected"] != "Status" or out_n["expected"] == ""


# ============================================================
# C1 — normalize layer keeps row_filter_match (runtime owns thead)
# ============================================================
class TestC1NormalizeShape:
    def test_header_list_runtime_shape_stays_row_filter(self, vi):
        """C#-built shape routes to row_filter_match at normalize — the thead
        match-rate gate can only run where the live table is available."""
        out = vi.normalize_verify_intent({
            "action": "verify", "expectation": f"verify '{HEADERS}' text",
            "highlight": True, "expected": True, "value": HEADERS,
            "target": {"type": "text", "expected": True,
                       "semantic_locator": {"context": "table", "label": HEADERS},
                       "value": HEADERS},
        }, expectation=f"verify '{HEADERS}' text")
        assert _norm_out(out) == {
            "type": "row_filter_match", "operator": "contains_all",
            "expected": [HEADERS]}

    def test_real_filter_intent_counter_example(self, vi):
        """NEG: real filter values must stay row_filter_match."""
        out = vi.normalize_verify_intent({
            "action": "verify",
            "expectation": "Verify new combination appears in combinations table",
            "highlight": True, "value": "AD1, test, 100",
            "target": {"type": "text",
                       "semantic_locator": {"context": "table",
                                            "label": "new combination"},
                       "value": "AD1, test, 100"},
        }, expectation="Verify new combination appears in combinations table")
        assert _norm_out(out)["type"] == "row_filter_match"


# ============================================================
# Runtime template — source-level integrity (tpl has no importable
# functions; mirror test_cell_value_probe.py's extraction pattern)
# ============================================================
def _read_tpl_source() -> str:
    code = _TPL_PATH.read_text(encoding="utf-8")
    code = re.sub(r"\{[A-Z_]+\}", "1000", code)
    code = code.replace("__STEP_VARIABLES_JSON__", "{}")
    code = code.replace("__INTENT_JSON__", "{}")
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
    return code


def _header_gate_block() -> str:
    code = _read_tpl_source()
    start = code.find("P-Fix-HeaderListNotRowFilter")
    end = code.find("# P-MultiValueExists", start)
    assert start != -1 and end != -1
    return code[start:end]


def _empty_intent_block() -> str:
    code = _read_tpl_source()
    start = code.find("P-Fix-CellExplicitEmptyIntent")
    end = code.find("# P-Fix: empty expected", start)
    assert start != -1 and end != -1
    return code[start:end]


def _slice_for(assert_type: str) -> str:
    from src.mcp_server.verify_engine.verify_executor import (
        _slice_verify_dispatch,
    )
    return _slice_verify_dispatch(_read_tpl_source(), assert_type)


class TestRuntimeTemplateIntegrity:
    def test_template_still_parses(self):
        ast.parse(_read_tpl_source())

    def test_gate_placement_between_crossstep_and_multivalue(self):
        """The gate must run after CrossStepAutoLink (real data values bypass it)
        and before P-MultiValueExists (exists-semantics must not mask tokens)."""
        code = _read_tpl_source()
        cross_idx = code.find("P-CrossStepAutoLink")
        gate_idx = code.find("P-Fix-HeaderListNotRowFilter")
        mv_idx = code.find("P-MultiValueExists")
        assert -1 < cross_idx < gate_idx < mv_idx

    def test_gate_thresholds(self):
        """Spec R2: >=2 tokens AND >=60% live-the match rate."""
        block = _header_gate_block()
        assert "len(_hfr_sub_tokens) >= 2" in block
        assert ">= 0.6" in block

    def test_gate_separator_regex(self):
        """ASCII comma / full-width comma / semicolon variants /、 + quote strip."""
        block = _header_gate_block()
        m = re.search(r"_re\.split\(r\"([^\"]+)\"", block)
        assert m, "split regex not found in gate block"
        splitter = re.compile(m.group(1))
        parts = splitter.split("File Name，Language；Size、Creator")
        assert [p.strip() for p in parts] == ["File Name", "Language", "Size", "Creator"]
        parts = splitter.split("File Name, Language, Action")
        assert [p.strip() for p in parts] == ["File Name", "Language", "Action"]

    def test_gate_strips_quote_variants(self):
        block = _header_gate_block()
        m = re.search(r'\.strip\("((?:\\.|[^"])*)"\)', block)
        assert m, "quote-strip set not found in gate block"
        quotes = m.group(1)
        for ch in ("'", '"', "“", "”", "‘", "’", "「", "」"):
            assert ch in quotes, f"quote variant {ch!r} missing from strip set"

    def test_row_filter_slice_keeps_header_gate(self):
        """The sliced dispatch the executor actually runs must keep the gate."""
        sliced = _slice_for("row_filter_match")
        assert "row_filter_header_reroute" in sliced
        assert ">= 0.6" in sliced

    def test_table_cell_slice_keeps_empty_intent_check(self):
        sliced = _slice_for("table_cell")
        assert "is_empty" in sliced

    def test_empty_intent_checked_before_legacy_non_empty(self):
        """Explicit-empty must precede the legacy empty-expected branch — the
        legacy branch treats "" as a NON-EMPTY check (opposite semantics)."""
        code = _read_tpl_source()
        cei_idx = code.find("P-Fix-CellExplicitEmptyIntent")
        legacy_idx = code.find("# P-Fix: empty expected", cei_idx)
        assert -1 < cei_idx < legacy_idx


# ============================================================
# Anti-drift lock: normalize keyword tuple vs runtime regex
# ============================================================
def _normalize_empty_keywords() -> tuple:
    src = _VI_PATH.read_text(encoding="utf-8")
    m = re.search(
        r"_c2_empty_intent = not _c2_not_empty and any\(k in _c2_exp_l "
        r"for k in \(\s*(.*?)\)\)",
        src, re.S)
    assert m, "normalize empty-keyword tuple not found"
    return tuple(re.findall(r'"([^"]+)"', m.group(1)))


def _runtime_empty_regex_pattern() -> str:
    block = _empty_intent_block()
    m = re.search(r"_re\.search\(\s*r\"([^\"]+)\"", block)
    assert m, "runtime empty-intent regex not found"
    return m.group(1)


class TestKeywordListSync:
    def test_every_normalize_keyword_is_matched_by_runtime_regex(self):
        """A keyword normalize understands but the runtime regex misses would
        emit expected="" that the legacy branch then treats as NON-EMPTY —
        a silent semantic inversion."""
        pattern = _runtime_empty_regex_pattern()
        rx = re.compile(pattern, re.I)
        for kw in _normalize_empty_keywords():
            assert rx.search(kw), f"keyword {kw!r} missing from runtime regex"

    def test_every_runtime_alternative_exists_in_normalize(self):
        """The reverse direction: a runtime-only keyword is dead routing."""
        normalize_kws = _normalize_empty_keywords()
        pattern = _runtime_empty_regex_pattern()
        alts = [a.strip() for a in pattern.split("|")]
        for alt in alts:
            core = alt.strip("\\b")
            assert core in normalize_kws, f"regex alt {alt!r} missing from normalize"


# ============================================================
# R18 E4a — P-Fix-HeaderListSpaceJoined
# ============================================================
def _word_split_rule(tokens):
    """Mirror of the template's word-split rule (kept in sync by the tests
    below): after comma-splitting, a SINGLE token with >=3 space-separated
    words is retried at word granularity."""
    sub_tokens = []
    for tok in tokens:
        for st in re.split(r"[，,；;、]", str(tok)):
            st = st.strip().strip("\"'“”‘’「」『』").strip()
            if st and st not in sub_tokens:
                sub_tokens.append(st)
    if len(sub_tokens) == 1 and len(sub_tokens[0].split()) >= 3:
        sub_tokens = sub_tokens[0].split()
    return sub_tokens


class TestHeaderListSpaceJoined:
    """R18 E4a: C# VerifyIntentBuilder strips quotes and JOINS quoted column
    names with SPACES → one filter token → the >=2 gate never fired and all
    rows mismatched (batch 8b1c117c TB List-3/-5, "Filter mismatch: 10 of 10
    rows"). Word-level retry when comma-split yields exactly 1 token with
    >=3 words."""

    SPACE_JOINED = "# Term Base Name Languages Terms Import Status Creator Created Action"

    def test_word_split_before_gate(self):
        """The word-split retry must sit between the comma split and the
        >=2 gate inside the gate block."""
        block = _header_gate_block()
        split_idx = block.find("P-Fix-HeaderListSpaceJoined")
        gate_idx = block.find("len(_hfr_sub_tokens) >= 2")
        assert -1 < split_idx < gate_idx

    def test_space_joined_header_list_splits_to_words(self):
        got = _word_split_rule([self.SPACE_JOINED])
        assert got == ["#", "Term", "Base", "Name", "Languages", "Terms",
                       "Import", "Status", "Creator", "Created", "Action"]
        assert len(got) >= 2  # gate now fires

    def test_comma_list_unchanged(self):
        """Existing R2 comma-separated token list keeps its sub-tokens."""
        got = _word_split_rule(["File Name, Language, Action"])
        assert got == ["File Name", "Language", "Action"]

    def test_short_single_token_not_split(self):
        """NEG: a single token with <3 words is not word-split (real filter
        values like 'New York' stay one token)."""
        got = _word_split_rule(["New York"])
        assert got == ["New York"]

    def test_space_joined_slice_keeps_word_split(self):
        sliced = _slice_for("row_filter_match")
        assert "_hfr_sub_tokens[0].split()" in sliced


# ============================================================
# R18 E3 — P-Fix-TooltipVerify
# ============================================================
class TestTooltipVerify:
    """R18 E3: hover-then-verify steps carry label='tooltip' (or hint={} →
    search text from action prose), so get_by_text('tooltip') never matches
    the live tooltip content (batch 8b1c117c: 6 "Text not found: tooltip"
    failures). The text-assert branch now checks tooltip VISIBILITY first."""

    def test_template_still_parses(self):
        ast.parse(_read_tpl_source())  # sanity: E3 edit kept the tpl valid

    def test_tooltip_block_after_generic_noun_guard(self):
        """The tooltip early-exit must sit AFTER the generic-noun guard and
        BEFORE the label-anchor fallback — it must pre-empt the element
        search entirely."""
        code = _read_tpl_source()
        gn_idx = code.find('if _gn_text in ("field", "input", "value", "element", "form field"):')
        tt_idx = code.find("P-Fix-TooltipVerify")
        anchor_idx = code.find("P-Fix-LabelAnchorTextValue")
        assert -1 < gn_idx < tt_idx < anchor_idx

    def test_text_slice_keeps_tooltip_branch(self):
        """The sliced dispatch the executor actually runs keeps the tooltip
        early-exit (comment markers are stripped by ast.unparse, so assert
        on code, not comments)."""
        sliced = _slice_for("text")
        assert '.ant-tooltip:not(.ant-tooltip-hidden)' in sliced
        assert "tooltip_visibility" in sliced

    def test_positive_only_gate(self):
        """Negative assertions (expected=false) keep the original search
        path — the tooltip branch is gated on _should_exist is not False."""
        block_start = _read_tpl_source().find("P-Fix-TooltipVerify")
        code = _read_tpl_source()[block_start:block_start + 3000]
        end = code.find("# P-Fix-LabelAnchorTextValue")
        block = code[: end if end != -1 else 3000]
        assert "_should_exist is not False" in block

    def test_tooltip_marker_set(self):
        """Search-text markers that trigger the tooltip check."""
        code = _read_tpl_source()
        m = re.search(r'_tt_lower in \(([^)]+)\)', code)
        assert m, "tooltip marker tuple not found"
        markers = [s.strip().strip('"') for s in m.group(1).split(",")]
        for wanted in ("tooltip", "提示", "悬浮提示", "悬停提示"):
            assert wanted in markers, f"marker {wanted!r} missing"
        # concrete labels must NOT trigger the branch
        for not_marker in ("Terms", "Status", "Created"):
            assert not_marker.lower() not in markers
