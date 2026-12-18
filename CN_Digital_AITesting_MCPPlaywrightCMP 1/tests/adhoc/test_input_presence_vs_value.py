"""P-Fix-InputPresenceVsValue: input presence checks must not route to value comparison.

Root cause (dealforce P59 New Deal Step2, 2026-09-14):
  Standardizer correctly emits flat ``target_type="input"`` for
  "Verify the 'Estimated ACV ($)' input field is displayed on the
  NewDealPage create form". ``_infer_assertion_from_expectation``'s
  input-value rule (``tt in ("input", ...)``) then routed it
  UNCONDITIONALLY to a value-equality assertion with
  ``expected = quoted field label``. At runtime the not-yet-filled input's
  value is "" → {"error": "Value mismatch", "operator": "equals",
  "expected": "Estimated ACV ($)", "actual": ""} → FAIL.

  The generic visible branch can't catch this: P-Fix-DisplaysWithQuotes
  skips visible routing when the sentence contains quoted text, and a
  field label IS quoted.

Fix:
  Inside the input/textarea routing, escape to a visible/hidden existence
  assertion when there is NO explicit fill value, the quoted label is
  present, and the sentence carries presence keywords
  (``_is_present_check``). Value sentences (explicit fill value, or no
  presence keyword) keep the value routing unchanged.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_SRC = _PROJECT_ROOT / "src"
_MOD_PATH = _SRC / "mcp_server" / "verify_engine" / "verify_intent.py"


def _load_verify_intent_module():
    """Load verify_intent.py with the correct `src.*` package context.
    Same shim as test_p10_target_type_priority.py."""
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
            f"InputPresenceVsValue test: failed to load verify_intent.py "
            f"via src.* shim: {exc}"
        ) from exc
    return mod


_mod = _load_verify_intent_module()
normalize_verify_intent = _mod.normalize_verify_intent

STEP_TEXT = ("Verify the 'Estimated ACV ($)' input field is displayed "
             "on the NewDealPage create form")

# Exact C# flat payload shape for the P59 Step2 hint (nested legacy
# "target" artifact from the DB is flattened away by GetIntentHintJson —
# it does NOT reach the verify engine).
P59_RAW = {
    "context": "form",
    "action": "verify",
    "target_type": "input",
    "label": "Estimated ACV ($)",
    "value": "",
    "expected": True,
    "project": "dealforce",
}


def test_p59_input_displayed_routes_visible_not_value():
    """Regression: the exact P59 Step2 payload must route to a visible
    existence assertion — NOT value/equals with the field label as
    expected (the observed 'Value mismatch' failure)."""
    result = normalize_verify_intent(
        dict(P59_RAW), expectation=STEP_TEXT,
    )
    assertion = result.get("assertion", {})
    assert assertion.get("type") == "visible", (
        "P-Fix-InputPresenceVsValue: 'input field is displayed' must route "
        "to visible (got %r) — value routing compared the empty input value "
        "against the field label" % assertion.get("type")
    )
    assert assertion.get("expected") is True
    assert assertion.get("operator") == "equals"


def test_input_not_displayed_routes_hidden():
    """Negative presence on an input → hidden assertion (not value)."""
    raw = dict(P59_RAW)
    raw["expected"] = False
    result = normalize_verify_intent(
        raw,
        expectation=("Verify the 'Estimated ACV ($)' input field is NOT "
                     "displayed on the NewDealPage create form"),
    )
    assertion = result.get("assertion", {})
    assert assertion.get("type") == "hidden", (
        "negative input presence must route to hidden (got %r)"
        % assertion.get("type")
    )
    assert assertion.get("expected") is False


def test_input_value_check_keeps_value_routing():
    """Explicit fill value on an input → value routing unchanged."""
    raw = {
        "action": "verify",
        "target_type": "input",
        "label": "Opportunity Name",
        "value": "Acme Corp",
        "project": "dealforce",
    }
    result = normalize_verify_intent(
        raw,
        expectation=("Verify the 'Opportunity Name' input field value "
                     "equals 'Acme Corp'"),
    )
    assertion = result.get("assertion", {})
    assert assertion.get("type") == "value", (
        "explicit fill value must keep value routing (got %r)"
        % assertion.get("type")
    )
    assert assertion.get("expected") == "Acme Corp"


def test_input_value_trigger_without_presence_keeps_value_routing():
    """Value phrasing without presence keywords → value routing unchanged."""
    raw = {
        "action": "verify",
        "target_type": "input",
        "label": "CRM ID",
        "value": "",
        "project": "dealforce",
    }
    result = normalize_verify_intent(
        raw,
        expectation="Verify the 'CRM ID' input value is stored",
    )
    assertion = result.get("assertion", {})
    assert assertion.get("type") == "value", (
        "no presence keyword + value phrasing must keep value routing "
        "(got %r)" % assertion.get("type")
    )


def test_textarea_displayed_routes_visible():
    """textarea presence check gets the same escape as input."""
    raw = {
        "action": "verify",
        "target_type": "textarea",
        "label": "Strategic Context",
        "value": "",
        "project": "dealforce",
    }
    result = normalize_verify_intent(
        raw,
        expectation=("Verify the 'Strategic Context' textarea field is "
                     "displayed on the form"),
    )
    assertion = result.get("assertion", {})
    assert assertion.get("type") == "visible", (
        "textarea presence check must route to visible (got %r)"
        % assertion.get("type")
    )


def test_chinese_input_displayed_routes_visible():
    """中文输入框存在性断言 → visible（'输入框' 触发 input 分支，'显示' 为 presence）。"""
    raw = {
        "action": "verify",
        "target_type": "input",
        "label": "商机名称",
        "value": "",
        "project": "dealforce",
    }
    result = normalize_verify_intent(
        raw,
        expectation="验证'商机名称'输入框已显示在创建表单上",
    )
    assertion = result.get("assertion", {})
    assert assertion.get("type") == "visible", (
        "中文输入框显示断言必须路由为 visible (got %r)" % assertion.get("type")
    )
