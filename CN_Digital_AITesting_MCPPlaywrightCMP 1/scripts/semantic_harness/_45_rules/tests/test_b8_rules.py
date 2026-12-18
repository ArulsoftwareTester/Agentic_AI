"""Unit tests for the B8 executor-contract rules (Task 1.5).

Covers the two Phase-1 B8 rules from spec §9:

- EC_003 (preconditions_consumed): ontology navigation preconditions must be
  consumed by the executor template's ``_navigate_menu``.
- DM_003 (dom_label_used): steps must use ``dom_label`` (not entity name) when
  dom_label exists — proxied by the pipeline wiring
  ``inject_dom_labels_into_steps``.

Each rule has four documented cases:
  1. BLOCKING when the contract is violated (template/pipeline missing the
     consumption token) while the ontology declares the trigger field.
  2. PASS (INFO) when the contract is honored (token present).
  3. SKIP (INFO "not applicable") when the ontology declares no trigger field
     — per spec §9.4 "字段不存在时跳过".
  4. Ontology-dict inspection: the trigger is derived from the ontology dict
     (not just a pre-computed flag).

Two extra end-to-end cases assert the real shipping template/pipeline files
honor the contract (the canonical testing_coworker ``page_template.py.tpl``
references ``navigation_preconditions`` and ``run_pipeline.py`` calls
``inject_dom_labels_into_steps``).

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._45_rules.tests.test_b8_rules -v

Or as a standalone script::

    python scripts/semantic_harness/_45_rules/tests/test_b8_rules.py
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

from semantic_harness._45_rules.domain_mapping_rules.DM_003_dom_label_used import (  # noqa: E402
    RULE as DM003_RULE,
)
from semantic_harness._45_rules.domain_mapping_rules.DM_003_dom_label_used import (  # noqa: E402
    _ontology_has_dom_labels,
)
from semantic_harness._45_rules.executor_capability_rules.EC_003_preconditions_consumed import (  # noqa: E402
    RULE as EC003_RULE,
)
from semantic_harness._45_rules.executor_capability_rules.EC_003_preconditions_consumed import (  # noqa: E402
    _ontology_has_navigation_preconditions,
)
from semantic_harness._45_rules.rule_base import RuleLevel, is_blocking  # noqa: E402


# ── Ontology fixtures ──────────────────────────────────────────────────────


def _ontology_with_preconditions():
    """Dict ontology whose single navigation entry carries a precondition."""
    return {
        "navigation": [
            {
                "action": "click menu Environment & Account",
                "target_url": "/account",
                "preconditions": [
                    {"type": "project_context_ready", "wait_for": "active project"},
                ],
            }
        ]
    }


def _ontology_with_dom_labels():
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


# ── EC_003 ─────────────────────────────────────────────────────────────────


class TestEC003PreconditionsConsumed(unittest.TestCase):
    """EC_003: ontology preconditions must be consumed by the executor template."""

    def setUp(self):
        self.rule = EC003_RULE

    def test_blocks_when_template_missing_token(self):
        """BLOCKING: ontology has preconditions, template does not consume them."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_navigation_preconditions": True,
                "template_content": "async def _navigate_menu(page, target):\n    pass\n",
            },
        )
        self.assertEqual(result.rule_id, "EC_003_preconditions_consumed")
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("preconditions not consumed", result.message)
        self.assertTrue(is_blocking(result))

    def test_passes_when_template_consumes_token(self):
        """PASS (INFO): template references navigation_preconditions."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_navigation_preconditions": True,
                "template_content": (
                    "_preconditions = target.get('navigation_preconditions') "
                    "if isinstance(target, dict) else None\n"
                ),
            },
        )
        self.assertEqual(result.rule_id, "EC_003_preconditions_consumed")
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("consumes", result.message)
        self.assertFalse(is_blocking(result))

    def test_blocks_when_token_only_in_comment(self):
        """BLOCKING: token mentioned only inside a comment must NOT count as
        consumption (position-aware regex detection, spec §9.2).

        A template that mentions ``navigation_preconditions`` solely in a
        line comment (``//`` or ``#``) while the executable branch is missing
        must be BLOCKING — the substring check would have falsely passed.
        """
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_navigation_preconditions": True,
                "template_content": (
                    "# NOTE: navigation_preconditions should be wired here\n"
                    "// TODO: read target.get('navigation_preconditions') later\n"
                    "async def _navigate_menu(page, target):\n"
                    "    pass\n"
                ),
            },
        )
        self.assertEqual(result.rule_id, "EC_003_preconditions_consumed")
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("preconditions not consumed", result.message)
        self.assertTrue(is_blocking(result))

    def test_skipped_when_ontology_has_no_preconditions(self):
        """SKIP (INFO): ontology declares no preconditions → not applicable."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_navigation_preconditions": False,
                "template_content": "async def _navigate_menu(page, target):\n    pass\n",
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("not applicable", result.message)

    def test_inspects_ontology_dict_for_preconditions(self):
        """Trigger is derived from the ontology dict, not just a flag."""
        # No explicit flag: the rule must walk the ontology dict.
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology": _ontology_with_preconditions(),
                "template_content": "async def _navigate_menu(page, target):\n    pass\n",
            },
        )
        self.assertTrue(_ontology_has_navigation_preconditions(_ontology_with_preconditions()))
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("preconditions not consumed", result.message)

    def test_real_testing_coworker_template_passes(self):
        """The canonical shipping template consumes navigation_preconditions."""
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
                "ontology_has_navigation_preconditions": True,
                "template_path": str(template_path),
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("consumes", result.message)


# ── DM_003 ─────────────────────────────────────────────────────────────────


class TestDM003DomLabelUsed(unittest.TestCase):
    """DM_003: steps must use dom_label instead of entity name when dom_label exists."""

    def setUp(self):
        self.rule = DM003_RULE

    def test_blocks_when_pipeline_missing_inject(self):
        """BLOCKING: ontology has dom_labels, pipeline does not call inject."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_dom_labels": True,
                "pipeline_content": (
                    "def _run_standardize_full_pipeline():\n    pass\n"
                ),
            },
        )
        self.assertEqual(result.rule_id, "DM_003_dom_label_used")
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("use dom_label instead of entity name", result.message)
        self.assertTrue(is_blocking(result))

    def test_passes_when_pipeline_calls_inject(self):
        """PASS (INFO): pipeline references inject_dom_labels_into_steps."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_dom_labels": True,
                "pipeline_content": (
                    "from semantic_harness._55_semantic_layer.dom_label_resolver "
                    "import inject_dom_labels_into_steps\n"
                    "_injected = inject_dom_labels_into_steps(cases, ontology)\n"
                ),
            },
        )
        self.assertEqual(result.rule_id, "DM_003_dom_label_used")
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("injects", result.message)
        self.assertFalse(is_blocking(result))

    def test_skipped_when_ontology_has_no_dom_labels(self):
        """SKIP (INFO): ontology declares no dom_labels → not applicable."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_dom_labels": False,
                "pipeline_content": "def _run():\n    pass\n",
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("not applicable", result.message)

    def test_inspects_ontology_dict_for_dom_labels(self):
        """Trigger is derived from the ontology dict, not just a flag."""
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology": _ontology_with_dom_labels(),
                "pipeline_content": "def _run_standardize_full_pipeline():\n    pass\n",
            },
        )
        self.assertTrue(_ontology_has_dom_labels(_ontology_with_dom_labels()))
        self.assertEqual(result.level, RuleLevel.BLOCKING)
        self.assertIn("use dom_label instead of entity name", result.message)

    def test_real_pipeline_passes(self):
        """The canonical shipping pipeline wires inject_dom_labels_into_steps."""
        repo_root = Path(__file__).resolve().parents[4]
        pipeline_path = (
            repo_root
            / "scripts"
            / "semantic_harness"
            / "_90_pipeline"
            / "run_pipeline.py"
        )
        if not pipeline_path.is_file():  # pragma: no cover - defensive
            self.skipTest(f"pipeline not found at {pipeline_path}")
        result = self.rule.check(
            intent={},
            snapshot={},
            executor_trace={
                "ontology_has_dom_labels": True,
                "pipeline_path": str(pipeline_path),
            },
        )
        self.assertEqual(result.level, RuleLevel.INFO)
        self.assertIn("injects", result.message)


if __name__ == "__main__":
    unittest.main()
