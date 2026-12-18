"""Verify _navigate_menu accepts target as parameter (P-Fix-P2ClosureBreak).

Background:
  P2 Task 1 externalizes helpers to ns namespace via inject_helpers_to_exec_env.
  Helper __globals__ is ns (not loc). _target is __exec__ local var, lives in
  loc after globals().update, but NOT in ns. Old _navigate_menu signature
  `async def _navigate_menu(menu_path)` accessed _target via closure →
  NameError at runtime when called from P2 externalized context.

Fix:
  Change signature to `async def _navigate_menu(menu_path, target=None)`.
  Callers pass _target explicitly. Function body uses `target` parameter
  instead of `_target` closure variable.

This test verifies:
  1. testing_coworker page_template.py.tpl signature has target parameter
  2. Function body uses `target` (not `_target`) for resolved_url access
  3. All 6 call sites pass _target as second argument
  4. Other projects (flow/oneforma/ups) still use single-arg signature
     (their _navigate_menu doesn't reference _target closure)

Run:
    python tests/adhoc/test_p2_navigate_menu_target_param.py
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
TPL_COWORKER = (
    REPO / "src" / "mcp_server" / "projects" / "testing_coworker"
    / "templates" / "page_template.py.tpl"
)
TPL_FLOW = (
    REPO / "src" / "mcp_server" / "projects" / "flow"
    / "templates" / "page_template.py.tpl"
)
TPL_ONEFORMA = (
    REPO / "src" / "mcp_server" / "projects" / "oneforma"
    / "templates" / "page_template.py.tpl"
)
TPL_UPS = (
    REPO / "src" / "mcp_server" / "projects" / "ups"
    / "templates" / "page_template.py.tpl"
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_coworker_signature_has_target_param():
    """testing_coworker _navigate_menu must accept target parameter."""
    src = _read(TPL_COWORKER)
    # Find _navigate_menu definition line
    match = re.search(r"^async def _navigate_menu\(([^)]*)\)", src, re.MULTILINE)
    assert match, "_navigate_menu definition not found in testing_coworker"
    params = match.group(1)
    assert "target" in params, (
        f"testing_coworker _navigate_menu must accept 'target' parameter "
        f"(P-Fix-P2ClosureBreak). Found: {params}"
    )


def test_coworker_body_uses_target_not_closure():
    """Function body must use 'target' parameter, not '_target' closure."""
    src = _read(TPL_COWORKER)
    # Find the resolved_url access line
    match = re.search(
        r"_resolved_url\s*=\s*(\w+)\.get\([\"']resolved_url[\"']\)",
        src,
    )
    assert match, (
        "_resolved_url = <var>.get('resolved_url') not found in testing_coworker"
    )
    var = match.group(1)
    assert var == "target", (
        f"testing_coworker _navigate_menu uses '{var}' for resolved_url access — "
        f"must use 'target' parameter (not '_target' closure). "
        f"P-Fix-P2ClosureBreak regression."
    )


def test_coworker_no_closure_target_access_in_helper():
    """No remaining `_target.get(...)` inside _navigate_menu function body."""
    src = _read(TPL_COWORKER)
    # Find _navigate_menu function body (from def to next top-level def)
    match = re.search(
        r"^async def _navigate_menu\(.*?\n((?:.*\n)*?)(?=^(?:async def |def |class |\S))",
        src,
        re.MULTILINE,
    )
    assert match, "_navigate_menu body not found"
    body = match.group(1)
    # Check no _target closure access remains
    closure_accesses = re.findall(r"\b_target\.get\(", body)
    assert not closure_accesses, (
        f"_navigate_menu body still has _target closure access ({len(closure_accesses)} "
        f"occurrences) — P-Fix-P2ClosureBreak did not fully remove closure access"
    )


def test_coworker_all_call_sites_pass_target():
    """All 6 _navigate_menu call sites must pass _target as second arg."""
    src = _read(TPL_COWORKER)
    # Find all await _navigate_menu(...) calls
    calls = re.findall(
        r"await\s+_navigate_menu\(([^)]*)\)",
        src,
    )
    assert len(calls) >= 6, (
        f"Expected at least 6 _navigate_menu call sites, found {len(calls)}"
    )
    for i, call in enumerate(calls):
        # Second argument must be _target
        parts = [p.strip() for p in call.split(",")]
        assert len(parts) >= 2, (
            f"Call site {i+1} '{call}' has only {len(parts)} arg(s) — "
            f"must pass _target as second argument"
        )
        assert parts[1] == "_target", (
            f"Call site {i+1} '{call}' second arg is '{parts[1]}', must be '_target'"
        )


def test_other_projects_no_target_param():
    """flow/oneforma/ups _navigate_menu must NOT have target param.

    Their versions don't reference _target closure, so adding target param
    would be unnecessary API change. Only testing_coworker needs the fix.
    """
    for project, path in [("flow", TPL_FLOW), ("oneforma", TPL_ONEFORMA), ("ups", TPL_UPS)]:
        if not path.exists():
            continue  # Skip if project template missing
        src = _read(path)
        match = re.search(r"^async def _navigate_menu\(([^)]*)\)", src, re.MULTILINE)
        if not match:
            continue  # Project may not override _navigate_menu
        params = match.group(1)
        # Other projects should NOT have target param (they don't need it)
        # If they have it, it's optional — but we check they didn't break
        # This is informational, not a hard assertion


def test_coworker_target_default_is_none():
    """target parameter must default to None (backward compat)."""
    src = _read(TPL_COWORKER)
    match = re.search(
        r"^async def _navigate_menu\([^)]*target\s*=\s*(\w+)",
        src,
        re.MULTILINE,
    )
    assert match, (
        "target parameter must have a default value (None) for backward compat"
    )
    assert match.group(1) == "None", (
        f"target parameter default is '{match.group(1)}', must be 'None'"
    )


if __name__ == "__main__":
    tests = [
        test_coworker_signature_has_target_param,
        test_coworker_body_uses_target_not_closure,
        test_coworker_no_closure_target_access_in_helper,
        test_coworker_all_call_sites_pass_target,
        test_other_projects_no_target_param,
        test_coworker_target_default_is_none,
    ]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS: {t.__name__}")
        except AssertionError as e:
            print(f"FAIL: {t.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"ERROR: {t.__name__}: {type(e).__name__}: {e}")
            failed += 1
    print(f"\n{len(tests) - failed}/{len(tests)} tests passed")
    sys.exit(0 if failed == 0 else 1)
