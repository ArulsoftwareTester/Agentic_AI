"""P10-Fix (TargetTypePriority): Unit tests for _infer_assertion_from_expectation.

Root cause (V9 batch failures after P9 fix):
  - LLM emits verify intent WITHOUT an assertion block, only:
      {"action":"verify","target":{"type":"table_cell","value":"X"},
       "expectation":"Verify the 'Field' field of the new row equals 'X'"}
  - _infer_assertion_from_expectation matched \brows?\b on "new row"
    → returned {"type":"row_count","expected": 1234567890}
    (digits extracted from "AutoTest-1234567890")
  - Runtime row_count branch ran → "Row count mismatch" (21 rows != 1234567890)
  - The CORRECT routing is table_cell (verify cell text equals value)

Fix (verify_intent.py _infer_assertion_from_expectation):
  When target_type is ITSELF a supported assertion_type (e.g., "table_cell",
  "table_header", "toast", "url", "title", "count", "sort_order"), use it
  directly as assertion.type — DON'T fall through to NL keyword inference
  which can misroute on incidental keywords like "row" in "new row".

Cross-project applicability:
  - The fix lives in shared verify_intent.py (used by ALL projects).
  - Any LLM that emits target.type=<supported assertion_type> without
    an assertion block is covered — not specific to testing_coworker.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_SRC = _PROJECT_ROOT / "src"
_MOD_PATH = _SRC / "mcp_server" / "verify_engine" / "verify_intent.py"


def _load_verify_intent_module():
    """Load verify_intent.py with the correct `src.*` package context.
    Reuses the same shim as test_p5_intent_type_inference.py."""
    if "src" not in sys.modules or not hasattr(sys.modules["src"], "__path__"):
        bare = types.ModuleType("src")
        bare.__path__ = [str(_SRC)]
        bare.__package__ = "src"
        sys.modules["src"] = bare
    if "src.log" not in sys.modules or not hasattr(sys.modules["src.log"], "__path__"):
        log_init = _SRC / "log" / "__init__.py"
        if log_init.exists():
            spec_log = importlib.util.spec_from_file_location(
                "src.log", log_init, submodule_search_locations=[str(_SRC / "log")]
            )
            mod_log = importlib.util.module_from_spec(spec_log)
            mod_log.__package__ = "src.log"
            sys.modules["src.log"] = mod_log
            try:
                spec_log.loader.exec_module(mod_log)
            except Exception:
                bare_log = types.ModuleType("src.log")
                bare_log.__path__ = [str(_SRC / "log")]
                bare_log.__package__ = "src.log"
                sys.modules["src.log"] = bare_log
    if "src.mcp_server" not in sys.modules or not hasattr(
        sys.modules["src.mcp_server"], "__path__"
    ):
        fake_mcp = types.ModuleType("src.mcp_server")
        fake_mcp.__path__ = [str(_SRC / "mcp_server")]
        fake_mcp.__package__ = "src.mcp_server"
        sys.modules["src.mcp_server"] = fake_mcp
    if "src.mcp_server.verify_engine" not in sys.modules or not hasattr(
        sys.modules["src.mcp_server.verify_engine"], "__path__"
    ):
        fake_ve = types.ModuleType("src.mcp_server.verify_engine")
        fake_ve.__path__ = [str(_SRC / "mcp_server" / "verify_engine")]
        fake_ve.__package__ = "src.mcp_server.verify_engine"
        sys.modules["src.mcp_server.verify_engine"] = fake_ve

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
            f"P10 test: failed to load verify_intent.py via src.* shim: {exc}"
        ) from exc
    return mod


_mod = _load_verify_intent_module()
normalize_verify_intent = _mod.normalize_verify_intent


# ============================================================
# Test 1: target.type=table_cell without assertion → table_cell
# ============================================================
def test_p10_table_cell_without_assertion_infers_table_cell():
    """P10-Fix: When target.type=table_cell and no assertion block,
    _infer_assertion_from_expectation must return type=table_cell
    (NOT row_count, even though "row" appears in "new row").
    """
    raw = {
        "action": "verify",
        "expectation": "Verify the 'Test Case ID' field of the new row equals 'AutoTest-1787135714'",
        "highlight": True,
        "value": "AutoTest-1787135714",
        "target": {
            "type": "table_cell",
            "value": "AutoTest-1787135714",
            "semantic_locator": {"label": "Test Case ID", "context": "table"},
        },
        "step_action": "Verify the 'Test Case ID' field of the new row equals 'AutoTest-1787135714'",
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assertion = result.get("assertion", {})
    assert assertion.get("type") == "table_cell", (
        "P10-Fix: target.type=table_cell must infer assertion.type=table_cell "
        "(got %r) — without P10, NL keyword 'row' in 'new row' misroutes "
        "to row_count + extracts digits from 'AutoTest-1787135714' as expected"
        % assertion.get("type")
    )
    # Expected must be the full string value, NOT extracted digits
    assert assertion.get("expected") == "AutoTest-1787135714", (
        "P10-Fix: expected must be full value 'AutoTest-1787135714' (got %r) — "
        "row_count misroute extracted digits 1787135714"
        % assertion.get("expected")
    )


# ============================================================
# Test 2: target.type=table_header → table_header
# ============================================================
def test_p10_table_header_infers_table_header():
    raw = {
        "action": "verify",
        "expectation": "Verify table shows columns 'A','B'",
        "target": {"type": "table_header", "semantic_locator": {"label": "table"}},
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assert result["assertion"]["type"] == "table_header"


# ============================================================
# Test 3: target.type=toast → toast (not visible from operator)
# ============================================================
def test_p10_toast_infers_toast():
    raw = {
        "action": "verify",
        "expectation": "Verify success toast",
        "target": {"type": "toast", "semantic_locator": {"label": "Success"}},
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assert result["assertion"]["type"] == "toast"


# ============================================================
# Test 4: target.type=url → url
# ============================================================
def test_p10_url_infers_url():
    raw = {
        "action": "verify",
        "expectation": "Verify page URL is /suite",
        "target": {"type": "url", "semantic_locator": {"label": "url"}},
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assert result["assertion"]["type"] == "url"


# ============================================================
# Test 5: target.type=title → title
# ============================================================
def test_p10_title_infers_title():
    raw = {
        "action": "verify",
        "expectation": "Verify page title is Test Suite",
        "target": {"type": "title", "semantic_locator": {"label": "title"}},
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assert result["assertion"]["type"] == "title"


# ============================================================
# Test 6: target.type=count → count
# ============================================================
def test_p10_count_infers_count():
    raw = {
        "action": "verify",
        "expectation": "Verify count >= 5",
        "target": {"type": "count", "semantic_locator": {"label": "count"}},
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assert result["assertion"]["type"] == "count"


# ============================================================
# Test 7: target.type=sort_order → sort_order
# ============================================================
def test_p10_sort_order_infers_sort_order():
    raw = {
        "action": "verify",
        "expectation": "Verify sort order is ascending",
        "target": {"type": "sort_order", "semantic_locator": {"label": "sort"}},
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assert result["assertion"]["type"] == "sort_order"


# ============================================================
# Test 8: target.type=button (NOT in supported) → falls through to NL
# ============================================================
def test_p10_unsupported_target_type_falls_through_to_nl():
    """P10-Fix: When target.type is NOT a supported assertion_type (e.g.,
    "button", "text"), the fix must NOT fire — fall through to NL keyword
    inference (preserving backward compatibility).
    """
    raw = {
        "action": "verify",
        "expectation": "Verify 'Save' button is visible",
        "target": {"type": "button", "semantic_locator": {"label": "Save"}},
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    # "button" is NOT in _SUPPORTED_ASSERTION_TYPES, so P10 doesn't fire.
    # NL inference kicks in: "visible" keyword + state operator → "visible"
    assertion_type = result["assertion"]["type"]
    assert assertion_type in ("visible", "text"), (
        f"P10-Fix: target.type=button (not a supported assertion_type) must "
        f"fall through to NL inference (got {assertion_type})"
    )


# ============================================================
# Test 9: V9 exact failing intent regression
# ============================================================
def test_p10_v9_exact_failing_intent():
    """P10-Fix: end-to-end regression for the EXACT intent that caused
    V9 runGuid=381fe3cb Step verify failure.

    Intent (no assertion):
      {"action":"verify","expectation":"Verify the 'Test Case ID' field
       of the new row equals 'AutoTest-1787135714'",
       "value":"AutoTest-1787135714",
       "target":{"type":"table_cell","value":"AutoTest-1787135714",
                  "semantic_locator":{"label":"Test Case ID","context":"table"}}}

    Before P10: _infer_assertion matched \brows?\b on "new row" →
      {type: row_count, expected: 1787135714} → Row count mismatch.
    After P10: target.type=table_cell is in _SUPPORTED_ASSERTION_TYPES →
      {type: table_cell, expected: "AutoTest-1787135714"} → cell text check.
    """
    raw = {
        "action": "verify",
        "expectation": "Verify the 'Test Case ID' field of the new row equals 'AutoTest-1787135714'",
        "highlight": True,
        "value": "AutoTest-1787135714",
        "target": {
            "type": "table_cell",
            "value": "AutoTest-1787135714",
            "semantic_locator": {"label": "Test Case ID", "context": "table"},
        },
        "step_action": "Verify the 'Test Case ID' field of the new row equals 'AutoTest-1787135714'",
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assertion = result["assertion"]
    assert assertion["type"] == "table_cell"
    assert assertion["expected"] == "AutoTest-1787135714"
    # Must NOT be row_count
    assert assertion["type"] != "row_count", (
        "P10-Fix: V9 failing intent must NOT route to row_count (regression)"
    )
    # Must NOT have digits-only expected
    assert assertion["expected"] != 1787135714, (
        "P10-Fix: expected must NOT be digits extracted from AutoTest-XXX"
    )


# ============================================================
# Test 10: P10 code present
# ============================================================
def test_p10_code_present():
    """Static guard: ensure P10 fix code exists in verify_intent.py."""
    src = _MOD_PATH.read_text(encoding="utf-8")
    assert "P10-TargetTypePriority" in src, (
        "P10-Fix: 'P10-TargetTypePriority' comment must exist in verify_intent.py"
    )
    assert "tt and tt in _SUPPORTED_ASSERTION_TYPES" in src, (
        "P10-Fix: target_type in _SUPPORTED_ASSERTION_TYPES check must exist"
    )


# ============================================================
# Test 11: regression — explicit assertion.type preserved
# ============================================================
def test_p10_explicit_assertion_preserved():
    """Regression guard: when assertion.type is explicitly set, P10 must
    NOT override it (it only fires when assertion is missing)."""
    raw = {
        "action": "verify",
        "expectation": "Verify cell equals X",
        "target": {"type": "table_cell", "semantic_locator": {"label": "X"}},
        "assertion": {"type": "row_count", "expected": 5},
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    # Explicit assertion.type=row_count must be preserved (P10 doesn't fire
    # because assertion block exists — only fires when assertion is MISSING).
    assert result["assertion"]["type"] == "row_count", (
        "P10-Fix: explicit assertion.type must be preserved (got %r)"
        % result["assertion"]["type"]
    )


# ============================================================
# Test 12: cross-project — Chinese expectation with table_cell
# ============================================================
def test_p10_chinese_expectation_table_cell():
    """P10-Fix: Chinese expectation '验证新行的 Test Case ID 字段等于 AutoTest-X'
    with target.type=table_cell must also route to table_cell."""
    raw = {
        "action": "verify",
        "expectation": "验证新行的 Test Case ID 字段等于 AutoTest-1787135714",
        "value": "AutoTest-1787135714",
        "target": {
            "type": "table_cell",
            "value": "AutoTest-1787135714",
            "semantic_locator": {"label": "Test Case ID", "context": "table"},
        },
    }
    result = normalize_verify_intent(raw, raw["expectation"])
    assert result["assertion"]["type"] == "table_cell", (
        "P10-Fix: Chinese expectation with target.type=table_cell must "
        "route to table_cell (got %r)"
        % result["assertion"]["type"]
    )
