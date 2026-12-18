"""Unit tests for the four harness rules (Task 3 — first 4 rules).

Covers:
- EC_001 (menu_resolved_url_used_first): trace-driven resolved_url priority.
- EC_002 (shared_vars_defined): shared UI helper variable definitions.
- DM_001 (nav_menu_to_url): menu label → resolved_url vs configured route URL.
- DM_002 (form_label_to_actual): fill label vs frontend element_registry.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._45_rules.tests.test_rules -v

Or as a standalone script::

    python scripts/semantic_harness/_45_rules/tests/test_rules.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Add scripts/ to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m unittest` from the CMP repo root.
# parents: [tests, _45_rules, semantic_harness, scripts] → parents[3] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[3]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._45_rules.domain_mapping_rules.form_label_to_actual import (  # noqa: E402
    RULE as DM002_RULE,
)
from semantic_harness._45_rules.domain_mapping_rules.nav_menu_to_url import (  # noqa: E402
    RULE as DM001_RULE,
)
from semantic_harness._45_rules.executor_capability_rules.menu_resolved_url_used_first import (  # noqa: E402
    RULE as EC001_RULE,
)
from semantic_harness._45_rules.executor_capability_rules.shared_vars_defined import (  # noqa: E402
    RULE as EC002_RULE,
)
from semantic_harness._45_rules.rule_base import RuleLevel  # noqa: E402


# ── Intent / snapshot builders ───────────────────────────────────────────


def _menu_step(label="Test Suite", resolved_url="/suite", step_no=2):
    """Build a menu click step in the documented IntentHint shape."""
    target = {"type": "menu", "label": label}
    if resolved_url is not None:
        target["resolved_url"] = resolved_url
        target["resolved_menu_path"] = label
    return {
        "StepNo": step_no,
        "Action": "click",
        "Target": {"action": "click", "target": target},
        "LlmFallbackEligible": False,
        "Source": "harness_standardize",
    }


def _fill_step(label="Case ID", step_no=4, value=""):
    """Build a fill step targeting an input by label."""
    return {
        "StepNo": step_no,
        "Action": "fill",
        "Target": {
            "action": "fill",
            "target": {"type": "input", "label": label},
            "value": value,
        },
    }


def _element_entry(label="Case ID", page="form_create", element_type="input"):
    """Build an element_registry entry."""
    return {
        "page": page,
        "element_type": element_type,
        "label": label,
        "field_name": label.lower().replace(" ", "_"),
    }


# ── EC_001 tests ──────────────────────────────────────────────────────────


class TestEC001MenuResolvedUrlPriority(unittest.TestCase):
    """EC_001: resolved_url must be checked before label-click attempts."""

    def test_ec001_no_menu_steps(self):
        """Intent with no menu steps → INFO (rule not applicable)."""
        intent = [_fill_step(label="Case ID")]
        result = EC001_RULE.check(intent, {}, executor_trace={})
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertEqual(result.rule_id, "EC_001_menu_resolved_url_priority")

    def test_ec001_resolved_url_first(self):
        """resolved_url_line=100 with no prior label clicks → INFO."""
        intent = [_menu_step(resolved_url="/suite")]
        executor_trace = {
            "resolved_url_position": {
                "resolved_url_line": 100,
                "prior_label_click_lines": [],
                "total_label_click_attempts": 0,
            }
        }
        result = EC001_RULE.check(intent, {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.INFO)

    def test_ec001_resolved_url_last(self):
        """resolved_url_line=1738 with prior clicks [100,200,300] → BLOCKING."""
        intent = [_menu_step(resolved_url="/suite")]
        executor_trace = {
            "resolved_url_position": {
                "resolved_url_line": 1738,
                "prior_label_click_lines": [100, 200, 300],
                "total_label_click_attempts": 3,
            }
        }
        result = EC001_RULE.check(intent, {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("100", result.evidence)
        self.assertIn("1738", result.evidence)

    def test_ec001_resolved_url_not_found(self):
        """resolved_url_line=None → BLOCKING with fix_hint."""
        intent = [_menu_step(resolved_url="/suite")]
        executor_trace = {
            "resolved_url_position": {
                "resolved_url_line": None,
                "prior_label_click_lines": [],
                "total_label_click_attempts": 0,
            }
        }
        result = EC001_RULE.check(intent, {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("page_template.py.tpl", result.fix_hint)

    def test_ec001_no_executor_trace(self):
        """executor_trace=None → INFO (cannot verify)."""
        intent = [_menu_step(resolved_url="/suite")]
        result = EC001_RULE.check(intent, {}, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.INFO)


# ── EC_002 tests ──────────────────────────────────────────────────────────


class TestEC002SharedVarsDefined(unittest.TestCase):
    """EC_002: shared UI helper variables must be defined in the template."""

    def test_ec002_vars_defined(self):
        """shared_vars defined=True → INFO."""
        executor_trace = {
            "shared_vars": {
                "defined": True,
                "vars": {
                    "_container_first_column": {"defined": True, "line": 5},
                    "_highlight": {"defined": True, "line": 7},
                },
                "missing": [],
            }
        }
        result = EC002_RULE.check([], {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertEqual(result.rule_id, "EC_002_shared_vars_defined")

    def test_ec002_vars_missing(self):
        """shared_vars defined=False, missing=['_container_first_column'] → BLOCKING."""
        executor_trace = {
            "shared_vars": {
                "defined": False,
                "vars": {
                    "_container_first_column": {"defined": False, "line": None},
                    "_highlight": {"defined": True, "line": 7},
                },
                "missing": ["_container_first_column"],
            }
        }
        result = EC002_RULE.check([], {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("_container_first_column", result.evidence)
        self.assertIn("shared_ui_helpers.py.tpl", result.fix_hint)

    def test_ec002_no_executor_trace(self):
        """executor_trace=None → INFO."""
        result = EC002_RULE.check([], {}, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.INFO)


# ── DM_001 tests ──────────────────────────────────────────────────────────


class TestDM001NavMenuToUrl(unittest.TestCase):
    """DM_001: nav menu resolved_url must match configured route URL.

    Uses the real nav_menu_config mapping:
        MENU_TO_ROUTE['Test Suite'] = 'Site'
        ROUTE_TO_URL['Site'] = '/suite'
    """

    def test_dm001_url_matches(self):
        """label='Test Suite', resolved_url='/suite' → INFO."""
        intent = [_menu_step(label="Test Suite", resolved_url="/suite")]
        result = DM001_RULE.check(intent, {}, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertEqual(result.rule_id, "DM_001_nav_menu_to_url")

    def test_dm001_url_mismatch(self):
        """label='Test Suite', resolved_url='/testsuite' → BLOCKING."""
        intent = [_menu_step(label="Test Suite", resolved_url="/testsuite")]
        result = DM001_RULE.check(intent, {}, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("/testsuite", result.evidence)
        self.assertIn("/suite", result.evidence)

    def test_dm001_missing_resolved_url(self):
        """menu step without resolved_url → WARNING."""
        intent = [_menu_step(label="Test Suite", resolved_url=None)]
        result = DM001_RULE.check(intent, {}, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.WARNING)
        self.assertIn("intent_resolver", result.fix_hint)

    def test_dm001_no_menu_steps(self):
        """Intent with no menu steps → INFO."""
        intent = [_fill_step(label="Case ID")]
        result = DM001_RULE.check(intent, {}, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.INFO)


# ── DM_002 tests ──────────────────────────────────────────────────────────


class TestDM002FormLabelToActual(unittest.TestCase):
    """DM_002: fill labels must match the frontend element_registry."""

    def test_dm002_label_matches(self):
        """element_registry has 'Case ID', fill label 'Case ID' → INFO."""
        snapshot = {"element_registry": [_element_entry(label="Case ID")]}
        intent = [_fill_step(label="Case ID")]
        result = DM002_RULE.check(intent, snapshot, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertEqual(result.rule_id, "DM_002_form_label_matches_frontend")

    def test_dm002_label_mismatch(self):
        """element_registry has 'Case ID', fill label 'Test Case ID' → WARNING."""
        snapshot = {"element_registry": [_element_entry(label="Case ID")]}
        intent = [_fill_step(label="Test Case ID")]
        result = DM002_RULE.check(intent, snapshot, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.WARNING)
        self.assertIn("element_registry.json", result.fix_hint)
        self.assertIn("Test Case ID", result.evidence)

    def test_dm002_no_element_registry(self):
        """snapshot without element_registry → INFO."""
        snapshot = {}
        intent = [_fill_step(label="Case ID")]
        result = DM002_RULE.check(intent, snapshot, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.INFO)

    def test_dm002_no_fill_steps(self):
        """Intent with no fill steps → INFO."""
        snapshot = {"element_registry": [_element_entry(label="Case ID")]}
        intent = [_menu_step(resolved_url="/suite")]
        result = DM002_RULE.check(intent, snapshot, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.INFO)


if __name__ == "__main__":
    unittest.main(verbosity=2)
