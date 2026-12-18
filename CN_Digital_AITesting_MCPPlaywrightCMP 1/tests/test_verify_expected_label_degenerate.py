"""P-Fix-VerifyExpectedLabelDegenerate (spec: harness-execution-contract-audit-and-p4-failures).

A verify hint like {"action":"verify","target_type":"input","expected":true}
carries no expected VALUE. verify_intent's input-value inference falls back to
the first quoted text of the expectation — which for "verify 'X' input" is the
LABEL X itself. The verify script then compares the input's runtime value
against its own label and always fails ("Value mismatch").

Evidence: 2026-08-30 16:07 reruns, cases 1013725886060564480 / 1013725887843143680 /
1013725884290568192 Step4:
    expected="Search action / selector / target" (label), actual="month 13" (filled).

Fix under test: verify_dispatch._resolve_label_degenerate_expected resolves the
expected from StepVariables[<label-lower-spaces-to-underscores>] when the inferred
expected equals the label.
"""
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

# Import via the `src.` package prefix (project convention, see
# test_base_executor.py etc.). Using the bare `mcp_server` prefix creates a
# SECOND module object for the package; its __init__ then re-enters
# playwright_manager mid-initialization and hits a circular import.
from src.mcp_server.verify_engine.verify_dispatch import (  # noqa: E402
    _resolve_label_degenerate_expected,
    prepare_verify_intent,
)

# The exact intent the C# VerifyIntentBuilder emitted for Step4 of the
# 2026-08-30 batch (assertion inferred by verify_intent from the hint with
# expected=true and no value: expected degenerated to the label).
STEP4_INTENT = json.dumps({
    "action": "verify",
    "expectation": "verify 'Search action / selector / target' input",
    "highlight": True,
    "expected": True,
    "target": {
        "type": "input",
        "expected": True,
        "semantic_locator": {
            "context": "form",
            "label": "Search action / selector / target",
            "column": "",
            "row": "first",
            "text": "Search action / selector / target",
        },
        "value": "",
    },
    "value": "",
})

# StepVariables as embedded by StepExecutor after Step3 fill (label lower,
# spaces -> underscores; mirrored as step_3).
STEP_VARIABLES = {
    "search_action_/_selector_/_target": "month 13",
    "step_3": "month 13",
}


def _normalize(intent_json: str) -> dict:
    return prepare_verify_intent(intent_json)


def test_degenerate_expected_resolved_from_label_keyed_variable():
    normalized = _normalize(STEP4_INTENT)
    assertion = normalized["assertion"]
    # Precondition: inference degenerated expected to the label
    assert assertion["type"] == "value"
    assert assertion["expected"] == "Search action / selector / target"

    _resolve_label_degenerate_expected(normalized, STEP_VARIABLES)

    assert assertion["expected"] == "month 13"


def test_step_variables_json_string_also_resolved():
    normalized = _normalize(STEP4_INTENT)
    _resolve_label_degenerate_expected(normalized, json.dumps(STEP_VARIABLES))
    assert normalized["assertion"]["expected"] == "month 13"


def test_real_expected_value_not_touched():
    # Expected differs from label — a real value; must NOT be overwritten.
    intent = json.dumps({
        "action": "verify",
        "expectation": "verify 'Search action / selector / target' input",
        "target": {
            "type": "input",
            "semantic_locator": {"context": "form", "label": "Search action / selector / target"},
        },
        "assertion": {"type": "value", "property": "value", "operator": "equals",
                      "expected": "some real value"},
    })
    normalized = _normalize(intent)
    _resolve_label_degenerate_expected(normalized, STEP_VARIABLES)
    assert normalized["assertion"]["expected"] == "some real value"


def test_no_matching_variable_leaves_expected_unchanged():
    normalized = _normalize(STEP4_INTENT)
    _resolve_label_degenerate_expected(normalized, {"unrelated_key": "x", "step_9": "y"})
    # Degenerate expected kept as-is (no label-keyed capture to resolve from)
    assert normalized["assertion"]["expected"] == "Search action / selector / target"


def test_non_value_assertion_untouched():
    intent = json.dumps({
        "action": "verify",
        "expectation": "verify dropdown 'Role' options",
        "target": {
            "type": "dropdown",
            "semantic_locator": {"context": "form", "label": "Role"},
        },
        "assertion": {"type": "options", "operator": "contains_all", "expected": "Role"},
    })
    normalized = _normalize(intent)
    _resolve_label_degenerate_expected(normalized, {"role": "Admin"})
    assert normalized["assertion"]["type"] == "options"
    assert normalized["assertion"]["expected"] == "Role"


def test_empty_step_variables_noop():
    normalized = _normalize(STEP4_INTENT)
    before = dict(normalized["assertion"])
    _resolve_label_degenerate_expected(normalized, None)
    _resolve_label_degenerate_expected(normalized, "{}")
    _resolve_label_degenerate_expected(normalized, {})
    assert normalized["assertion"] == before
