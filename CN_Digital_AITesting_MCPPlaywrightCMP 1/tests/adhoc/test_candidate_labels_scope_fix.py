"""P-Fix-CandidateLabelsScope verification.

Reproduces the P2 externalization NameError scenario:
  1. Helper functions compiled into a separate ns namespace (simulating
     helper_bundle.build_helper_namespace)
  2. sample_code wrapped in `async def __exec__():` (simulating
     nl_tools_registry.encode_custom_code)
  3. __exec__ defines _candidate_labels as a local var, then injects it
     into helpers' __globals__ (the P-Fix-CandidateLabelsScope fix)
  4. Helper accesses _candidate_labels — must NOT NameError

Without the fix, Step 4 raises NameError: name '_candidate_labels' is not defined.
With the fix, the helper reads the injected value from its __globals__.
"""
import asyncio
import json


def build_helper_namespace():
    """Simulate helper_bundle.build_helper_namespace — compile helpers into ns."""
    ns = {
        "__builtins__": __builtins__,
    }
    # Helper references _candidate_labels from its __globals__ (ns).
    # Without injection, this NameErrors.
    # Mimics _resolve_input line 441: `if _candidate_labels and label:` (OUTSIDE
    # try/except — NameError propagates to __exec__'s try/except, returned as
    # failed status with the NameError message).
    helper_code = """
async def _resolve_label_from_candidates(root, original_label, probe_selector_template):
    # P-Fix-CandidateLabelsScope: this line is OUTSIDE try/except — mimics
    # _resolve_input line 441 `if _candidate_labels and label:`. Without
    # injection, NameError propagates and step fails.
    if not _candidate_labels or not original_label:
        return original_label
    try:
        if original_label in _candidate_labels:
            return original_label
        for _cand in _candidate_labels:
            if not _cand or "'" in _cand:
                continue
            try:
                _sel = probe_selector_template.replace("{label}", _cand)
                if await root.locator(_sel).count() > 0:
                    return _cand
            except Exception:
                continue
        if _fallback_ead_alias and "'" not in _fallback_ead_alias:
            try:
                _sel = probe_selector_template.replace("{label}", _fallback_ead_alias)
                if await root.locator(_sel).count() > 0:
                    return _fallback_ead_alias
            except Exception:
                pass
    except Exception:
        pass
    return original_label
"""
    exec(helper_code, ns)
    return ns


def encode_custom_code(sample_code):
    """Simulate nl_tools_registry.encode_custom_code — wrap in __exec__."""
    indented = "\n".join("        " + line if line.strip() else line for line in sample_code.split("\n"))
    return f"""
import json
import asyncio

async def __exec__():
    try:
{indented}
        return json.dumps({{"status": "passed"}})
    except Exception as e:
        return json.dumps({{"status": "failed", "error": str(e)}})
"""


class FakeRoot:
    """Fake Playwright locator root for testing."""
    async def locator(self, sel):
        class FakeLoc:
            async def count(self_inner):
                return 1 if "Save" in sel else 0
        return FakeLoc()


async def test_candidate_labels_injected_into_helper_globals():
    """Verify the P-Fix-CandidateLabelsScope fix works.

    Without fix: helper raises NameError on _candidate_labels.
    With fix: helper reads injected _candidate_labels from __globals__.
    """
    ns = build_helper_namespace()
    helper_fn = ns["_resolve_label_from_candidates"]

    # Build sample_code mimicking form_template.py.tpl top-level
    sample_code = """
_intent = json.loads('{"target": {"candidate_labels": ["Save", "保存"], "fallback_ead_alias": "Submit"}}')
_target = _intent.get("target", {})
_candidate_labels = _target.get("candidate_labels") or []
_fallback_ead_alias = _target.get("fallback_ead_alias") or ""
try:
    for _fn_name_fix, _fn_val_fix in list(globals().items()):
        if _fn_name_fix.startswith("_") and callable(_fn_val_fix) and hasattr(_fn_val_fix, "__globals__"):
            _fn_val_fix.__globals__["_candidate_labels"] = _candidate_labels
            _fn_val_fix.__globals__["_fallback_ead_alias"] = _fallback_ead_alias
except Exception:
    pass
_result = await _resolve_label_from_candidates(FakeRoot(), "Submit", "button:has-text('{label}')")
"""
    wrapped = encode_custom_code(sample_code)

    loc = {"__builtins__": __builtins__, "FakeRoot": FakeRoot, "json": json, "asyncio": asyncio}
    # Simulate exec(wrapped_code, loc) — defines __exec__
    exec(wrapped, loc)
    # Simulate inject_helpers_to_exec_env — copy helper from ns to loc
    loc["_resolve_label_from_candidates"] = helper_fn

    # Execute __exec__ — must NOT raise NameError
    result = await loc["__exec__"]()
    result_obj = json.loads(result)
    assert result_obj["status"] == "passed", f"Expected passed, got: {result_obj}"


async def test_candidate_labels_nameerror_without_fix():
    """Verify that WITHOUT the fix, NameError is raised (regression guard)."""
    ns = build_helper_namespace()
    helper_fn = ns["_resolve_label_from_candidates"]

    # Same sample_code but WITHOUT the injection loop
    sample_code = """
_intent = json.loads('{"target": {"candidate_labels": ["Save", "保存"]}}')
_target = _intent.get("target", {})
_candidate_labels = _target.get("candidate_labels") or []
_fallback_ead_alias = _target.get("fallback_ead_alias") or ""
_result = await _resolve_label_from_candidates(FakeRoot(), "Submit", "button:has-text('{label}')")
"""
    wrapped = encode_custom_code(sample_code)

    loc = {"__builtins__": __builtins__, "FakeRoot": FakeRoot, "json": json, "asyncio": asyncio}
    exec(wrapped, loc)
    loc["_resolve_label_from_candidates"] = helper_fn

    result = await loc["__exec__"]()
    result_obj = json.loads(result)
    # Without fix, NameError is caught by __exec__'s try/except and returned as failed
    assert result_obj["status"] == "failed", f"Expected failed (NameError), got: {result_obj}"
    assert "_candidate_labels" in result_obj.get("error", ""), (
        f"Expected NameError on _candidate_labels, got: {result_obj}"
    )


def main():
    """Run both tests."""
    print("=== Test 1: WITH fix — helper reads _candidate_labels ===")
    try:
        asyncio.run(test_candidate_labels_injected_into_helper_globals())
        print("PASS: helper accessed _candidate_labels without NameError")
    except AssertionError as e:
        print(f"FAIL: {e}")
        return 1

    print("\n=== Test 2: WITHOUT fix — NameError regression guard ===")
    try:
        asyncio.run(test_candidate_labels_nameerror_without_fix())
        print("PASS: without fix, NameError is raised (regression confirmed)")
    except AssertionError as e:
        print(f"FAIL: {e}")
        return 1

    print("\n=== All tests passed ===")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
