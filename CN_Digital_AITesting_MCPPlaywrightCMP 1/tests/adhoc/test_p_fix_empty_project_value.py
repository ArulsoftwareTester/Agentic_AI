"""P-Fix-EmptyProjectValue: V8 batch 0% pass-rate root-cause regression test.

Verifies the fix for the empty-string `"project": ""` edge case in
ExecutorBase.build() (template_base.py).

Background:
  - P-Fix-ProjectBackflow (V7 fix) wrote derived project back into intent_json
    when sample_code was built. Original condition: `"project" not in _intent_dict`.
  - V8 batch (134 cases) all failed with "name '_navigate_menu' is not defined"
    despite the V7 fix being applied and the MCP server running the latest code.
  - Root cause: LLM-generated IntentHint JSON sometimes contains `"project": ""`
    (empty string). The original condition `"project" not in _intent_dict` is
    FALSE in this case (key IS present, just with empty value), so backflow
    is skipped. extract_project_from_script() then finds nothing → helpers
    NOT injected → NameError on _navigate_menu.
  - Fix (P-Fix-EmptyProjectValue): change condition to
    `not _intent_dict.get("project")` so it covers BOTH:
      (a) missing-key (None → backflow triggers)
      (b) empty-string ("" → backflow triggers)
      (c) valid value ("testing_coworker" → backflow skipped, no overwrite)

Test matrix:
  1. intent_json WITHOUT 'project' key → backflow triggers, project detected
  2. intent_json WITH 'project': '' (empty string) → backflow triggers
  3. intent_json WITH 'project': null → backflow triggers
  4. intent_json WITH 'project': 'testing_coworker' → NO backflow (idempotent)
  5. End-to-end: extract_project_from_script finds 'testing_coworker' for all
     backflow cases above

Reproduces: 134 V8 batch failures (0% pass rate, 2026-08-19 batch v8).
"""
import json
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(_REPO_ROOT))
sys.path.insert(0, str(_REPO_ROOT / "src"))

from src.mcp_server.helper_bundle import extract_project_from_script
from src.mcp_server.projects.testing_coworker.page_executor import (
    TestingCoworkerPageExecutor,
)


# Intent base mimicking the V8 failing case "Home - Chained Navigation (P8)"
# Step 1 = select project navigator (no project field, like LLM output)
_BASE_INTENT = {
    "action": "select",
    "dna_id": "project_selector",
    "dna_params": {
        "project_name": "Testing Coworker",
        "project_id": "1001196378115809280",
    },
    "fallback_ead_alias": "project_navigator",
}


def _build_with_project(project_value=None, include_key=True):
    """Helper: build sample_code with a given project value (or no key)."""
    intent = dict(_BASE_INTENT)
    if include_key:
        intent["project"] = project_value
    intent_json = json.dumps(intent, ensure_ascii=False)
    return TestingCoworkerPageExecutor.build("select", intent_json), intent_json


class TestProjectBackflowEmptyValue:
    """P-Fix-EmptyProjectValue: empty project value triggers backflow."""

    def test_no_project_key_triggers_backflow(self):
        """Case (a): no 'project' key → backflow triggers (V7 path)."""
        sample, _ = _build_with_project(include_key=False)
        detected = extract_project_from_script(sample)
        assert detected == "testing_coworker", (
            f"Expected 'testing_coworker', got '{detected}'. "
            f"Backflow should trigger when 'project' key is absent."
        )

    def test_empty_string_project_triggers_backflow(self):
        """Case (b): 'project': '' → backflow MUST trigger (V8 root cause).

        This is the regression test for the 134 V8 batch failures. Without
        the P-Fix-EmptyProjectValue fix, this case would NOT trigger backflow
        because the original condition was `"project" not in _intent_dict`,
        which is FALSE when the key exists with empty value.
        """
        sample, _ = _build_with_project(project_value="", include_key=True)
        detected = extract_project_from_script(sample)
        assert detected == "testing_coworker", (
            f"Expected 'testing_coworker', got '{detected}'. "
            f"Empty-string project value MUST trigger backflow "
            f"(V8 batch 0% pass rate root cause)."
        )

    def test_null_project_triggers_backflow(self):
        """Case (c): 'project': null → backflow triggers."""
        sample, _ = _build_with_project(project_value=None, include_key=True)
        detected = extract_project_from_script(sample)
        assert detected == "testing_coworker", (
            f"Expected 'testing_coworker', got '{detected}'. "
            f"null project value MUST trigger backflow."
        )

    def test_valid_project_does_not_overwrite(self):
        """Case (d): 'project': 'testing_coworker' → no overwrite (idempotent)."""
        sample, _ = _build_with_project(
            project_value="testing_coworker", include_key=True
        )
        detected = extract_project_from_script(sample)
        assert detected == "testing_coworker"

    def test_sample_code_contains_project_field(self):
        """All backflow cases must embed `"project": "testing_coworker"` in sample."""
        for include_key, project_value in [
            (False, None),       # case (a)
            (True, ""),          # case (b)
            (True, None),        # case (c)
        ]:
            sample, intent_json = _build_with_project(
                project_value=project_value, include_key=include_key
            )
            # The embedded intent_json MUST contain "project": "testing_coworker"
            assert '"project": "testing_coworker"' in sample, (
                f"sample_code missing project field for case "
                f"(include_key={include_key}, value={project_value!r}). "
                f"intent_json was: {intent_json}"
            )

    def test_sample_code_is_valid_python(self):
        """Generated sample_code must be syntactically valid Python."""
        import ast
        sample, _ = _build_with_project(project_value="", include_key=True)
        ast.parse(sample)  # raises SyntaxError if invalid

    def test_backflow_log_line_emitted(self, caplog):
        """build() must emit InjectTrace log when backflow triggers."""
        import logging
        with caplog.at_level(logging.INFO, logger="logging"):
            _build_with_project(project_value="", include_key=True)
        # The backflow log line should appear somewhere in the captured records
        all_logs = "\n".join(r.getMessage() for r in caplog.records)
        assert "backflowed into intent_json" in all_logs, (
            f"Expected 'backflowed into intent_json' in logs, got:\n{all_logs}"
        )
