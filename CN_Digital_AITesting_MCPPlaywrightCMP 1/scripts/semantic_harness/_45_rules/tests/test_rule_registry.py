"""Unit tests for the harness rule registry skeleton.

Covers:
- ``detect_run_context``: env var → RunContext mapping (ai_tool / web_ui / unset).
- ``load_rules``: empty layer returns ``[]``; mocked rule module is loaded via
  the module-level ``RULE`` instance pattern.
- ``check_rules``: collects results from mocked rules.
- ``is_blocking``: BLOCKING → True; INFO/WARNING → False.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._45_rules.tests.test_rule_registry -v

Or standalone::

    python scripts/semantic_harness/_45_rules/tests/test_rule_registry.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m unittest` from the CMP repo root.
# parents: [tests, _45_rules, semantic_harness, scripts] → parents[3] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[3]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._45_rules import rule_registry as rr
from semantic_harness._45_rules.rule_base import (
    Rule,
    RuleLevel,
    RuleResult,
    RunContext,
    is_blocking,
)


class TestDetectRunContext(unittest.TestCase):
    """detect_run_context reads HARNESS_RUN_CONTEXT and returns RunContext."""

    def setUp(self):
        # Save and clear the env var so each test starts from a known state.
        self._saved = os.environ.pop("HARNESS_RUN_CONTEXT", None)

    def tearDown(self):
        # Restore original env (set or unset).
        if self._saved is None:
            os.environ.pop("HARNESS_RUN_CONTEXT", None)
        else:
            os.environ["HARNESS_RUN_CONTEXT"] = self._saved

    def test_detect_run_context_ai_tool(self):
        os.environ["HARNESS_RUN_CONTEXT"] = "ai_tool"
        self.assertEqual(rr.detect_run_context(), RunContext.AI_TOOL)

    def test_detect_run_context_web_ui(self):
        os.environ["HARNESS_RUN_CONTEXT"] = "web_ui"
        self.assertEqual(rr.detect_run_context(), RunContext.WEB_UI)

    def test_detect_run_context_unset(self):
        # Variable deleted → default to WEB_UI.
        os.environ.pop("HARNESS_RUN_CONTEXT", None)
        self.assertEqual(rr.detect_run_context(), RunContext.WEB_UI)


class TestLoadRules(unittest.TestCase):
    """load_rules discovers rule objects from layer directories."""

    def test_load_rules_empty(self):
        # "intent_shape" directory does not exist (real layer is
        # "intent_shape_rules"), so load_rules must return [].
        self.assertEqual(rr.load_rules("intent_shape"), [])

    def test_load_rules_with_mock(self):
        """A module-level RULE instance is discovered and loaded."""
        tmpdir = tempfile.mkdtemp(prefix="rule_registry_test_")
        self.addCleanup(shutil.rmtree, tmpdir, ignore_errors=True)

        layer_dir = Path(tmpdir) / "intent_shape_rules"
        layer_dir.mkdir()
        # Write a placeholder .py file so iterdir() finds it. The module body
        # is irrelevant because importlib.import_module is mocked below.
        (layer_dir / "fake_rule.py").write_text("# placeholder rule module\n", encoding="utf-8")

        class _FakeRule:
            rule_id = "fake_rule_001"
            level = RuleLevel.INFO

            def check(self, intent, snapshot, executor_trace=None):
                return RuleResult(
                    rule_id="fake_rule_001",
                    level=RuleLevel.INFO,
                    message="ok",
                )

        fake_module = types.ModuleType("fake_rule")
        fake_module.RULE = _FakeRule()

        with patch.object(rr, "_RULES_ROOT", Path(tmpdir)):
            with patch("importlib.import_module", return_value=fake_module):
                rules = rr.load_rules("intent_shape_rules")

        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0].rule_id, "fake_rule_001")
        self.assertEqual(rules[0].level, RuleLevel.INFO)


class TestCheckRules(unittest.TestCase):
    """check_rules runs each rule.check() and collects RuleResult objects."""

    def test_check_rules_collects_results(self):
        class _FakeInfoRule:
            rule_id = "fake_info_001"
            level = RuleLevel.INFO

            def check(self, intent, snapshot, executor_trace=None):
                return RuleResult(
                    rule_id="fake_info_001",
                    level=RuleLevel.INFO,
                    message="info finding",
                )

        with patch.object(rr, "load_rules", return_value=[_FakeInfoRule()]):
            results = rr.check_rules(
                {"page": "Home"},
                {},
                ["intent_shape_rules"],
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].rule_id, "fake_info_001")
        self.assertEqual(results[0].level, RuleLevel.INFO)
        self.assertEqual(results[0].message, "info finding")


class TestIsBlocking(unittest.TestCase):
    """is_blocking returns True only for BLOCKING level."""

    def test_is_blocking(self):
        blocking = RuleResult(rule_id="r1", level=RuleLevel.BLOCKING, message="stop")
        warning = RuleResult(rule_id="r2", level=RuleLevel.WARNING, message="warn")
        info = RuleResult(rule_id="r3", level=RuleLevel.INFO, message="info")

        self.assertTrue(is_blocking(blocking))
        self.assertFalse(is_blocking(warning))
        self.assertFalse(is_blocking(info))


if __name__ == "__main__":
    unittest.main()
