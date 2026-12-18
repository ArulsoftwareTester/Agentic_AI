"""Unit tests for rule-path cross_object_flows in case_ontology_inferrer.

Spec (Task 3 — rule fallback cross-entity flows): the rule-based fallback
must infer ``cross_object_flows`` with the FIXED criterion —

    ONE case hits when it mentions >= 2 distinct page/Module entity nouns
    AND contains a page-switch verb (a navigate step, or a click pointing
    at a menu / another page of the case).

Fixtures follow the real Library step-text conventions the case generator
emits (case_semantic_auditor §1.3 unified nav formats:
``Click header menu 'X'``, ``Hover 'Parent' header menu then click
'Child'``, ``Navigate to {page} page``) and both input shapes
``decode_case_steps`` supports (base64 ``TestStepComplete`` JSON with
``{"steps": [...]}`` — same storage format as TestCaseEntity, and numbered
``TestCaseDetail`` text lines). Rows are shaped like the TestCaseModel
rows the backend ``GetTestCasePageList`` returns (Id / TestName / Module /
TestStepComplete / TestCaseDetail). No DB access — pure in-memory.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_05_ontology/test_case_ontology_inferrer_cross_object_flows.py -v
"""
from __future__ import annotations

import base64
import json
import sys
import unittest
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from the
# repo root (parents[2] = scripts).
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.case_ontology_inferrer import (  # noqa: E402
    RULE_SOURCE_TAG,
    infer_ontology_from_cases,
    rule_based_cross_object_flows,
    rule_based_ontology,
)


def _tsc(steps: list) -> str:
    """Encode steps into the base64 TestStepComplete storage format."""
    return base64.b64encode(
        json.dumps({"steps": steps}).encode("utf-8"),
    ).decode("ascii")


def _positive_rows() -> list:
    """3 positive cases — cross-page evidence per the spec-fixed criterion."""
    return [
        {
            # P1 — menu-click page switch, TestCaseDetail text shape
            "Id": 301,
            "TestName": "Go to Test Plan from Test Case Library",
            "Module": "Test Case Library",
            "TestCaseDetail": (
                "1.Click header menu 'Test Plan Library'\n"
                "2.Verify 'Test Plan' list loads"
            ),
        },
        {
            # P2 — navigate step, TSC base64 shape
            "Id": 302,
            "TestName": "Dashboard to Reports",
            "Module": "Dashboard",
            "TestStepComplete": _tsc([
                {"step_no": 1, "action": "Navigate to 'Reports' page"},
                {"step_no": 2, "action": "Verify 'Reports' chart renders"},
            ]),
        },
        {
            # P3 — step-level page fields + click naming another case page
            "Id": 303,
            "TestName": "User List to User Detail",
            "Module": "User List",
            "TestStepComplete": _tsc([
                {"step_no": 1, "page": "User List",
                 "action": "Fill 'Alice' into 'Search' box"},
                {"step_no": 2, "page": "User List",
                 "action": "Click 'User Detail' row"},
                {"step_no": 3, "page": "User Detail",
                 "action": "Verify 'Detail' title"},
            ]),
        },
    ]


def _negative_rows() -> list:
    """2 negative cases — multi-entity but NO page-switch verb."""
    return [
        {
            # N1 — two distinct page nouns (step page fields) but only
            # fill/verify steps: no navigate, no menu/other-page click.
            "Id": 401,
            "TestName": "Fill-only multi-page case",
            "Module": "User List",
            "TestStepComplete": _tsc([
                {"step_no": 1, "page": "User List",
                 "action": "Fill 'Alice' into 'Name' field"},
                {"step_no": 2, "page": "User Detail",
                 "action": "Fill 'alice@x.com' into 'Email' field"},
                {"step_no": 3, "page": "User Detail",
                 "action": "Verify 'Saved' toast"},
            ]),
        },
        {
            # N2 — two quoted entities in ONE step (the old co-occurrence
            # trap: pre-rule the fallback emitted User->Account here) plus
            # a plain button click — no menu, no other-page targeting.
            "Id": 402,
            "TestName": "Assign without navigation",
            "Module": "Account",
            "TestCaseDetail": (
                "1.Assign 'User' to 'Account'\n"
                "2.Click 'Save' button"
            ),
        },
    ]


class TestPositiveCrossPageCases(unittest.TestCase):
    """3 正例：跨页 case → cross_object_flows 非空 + source + evidence."""

    def test_positive_cases_produce_rule_flows_with_evidence(self):
        ontology = infer_ontology_from_cases(_positive_rows(), llm_client=None)
        self.assertEqual(ontology["extraction_path"], "rule_based")
        flows = ontology["cross_object_flows"]
        self.assertTrue(flows, "rule path must produce cross_object_flows")
        by_pair = {(f["parent_page"], f["child_page"]): f for f in flows}

        # P1 — Test Case Library -> Test Plan Library via menu click
        f1 = by_pair[("Test Case Library", "Test Plan Library")]
        self.assertEqual(f1["detection_source"], RULE_SOURCE_TAG)
        self.assertEqual(f1["source"], "cases_only_rule")
        self.assertEqual(f1["evidence_case_ids"], [301])
        self.assertEqual(f1["parent_entity"], "Test Case Library")
        self.assertEqual(f1["child_entity"], "Test Plan Library")
        self.assertIn("menu_click", f1["detection_detail"])

        # P2 — Dashboard -> Reports via navigate
        f2 = by_pair[("Dashboard", "Reports")]
        self.assertEqual(f2["detection_source"], RULE_SOURCE_TAG)
        self.assertEqual(f2["evidence_case_ids"], [302])
        self.assertIn("navigate", f2["detection_detail"])

        # P3 — User List -> User Detail via click on another case page
        f3 = by_pair[("User List", "User Detail")]
        self.assertEqual(f3["detection_source"], RULE_SOURCE_TAG)
        self.assertEqual(f3["evidence_case_ids"], [303])
        self.assertIn("page_click", f3["detection_detail"])

        # every flow keeps the LLM-path field shape (field-level parity)
        for f in flows:
            for key in ("id", "parent_entity", "child_entity",
                        "relationship_type", "detection_source",
                        "detection_detail", "parent_page", "child_page"):
                self.assertIn(key, f)
            self.assertEqual(f["relationship_type"], "one_to_many")
            self.assertTrue(f["evidence_case_ids"])
            self.assertEqual(f["pages"], [f["parent_page"], f["child_page"]])

    def test_llm_path_still_beats_rule_path_when_client_succeeds(self):
        class _FakeLLM:
            def is_configured(self):
                return True

            def __call__(self, prompt):
                return json.dumps({
                    "entities": [{"name": "X", "pages": []}],
                    "core_flows": [],
                    "cross_object_flows": [{
                        "id": "llm_one", "parent_entity": "A",
                        "child_entity": "B", "relationship_type": "one_to_many",
                    }],
                })

        ontology = infer_ontology_from_cases(
            _positive_rows(), llm_client=_FakeLLM())
        self.assertEqual(ontology["extraction_path"], "llm")
        self.assertEqual(ontology["cross_object_flows"][0]["id"], "llm_one")


class TestNegativeMultiEntityNoSwitchVerb(unittest.TestCase):
    """2 反例：多实体但无切页动词 → 不产出（空）。"""

    def test_negative_cases_produce_no_cross_object_flows(self):
        ontology = infer_ontology_from_cases(_negative_rows(), llm_client=None)
        self.assertEqual(ontology["extraction_path"], "rule_based")
        self.assertEqual(
            ontology["cross_object_flows"], [],
            "multi-entity without a page-switch verb must not produce flows",
        )

    def test_old_co_occurrence_behavior_is_gone(self):
        # N2 alone: pre-rule the fallback emitted a User->Account flow from
        # the two quoted labels in one step; the spec criterion forbids it.
        flows = rule_based_cross_object_flows([_negative_rows()[1]])
        self.assertEqual(flows, [])


class TestEvidenceAggregationAndNavFormats(unittest.TestCase):
    """evidence_case_ids 聚合 + case generator 的真实切页步骤格式。"""

    def test_evidence_ids_aggregate_across_cases_for_same_pair(self):
        rows = [
            {"Id": 501, "Module": "Alpha", "TestStepComplete": _tsc(
                [{"step_no": 1, "action": "Click header menu 'Beta'"}])},
            {"Id": 502, "Module": "Alpha",
             "TestCaseDetail": "1.Click header menu 'Beta'"},
            {"Id": 503, "Module": "Gamma", "TestStepComplete": _tsc(
                [{"step_no": 1, "action": "Click header menu 'Beta'"}])},
        ]
        flows = rule_based_cross_object_flows(rows)
        by_pair = {(f["parent_page"], f["child_page"]): f for f in flows}
        self.assertEqual(
            by_pair[("Alpha", "Beta")]["evidence_case_ids"], [501, 502])
        self.assertEqual(
            by_pair[("Gamma", "Beta")]["evidence_case_ids"], [503])

    def test_hover_cascade_menu_click_detected(self):
        # Real dropdown nav format from nav_menu_config.py / auditor §1.3.
        rows = [{
            "Id": 601, "Module": "Docs",
            "TestCaseDetail": (
                "1.Hover 'Resources' header menu then click 'Translation Memory'"
            ),
        }]
        flows = rule_based_cross_object_flows(rows)
        self.assertEqual(len(flows), 1)
        self.assertEqual(flows[0]["parent_page"], "Docs")
        self.assertEqual(flows[0]["child_page"], "Translation Memory")
        self.assertEqual(flows[0]["evidence_case_ids"], [601])
        self.assertIn("menu_click", flows[0]["detection_detail"])


class TestNeverRaiseDegradation(unittest.TestCase):
    """E4.3 never-raise：任何内部失败降级为空列表。"""

    def test_garbage_rows_degrade_to_empty_without_raising(self):
        rows = [
            None, 42,
            {"Id": 1, "TestStepComplete": "!!!not-base64!!!"},
            {"Module": "A"},  # no steps at all
        ]
        flows = rule_based_cross_object_flows(rows)
        self.assertEqual(flows, [])
        ontology = infer_ontology_from_cases(rows, llm_client=None)
        self.assertEqual(ontology["extraction_path"], "rule_based")
        self.assertEqual(ontology["cross_object_flows"], [])

    def test_rows_without_ids_are_skipped_not_crashing(self):
        rows = [{"Module": "Alpha", "TestCaseDetail":
                 "1.Click header menu 'Beta'"}]
        self.assertEqual(rule_based_cross_object_flows(rows), [])


class TestRuleBasedOntologyRegression(unittest.TestCase):
    """entities / core_flows 行为不变；rows 缺省时 cross 列表为空。"""

    def test_entities_and_core_flows_unchanged(self):
        ontology = rule_based_ontology(
            {"PageA": ["Click 'Save' button", "Create 'User' record"]})
        names = [e["name"] for e in ontology["entities"]]
        self.assertIn("Save", names)
        self.assertIn("User", names)
        self.assertTrue(ontology["core_flows"])
        self.assertEqual(ontology["cross_object_flows"], [])

    def test_cross_flows_fill_when_rows_passed(self):
        ontology = rule_based_ontology({}, rows=[{
            "Id": 701, "Module": "Alpha",
            "TestCaseDetail": "1.Click header menu 'Beta'",
        }])
        self.assertEqual(len(ontology["cross_object_flows"]), 1)
        self.assertEqual(ontology["cross_object_flows"][0]["source"],
                         "cases_only_rule")


if __name__ == "__main__":
    unittest.main()
