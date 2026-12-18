"""P5-Fix (IntentTypeInference): Unit tests for verify_intent.py normalize fix.

Root cause (V9 batch failures after P1/P2 fixes):
  - V9 verify intents emitted by the LLM look like:
      {"action": "verify", "target_type": "toast",
       "assertion": {"operator": "visible", "expected": true}}
  - Note: assertion.type is MISSING. Only operator and expected are present.
  - normalize_verify_intent line 1288 was:
      assertion_type = _lower(assertion.get("type") or "text")
    So when type was missing, it defaulted to "text".
  - Downstream, the verify_executor.py slicer keeps only branches matching
    assertion_type. With type="text", the visible/toast branches added by
    P1-VerifyBooleanExpected in verify_runtime.py.tpl were STRIPPED.
  - Result: P1 fix never fired at runtime → "Text not found: True"
    failures persisted across P19/P10 cases. Pass rate stuck at 0%.

Fix (verify_intent.py normalize_verify_intent):
  Before defaulting to "text", infer assertion.type from:
    1. operator in (visible, hidden, disappears, appears, invalid) -> "visible"
    2. target_type in (toast, notification) -> that type
    3. otherwise -> "text" (original default)
  The inferred type is written back to assertion["type"] so downstream
  (slicer + template) see the correct type. P1's runtime fallback in
  verify_runtime.py.tpl remains as a second layer of defense.

Cross-project applicability:
  - The fix lives in shared verify_intent.py (used by ALL projects).
  - Any project whose LLM emits {operator: "visible", expected: true}
    without an explicit assertion.type benefits — not specific to
    testing_coworker.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

# verify_intent.py lives at src/mcp_server/verify_engine/verify_intent.py and
# uses `from ...log import logger` (3 dots). The package structure is:
#   src (top) -> log (subpkg with __init__ re-exporting logger)
#   src (top) -> mcp_server -> verify_engine -> verify_intent
# So `...log` from `src.mcp_server.verify_engine.verify_intent` resolves to
# `src.log`. We need to load verify_intent.py with __package__ set to
# `src.mcp_server.verify_engine` and have `src`, `src.log` available in
# sys.modules. mcp_server/__init__.py has a circular import (playwright_tools
# ↔ playwright_manager), so we bypass it by injecting a fake mcp_server.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_SRC = _PROJECT_ROOT / "src"
_MOD_PATH = _SRC / "mcp_server" / "verify_engine" / "verify_intent.py"


def _load_verify_intent_module():
    """Load verify_intent.py with the correct `src.*` package context."""
    # Ensure `src` is importable as a package (real one, since src/__init__.py
    # exists and does NOT trigger the circular import).
    if "src" not in sys.modules:
        src_init = _SRC / "__init__.py"
        if src_init.exists():
            # Load the real src package
            spec_src = importlib.util.spec_from_file_location(
                "src", src_init, submodule_search_locations=[str(_SRC)]
            )
            mod_src = importlib.util.module_from_spec(spec_src)
            mod_src.__package__ = "src"
            sys.modules["src"] = mod_src
            try:
                spec_src.loader.exec_module(mod_src)
            except Exception:
                # src/__init__.py may have its own imports that fail; fall back
                # to a bare namespace package.
                bare = types.ModuleType("src")
                bare.__path__ = [str(_SRC)]
                bare.__package__ = "src"
                sys.modules["src"] = bare
        else:
            bare = types.ModuleType("src")
            bare.__path__ = [str(_SRC)]
            bare.__package__ = "src"
            sys.modules["src"] = bare

    # Load the REAL src.log package (it has a simple __init__.py that
    # re-exports logger from src.log.logger). This satisfies `from ...log
    # import logger` in verify_intent.py.
    if "src.log" not in sys.modules:
        log_init = _SRC / "log" / "__init__.py"
        spec_log = importlib.util.spec_from_file_location(
            "src.log", log_init, submodule_search_locations=[str(_SRC / "log")]
        )
        mod_log = importlib.util.module_from_spec(spec_log)
        mod_log.__package__ = "src.log"
        sys.modules["src.log"] = mod_log
        spec_log.loader.exec_module(mod_log)

    # Inject a FAKE src.mcp_server package (do NOT load the real __init__.py
    # — it triggers playwright_tools ↔ playwright_manager circular import).
    # verify_intent.py only needs `src.log` (relative) plus stdlib imports,
    # so a bare package shim is enough.
    if "src.mcp_server" not in sys.modules or not hasattr(
        sys.modules["src.mcp_server"], "__path__"
    ):
        fake_mcp = types.ModuleType("src.mcp_server")
        fake_mcp.__path__ = [str(_SRC / "mcp_server")]
        fake_mcp.__package__ = "src.mcp_server"
        sys.modules["src.mcp_server"] = fake_mcp

    # Inject a FAKE src.mcp_server.verify_engine package (same reason).
    if "src.mcp_server.verify_engine" not in sys.modules or not hasattr(
        sys.modules["src.mcp_server.verify_engine"], "__path__"
    ):
        fake_ve = types.ModuleType("src.mcp_server.verify_engine")
        fake_ve.__path__ = [str(_SRC / "mcp_server" / "verify_engine")]
        fake_ve.__package__ = "src.mcp_server.verify_engine"
        sys.modules["src.mcp_server.verify_engine"] = fake_ve

    # Now load verify_intent.py with the correct package context so relative
    # imports (`from ...log import logger`) resolve to `src.log`.
    spec = importlib.util.spec_from_file_location(
        "src.mcp_server.verify_engine.verify_intent",
        _MOD_PATH,
        submodule_search_locations=[str(_SRC / "mcp_server" / "verify_engine")],
    )
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "src.mcp_server.verify_engine"
    sys.modules["src.mcp_server.verify_engine.verify_intent"] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception as exc:
        raise ImportError(
            f"P5 test: failed to load verify_intent.py via src.* package shim: "
            f"{exc}. verify_intent.py uses `from ...log import logger` which "
            f"resolves to src.log — ensure src.log is loadable."
        ) from exc
    return mod


_mod = _load_verify_intent_module()
normalize_verify_intent = _mod.normalize_verify_intent


# ============================================================
# Test 1: operator=visible without assertion.type -> "visible"
# ============================================================
def test_operator_visible_infers_visible():
    """P5-Fix: When assertion.type is missing but operator="visible",
    assertion_type must be inferred as "visible" (not defaulted to "text").
    """
    raw = {
        "action": "verify",
        "expectation": "Verify toast visible",
        "target_type": "toast",
        "assertion": {
            "operator": "visible",
            "expected": True,
        },
    }
    result = normalize_verify_intent(raw, "Verify toast visible")
    assert result["assertion"]["type"] == "visible", (
        "P5-Fix: assertion.type missing + operator=visible must infer 'visible' "
        "(got %r) — otherwise slicer strips visible branch and P1 fix never fires"
        % result["assertion"]["type"]
    )


# ============================================================
# Test 2: operator=hidden without assertion.type -> "visible"
# ============================================================
def test_operator_hidden_infers_visible():
    """P5-Fix: operator='hidden' is a state operator -> infer 'visible'."""
    raw = {
        "action": "verify",
        "expectation": "Verify element is hidden",
        "target": {"type": "button", "semantic_locator": {"label": "Save"}},
        "assertion": {"operator": "hidden", "expected": False},
    }
    result = normalize_verify_intent(raw, "Verify element is hidden")
    assert result["assertion"]["type"] == "visible", (
        "P5-Fix: operator=hidden must infer 'visible' (got %r)"
        % result["assertion"]["type"]
    )


# ============================================================
# Test 3: operator=disappears -> "visible"
# ============================================================
def test_operator_disappears_infers_visible():
    raw = {
        "action": "verify",
        "expectation": "Verify modal disappears",
        "assertion": {"operator": "disappears", "expected": True},
    }
    result = normalize_verify_intent(raw, "Verify modal disappears")
    assert result["assertion"]["type"] == "visible"


# ============================================================
# Test 4: operator=appears -> "visible"
# ============================================================
def test_operator_appears_infers_visible():
    raw = {
        "action": "verify",
        "expectation": "Verify toast appears",
        "assertion": {"operator": "appears", "expected": True},
    }
    result = normalize_verify_intent(raw, "Verify toast appears")
    assert result["assertion"]["type"] == "visible"


# ============================================================
# Test 5: operator=invalid -> "visible"
# ============================================================
def test_operator_invalid_infers_visible():
    raw = {
        "action": "verify",
        "expectation": "Verify field is invalid",
        "assertion": {"operator": "invalid", "expected": True},
    }
    result = normalize_verify_intent(raw, "Verify field is invalid")
    assert result["assertion"]["type"] == "visible"


# ============================================================
# Test 6: target_type=toast (top-level) without operator hint -> "toast"
# ============================================================
def test_target_type_toast_infers_toast():
    """P5-Fix: target_type=toast + no operator hint + no assertion.type
    -> infer 'toast' (a form/notification context).
    """
    raw = {
        "action": "verify",
        "expectation": "Verify toast message",
        "target_type": "toast",
        "assertion": {"expected": True},
    }
    result = normalize_verify_intent(raw, "Verify toast message")
    assert result["assertion"]["type"] == "toast", (
        "P5-Fix: target_type=toast must infer 'toast' (got %r)"
        % result["assertion"]["type"]
    )


# ============================================================
# Test 7: target.type=notification (nested) -> "notification"
# ============================================================
def test_target_type_notification_infers_notification():
    raw = {
        "action": "verify",
        "expectation": "Verify notification visible",
        "target": {"type": "notification", "semantic_locator": {"label": "Success"}},
        "assertion": {"expected": True},
    }
    result = normalize_verify_intent(raw, "Verify notification visible")
    assert result["assertion"]["type"] == "notification", (
        "P5-Fix: target.type=notification must infer 'notification' (got %r)"
        % result["assertion"]["type"]
    )


# ============================================================
# Test 8: no operator hint, no target_type -> default "text"
# ============================================================
def test_no_hint_defaults_to_text():
    """P5-Fix: When nothing can be inferred, default to 'text' (original behavior).
    This preserves backward compatibility for text-search verifies.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify 'Hello' appears on page",
        "target": {"type": "text", "semantic_locator": {"label": "Hello"}},
        "assertion": {"operator": "contains"},
    }
    result = normalize_verify_intent(raw, "Verify 'Hello' appears on page")
    assert result["assertion"]["type"] == "text", (
        "P5-Fix: no operator/target_type hint must default to 'text' (got %r) — "
        "regression guard for text-search verifies"
        % result["assertion"]["type"]
    )


# ============================================================
# Test 9: assertion.type explicitly set -> preserved (no inference)
# ============================================================
def test_explicit_type_preserved():
    """P5-Fix: When assertion.type is explicitly set, inference must NOT override it.
    Regression guard: ensure P5 doesn't trample explicit color/text/etc. types.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify button color is blue",
        "target": {"type": "button", "semantic_locator": {"label": "Save"}},
        "assertion": {"type": "color", "operator": "equals", "expected": "blue"},
    }
    result = normalize_verify_intent(raw, "Verify button color is blue")
    assert result["assertion"]["type"] == "color", (
        "P5-Fix: explicit type=color must be preserved (got %r) — inference "
        "must only fire when type is MISSING"
        % result["assertion"]["type"]
    )


# ============================================================
# Test 10: V9 exact failing intent format (from ActualResult)
# ============================================================
def test_v9_exact_failing_intent_infers_visible():
    """P5-Fix: End-to-end regression for the EXACT intent shape that caused
    V9 batch failures. The LLM emitted this (decoded from ActualResult):

        {"action":"verify","expectation":"Verify toast visible",
         "highlight":true,
         "target":{"type":"toast","semantic_locator":{"label":""}},
         "assertion":{"operator":"visible","expected":true}}

    Note: target.type=toast IS present, but assertion.type is MISSING.
    Before P5: assertion_type defaulted to "text" -> slicer kept only
    text branch -> P1's visible branch stripped -> "Text not found: True".
    After P5: target.type=toast + operator=visible -> inferred "visible"
    (operator takes priority over target_type because visible is a state
    operator that needs the visible branch, not the toast text branch).
    """
    raw = {
        "action": "verify",
        "expectation": "Verify toast visible",
        "highlight": True,
        "target": {"type": "toast", "semantic_locator": {"label": ""}},
        "assertion": {"operator": "visible", "expected": True},
    }
    result = normalize_verify_intent(raw, "Verify toast visible")
    # operator=visible takes priority -> "visible" (not "toast")
    assert result["assertion"]["type"] == "visible", (
        "P5-Fix: V9 failing intent must infer 'visible' (operator priority) "
        "(got %r) — this is THE regression that kept V9 pass rate at 0%%"
        % result["assertion"]["type"]
    )


# ============================================================
# Test 11: P5 fix code present in verify_intent.py source
# ============================================================
def test_p5_fix_code_present():
    """Static guard: ensure the P5 inference block exists in verify_intent.py.
    Prevents accidental removal during future refactors.
    """
    src = _MOD_PATH.read_text(encoding="utf-8")
    assert "P5-IntentInfer" in src, (
        "P5-Fix: inference block comment 'P5-IntentInfer' must exist in "
        "verify_intent.py — guard against accidental removal"
    )
    assert "_p5_raw_type" in src, (
        "P5-Fix: _p5_raw_type inference variable must exist"
    )
    # Verify the priority order: operator check BEFORE target_type check
    op_pos = src.find('_p5_op in ("visible"')
    tt_pos = src.find('_p5_tt in ("toast"')
    assert op_pos > 0 and tt_pos > 0, "P5-Fix: both operator and target_type branches must exist"
    assert op_pos < tt_pos, (
        "P5-Fix: operator check must come BEFORE target_type check so that "
        "{operator: visible, target_type: toast} infers 'visible' (state op "
        "priority) — required for V9 fix"
    )


# ============================================================
# Test 12: regression — text verify with operator=contains still "text"
# ============================================================
def test_text_verify_with_contains_operator_stays_text():
    """Regression guard: a normal text-search verify that happens to have
    operator=contains must NOT be misrouted to 'visible'. Only state
    operators (visible/hidden/disappears/appears/invalid) trigger inference.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify 'Success' message",
        "target": {"type": "text", "semantic_locator": {"label": "Success"}},
        "assertion": {"operator": "contains", "expected": "Success"},
    }
    result = normalize_verify_intent(raw, "Verify 'Success' message")
    assert result["assertion"]["type"] == "text", (
        "P5-Fix: operator=contains must NOT trigger visible inference — "
        "only state operators (visible/hidden/etc.) should (got %r)"
        % result["assertion"]["type"]
    )


# ============================================================
# P8 Tests: operator itself is a supported assertion_type
# (row_count / row_filter_match / sort_order / count / url / title)
# ============================================================
def test_p8_operator_row_count_infers_row_count():
    """P8-Fix: When assertion.type is missing but operator='row_count'
    (which IS a supported assertion_type), infer type='row_count'.

    Evidence: V9 runGuid=828651ff Step11 verify table has >=1 row emitted
    {operator: 'row_count', expected: 'gte_1'} without assertion.type.
    Before P8: P5 fell through to 'text' -> slicer kept text branch ->
    row_count branch stripped -> FILTER_MISMATCH.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify table has >=1 row",
        "target": {"type": "table", "semantic_locator": {"label": "Test Cases"}},
        "assertion": {"operator": "row_count", "expected": "gte_1"},
    }
    result = normalize_verify_intent(raw, "Verify table has >=1 row")
    assert result["assertion"]["type"] == "row_count", (
        "P8-Fix: operator=row_count must infer 'row_count' (got %r) — "
        "otherwise FILTER_MISMATCH persists (text branch checks each row "
        "for the literal string 'gte_1')" % result["assertion"]["type"]
    )


def test_p8_operator_row_filter_match_infers_correctly():
    """P8-Fix: operator='row_filter_match' (a supported assertion_type)
    must infer type='row_filter_match'.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify rows match filter",
        "target": {"type": "table", "semantic_locator": {"label": "Items"}},
        "assertion": {"operator": "row_filter_match", "expected": "all_match"},
    }
    result = normalize_verify_intent(raw, "Verify rows match filter")
    assert result["assertion"]["type"] == "row_filter_match", (
        "P8-Fix: operator=row_filter_match must infer 'row_filter_match' (got %r)"
        % result["assertion"]["type"]
    )


def test_p8_operator_sort_order_infers_correctly():
    """P8-Fix: operator='sort_order' (a supported assertion_type) must
    infer type='sort_order'.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify sort order",
        "target": {"type": "table", "semantic_locator": {"label": "Rows"}},
        "assertion": {"operator": "sort_order", "expected": "asc"},
    }
    result = normalize_verify_intent(raw, "Verify sort order")
    assert result["assertion"]["type"] == "sort_order", (
        "P8-Fix: operator=sort_order must infer 'sort_order' (got %r)"
        % result["assertion"]["type"]
    )


def test_p8_operator_count_infers_count():
    """P8-Fix: operator='count' (a supported assertion_type) must infer
    type='count'.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify count >= 5",
        "assertion": {"operator": "count", "expected": "gte_5"},
    }
    result = normalize_verify_intent(raw, "Verify count >= 5")
    assert result["assertion"]["type"] == "count", (
        "P8-Fix: operator=count must infer 'count' (got %r)"
        % result["assertion"]["type"]
    )


def test_p8_operator_url_infers_url():
    """P8-Fix: operator='url' (a supported assertion_type) must infer
    type='url'. Common for SPA URL verifies.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify URL is /suite",
        "assertion": {"operator": "url", "expected": "/suite"},
    }
    result = normalize_verify_intent(raw, "Verify URL is /suite")
    assert result["assertion"]["type"] == "url", (
        "P8-Fix: operator=url must infer 'url' (got %r)"
        % result["assertion"]["type"]
    )


def test_p8_operator_title_infers_title():
    """P8-Fix: operator='title' (a supported assertion_type) must infer
    type='title'.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify page title",
        "assertion": {"operator": "title", "expected": "Test Suite"},
    }
    result = normalize_verify_intent(raw, "Verify page title")
    assert result["assertion"]["type"] == "title", (
        "P8-Fix: operator=title must infer 'title' (got %r)"
        % result["assertion"]["type"]
    )


def test_p8_state_operator_priority_over_supported_type():
    """P8-Fix: 'visible' is BOTH a state operator AND not in
    _SUPPORTED_ASSERTION_TYPES as operator. The state-operator branch
    (P5) must take priority over the P8 supported-type branch so that
    {operator: 'visible'} infers 'visible' (state-check), not falls
    through to P8. (This is a regression guard — P5 already covers it,
    but ensure P8's new branch doesn't accidentally re-route 'visible'.)
    """
    raw = {
        "action": "verify",
        "expectation": "Verify element visible",
        "target": {"type": "button", "semantic_locator": {"label": "Save"}},
        "assertion": {"operator": "visible", "expected": True},
    }
    result = normalize_verify_intent(raw, "Verify element visible")
    assert result["assertion"]["type"] == "visible", (
        "P8-Fix: operator=visible must still infer 'visible' (state-op branch "
        "priority) (got %r)" % result["assertion"]["type"]
    )


def test_p8_unknown_operator_falls_back_to_text():
    """P8-Fix: When operator is NOT a state operator AND NOT in
    _SUPPORTED_ASSERTION_TYPES, fall back to 'text' (original default).
    Regression guard: e.g. operator='contains' should not match P8 branch.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify text contains",
        "assertion": {"operator": "contains", "expected": "hello"},
    }
    result = normalize_verify_intent(raw, "Verify text contains")
    assert result["assertion"]["type"] == "text", (
        "P8-Fix: operator=contains (not a supported assertion_type) must "
        "fall back to 'text' (got %r)" % result["assertion"]["type"]
    )


def test_p8_code_present_in_verify_intent():
    """Static guard: ensure the P8 inference branch exists in verify_intent.py.
    """
    src = _MOD_PATH.read_text(encoding="utf-8")
    assert "P8-Extend" in src, (
        "P8-Fix: 'P8-Extend' comment must exist in verify_intent.py"
    )
    assert "_p5_op in _SUPPORTED_ASSERTION_TYPES" in src, (
        "P8-Fix: operator-in-_SUPPORTED_ASSERTION_TYPES branch must exist"
    )
    # Verify P8 branch comes AFTER state-operator and target_type branches
    state_pos = src.find('_p5_op in ("visible"')
    tt_pos = src.find('_p5_tt in ("toast"')
    p8_pos = src.find("_p5_op in _SUPPORTED_ASSERTION_TYPES")
    assert state_pos > 0 and tt_pos > 0 and p8_pos > 0
    assert state_pos < p8_pos, "P8 branch must come after state-operator branch"
    assert tt_pos < p8_pos, "P8 branch must come after target_type branch"


# ============================================================
# P-Fix-RowTargetRouting Tests: target_type="row" + value →
# row_filter_match (not row_count)
# ============================================================
def test_row_target_with_value_routes_to_row_filter_match():
    """P-Fix-RowTargetRouting: target.type="row" + concrete value must
    route to row_filter_match, NOT row_count.

    Evidence: A3 Text-mismatch failure — the word "row" in the expectation
    matched \\brows?\\b in the row_count branch, which then extracted digits
    from the record-id VALUE as the expected row count → "Row count mismatch".
    """
    raw = {
        "action": "verify",
        "expectation": "Verify the new row contains AutoTest-1787135714",
        "target": {
            "type": "row",
            "value": "AutoTest-1787135714",
            "semantic_locator": {"label": "Test Cases", "context": "table"},
        },
        "assertion": {},
    }
    result = normalize_verify_intent(raw, "Verify the new row contains AutoTest-1787135714")
    at = result["assertion"]["type"]
    assert at == "row_filter_match", (
        "P-Fix-RowTargetRouting: target.type=row + value must infer "
        "'row_filter_match' (got %r) — otherwise digits in the value are "
        "misread as row count" % at
    )
    expected = result["assertion"].get("expected")
    assert "AutoTest-1787135714" in str(expected), (
        "P-Fix-RowTargetRouting: expected must contain the row value "
        "(got %r)" % (expected,)
    )


def test_row_target_quoted_expectation_routes_to_row_filter_match():
    """P-Fix-RowTargetRouting: even without target.value, a quoted concrete
    value in the expectation must route to row_filter_match."""
    raw = {
        "action": "verify",
        "expectation": "Verify the row contains 'AutoTest-2026'",
        "target": {
            "type": "row",
            "semantic_locator": {"label": "Library", "context": "table"},
        },
        "assertion": {},
    }
    result = normalize_verify_intent(raw, "Verify the row contains 'AutoTest-2026'")
    assert result["assertion"]["type"] == "row_filter_match", (
        "P-Fix-RowTargetRouting: quoted value in expectation with "
        "target.type=row must infer 'row_filter_match' (got %r)"
        % result["assertion"]["type"]
    )


def test_row_target_without_value_still_supports_row_count():
    """P-Fix-RowTargetRouting regression guard: target.type="row" WITHOUT a
    concrete value must NOT hijack genuine row-count expectations."""
    raw = {
        "action": "verify",
        "expectation": "Verify the table has 3 rows",
        "target": {
            "type": "row",
            "semantic_locator": {"label": "Test Cases", "context": "table"},
        },
        "assertion": {},
    }
    result = normalize_verify_intent(raw, "Verify the table has 3 rows")
    assert result["assertion"]["type"] == "row_count", (
        "P-Fix-RowTargetRouting: no value present → row_count must still be "
        "inferred (got %r)" % result["assertion"]["type"]
    )


def test_row_target_routing_code_present():
    """Static guard: ensure the routing branch exists and precedes the
    row_count digit-extraction branch in verify_intent.py."""
    src = _MOD_PATH.read_text(encoding="utf-8")
    routing_pos = src.find('P-Fix-RowTargetRouting: target_type="row"')
    row_count_pos = src.find('_row_count_visibility_kws = (')
    assert routing_pos > 0, "P-Fix-RowTargetRouting branch must exist"
    assert row_count_pos > routing_pos, (
        "P-Fix-RowTargetRouting branch must come BEFORE the row_count branch"
    )
