"""Unit tests for IS_003 (find_phase_use_count_probe) — Task 12.

Covers:
- No executor_trace → INFO (cannot verify).
- No hover_anti_patterns in trace → INFO (cannot verify).
- No steps in intent → INFO (rule not applicable).
- Zero anti-patterns (count() probe used) → INFO (good pattern).
- One anti-pattern (hover in find phase) → WARNING.
- Multiple anti-patterns → WARNING with line numbers in evidence.
- Template-var timeout (timeout=0) → WARNING.
- Integration: scan the real page_template.py.tpl and run the rule.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_45_rules/intent_shape_rules/test_find_phase_use_count_probe.py -v

Or as a standalone script::

    python scripts/semantic_harness/_45_rules/intent_shape_rules/test_find_phase_use_count_probe.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Add scripts/ to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m pytest` from the CMP repo root.
# parents: [intent_shape_rules, _45_rules, semantic_harness, scripts]
#           → parents[3] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[3]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# Repo root (one level above scripts/) — used for the real template path.
_REPO_ROOT = Path(__file__).resolve().parents[4]

from semantic_harness._45_rules.intent_shape_rules import (  # noqa: E402
    find_phase_use_count_probe as _is003_module,
)
from semantic_harness._45_rules.rule_base import RuleLevel  # noqa: E402

# NOTE: Access the RULE instance through _is003_module.RULE in each test,
# NOT via a module-level variable. A module-level variable holding the rule
# instance would be detected by the rule registry's fallback attribute scan
# (it has rule_id + check), causing this test file to be loaded as a rule.
# A module object does not expose rule_id/check, so it is safely skipped.


# ── Intent builders ──────────────────────────────────────────────────────


def _fill_step(label="Case ID", step_no=4, value=""):
    """Build a fill step in the documented IntentHint shape."""
    return {
        "StepNo": step_no,
        "Action": "fill",
        "Target": {
            "action": "fill",
            "target": {"type": "input", "label": label},
            "value": value,
        },
    }


def _menu_step(label="Test Suite", resolved_url="/suite", step_no=2):
    """Build a menu click step in the documented IntentHint shape."""
    target = {"type": "menu", "label": label}
    if resolved_url is not None:
        target["resolved_url"] = resolved_url
    return {
        "StepNo": step_no,
        "Action": "click",
        "Target": {"action": "click", "target": target},
    }


def _hover_anti_pattern(line=1668, timeout=2000, context=""):
    """Build a single hover anti-pattern entry (as scan_hover_anti_patterns
    would produce)."""
    return {
        "line": line,
        "pattern": "hover_in_find_phase",
        "timeout": timeout,
        "context": context or f"  L{line}: await _submenu.hover(timeout={timeout})",
    }


# ── Tests ─────────────────────────────────────────────────────────────────


class TestIS003NoTrace(unittest.TestCase):
    """IS_003: missing inputs → INFO (cannot verify)."""

    def test_no_executor_trace(self):
        """executor_trace=None → INFO."""
        intent = [_fill_step()]
        result = _is003_module.RULE.check(intent, {}, executor_trace=None)
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertEqual(result.rule_id, "IS_003_find_phase_use_count_probe")

    def test_no_hover_scan(self):
        """executor_trace without hover_anti_patterns key → INFO."""
        intent = [_fill_step()]
        result = _is003_module.RULE.check(intent, {}, executor_trace={"other": 1})
        self.assertEqual(result.level, RuleLevel.INFO)

    def test_hover_scan_wrong_type(self):
        """executor_trace['hover_anti_patterns'] is not a dict → INFO."""
        intent = [_fill_step()]
        result = _is003_module.RULE.check(
            intent, {}, executor_trace={"hover_anti_patterns": "not-a-dict"}
        )
        self.assertEqual(result.level, RuleLevel.INFO)

    def test_no_steps(self):
        """Intent with no steps → INFO (rule not applicable)."""
        result = _is003_module.RULE.check([], {}, executor_trace={"hover_anti_patterns": {}})
        self.assertEqual(result.level, RuleLevel.INFO)


class TestIS003GoodPattern(unittest.TestCase):
    """IS_003: zero anti-patterns → INFO (count() probe used)."""

    def test_zero_anti_patterns(self):
        """hover_scan with anti_patterns=[] and total_hovers=5 → INFO."""
        intent = [_fill_step(), _menu_step()]
        executor_trace = {
            "hover_anti_patterns": {
                "anti_patterns": [],
                "total_hovers": 5,
                "error": None,
            }
        }
        result = _is003_module.RULE.check(intent, {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("count() probe", result.message)
        self.assertIn("5", result.evidence)

    def test_zero_hovers(self):
        """No hover calls at all → INFO."""
        intent = [_fill_step()]
        executor_trace = {
            "hover_anti_patterns": {
                "anti_patterns": [],
                "total_hovers": 0,
                "error": None,
            }
        }
        result = _is003_module.RULE.check(intent, {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.INFO)


class TestIS003Warning(unittest.TestCase):
    """IS_003: anti-patterns found → WARNING."""

    def test_single_anti_pattern(self):
        """One hover anti-pattern at L1668, timeout=2000 → WARNING."""
        intent = [_fill_step()]
        ap = _hover_anti_pattern(line=1668, timeout=2000)
        executor_trace = {
            "hover_anti_patterns": {
                "anti_patterns": [ap],
                "total_hovers": 1,
                "error": None,
            }
        }
        result = _is003_module.RULE.check(intent, {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.WARNING)
        self.assertIn("1668", result.message)
        self.assertIn("2000", result.message)
        self.assertIn("1668", result.evidence)
        self.assertIn("_locate_page_button", result.fix_hint)

    def test_multiple_anti_patterns(self):
        """Three anti-patterns → WARNING with all line numbers in evidence."""
        intent = [_fill_step(), _menu_step()]
        aps = [
            _hover_anti_pattern(line=1668, timeout=2000),
            _hover_anti_pattern(line=1683, timeout=2000),
            _hover_anti_pattern(line=1701, timeout=3000),
        ]
        executor_trace = {
            "hover_anti_patterns": {
                "anti_patterns": aps,
                "total_hovers": 3,
                "error": None,
            }
        }
        result = _is003_module.RULE.check(intent, {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.WARNING)
        self.assertIn("3", result.message)
        for line in ("1668", "1683", "1701"):
            self.assertIn(line, result.evidence, f"Line {line} missing from evidence")
        self.assertIn("count()", result.fix_hint)

    def test_template_var_timeout(self):
        """Anti-pattern with timeout=0 (template var like {FAST_TIMEOUT})
        → WARNING with '(template vars)' in the message."""
        intent = [_fill_step()]
        ap = _hover_anti_pattern(line=500, timeout=0)
        executor_trace = {
            "hover_anti_patterns": {
                "anti_patterns": [ap],
                "total_hovers": 1,
                "error": None,
            }
        }
        result = _is003_module.RULE.check(intent, {}, executor_trace=executor_trace)
        self.assertEqual(result.level, RuleLevel.WARNING)
        self.assertIn("500", result.evidence)


class TestIS003RealTemplateIntegration(unittest.TestCase):
    """Integration: scan the real page_template.py.tpl and run the rule.

    The real testing_coworker template has hover() calls in _navigate_menu
    (L1664-1696 per spec). The scan should detect anti-patterns, and the
    rule should return WARNING. If the template is later fixed to use
    count() probes, the rule should return INFO.
    """

    def test_real_template_scan_and_rule(self):
        """Scan real page_template.py.tpl → run IS_003 → WARNING or INFO."""
        real_template = (
            _REPO_ROOT
            / "src"
            / "mcp_server"
            / "projects"
            / "testing_coworker"
            / "templates"
            / "page_template.py.tpl"
        )
        if not real_template.exists():
            self.skipTest(f"Real template not found: {real_template}")

        from semantic_harness._45_rules.template_scanner import (
            scan_hover_anti_patterns,
        )

        scan_result = scan_hover_anti_patterns(real_template)
        self.assertIsNone(scan_result.get("error"))

        intent = [_fill_step(), _menu_step()]
        executor_trace = {"hover_anti_patterns": scan_result}
        result = _is003_module.RULE.check(intent, {}, executor_trace=executor_trace)

        # The real template has hover() calls; the level depends on whether
        # they're classified as anti-patterns (inside probing context without
        # count() guard). We assert the rule runs and produces a valid
        # result with the correct rule_id.
        self.assertEqual(result.rule_id, "IS_003_find_phase_use_count_probe")
        self.assertIn(result.level, (RuleLevel.INFO, RuleLevel.WARNING))

        # If anti-patterns were found, level must be WARNING.
        if scan_result["anti_patterns"]:
            self.assertEqual(
                result.level, RuleLevel.WARNING,
                "Anti-patterns found but rule did not return WARNING",
            )
        else:
            self.assertEqual(
                result.level, RuleLevel.INFO,
                "No anti-patterns but rule did not return INFO",
            )

        # Print a summary for the report.
        print(
            f"\n[IS_003 real] total_hovers={scan_result['total_hovers']} "
            f"anti_patterns={len(scan_result['anti_patterns'])} "
            f"level={result.level}"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
