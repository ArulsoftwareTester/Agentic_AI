"""Mock data for 8-scenario coverage check validation.

Spec: .trae/specs/llm-fallback-classifier-rule-resync/spec.md (Task 6)

This module provides:
1. MOCK_COVERAGE_CASES — 8 mock test cases, each triggering one LLM fallback scenario
2. MOCK_PROJECT_TEMPLATE_SCAN — simulated project template implemented actions
3. MOCK_SEMANTIC_SNAPSHOT — simulated project semantic snapshot (for iframe detection)
4. EXPECTED_CLASSIFICATIONS — expected classify_llm_fallback_eligible results per case

Usage:
    from tests.adhoc.test_scenario_coverage_mock_data import (
        MOCK_COVERAGE_CASES,
        MOCK_PROJECT_TEMPLATE_SCAN,
        MOCK_SEMANTIC_SNAPSHOT,
        EXPECTED_CLASSIFICATIONS,
    )

    for case in MOCK_COVERAGE_CASES:
        for step in case["steps"]:
            eligible, reason = classify_llm_fallback_eligible(
                step["action"], step["intent_hint"], case["project"]
            )
            expected = EXPECTED_CLASSIFICATIONS[step["step_no"]]
            assert (eligible, reason) == expected
"""

from __future__ import annotations

from typing import Any

# ─── Mock project template scan (Rule 2: template_not_implemented) ───────────
# Simulates scanning testing_coworker templates for `elif _action == "xxx":` blocks.
# Key: action verb, Value: True if project template implements it.
MOCK_PROJECT_TEMPLATE_SCAN: dict[str, dict[str, bool]] = {
    "testing_coworker": {
        "click": True,
        "fill": True,
        "select": True,
        "verify": True,
        "navigate": True,
        "wait": True,
        "hover": True,        # testing_coworker has _handle_hover
        "drag": False,        # NOT implemented — triggers Rule 2
        "scroll": False,      # NOT implemented — triggers Rule 2
        "submit": True,
        "toggle": True,
        "upload": False,     # NOT implemented
        "keyboard": False,    # NOT implemented
        "clear": False,       # NOT implemented
    },
    "ups": {
        "click": True, "fill": True, "select": True, "verify": True,
        "navigate": True, "wait": True, "hover": True,
        "drag": False, "scroll": False, "submit": True, "toggle": True,
        "upload": False, "keyboard": False, "clear": False,
    },
    "oneforma": {
        "click": True, "fill": True, "select": True, "verify": True,
        "navigate": True, "wait": True, "hover": True,
        "drag": False, "scroll": False, "submit": True, "toggle": False,
        "upload": False, "keyboard": False, "clear": False,
    },
    "flow": {
        "click": True, "fill": True, "select": True, "verify": True,
        "navigate": True, "wait": True, "hover": True,
        "drag": False, "scroll": False, "submit": True, "toggle": True,
        "upload": False, "keyboard": False, "clear": False,
    },
    "centrifuge_pricing": {
        "click": True, "fill": True, "select": True, "verify": True,
        "navigate": True, "wait": True, "hover": False,   # centrifuge_pricing does NOT implement hover
        "drag": False, "scroll": False, "submit": True, "toggle": False,
        "upload": False, "keyboard": False, "clear": False,
    },
    "intune": {
        "click": True, "fill": True, "select": True, "verify": True,
        "navigate": True, "wait": True, "hover": False,   # intune does NOT implement hover
        "drag": False, "scroll": False, "submit": True, "toggle": False,
        "upload": False, "keyboard": False, "clear": False,
    },
}


# ─── Mock semantic snapshot (Rule 5: iframe_context) ─────────────────────────
# Simulates semantic_snapshot.yml for each project. Used to detect iframe presence.
MOCK_SEMANTIC_SNAPSHOT: dict[str, dict[str, Any]] = {
    "testing_coworker": {
        "has_iframe": True,           # project has iframe pages
        "iframe_pages": ["/embed/dashboard", "/embed/report"],
        "css_prefix": "ai-testing",
        "table": {"container": ".ai-testing-table"},
    },
    "ups": {
        "has_iframe": False,          # project has NO iframe pages
        "iframe_pages": [],
        "css_prefix": "ant",
    },
    "oneforma": {
        "has_iframe": True,
        "iframe_pages": ["/embedded-view"],
        "css_prefix": "ant",
    },
    "flow": {
        "has_iframe": False,
        "iframe_pages": [],
        "css_prefix": "ant",
    },
    "centrifuge_pricing": {
        "has_iframe": False,
        "iframe_pages": [],
        "css_prefix": "ant",
    },
    "intune": {
        "has_iframe": True,
        "iframe_pages": ["/embedded-dashboard"],
        "css_prefix": "ant",
    },
}


# ─── 8 Mock Coverage Cases (one per scenario) ────────────────────────────────
# Each case has:
#   - case_id: mock ID
#   - project: project name
#   - scenario_type: which of the 8 scenarios it tests
#   - steps: list of steps with action + intent_hint
MOCK_COVERAGE_CASES: list[dict[str, Any]] = [
    # ─── Case 1: complex_verify (free-text) ─────────────────────────────────
    # NOTE: intent_hint must NOT have assertion.operator, otherwise
    # _has_structured_operator returns True and Rule 1 is skipped.
    {
        "case_id": 1001,
        "project": "testing_coworker",
        "scenario_type": "complex_verify",
        "case_name": "[CoverageCheck] complex_verify for testing_coworker",
        "steps": [
            {
                "step_no": 1,
                "action": "Verify the dashboard looks correct after loading",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "page", "label": "dashboard"},
                },
            },
        ],
    },

    # ─── Case 2: template_not_implemented (drag) ─────────────────────────────
    {
        "case_id": 1002,
        "project": "testing_coworker",
        "scenario_type": "template_not_implemented",
        "case_name": "[CoverageCheck] template_not_implemented for testing_coworker",
        "steps": [
            {
                "step_no": 1,
                "action": "Drag the row to position 5",
                "intent_hint": {
                    "action": "drag",
                    "target": {"type": "row", "label": "data row"},
                },
            },
        ],
    },

    # ─── Case 3: unknown_target_type (tree) ──────────────────────────────────
    {
        "case_id": 1003,
        "project": "testing_coworker",
        "scenario_type": "unknown_target_type",
        "case_name": "[CoverageCheck] unknown_target_type for testing_coworker",
        "steps": [
            {
                "step_no": 1,
                "action": "Click node in the organization tree",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "tree", "label": "organization tree"},  # tree not in KNOWN_TARGET_TYPES
                },
            },
        ],
    },

    # ─── Case 4: multi_target (from ... to ...) ──────────────────────────────
    # NOTE: action verb must be "click" (in KNOWN_ACTION_VERBS) so Rule 2
    # does not fire before Rule 4. Using "drag" would classify as
    # template_not_implemented instead of multi_target.
    {
        "case_id": 1004,
        "project": "testing_coworker",
        "scenario_type": "multi_target",
        "case_name": "[CoverageCheck] multi_target for testing_coworker",
        "steps": [
            {
                "step_no": 1,
                "action": "Click item from list A to list B",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "row", "label": "file item"},
                },
            },
        ],
    },

    # ─── Case 5: iframe_context ─────────────────────────────────────────────
    {
        "case_id": 1005,
        "project": "testing_coworker",
        "scenario_type": "iframe_context",
        "case_name": "[CoverageCheck] iframe_context for testing_coworker",
        "steps": [
            {
                "step_no": 1,
                "action": "Click Save button inside the embedded iframe",
                "intent_hint": {
                    "action": "click",
                    "target": {
                        "type": "button",
                        "label": "Save",
                        "context": "iframe",   # triggers Rule 5
                    },
                },
            },
        ],
    },

    # ─── Case 6: error_recovery ──────────────────────────────────────────────
    {
        "case_id": 1006,
        "project": "testing_coworker",
        "scenario_type": "error_recovery",
        "case_name": "[CoverageCheck] error_recovery for testing_coworker",
        "steps": [
            {
                "step_no": 1,
                "action": "Retry clicking the button if popup appears",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "button", "label": "Submit"},
                },
            },
        ],
    },

    # ─── Case 7: conditional_branch ──────────────────────────────────────────
    {
        "case_id": 1007,
        "project": "testing_coworker",
        "scenario_type": "conditional_branch",
        "case_name": "[CoverageCheck] conditional_branch for testing_coworker",
        "steps": [
            {
                "step_no": 1,
                "action": "Click Save if error dialog appears",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "button", "label": "Save"},
                },
            },
        ],
    },

    # ─── Case 8: runtime_variable_dependency ─────────────────────────────────
    {
        "case_id": 1008,
        "project": "testing_coworker",
        "scenario_type": "runtime_variable_dependency",
        "case_name": "[CoverageCheck] runtime_variable_dependency for testing_coworker",
        "steps": [
            {
                "step_no": 1,
                "action": "Verify the cell value matches {previous_step.output}",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "cell", "label": "result cell"},
                    "assertion": {
                        "type": "text",
                        "operator": "equals",
                        "expected": "{previous_step.output}",  # triggers Rule 8
                    },
                },
            },
        ],
    },
]


# ─── Expected classifications (for assertion) ────────────────────────────────
# Key: step_no, Value: (eligible, reason)
# These are the EXPECTED results from classify_llm_fallback_eligible for each mock case.
EXPECTED_CLASSIFICATIONS: dict[int, tuple[bool, str]] = {
    1: (True, "complex_verify"),               # "looks" keyword
    2: (True, "template_not_implemented"),     # drag action, testing_coworker has no drag template
    3: (True, "unknown_target_type"),          # tree not in KNOWN_TARGET_TYPES
    4: (True, "multi_target"),                 # "from ... to ..." pattern
    5: (True, "iframe_context"),               # target.context == "iframe"
    6: (True, "error_recovery"),               # "retry" keyword
    7: (True, "conditional_branch"),           # " if " keyword
    8: (True, "runtime_variable_dependency"),   # {previous_step.output} placeholder
}


# ─── Negative cases (should NOT trigger LLM fallback) ───────────────────────
# These cases should return (False, "default_static").
MOCK_NEGATIVE_CASES: list[dict[str, Any]] = [
    {
        "case_id": 2001,
        "project": "testing_coworker",
        "scenario_type": "default_static_click",
        "case_name": "[Negative] default click should not trigger LLM",
        "steps": [
            {
                "step_no": 101,
                "action": "Click 'Save' button",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "button", "label": "Save"},
                },
            },
        ],
        "expected": (False, "default_static"),
    },
    {
        "case_id": 2002,
        "project": "testing_coworker",
        "scenario_type": "default_static_hover",
        "case_name": "[Negative] hover WITH template should not trigger LLM",
        "steps": [
            {
                "step_no": 102,
                "action": "Hover over the tooltip",
                "intent_hint": {
                    "action": "hover",
                    "target": {"type": "element", "label": "tooltip"},
                },
            },
        ],
        "expected": (False, "default_static"),
    },
    {
        "case_id": 2003,
        "project": "testing_coworker",
        "scenario_type": "default_static_simple_verify",
        "case_name": "[Negative] simple verify with operator should not trigger LLM",
        "steps": [
            {
                "step_no": 103,
                "action": "Verify the cell value equals 5",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "cell", "label": "count cell"},
                    "assertion": {
                        "type": "numeric",
                        "operator": "equals",
                        "expected": 5,
                    },
                },
            },
        ],
        "expected": (False, "default_static"),
    },
    {
        "case_id": 2004,
        "project": "testing_coworker",
        "scenario_type": "default_static_at_least",
        "case_name": "[Negative] verify at_least N rows should not trigger LLM (uses new operator)",
        "steps": [
            {
                "step_no": 104,
                "action": "Verify the table contains at least 5 rows",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "table", "label": "data table"},
                    "assertion": {
                        "type": "numeric",
                        "operator": "at_least",
                        "expected": 5,
                    },
                },
            },
        ],
        "expected": (False, "default_static"),
    },
    {
        "case_id": 2005,
        "project": "testing_coworker",
        "scenario_type": "default_static_menu_navigation",
        "case_name": "[Negative] menu navigation should not trigger LLM (DNA handles it)",
        "steps": [
            {
                "step_no": 105,
                "action": "Click 'Test Suite' menu item",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "menu_item", "label": "Test Suite"},
                },
            },
        ],
        "expected": (False, "default_static"),
    },
]


# ─── Edge cases (rule priority conflicts) ────────────────────────────────────
# These cases test that the FIRST matching rule wins.
MOCK_EDGE_CASES: list[dict[str, Any]] = [
    {
        "case_id": 3001,
        "project": "testing_coworker",
        "scenario_type": "priority_complex_verify_over_conditional",
        "case_name": "[Edge] complex_verify should win over conditional_branch",
        "steps": [
            {
                "step_no": 201,
                "action": "Verify the page looks correct if loaded",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "page", "label": "page"},
                },
            },
        ],
        "expected": (True, "complex_verify"),  # Rule 1 fires before Rule 7
    },
    {
        "case_id": 3002,
        "project": "testing_coworker",
        "scenario_type": "priority_template_not_implemented_over_multi_target",
        "case_name": "[Edge] template_not_implemented should win over multi_target",
        "steps": [
            {
                "step_no": 202,
                "action": "Drag file from folder A to folder B",
                "intent_hint": {
                    "action": "drag",      # testing_coworker has no drag template
                    "target": {"type": "row", "label": "file"},
                },
            },
        ],
        "expected": (True, "template_not_implemented"),  # Rule 2 fires before Rule 4
    },
    {
        "case_id": 3003,
        "project": "centrifuge_pricing",
        "scenario_type": "priority_unknown_target_type_over_multi_target",
        "case_name": "[Edge] unknown_target_type should win over multi_target",
        "steps": [
            {
                "step_no": 203,
                "action": "Drag element from list A to list B",
                "intent_hint": {
                    "action": "drag",
                    "target": {"type": "tree", "label": "node"},  # tree not in KNOWN_TARGET_TYPES
                },
            },
        ],
        "expected": (True, "unknown_target_type"),  # Rule 3 fires before Rule 4
    },
]


# ─── Expected coverage report (output of check_scenario_coverage) ────────────
EXPECTED_COVERAGE_REPORT: dict[str, Any] = {
    "project": "testing_coworker",
    "all_covered": True,
    "covered_scenarios": [
        "complex_verify",
        "template_not_implemented",
        "unknown_target_type",
        "multi_target",
        "iframe_context",
        "error_recovery",
        "conditional_branch",
        "runtime_variable_dependency",
    ],
    "missing_scenarios": [],
    "synthesized_cases": [],
    "last_check_time": "2026-08-14T12:00:00Z",
}


# ─── Expected coverage report with missing scenarios ─────────────────────────
# Simulates a project where only 5 of 8 scenarios are covered.
EXPECTED_COVERAGE_REPORT_WITH_GAPS: dict[str, Any] = {
    "project": "ups",
    "all_covered": False,
    "covered_scenarios": [
        "complex_verify",
        "template_not_implemented",
        "unknown_target_type",
        "error_recovery",
        "conditional_branch",
    ],
    "missing_scenarios": [
        "multi_target",
        "iframe_context",      # ups has no iframe pages
        "runtime_variable_dependency",
    ],
    "synthesized_cases": [],  # will be populated by ScenarioCoverageGenerator
    "last_check_time": "2026-08-14T12:00:00Z",
}


# ─── Synthesized cases (output of synthesize_coverage_cases) ────────────────
# Expected output when ScenarioCoverageGenerator synthesizes cases for missing scenarios.
EXPECTED_SYNTHESIZED_CASES: list[dict[str, Any]] = [
    {
        "scenario_type": "multi_target",
        "case_name": "[CoverageCheck] multi_target for ups",
        "case_type": "coverage_check",
        # is_coverage_check=True: case-level marker consumed by
        # case_semantic_auditor.audit_case to downgrade Check 1/2/11/13
        # failures to warnings (these cases deliberately use non-standard
        # verbs / target types not in static intent_hints — they exercise
        # the LLM fallback path at execution time, not IntentDirect).
        "is_coverage_check": True,
        "steps": [
            {
                "step_no": 1,
                "action": "Drag item from list A to list B",
                "intent_hint": {
                    "action": "drag",
                    "target": {"type": "row", "label": "list item"},
                    # llm_fallback_eligible=True: step-level marker read
                    # by the C# IntentHintLoader from TestStepComplete
                    # JSON. Routes the step to LLM fallback (not
                    # IntentDirect) at execution time. Without this,
                    # IntentDirect would be tried first (and fail for
                    # drag/iframe/etc. — defeating the CoverageCheck
                    # purpose of exercising the LLM fallback path).
                    "llm_fallback_eligible": True,
                },
            },
        ],
    },
    # iframe_context is SKIPPED for ups (has_iframe=False)
    # See EXPECTED_SYNTHESIS_SKIP below
    {
        "scenario_type": "runtime_variable_dependency",
        "case_name": "[CoverageCheck] runtime_variable_dependency for ups",
        "case_type": "coverage_check",
        "is_coverage_check": True,
        "steps": [
            {
                "step_no": 1,
                "action": "Verify the cell value matches {previous_step.output}",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "cell", "label": "result cell"},
                    "assertion": {
                        "type": "text",
                        "operator": "equals",
                        "expected": "{previous_step.output}",
                    },
                    "llm_fallback_eligible": True,
                },
            },
        ],
    },
]

# Scenarios that should be SKIPPED for ups (no iframe pages).
EXPECTED_SYNTHESIS_SKIP: list[dict[str, str]] = [
    {
        "scenario_type": "iframe_context",
        "reason": "no_iframe_in_project",
        "project": "ups",
    },
]


# ─── LLM Script Lock expectations ──────────────────────────────────────────
# After a CoverageCheck case passes, the LLM-generated script should be locked
# in CapabilityLearned table. Next time the same step runs, lock script is used
# instead of calling LLM again.
EXPECTED_LLM_SCRIPT_LOCK: dict[str, Any] = {
    "case_id": 1001,
    "step_no": 1,
    "scenario_type": "complex_verify",
    "lock_key": "testing_coworker:verify:dashboard:looks_correct",
    "script_hash": "sha256:abc123...",
    "lock_status": "locked",
    "lock_time": "2026-08-14T12:05:00Z",
    "next_run_uses_lock": True,
    "llm_calls_saved": 1,
}
