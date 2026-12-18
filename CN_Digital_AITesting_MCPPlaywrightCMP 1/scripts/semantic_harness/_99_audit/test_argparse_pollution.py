"""Unit test for the argparse parameter pollution fix in run_regression_suite.

P-ArgparsePollution (2026-08-24): When _run_main_style_test calls a test
module's main() that uses argparse, our own --tier argument would leak
into the subprocess's argparse, causing "unrecognized arguments: --tier X"
errors. The fix temporarily clears sys.argv before calling main() and
restores it afterwards.

This test verifies:
  1. argparse-based main() doesn't see our --tier argument
  2. sys.argv is correctly restored after the call (even on exceptions)
  3. argparse-based main() still receives its own arguments if needed
  4. Non-argparse main() (run_all_tests style) still works

Run:
    python -m semantic_harness._99_audit.test_argparse_pollution
"""
from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import patch

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semantic_harness._99_audit.run_regression_suite import _run_main_style_test


def _make_argparse_test_module(name: str) -> types.ModuleType:
    """Create a mock module with an argparse-based main()."""
    mod = types.ModuleType(name)
    mod.__dict__["__module__"] = name

    def main():
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument("--api-base", default="http://localhost:5001")
        # This will raise SystemExit(2) if unrecognized args leak in
        args = parser.parse_args()
        return 0

    mod.main = main
    return mod


def _make_argparse_test_module_that_records_argv(name: str) -> types.ModuleType:
    """Create a mock module that records the sys.argv it sees during main()."""
    mod = types.ModuleType(name)
    mod.recorded_argv = None

    def main():
        mod.recorded_argv = list(sys.argv)
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument("--api-base", default="http://localhost:5001")
        args = parser.parse_args()
        return 0

    mod.main = main
    return mod


def _make_failing_argparse_module(name: str) -> types.ModuleType:
    """Create a mock module whose main() raises an exception."""
    mod = types.ModuleType(name)

    def main():
        raise RuntimeError("intentional failure")

    mod.main = main
    return mod


def _make_run_all_tests_module(name: str) -> types.ModuleType:
    """Create a mock module with run_all_tests() (non-argparse style)."""
    mod = types.ModuleType(name)
    mod.call_count = 0

    def run_all_tests():
        mod.call_count += 1
        return None  # Success (no return value)

    mod.run_all_tests = run_all_tests
    return mod


def test_argparse_main_does_not_see_tier_argument():
    """Test 1: argparse-based main() does not see our --tier argument.

    Before the fix: calling _run_main_style_test while sys.argv contains
    --tier online would cause argparse to raise SystemExit(2) with
    "unrecognized arguments: --tier online".
    After the fix: sys.argv is cleared before calling main().
    """
    mod = _make_argparse_test_module("mock_argparse_test")
    with patch.dict(sys.modules, {"mock_argparse_test": mod}):
        # Simulate our runner being called with --tier online
        with patch.object(sys, "argv", ["runner.py", "--tier", "online"]):
            result = _run_main_style_test("mock_argparse_test", "main")
    assert result == 0, f"Expected 0 (success), got {result}"
    print("[OK] Test 1: argparse main() does not see --tier argument")


def test_sys_argv_restored_after_call():
    """Test 2: sys.argv is correctly restored after _run_main_style_test.

    The fix saves and restores sys.argv. If restoration fails, subsequent
    code in the runner would see a polluted argv.
    """
    mod = _make_argparse_test_module_that_records_argv("mock_argv_recorder")
    original_argv = ["runner.py", "--tier", "all"]
    with patch.dict(sys.modules, {"mock_argv_recorder": mod}):
        with patch.object(sys, "argv", original_argv):
            _run_main_style_test("mock_argv_recorder", "main")
            # After the call, sys.argv should be restored to original_argv
            # (by the finally block in _run_main_style_test)
            assert sys.argv == original_argv, \
                f"sys.argv not restored: expected {original_argv}, got {sys.argv}"
    # Verify the recorded argv during main() was minimal (just script name)
    assert mod.recorded_argv is not None, "recorded_argv was never set"
    assert len(mod.recorded_argv) == 1, \
        f"Expected minimal argv during main(), got {mod.recorded_argv}"
    assert mod.recorded_argv == ["runner.py"], \
        f"Expected ['runner.py'], got {mod.recorded_argv}"
    print(f"[OK] Test 2: sys.argv restored after call (recorded: {mod.recorded_argv})")


def test_sys_argv_restored_even_on_exception():
    """Test 3: sys.argv is restored even when main() raises an exception.

    The fix uses try/finally to ensure restoration. If main() raises,
    the runner should still restore sys.argv.
    """
    mod = _make_failing_argparse_module("mock_failing_test")
    original_argv = ["runner.py", "--tier", "online"]
    with patch.dict(sys.modules, {"mock_failing_test": mod}):
        with patch.object(sys, "argv", original_argv):
            result = _run_main_style_test("mock_failing_test", "main")
            # Should return 1 (failure) due to exception
            assert result == 1, f"Expected 1 (failure), got {result}"
            # sys.argv should still be restored
            assert sys.argv == original_argv, \
                f"sys.argv not restored after exception: {sys.argv}"
    print("[OK] Test 3: sys.argv restored even on exception")


def test_sys_argv_restored_on_system_exit():
    """Test 4: sys.argv is restored when main() calls sys.exit().

    argparse calls sys.exit(2) on error. The fix's try/finally should
    catch SystemExit and restore argv.
    """
    mod = types.ModuleType("mock_exit_test")

    def main():
        sys.exit(2)  # argparse-style error exit

    mod.main = main
    original_argv = ["runner.py", "--tier", "online"]
    with patch.dict(sys.modules, {"mock_exit_test": mod}):
        with patch.object(sys, "argv", original_argv):
            result = _run_main_style_test("mock_exit_test", "main")
            # SystemExit(2) → return 1 (failure)
            assert result == 1, f"Expected 1 (SystemExit failure), got {result}"
            # sys.argv should still be restored
            assert sys.argv == original_argv, \
                f"sys.argv not restored after SystemExit: {sys.argv}"
    print("[OK] Test 4: sys.argv restored on SystemExit")


def test_run_all_tests_style_still_works():
    """Test 5: Non-argparse main() (run_all_tests style) still works.

    The fix should not break the existing pattern where tests use
    run_all_tests() that doesn't parse args.
    """
    mod = _make_run_all_tests_module("mock_run_all_tests")
    with patch.dict(sys.modules, {"mock_run_all_tests": mod}):
        result = _run_main_style_test("mock_run_all_tests", "run_all_tests")
    assert result == 0, f"Expected 0 (success), got {result}"
    assert mod.call_count == 1, f"Expected 1 call, got {mod.call_count}"
    print("[OK] Test 5: run_all_tests style still works")


def test_fallback_to_main_when_callable_missing():
    """Test 6: Falls back to main() when callable_name not found.

    If the specified callable_name doesn't exist, the runner should
    fall back to main().
    """
    mod = _make_argparse_test_module("mock_fallback_test")
    with patch.dict(sys.modules, {"mock_fallback_test": mod}):
        result = _run_main_style_test("mock_fallback_test", "nonexistent_func")
    assert result == 0, f"Expected 0 (fallback to main), got {result}"
    print("[OK] Test 6: Fallback to main() when callable_name missing")


def test_returns_error_when_no_callable():
    """Test 7: Returns error when neither callable_name nor main() exists."""
    mod = types.ModuleType("mock_no_callable")
    with patch.dict(sys.modules, {"mock_no_callable": mod}):
        result = _run_main_style_test("mock_no_callable", "nonexistent")
    assert result == 1, f"Expected 1 (error), got {result}"
    print("[OK] Test 7: Returns error when no callable found")


def main():
    print("=" * 70)
    print("Argparse Parameter Pollution Fix — Unit Tests")
    print("=" * 70)
    print()
    test_argparse_main_does_not_see_tier_argument()
    test_sys_argv_restored_after_call()
    test_sys_argv_restored_even_on_exception()
    test_sys_argv_restored_on_system_exit()
    test_run_all_tests_style_still_works()
    test_fallback_to_main_when_callable_missing()
    test_returns_error_when_no_callable()
    print()
    print("=" * 70)
    print("All argparse pollution tests passed!")
    print("=" * 70)


if __name__ == "__main__":
    main()
