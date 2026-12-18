"""Unified regression test runner for the semantic harness.

Integrates all test files into a single runner with clear pass/fail reporting.
Tests are grouped into two tiers:

  Tier 1 (Offline): Tests that don't need backend/frontend/MCP services.
    - test_handler_logic_probe.py (P1 cascade guards)
    - test_fe_probe_disabled.py (P2 JSX disabled scanning)
    - test_step_preconditions.py (P4 data-driven injection)
    - test_topic_registry.py (P-Fix-Topic audit)
    - test_entity_classifier.py (ontology classification)

  Tier 2 (Online): Tests that need backend API running.
    - test_testcase_validation_persist.py (DB persist via API)

Usage:
    # Run offline tests only (fast, no services needed)
    python -m semantic_harness._99_audit.run_regression_suite --tier offline

    # Run online tests only (requires backend on :5001)
    python -m semantic_harness._99_audit.run_regression_suite --tier online

    # Run all tests
    python -m semantic_harness._99_audit.run_regression_suite --tier all
"""
from __future__ import annotations

import argparse
import importlib
import sys
import time
import traceback
from pathlib import Path
from typing import Callable, List, Tuple

# Ensure scripts dir is on path
_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)


# ── Test registry ───────────────────────────────────────────────────────────

# Each entry: (test_name, module_path, callable_name, tier)
# - callable_name: function to call (e.g. "main" or "run_all_tests")
# - If the module uses pytest-style (test_* functions), call a wrapper
_OFFLINE_TESTS: List[Tuple[str, str, str]] = [
    (
        "handler_logic_probe cascade guards (P1)",
        "semantic_harness._10_source_probe.test_handler_logic_probe",
        "main",
    ),
    (
        "fe_probe JSX disabled scanning (P2)",
        "semantic_harness._10_source_probe.test_fe_probe_disabled",
        "main",
    ),
    (
        "step_preconditions data-driven injection (P3.5+P4)",
        "semantic_harness._60_generator.test_step_preconditions",
        "run_all_tests",
    ),
    (
        "topic_registry P-Fix-Topic audit",
        "semantic_harness._99_audit.test_topic_registry",
        "_run_pytest_style",
    ),
    (
        "argparse pollution fix (P-ArgparsePollution)",
        "semantic_harness._99_audit.test_argparse_pollution",
        "main",
    ),
    (
        "entity_classifier ontology classification",
        "semantic_harness._05_ontology.test_entity_classifier",
        "main",
    ),
]

_ONLINE_TESTS: List[Tuple[str, str, str]] = [
    (
        "TestCaseValidation DB persist (API)",
        "semantic_harness._99_audit.test_testcase_validation_persist",
        "main",
    ),
]


# ── Runner ──────────────────────────────────────────────────────────────────


def _run_pytest_style_tests(module_path: str) -> int:
    """Run all test_* functions in a pytest-style module.

    Pytest-style modules define functions named test_* that use assert.
    This runner calls each one and catches AssertionError.
    """
    mod = importlib.import_module(module_path)
    test_funcs = [
        (name, getattr(mod, name))
        for name in dir(mod)
        if name.startswith("test_") and callable(getattr(mod, name))
    ]
    if not test_funcs:
        print(f"  [WARN] No test_* functions found in {module_path}")
        return 0
    failures = 0
    for name, func in test_funcs:
        try:
            func()
            print(f"  [PASS] {name}")
        except AssertionError as e:
            print(f"  [FAIL] {name}: {e}")
            failures += 1
        except Exception as e:
            print(f"  [ERROR] {name}: {e}")
            failures += 1
    return failures


def _run_main_style_test(module_path: str, callable_name: str) -> int:
    """Run a test module that uses main() or run_all_tests() pattern.

    NOTE: We temporarily clear sys.argv before calling the test's main() so
    that argparse-based tests (e.g. test_testcase_validation_persist.py) don't
    pick up our --tier argument and fail with "unrecognized arguments".
    """
    mod = importlib.import_module(module_path)
    func = getattr(mod, callable_name, None)
    if func is None:
        # Fall back to main()
        func = getattr(mod, "main", None)
    if func is None:
        print(f"  [ERROR] {callable_name} not found in {module_path}")
        return 1
    # Save and clear sys.argv so argparse-based tests don't see our --tier
    saved_argv = sys.argv
    sys.argv = [sys.argv[0]]  # minimal argv (script name only)
    try:
        result = func()
        # main() may return 0 (success) or non-zero (failure)
        if isinstance(result, int):
            return 0 if result == 0 else 1
        return 0
    except SystemExit as e:
        return 0 if e.code in (0, None) else 1
    except Exception:
        traceback.print_exc()
        return 1
    finally:
        sys.argv = saved_argv


def _run_test_suite(
    tests: List[Tuple[str, str, str]], tier_name: str,
) -> Tuple[int, int, float]:
    """Run a list of tests and return (passed, failed, elapsed_seconds)."""
    print(f"\n{'=' * 70}")
    print(f"Tier: {tier_name} ({len(tests)} test suite(s))")
    print(f"{'=' * 70}")

    passed = 0
    failed = 0
    start = time.monotonic()

    for test_name, module_path, callable_name in tests:
        print(f"\n── {test_name} ──")
        print(f"   module: {module_path}")
        try:
            if callable_name == "_run_pytest_style":
                failures = _run_pytest_style_tests(module_path)
            else:
                failures = _run_main_style_test(module_path, callable_name)
            if failures == 0:
                passed += 1
                print(f"   [SUITE PASS]")
            else:
                failed += 1
                print(f"   [SUITE FAIL] {failures} test(s) failed")
        except Exception:
            failed += 1
            print(f"   [SUITE ERROR]")
            traceback.print_exc()

    elapsed = time.monotonic() - start
    return passed, failed, elapsed


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Unified regression test runner for semantic harness",
    )
    parser.add_argument(
        "--tier", choices=["offline", "online", "all"], default="offline",
        help="Which tier of tests to run (default: offline)",
    )
    args = parser.parse_args()

    print("=" * 70)
    print("Semantic Harness — Unified Regression Test Suite")
    print(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Tier: {args.tier}")
    print("=" * 70)

    total_passed = 0
    total_failed = 0
    total_elapsed = 0.0

    if args.tier in ("offline", "all"):
        p, f, t = _run_test_suite(_OFFLINE_TESTS, "Offline (no services needed)")
        total_passed += p
        total_failed += f
        total_elapsed += t

    if args.tier in ("online", "all"):
        p, f, t = _run_test_suite(_ONLINE_TESTS, "Online (requires backend :5001)")
        total_passed += p
        total_failed += f
        total_elapsed += t

    print(f"\n{'=' * 70}")
    print("REGRESSION TEST SUMMARY")
    print(f"{'=' * 70}")
    print(f"  Suites passed: {total_passed}")
    print(f"  Suites failed: {total_failed}")
    print(f"  Total elapsed: {total_elapsed:.1f}s")
    print(f"  Result: {'ALL PASS' if total_failed == 0 else 'FAILURES DETECTED'}")

    # Exit code: 0 if all passed, 1 if any failed
    return 0 if total_failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
