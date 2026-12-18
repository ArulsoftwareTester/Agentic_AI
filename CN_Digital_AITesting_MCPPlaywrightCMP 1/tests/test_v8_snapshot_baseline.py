"""V8 (Cross-Project Template Dedup) Snapshot baseline skeleton.

Spec: .trae/specs/v8-cross-project-template-dedup/spec.md
  - section "Pre-cluster baseline snapshot"
  - section "Post-cluster manifest diff"
  - section "Snapshot Test Representative Inputs Selection Guide"

This file is a SKELETON — per-cluster test cases are populated in
Tasks 5-10 (P1-P3) as each cluster is migrated. The pattern is:

    1. Pre-cluster: run `pytest tests/test_v8_snapshot_baseline.py::cluster_N --record`
       to capture baseline output for each helper being deduped.
    2. Migrate: move helper to shared layer, delete local definition.
    3. Post-cluster: run `pytest tests/test_v8_snapshot_baseline.py::cluster_N`
       (no --record) to replay; assert identical output.

Input coverage (per spec "Snapshot Test Representative Inputs Selection Guide"):
    Each helper snapshot MUST cover ≥ 3 of the 4 input categories:
      1. Normal success path
      2. Empty / null / missing input
      3. Input with special characters (\\n\\n, ~, /, whitespace)
      4. Element-not-found / lookup-failure case (if helper supports it)

    A "1-input snapshot" is NOT acceptable.

How to add a new cluster's snapshot:
    1. Add a `Cluster{N}Snapshot` class below
    2. For each helper, add:
       - test_<helper>_signature (AST signature capture)
       - test_<helper>_returns_expected_type (AST return annotation)
       - test_<helper>_input_cat_{1,2,3,4} (one test per input category)
    3. Add a `# covers: cat 1, 2, 4 (cat 3 N/A: <reason>)` comment

The snapshot file format (JSON, one file per cluster):
    tests/__snapshots__/v8-cluster-{N}-snapshot.json
    {
      "_metadata": {"recorded_at": "...", "cluster": N, "helpers": [...]},
      "_click_with_spa_wait": {
        "signature": "async def _click_with_spa_wait(el, wait_navigation=False) -> bool",
        "return_type": "bool",
        "inputs": [
          {"category": 1, "name": "normal_success", "args": [...], "output": true},
          {"category": 2, "name": "empty_locator", "args": [null], "output": false},
          {"category": 3, "name": "special_chars_in_label", "args": ["QA\\n\\nQA duties"], "output": null},
          {"category": 4, "name": "element_not_found", "args": ["Nonexistent"], "output": false}
        ]
      },
      ...
    }
"""
import ast
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

_PROJECT_ROOT = Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


# ============================================================
# Shared utilities for snapshot recording / replay
# ============================================================

SNAPSHOT_DIR = Path(__file__).parent / "__snapshots__"


def _snapshot_path(cluster_n: int) -> Path:
    """Path to the per-cluster snapshot JSON file."""
    return SNAPSHOT_DIR / f"v8-cluster-{cluster_n}-snapshot.json"


def _record_snapshot(cluster_n: int, data: Dict[str, Any]) -> None:
    """Write the snapshot data to disk (used with --record flag)."""
    SNAPSHOT_DIR.mkdir(exist_ok=True)
    path = _snapshot_path(cluster_n)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=True)


def _load_snapshot(cluster_n: int) -> Dict[str, Any]:
    """Load a previously-recorded snapshot from disk (for replay)."""
    path = _snapshot_path(cluster_n)
    if not path.exists():
        pytest.fail(
            f"Snapshot file not found: {path}\n"
            f"Run with --record first to capture baseline."
        )
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _is_record_mode() -> bool:
    """True if pytest was invoked with --record (to capture baseline)."""
    return "--record" in sys.argv


def _extract_signature(func: Any) -> str:
    """Extract the function signature string via AST introspection."""
    import inspect
    try:
        sig = inspect.signature(func)
        return f"{func.__name__}{sig}"
    except (ValueError, TypeError):
        return f"<unable to extract signature for {func.__name__}>"


def _extract_return_type_from_ast(func: Any) -> str:
    """Extract the return type annotation from the function's AST.

    Returns:
        - The return annotation string if present (e.g., "bool", "Dict[str, Any]")
        - "None" if no return annotation
        - "<unknown>" if the AST can't be parsed
    """
    import inspect
    try:
        source = inspect.getsource(func)
        # Dedent source (in case function is nested)
        import textwrap
        source = textwrap.dedent(source)
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == func.__name__:
                    if node.returns:
                        return ast.unparse(node.returns)
                    return "None"
        return "<unknown>"
    except (OSError, TypeError, SyntaxError):
        return "<unknown>"


def _assert_signature_unchanged(
    helper_name: str,
    expected_signature: str,
    actual_signature: str,
) -> None:
    """Assert the function signature is identical pre/post migration."""
    assert actual_signature == expected_signature, (
        f"V8 snapshot mismatch for {helper_name}: signature changed!\n"
        f"  Before: {expected_signature}\n"
        f"  After:  {actual_signature}\n"
        f"V8 spec requires signature stability for deduped helpers."
    )


def _assert_return_type_unchanged(
    helper_name: str,
    expected_type: str,
    actual_type: str,
) -> None:
    """Assert the return type annotation is identical pre/post migration."""
    assert actual_type == expected_type, (
        f"V8 snapshot mismatch for {helper_name}: return type changed!\n"
        f"  Before: {expected_type}\n"
        f"  After:  {actual_type}\n"
        f"V8 spec requires return type stability for deduped helpers."
    )


def _assert_output_unchanged(
    helper_name: str,
    input_desc: str,
    expected_output: Any,
    actual_output: Any,
) -> None:
    """Assert the function output is identical pre/post migration on the
    same input. Used to detect behavioral regressions during dedup.
    """
    if expected_output != actual_output:
        pytest.fail(
            f"V8 snapshot mismatch for {helper_name} on input {input_desc!r}:\n"
            f"  Before: {expected_output!r}\n"
            f"  After:  {actual_output!r}\n"
            f"V8 spec requires identical output on identical input. "
            f"If this is an intentional change, re-run with --record."
        )


# ============================================================
# Cluster 3: Ant Design date picker helpers (flow.form + oneforma.form)
# Populated in Task 5 (P1) — see tasks.md Task 5.
# Helpers: _confirm_ant_picker, _date_input_matches, _fill_ant_date_picker,
#          _navigate_ant_picker_to_date, _normalize_date_string
# ============================================================

class TestCluster3Snapshot:
    """Snapshot baseline for Cluster 3 — Ant Design date picker helpers.

    Populated in Task 5 (P1). Each helper MUST cover ≥ 3 of the 4 input
    categories defined in spec.md "Snapshot Test Representative Inputs
    Selection Guide".
    """

    # TODO(Task 5.2): Populate with snapshot tests for:
    #   _confirm_ant_picker(page, picker_locator)
    #     - cat 1: normal success (valid picker visible)
    #     - cat 2: empty/None picker_locator
    #     - cat 4: picker not visible
    #   _date_input_matches(value, target)
    #     - cat 1: normal success ("2024-01-01" == "2024-01-01")
    #     - cat 2: empty string
    #     - cat 3: special chars ("2024-01-01\n\nExtra" — leak case)
    #     - cat 4: None target
    #   _fill_ant_date_picker(page, label, value)
    #     - cat 1: normal success
    #     - cat 2: empty value
    #     - cat 3: value with ~ (range case)
    #   _navigate_ant_picker_to_date(picker, target_date)
    #     - cat 1: normal success (current month)
    #     - cat 4: target_date in future (requires navigation)
    #   _normalize_date_string(raw)
    #     - cat 1: normal success ("2024/1/1" → "2024-01-01")
    #     - cat 2: empty string
    #     - cat 3: special chars ("2024-1-1\n\nNote")
    #     - cat 4: None input
    pass


# ============================================================
# Cluster 5: Modal-template helpers (flow / intune / oneforma / ups)
# Populated in Task 6 (P1) — see tasks.md Task 6.
# Helpers: _collect_modal_tags, _locate_modal, _locate_modal_button
# ============================================================

class TestCluster5Snapshot:
    """Snapshot baseline for Cluster 5 — Modal-template helpers.

    Populated in Task 6 (P1). Each helper MUST cover ≥ 3 of the 4 input
    categories defined in spec.md.
    """

    # TODO(Task 6.2): Populate with snapshot tests for:
    #   _collect_modal_tags(page)
    #     - cat 1: normal success (modal visible with tags)
    #     - cat 2: no modal open (empty result)
    #     - cat 4: modal open with no tags
    #   _locate_modal(page, title=None)
    #     - cat 1: normal success (title given, modal found)
    #     - cat 2: title=None (any modal)
    #     - cat 4: no modal visible
    #   _locate_modal_button(modal_locator, button_text)
    #     - cat 1: normal success ("Save")
    #     - cat 2: empty button_text
    #     - cat 3: button_text with special chars
    #     - cat 4: button not found
    pass


# ============================================================
# Cluster 4: Table-template helpers (flow / oneforma / ups + verify_engine)
# Populated in Task 7 (P2) — see tasks.md Task 7.
# Helpers: _click_ellipsis_menu_item, _find_cell_click_target,
#          _find_clickable_link, _locate_row_by_key, _try_click_text_in_cell,
#          _locate_cell, _locate_row, _locate_table (verify_engine)
# ============================================================

class TestCluster4Snapshot:
    """Snapshot baseline for Cluster 4 — Table-template helpers."""
    pass  # TODO(Task 7.1): Populate


# ============================================================
# Cluster 1: Page-template utilities (flow / oneforma / ups)
# Populated in Task 8 (P2) — see tasks.md Task 8.
# Helpers: 19 helpers × 3 projects = 57 sites (largest cluster)
# ============================================================

class TestCluster1Snapshot:
    """Snapshot baseline for Cluster 1 — Page-template utilities."""
    pass  # TODO(Task 8.1): Populate


# ============================================================
# Cluster 6: Cross-cutting state helpers (centrifuge_pricing + 4 modal)
# Populated in Task 9 (P3) — see tasks.md Task 9.
# Helpers: _wait_for_content_ready, _capture_element_state,
#          _wait_for_toggle_state_change, _locate_by_recorded_locator
# ============================================================

class TestCluster6Snapshot:
    """Snapshot baseline for Cluster 6 — Cross-cutting state helpers."""
    pass  # TODO(Task 9.1): Populate


# ============================================================
# Cluster 2: Form-template Ant Design helpers (flow / oneforma / ups)
# Populated in Task 10 (P3) — see tasks.md Task 10.
# Helpers: 14+ form helpers
# ============================================================

class TestCluster2Snapshot:
    """Snapshot baseline for Cluster 2 — Form-template Ant Design helpers."""
    pass  # TODO(Task 10.1): Populate


# ============================================================
# Smoke tests — verify skeleton imports + utilities work
# ============================================================

class TestSkeletonSmoke:
    """Smoke tests for the V8 snapshot baseline skeleton itself.

    These tests verify the file loads cleanly and utility functions work
    correctly. They do NOT require MCP or templates — they're pure Python.
    """

    def test_snapshot_dir_exists(self):
        """Spec: tests/__snapshots__/ directory must exist for per-cluster files."""
        assert SNAPSHOT_DIR.exists(), (
            f"Snapshot directory not found: {SNAPSHOT_DIR}\n"
            f"Run Task 2.1 (save v8-baseline-manifest.json) first."
        )

    def test_baseline_manifest_exists(self):
        """Spec Task 2.1: v8-baseline-manifest.json must exist (saved at P0)."""
        baseline = SNAPSHOT_DIR / "v8-baseline-manifest.json"
        assert baseline.exists(), (
            f"V8 baseline manifest not found: {baseline}\n"
            f"This is the pre-V8-clusters reference. Run Task 2.1 to save it."
        )

    def test_record_mode_flag_detection(self):
        """Spec: --record flag should be detectable from sys.argv."""
        # Just verify the function exists and returns a bool
        result = _is_record_mode()
        assert isinstance(result, bool)

    def test_extract_signature_works_on_simple_function(self):
        """Verify _extract_signature works on a simple test function."""
        def my_test_func(a: int, b: str = "hi") -> bool:
            return True
        sig = _extract_signature(my_test_func)
        assert "my_test_func" in sig
        assert "a" in sig
        assert "b" in sig

    def test_extract_return_type_from_ast_works(self):
        """Verify _extract_return_type_from_ast correctly parses a typed function."""
        def my_typed_func(x: int) -> str:
            return str(x)
        rt = _extract_return_type_from_ast(my_typed_func)
        assert rt == "str", f"Expected 'str', got {rt!r}"

    def test_extract_return_type_from_ast_handles_no_annotation(self):
        """Verify _extract_return_type_from_ast returns 'None' for untyped function."""
        def my_untyped_func(x):
            return x
        rt = _extract_return_type_from_ast(my_untyped_func)
        assert rt == "None", f"Expected 'None', got {rt!r}"

    def test_snapshot_path_naming(self):
        """Verify snapshot file paths follow v8-cluster-{N}-snapshot.json convention."""
        path = _snapshot_path(3)
        assert path.name == "v8-cluster-3-snapshot.json"
