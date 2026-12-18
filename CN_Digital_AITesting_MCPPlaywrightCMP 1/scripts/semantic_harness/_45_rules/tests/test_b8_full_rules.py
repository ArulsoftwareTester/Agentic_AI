"""Unit tests for the B8 full executor-contract rule (Task 3.3).

Covers EC_004 (injected_fields_consumed) — the B8 full rule that
generalizes the "injected field MUST be consumed" contract from EC_003
(navigation_preconditions only) to EVERY field the harness injects
into the per-step ``target`` dict:

    navigation_preconditions, runtime_states, dom_label,
    resolved_url, resolved_menu_path

Each rule has the documented cases per spec §9.2:
  1. BLOCKING when an injected field has no consumption branch.
  2. PASS (INFO) when every injected field has a consumption branch.
  3. SKIP (INFO "not applicable") when no field is injected — per
     spec §9.4 "字段不存在时跳过".
  4. Position-aware: a token mentioned only inside a comment does NOT
     count as a consumption branch.
  5. Subscript form: ``target["field"]`` also counts as consumption.
  6. Auto-registration: the rule is discoverable via the rule_registry
     filesystem scan (the canonical auto-register pattern).
  7. Ontology-dict inspection: the trigger is derived from the ontology
     dict (not just a pre-computed flag).
  8. Real shipping template: the canonical testing_coworker
     page_template.py.tpl consumes the canonical
     ``navigation_preconditions`` / ``resolved_url`` /
     ``resolved_menu_path`` triple.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._45_rules.tests.test_b8_full_rules -v

Or as a standalone script::

    python scripts/semantic_harness/_45_rules/tests/test_b8_full_rules.py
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

from semantic_harness._45_rules.executor_capability_rules.EC_004_injected_fields_consumed import (  # noqa: E402
    RULE as EC004_RULE,
)
from semantic_harness._45_rules.executor_capability_rules.EC_004_injected_fields_consumed import (  # noqa: E402
    InjectedFieldsConsumedRule,
    _INJECTED_FIELDS,
    _ontology_has_injected_fields,
    _template_consumes_field,
)
from semantic_harness._45_rules.rule_base import RuleLevel, is_blocking  # noqa: E402
from semantic_harness._45_rules import rule_registry  # noqa: E402


# ── Template fixtures ──────────────────────────────────────────────────────

# A template that consumes ALL canonical injected fields. Each branch
# uses a different consumption form (target.get / target[...]) to verify
# the regex accepts both.
_FULL_CONSUME_TEMPLATE = (
    "_preconditions = target.get('navigation_preconditions') "
    "if isinstance(target, dict) else None\n"
    "_states = target.get('runtime_states') or {}\n"
    "_dom_label = target['dom_label']\n"
    "_early_url = target.get('resolved_url') if isinstance(target, dict) else None\n"
    "_menu = target.get('resolved_menu_path')\n"
    "async def _navigate_menu(page, target):\n    pass\n"
)

# A template that consumes ONLY navigation_preconditions — leaves
# runtime_states, dom_label, resolved_url, resolved_menu_path without a
# consumption branch (used to verify BLOCKING).
_PARTIAL_CONSUME_TEMPLATE = (
    "_preconditions = target.get('navigation_preconditions') "
    "if isinstance(target, dict) else None\n"
    "async def _navigate_menu(page, target):\n    pass\n"
)

# A template that mentions navigation_preconditions ONLY in comments —
# the executable branch is missing (position-aware detection must fail).
_COMMENT_ONLY_TEMPLATE = (
    "# NOTE: navigation_preconditions should be wired here\n"
    "// TODO: read target.get('navigation_preconditions') later\n"
    "async def _navigate_menu(page, target):\n    pass\n"
)


def _ontology_with_injected_fields():
    """Dict ontology whose navigation carries a precondition (B2 trigger)."""
    return {
        "navigation": [
            {
                "action": "click menu Home",
                "target_url": "/home",
                "preconditions": [
                    {"type": "project_context_ready", "wait_for": "active project"},
                ],
            }
        ]
    }


def _ontology_with_dom_label():
    """Dict ontology whose entity property carries a non-empty dom_label."""
    return {
        "entity_hierarchy": {
            "entities": [
                {
                    "name": "TestCase",
                    "properties": [
                        {"name": "testCaseId", "dom_label": "Case ID"},
                    ],
                }
            ]
        }
    }


def _ontology_empty():
    """Dict ontology with no injected-field triggers (rule not applicable)."""
    return {
        "navigation": [],
        "entity_hierarchy": {"entities": [{"name": "TestCase"}]},
        "core_flows": [],
        "cross_object_flows": [],
    }


# ── EC_004 ─────────────────────────────────────────────────────────────────


class TestEC004InjectedFieldsConsumed(unittest.TestCase):
    """EC_004: harness-injected fields must be consumed by the executor template."""

    def setUp(self):
        self.rule = EC004_RULE

    def test_rule_id_and_level(self):
        """Sanity: rule_id is EC_004_injected_fields_consumed and level BLOCKING."""
        self.assertEqual(self.rule.rule_id, "EC_004_injected_fields_consumed")
        self.assertEqual(self.rule.level, RuleLevel.BLOCKING)

    def test_canonical_injected_fields_set(self):
        """The canonical _INJECTED_FIELDS list matches the spec."""
        expected = {
            "navigation_preconditions",
            "runtime_states",
            "dom_label",
            "resolved_url",
            "resolved_menu_path",
        }
        self.assertEqual(set(_INJECTED_FIELDS), expected)
        self.assertEqual(len(_INJECTED_FIELDS), 5)

    def test_passes_when_all_injected_fields_have_consumption_branches(self):
        """PASS (INFO): every injected field has a target.get/target[...] branch."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_injected_fields": True,
                "template_content": _FULL_CONSUME_TEMPLATE,
            },
        )
        self.assertEqual(result.rule_id, "EC_004_injected_fields_consumed")
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("consumes all injected fields", result.message)
        self.assertFalse(is_blocking(result))

    def test_blocks_when_field_injected_but_not_consumed(self):
        """BLOCKING: an injected field lacks a consumption branch."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_injected_fields": True,
                "template_content": _PARTIAL_CONSUME_TEMPLATE,
            },
        )
        self.assertEqual(result.rule_id, "EC_004_injected_fields_consumed")
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("not consumed", result.message)
        self.assertTrue(is_blocking(result))
        # The missing fields must be named in the message —
        # runtime_states / dom_label / resolved_url / resolved_menu_path
        # are the canonical fields not consumed by _PARTIAL_CONSUME_TEMPLATE.
        for field in (
            "runtime_states", "dom_label",
            "resolved_url", "resolved_menu_path",
        ):
            self.assertIn(field, result.message, (
                f"missing field {field!r} must be named in BLOCKING message"
            ))

    def test_blocks_only_missing_fields_named(self):
        """BLOCKING message lists ONLY the fields that lack a consumption branch.

        navigation_preconditions IS consumed by _PARTIAL_CONSUME_TEMPLATE,
        so it must NOT appear in the missing-field list.
        """
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_injected_fields": True,
                "template_content": _PARTIAL_CONSUME_TEMPLATE,
            },
        )
        # navigation_preconditions IS consumed — must NOT be in the message
        # as a missing field. We check it doesn't appear in the
        # evidence (which lists only the missing fields).
        self.assertIn("runtime_states", result.evidence)
        self.assertNotIn("navigation_preconditions", result.evidence)

    def test_blocks_when_token_only_in_comment(self):
        """BLOCKING: a token mentioned only inside a comment must NOT count as
        consumption (position-aware regex detection, spec §9.2).

        A template that mentions ``navigation_preconditions`` solely in a
        line comment while the executable branch is missing must be
        BLOCKING — the substring check would have falsely passed.
        """
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                # Only navigation_preconditions is injected — verify the
                # comment-only form fails for that specific field.
                "injected_fields": ["navigation_preconditions"],
                "template_content": _COMMENT_ONLY_TEMPLATE,
            },
        )
        self.assertEqual(result.rule_id, "EC_004_injected_fields_consumed")
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("navigation_preconditions", result.message)
        self.assertTrue(is_blocking(result))

    def test_skipped_when_no_fields_injected(self):
        """SKIP (INFO): no injected fields in scope → not applicable."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_injected_fields": False,
                "template_content": _PARTIAL_CONSUME_TEMPLATE,
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("not applicable", result.message)
        self.assertFalse(is_blocking(result))

    def test_skipped_when_trace_has_no_trigger(self):
        """SKIP (INFO): no flag/list/ontology in trace → not applicable."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "template_content": _PARTIAL_CONSUME_TEMPLATE,
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("not applicable", result.message)

    def test_subscript_form_counts_as_consumption(self):
        """target["field"] (subscript form) also counts as consumption."""
        self.assertTrue(_template_consumes_field(
            "_dom = target['dom_label']\n", "dom_label"
        ))
        self.assertTrue(_template_consumes_field(
            "_precond = target['navigation_preconditions']\n",
            "navigation_preconditions",
        ))

    def test_get_form_counts_as_consumption(self):
        """target.get("field") (getter form) counts as consumption."""
        self.assertTrue(_template_consumes_field(
            "_dom = target.get('dom_label')\n", "dom_label"
        ))
        self.assertTrue(_template_consumes_field(
            '_dom = target.get("dom_label")\n', "dom_label"
        ))

    def test_bare_token_in_comment_does_not_count(self):
        """A bare token mention inside a comment is NOT consumption."""
        self.assertFalse(_template_consumes_field(
            "# navigation_preconditions\n", "navigation_preconditions"
        ))
        self.assertFalse(_template_consumes_field(
            "// TODO: target.get('dom_label') later\n", "dom_label"
        ))

    def test_inspects_ontology_dict_for_preconditions_trigger(self):
        """Trigger is derived from the ontology dict (navigation preconditions)."""
        ont = _ontology_with_injected_fields()
        self.assertTrue(_ontology_has_injected_fields(ont))
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology": ont,
                "template_content": _PARTIAL_CONSUME_TEMPLATE,
            },
        )
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("not consumed", result.message)

    def test_inspects_ontology_dict_for_dom_label_trigger(self):
        """Trigger is derived from the ontology dict (entity dom_label)."""
        ont = _ontology_with_dom_label()
        self.assertTrue(_ontology_has_injected_fields(ont))
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology": ont,
                # Only dom_label is injected in this scope; the partial
                # template lacks a dom_label branch → BLOCKING.
                "injected_fields": ["dom_label"],
                "template_content": _PARTIAL_CONSUME_TEMPLATE,
            },
        )
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("dom_label", result.message)

    def test_empty_ontology_has_no_injected_fields(self):
        """An ontology with no triggers → _ontology_has_injected_fields False."""
        self.assertFalse(_ontology_has_injected_fields(_ontology_empty()))
        self.assertFalse(_ontology_has_injected_fields(None))

    def test_explicit_injected_fields_list_used(self):
        """executor_trace['injected_fields'] (list) is honored verbatim."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                # Only one field in scope; the partial template consumes
                # navigation_preconditions → PASS.
                "injected_fields": ["navigation_preconditions"],
                "template_content": _PARTIAL_CONSUME_TEMPLATE,
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("consumes all injected fields", result.message)
        self.assertIn("navigation_preconditions", result.message)

    def test_explicit_injected_fields_list_blocks_when_missing(self):
        """executor_trace['injected_fields'] list blocks when a field is missing."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "injected_fields": ["dom_label"],
                "template_content": _PARTIAL_CONSUME_TEMPLATE,
            },
        )
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("dom_label", result.message)

    def test_missing_template_surface_as_info(self):
        """Cannot read template → INFO (no false-positive BLOCK)."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_injected_fields": True,
                "template_path": "/nonexistent/template.py.tpl",
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("Cannot read executor template", result.message)

    def test_real_testing_coworker_template_consumes_canonical_triple(self):
        """The canonical shipping template consumes the canonical injected
        triple: navigation_preconditions / resolved_url / resolved_menu_path.

        (runtime_states / dom_label are pipeline-level fields — the
        harness injects them into the step dict, not the executor target;
        so we assert only the canonical executor-template triple here.)
        """
        repo_root = Path(__file__).resolve().parents[4]
        template_path = (
            repo_root
            / "src"
            / "mcp_server"
            / "projects"
            / "testing_coworker"
            / "templates"
            / "page_template.py.tpl"
        )
        if not template_path.is_file():  # pragma: no cover - defensive
            self.skipTest(f"template not found at {template_path}")
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "injected_fields": [
                    "navigation_preconditions",
                    "resolved_url",
                    "resolved_menu_path",
                ],
                "template_path": str(template_path),
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("consumes all injected fields", result.message)


# ── Auto-registration ───────────────────────────────────────────────────────


class TestEC004AutoRegistration(unittest.TestCase):
    """EC_004 is discoverable via the rule_registry filesystem scan."""

    def test_rule_discoverable_in_executor_capability_rules_layer(self):
        """load_rules('executor_capability_rules') returns EC_004."""
        rules = rule_registry.load_rules("executor_capability_rules")
        rule_ids = [getattr(r, "rule_id", "") for r in rules]
        self.assertIn("EC_004_injected_fields_consumed", rule_ids)

    def test_rule_class_matches_module_RULE_constant(self):
        """The discovered rule object is the module-level RULE instance."""
        rules = rule_registry.load_rules("executor_capability_rules")
        ec004_rules = [
            r for r in rules
            if getattr(r, "rule_id", "") == "EC_004_injected_fields_consumed"
        ]
        self.assertEqual(len(ec004_rules), 1)
        self.assertIsInstance(ec004_rules[0], InjectedFieldsConsumedRule)
        self.assertIs(ec004_rules[0], EC004_RULE)


if __name__ == "__main__":
    unittest.main()
