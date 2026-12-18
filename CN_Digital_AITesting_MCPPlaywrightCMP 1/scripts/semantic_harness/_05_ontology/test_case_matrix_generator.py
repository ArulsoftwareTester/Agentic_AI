"""Unit tests for case_matrix_generator — spec `ontology-llm-augmentation-and-scale`
Phase 2 SubTask 2.1 + SubTask 2.2 + SubTask 2.3.

Verifies the spec §横切原则 (cross-cutting fallback) contract:

  1. Rule-based user_task × scenario matrix generation (the LLM-free
     fallback path). Covers ALL 4 canonical user_task types.
  2. Workflow-coverage cases (one per workflow_template).
  3. Rule-based boundary case supplementation (empty_input /
     abnormal_value / permission_denied) — the LLM-free fallback.
  4. LLM path: when ``AzureOpenAIClient.is_configured()`` is True and the
     call succeeds, LLM boundary cases are ADDED and marked
     ``source: "llm_enhanced"``.
  5. Fallback when the LLM API key is missing (``is_configured()`` False):
     returns rule-based cases only marked ``source: "rule_based"`` — NEVER
     raises (spec 横切原则 + §4 Principle 6).
  6. Fallback on rate-limit exceeded / empty LLM response / unparseable
     JSON — returns rule-based cases only.
  7. Coverage report: user_task_coverage / scenario_coverage /
     workflow_coverage computed correctly.
  8. ``write_cases`` writes ``<project>.case_matrix.yaml`` (NEVER
     ``ontology.yaml``).
  9. Smoke test against the real testing_coworker ontology.yaml — verifies
     the rule-based matrix generates from real ontology data without an
     LLM key.

SubTask 2.2 (cross-page combination cases from cross_object_flows):
  10. ``extract_cross_object_flows`` reads flows from the ontology.
  11. ``generate_cross_page_cases`` emits one cross-page case per
      page-bearing flow (foreign_key-only flows skipped), marked
      ``case_type: "cross_page"`` + referencing ``flow_id``.
  12. ``enhance_cross_page_with_llm`` follows the same fallback contract
      (no key / rate limit / empty / unparseable → rule-based only).
  13. LLM hallucinated flow_ids are dropped by the normaliser.
  14. Coverage report includes ``cross_object_flow_coverage`` +
      ``by_case_type``.
  15. Orchestrator ``generate_case_matrix`` includes cross-page cases.
  16. Smoke test: real testing_coworker ontology yields cross-page cases.

SubTask 2.3 (case deduplication + coverage calculation):
  17. ``compute_case_signature`` returns the 4-tuple
      (user_task, scenario, primary_selector, case_type).
  18. ``deduplicate_cases`` removes duplicates sharing a signature.
  19. ``deduplicate_cases`` prefers ``rule_based`` over ``llm_enhanced``.
  20. ``deduplicate_cases`` prefers non-boundary over boundary cases.
  21. ``deduplicate_cases`` returns stats (total_before_dedup,
      total_after_dedup, duplicates_removed, by_case_type).
  22. ``deduplicate_cases`` does NOT mutate the input list.
  23. ``generate_coverage_report`` embeds dedup_stats when provided.
  24. Orchestrator includes dedup_stats in the coverage report.
  25. Smoke test: real testing_coworker ontology yields non-trivial
      dedup stats (duplicates_removed > 0).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_case_matrix_generator.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_case_matrix_generator -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# CMP repo root (parents[3] = codenew/CN_Digital_AITesting_MCPPlaywrightCMP)
# for locating the real testing_coworker.ontology.yaml + scan_profiles.
_CMP_ROOT = Path(__file__).resolve().parents[3]
_REAL_ONT = _CMP_ROOT / "config" / "scan_profiles" / "testing_coworker.ontology.yaml"

from semantic_harness._05_ontology.case_matrix_generator import (  # noqa: E402
    LLMConfigError,
    _BOUNDARY_TEMPLATES,
    _CANONICAL_USER_TASKS,
    _coverage_frac,
    _make_case_id,
    _make_cross_page_case_id,
    _normalise_llm_boundary_case,
    _normalise_llm_cross_page_case,
    cases_manifest_path,
    compute_case_signature,
    deduplicate_cases,
    derive_user_tasks,
    enhance_cross_page_with_llm,
    enhance_with_llm,
    extract_cross_object_flows,
    extract_scenarios,
    generate_case_matrix,
    generate_coverage_report,
    generate_cross_page_cases,
    generate_matrix,
    generate_rule_based_boundary_cases,
    load_ontology,
    write_cases,
)
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    RateLimitExceeded,
)
from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    CoreFlow,
    CrossObjectFlow,
    EntityDef,
    EntityHierarchy,
    Ontology,
    PageNavigation,
    UserTask,
    WorkflowTemplate,
)


# ── Test doubles (cached mock instances) ──────────────────────────────────


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across calls (per the cached-MockLocator
    guidance: avoid returning new instances so call counts persist on the
    same object). ``is_configured()`` and ``__call__`` are controlled by
    the test via constructor flags.
    """

    def __init__(self, configured=True, responses=None, raise_on_call=None):
        self._configured = configured
        # responses: list of strings returned on successive __call__s.
        self._responses = list(responses or [])
        self._raise_on_call = raise_on_call
        self.call_count = 0
        self.last_prompt = ""

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self.call_count += 1
        self.last_prompt = prompt
        if self._raise_on_call is not None:
            raise self._raise_on_call
        if self._responses:
            return self._responses.pop(0)
        return ""


class _FakeRateLimiter:
    """Fake RateLimiter whose acquire_sync either succeeds or raises."""

    def __init__(self, raise_on_acquire=False):
        self._raise = raise_on_acquire
        self.acquire_count = 0

    def acquire_sync(self, timeout=None):
        self.acquire_count += 1
        if self._raise:
            raise RateLimitExceeded("test-induced rate limit")

    def reset(self):
        pass


# ── Test fixtures ─────────────────────────────────────────────────────────


def _make_minimal_ontology() -> Ontology:
    """Build a minimal Ontology with 2 navigation scenarios + 3 workflow
    templates (no user_tasks — exercises the canonical-derivation path).
    """
    return Ontology(
        project="test_proj",
        navigation=[
            PageNavigation(action="go home", target_url="/home"),
            PageNavigation(action="go library", target_url="/library"),
        ],
        workflow_templates=[
            WorkflowTemplate(
                id="login", name="User Login", kind="login",
                steps=["navigate_to_login", "fill_credentials"],
                required_data=["username", "password"],
                expected_outcome="redirected to home page",
            ),
            WorkflowTemplate(
                id="form_submit", name="Form Submit", kind="form_submit",
                steps=["fill_form", "click_save"],
                required_data=["form_data"],
                expected_outcome="success toast displayed",
            ),
        ],
        entity_hierarchy=EntityHierarchy(
            entities=[EntityDef(name="TestCase"), EntityDef(name="Intent")],
        ),
    )


def _make_ontology_with_user_tasks() -> Ontology:
    """Ontology with explicit user_tasks (exercises the populated path)."""
    o = _make_minimal_ontology()
    o.user_tasks = [
        UserTask(
            task_id="ut-001",
            task_type="run-pass",
            entry_page="/run-pass",
            steps=["select_suite", "start_run"],
            exit_states=["run_completed"],
        ),
        UserTask(
            task_id="ut-002",
            task_type="phantom-task",
            entry_page="/phantom",
            phantom=True,  # MUST be skipped by derive_user_tasks
        ),
    ]
    return o


def _make_ontology_with_cross_object_flows() -> Ontology:
    """Ontology with cross_object_flows (SubTask 2.2 fixture).

    Three flows exercising the page-bearing / foreign_key-only distinction:
      - page_bearing_1: Batch → Preprocessing (both pages populated).
      - page_bearing_2: Case → TestSuite (both pages populated).
      - fk_only_1: Project → Environment (foreign_key, no pages → skipped
        by generate_cross_page_cases, but counted in coverage denominator
        exclusion since it's not page-bearing).
    """
    o = _make_minimal_ontology()
    o.cross_object_flows = [
        CrossObjectFlow(
            id="batch_to_preprocessing",
            parent_entity="Batch",
            child_entity="Preprocessing",
            relationship_type="one_to_many",
            detection_source="navigation_chain",
            detection_detail="navigate('/preprocessing', { state: { batchId } })",
            parent_page="BatchList",
            child_page="preprocessing",
        ),
        CrossObjectFlow(
            id="case_to_test_suite",
            parent_entity="Case",
            child_entity="TestSuite",
            relationship_type="one_to_many",
            detection_source="route_param",
            detection_detail="searchParams.get('suiteId') in TestSuite.tsx",
            parent_page="CaseList",
            child_page="TestSuite",
        ),
        CrossObjectFlow(
            id="project_to_environment",
            parent_entity="Project",
            child_entity="Environment",
            relationship_type="one_to_many",
            detection_source="foreign_key",
            detection_detail="FK field 'ProjectId' in EnvironmentEntity",
            parent_page="",  # foreign_key-only → no UI navigation
            child_page="",
        ),
    ]
    return o


# ── Part 1: load + derive + extract (rule-based) ──────────────────────────


class TestLoadAndDerive(unittest.TestCase):
    """Rule-based ontology loading + axis derivation."""

    def test_load_ontology_missing_returns_none(self):
        # Non-existent project → None (degraded mode, not an exception).
        self.assertIsNone(load_ontology("definitely_not_a_project_xyz"))

    def test_derive_user_tasks_empty_ontology_returns_canonical(self):
        uts = derive_user_tasks(None)
        self.assertEqual(len(uts), len(_CANONICAL_USER_TASKS))
        types = {u["task_type"] for u in uts}
        self.assertEqual(
            types, {"run-pass", "intent", "preprocess", "form_submit"},
        )

    def test_derive_user_tasks_ontology_without_user_tasks(self):
        # Ontology with no user_tasks section → canonical defaults.
        o = _make_minimal_ontology()
        self.assertEqual(o.user_tasks, [])
        uts = derive_user_tasks(o)
        self.assertEqual(len(uts), len(_CANONICAL_USER_TASKS))
        for u in uts:
            self.assertIn("task_type", u)
            self.assertIn("expected_steps", u)
            self.assertIsInstance(u["expected_steps"], list)
            self.assertGreater(len(u["expected_steps"]), 0)

    def test_derive_user_tasks_populated_ontology_uses_them(self):
        o = _make_ontology_with_user_tasks()
        uts = derive_user_tasks(o)
        # Phantom task MUST be skipped → only 1 valid user_task.
        self.assertEqual(len(uts), 1)
        self.assertEqual(uts[0]["task_type"], "run-pass")
        self.assertEqual(uts[0]["entry_page"], "/run-pass")
        self.assertEqual(uts[0]["expected_steps"], ["select_suite", "start_run"])
        self.assertEqual(uts[0]["expected_entities"], ["run_completed"])

    # ── P-Fix-F3 (2026-09-02): core_flows → user_tasks derivation ──────

    def test_derive_user_tasks_from_core_flows(self):
        # Ontology with NO user_tasks but core_flows → one user task per
        # flow (project-scoped, NOT the platform-canonical four).
        o = Ontology(
            project="dealforce_like",
            core_flows=[
                CoreFlow(
                    name="Create Reference", pages=["ReferencesView"],
                    entity="Reference", action="create",
                    ui_selector="+ New Reference",
                ),
                CoreFlow(name="Deal Scoring", pages=["ScoringPage"]),
            ],
        )
        uts = derive_user_tasks(o)
        self.assertEqual(len(uts), 2)
        by_type = {u["task_type"]: u for u in uts}
        # Flow name → slugged task_type
        self.assertIn("flow_create_reference", by_type)
        self.assertIn("flow_deal_scoring", by_type)
        ref = by_type["flow_create_reference"]
        self.assertEqual(ref["entry_page"], "ReferencesView")
        self.assertEqual(ref["expected_entities"], ["Reference"])
        # Steps: navigate → action → verify
        self.assertEqual(
            ref["expected_steps"],
            [
                "navigate_to_referencesview",
                "create_reference",
                "verify_create_reference_result",
            ],
        )
        # Flow without entity/action falls back to name slug + navigate
        scoring = by_type["flow_deal_scoring"]
        self.assertEqual(scoring["expected_entities"], [])
        self.assertIn("navigate_deal_scoring", scoring["expected_steps"])

    def test_derive_user_tasks_core_flows_skips_unnamed_and_dedupes(self):
        o = Ontology(
            project="p",
            core_flows=[
                CoreFlow(name="", pages=["A"]),          # no name → skipped
                CoreFlow(name="Create Reference"),       # dup slug
                CoreFlow(name="create-reference"),       # → deduped
            ],
        )
        uts = derive_user_tasks(o)
        self.assertEqual(len(uts), 1)
        self.assertEqual(uts[0]["task_type"], "flow_create_reference")

    def test_derive_user_tasks_user_tasks_win_over_core_flows(self):
        # Priority: authored user_tasks > core_flows > canonical four.
        o = _make_ontology_with_user_tasks()
        o.core_flows = [CoreFlow(name="Some Flow")]
        uts = derive_user_tasks(o)
        self.assertEqual(len(uts), 1)
        self.assertEqual(uts[0]["task_type"], "run-pass")

    def test_extract_scenarios_from_navigation(self):
        o = _make_minimal_ontology()
        scenarios = extract_scenarios(o)
        self.assertEqual(len(scenarios), 2)
        urls = [s["target_url"] for s in scenarios]
        self.assertIn("/home", urls)
        self.assertIn("/library", urls)

    def test_extract_scenarios_empty_ontology_returns_canonical(self):
        scenarios = extract_scenarios(None)
        self.assertGreater(len(scenarios), 0)
        urls = [s["target_url"] for s in scenarios]
        self.assertIn("/home", urls)

    def test_extract_scenarios_from_core_flows_when_no_navigation(self):
        # When navigation is empty, fall back to core_flows pages.
        o = Ontology(
            project="test",
            core_flows=[CoreFlow(name="F1", pages=["PageA", "PageB"])],
        )
        scenarios = extract_scenarios(o)
        pages = [s["page_name"] for s in scenarios]
        self.assertIn("PageA", pages)
        self.assertIn("PageB", pages)


# ── Part 2: rule-based matrix generation ──────────────────────────────────


class TestGenerateMatrix(unittest.TestCase):
    """Rule-based user_task × scenario matrix."""

    def test_matrix_covers_all_user_task_types(self):
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        cases = generate_matrix(uts, scenarios)
        covered_tasks = {c["user_task"] for c in cases}
        for canonical in _CANONICAL_USER_TASKS:
            self.assertIn(canonical["task_type"], covered_tasks,
                         f"missing user_task type {canonical['task_type']}")

    def test_matrix_size_is_user_tasks_x_scenarios(self):
        uts = [{"task_type": "a", "expected_steps": [], "expected_entities": []},
               {"task_type": "b", "expected_steps": [], "expected_entities": []}]
        scenarios = [{"target_url": "/x"}, {"target_url": "/y"}, {"target_url": "/z"}]
        cases = generate_matrix(uts, scenarios)
        # 2 user_tasks × 3 scenarios = 6 cases (no workflow_templates).
        self.assertEqual(len(cases), 6)

    def test_matrix_case_fields(self):
        uts = [{"task_type": "run-pass",
                "expected_steps": ["s1"], "expected_entities": ["E1"]}]
        scenarios = [{"target_url": "/home",
                      "navigation_preconditions": [{"type": "t"}]}]
        cases = generate_matrix(uts, scenarios)
        self.assertEqual(len(cases), 1)
        c = cases[0]
        self.assertEqual(c["user_task"], "run-pass")
        self.assertEqual(c["scenario"], "/home")
        self.assertEqual(c["target_url"], "/home")
        self.assertEqual(c["expected_steps"], ["s1"])
        self.assertEqual(c["expected_entities"], ["E1"])
        self.assertEqual(c["source"], "rule_based")
        self.assertEqual(c["boundary_kind"], "normal")
        self.assertEqual(c["navigation_preconditions"], [{"type": "t"}])

    def test_matrix_workflow_coverage_cases(self):
        uts = derive_user_tasks(None)
        scenarios = [{"target_url": "/home"}]
        wts = [
            {"id": "login", "name": "Login", "steps": ["s1"],
             "required_data": ["username"], "expected_outcome": "redirect"},
            {"id": "form_submit", "name": "Form", "steps": ["s2"],
             "required_data": ["data"], "expected_outcome": "toast"},
        ]
        cases = generate_matrix(uts, scenarios, wts)
        wf_cases = [c for c in cases if c["user_task"] == "workflow"]
        self.assertEqual(len(wf_cases), 2)
        wf_ids = {c["scenario"] for c in wf_cases}
        self.assertEqual(wf_ids, {"login", "form_submit"})

    def test_matrix_empty_inputs_returns_empty(self):
        # Empty user_tasks × empty scenarios → empty matrix (no crash).
        self.assertEqual(generate_matrix([], []), [])

    def test_case_id_stable_and_unique(self):
        uts = [{"task_type": "run-pass", "expected_steps": [], "expected_entities": []}]
        scenarios = [{"target_url": "/home"}]
        cases1 = generate_matrix(uts, scenarios)
        cases2 = generate_matrix(uts, scenarios)
        self.assertEqual(cases1[0]["case_id"], cases2[0]["case_id"])
        # Different inputs → different ids.
        cases3 = generate_matrix(
            [{"task_type": "intent", "expected_steps": [], "expected_entities": []}],
            scenarios,
        )
        self.assertNotEqual(cases1[0]["case_id"], cases3[0]["case_id"])


class TestRuleBasedBoundaryCases(unittest.TestCase):
    """Rule-based boundary case supplementation (LLM-free fallback)."""

    def test_three_boundary_kinds_per_user_task(self):
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        boundary = generate_rule_based_boundary_cases(uts, scenarios)
        # 4 canonical user_tasks × 3 boundary templates = 12 cases.
        self.assertEqual(len(boundary), len(_CANONICAL_USER_TASKS) * len(_BOUNDARY_TEMPLATES))
        kinds = {c["boundary_kind"] for c in boundary}
        self.assertEqual(kinds, {"empty_input", "abnormal_value", "permission_denied"})

    def test_boundary_cases_marked_rule_based(self):
        uts = [{"task_type": "run-pass", "expected_steps": ["s1"], "expected_entities": []}]
        scenarios = [{"target_url": "/home"}]
        boundary = generate_rule_based_boundary_cases(uts, scenarios)
        for c in boundary:
            self.assertEqual(c["source"], "rule_based")

    def test_boundary_cases_extend_steps(self):
        uts = [{"task_type": "run-pass",
                "expected_steps": ["base_step"], "expected_entities": []}]
        scenarios = [{"target_url": "/home"}]
        boundary = generate_rule_based_boundary_cases(uts, scenarios)
        for c in boundary:
            self.assertIn("base_step", c["expected_steps"])
            # Boundary template appended extra steps.
            self.assertGreater(len(c["expected_steps"]), 1)

    def test_boundary_empty_scenarios_returns_empty(self):
        uts = derive_user_tasks(None)
        self.assertEqual(generate_rule_based_boundary_cases(uts, []), [])


# ── Part 3: LLM enhancement + fallback ────────────────────────────────────


class TestEnhanceWithLLM(unittest.TestCase):
    """LLM boundary case supplementation with rule-based fallback."""

    def test_llm_not_configured_falls_back_to_rule_based(self):
        # _FakeLLMClient with is_configured()=False → LLMConfigError
        # internally → rule-based boundary cases only, no LLM call.
        client = _FakeLLMClient(configured=False)
        rl = _FakeRateLimiter()
        matrix = generate_matrix(
            derive_user_tasks(None), extract_scenarios(None),
        )
        before = len(matrix)
        enhance_with_llm(matrix, derive_user_tasks(None), extract_scenarios(None),
                        llm_client=client, rate_limiter=rl)
        # No LLM call happened.
        self.assertEqual(client.call_count, 0)
        # Boundary cases were appended (rule-based fallback).
        self.assertGreater(len(matrix), before)
        # All cases remain rule_based.
        self.assertTrue(all(c["source"] == "rule_based" for c in matrix))

    def test_llm_configured_adds_enhanced_cases(self):
        # Scripted LLM response: 2 boundary cases.
        llm_response = json.dumps([
            {
                "user_task": "run-pass",
                "scenario": "/home",
                "boundary_kind": "empty_input",
                "expected_steps": ["leave_empty", "submit", "verify_error"],
                "expected_entities": ["TestCase"],
                "description": "empty form field",
            },
            {
                "user_task": "intent",
                "scenario": "/library",
                "boundary_kind": "permission_denied",
                "expected_steps": ["no_perm", "verify_denied"],
                "expected_entities": ["Intent"],
                "description": "no permission",
            },
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        matrix = generate_matrix(uts, scenarios)
        before = len(matrix)
        enhance_with_llm(matrix, uts, scenarios, llm_client=client, rate_limiter=rl)
        # LLM was called once.
        self.assertEqual(client.call_count, 1)
        # 2 LLM cases appended (plus the rule-based fallback boundary cases).
        llm_cases = [c for c in matrix if c["source"] == "llm_enhanced"]
        self.assertEqual(len(llm_cases), 2)
        # Rule-based boundary cases also present (always run).
        rule_boundary = [
            c for c in matrix
            if c["source"] == "rule_based" and c["boundary_kind"] != "normal"
        ]
        self.assertGreater(len(rule_boundary), 0)
        self.assertGreater(len(matrix), before)

    def test_llm_rate_limit_falls_back(self):
        # RateLimiter raises RateLimitExceeded → _call_llm returns "" →
        # rule-based fallback only.
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter(raise_on_acquire=True)
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        matrix = generate_matrix(uts, scenarios)
        enhance_with_llm(matrix, uts, scenarios, llm_client=client, rate_limiter=rl)
        # Rate limiter was attempted (and raised).
        self.assertEqual(rl.acquire_count, 1)
        # No LLM call (rate-limited before the call).
        self.assertEqual(client.call_count, 0)
        # All cases rule_based.
        self.assertTrue(all(c["source"] == "rule_based" for c in matrix))

    def test_llm_empty_response_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=[""])  # empty reply
        rl = _FakeRateLimiter()
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        matrix = generate_matrix(uts, scenarios)
        enhance_with_llm(matrix, uts, scenarios, llm_client=client, rate_limiter=rl)
        # LLM was called but returned empty → rule-based fallback only.
        self.assertEqual(client.call_count, 1)
        llm_cases = [c for c in matrix if c["source"] == "llm_enhanced"]
        self.assertEqual(len(llm_cases), 0)

    def test_llm_unparseable_json_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=["not json at all"])
        rl = _FakeRateLimiter()
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        matrix = generate_matrix(uts, scenarios)
        enhance_with_llm(matrix, uts, scenarios, llm_client=client, rate_limiter=rl)
        # LLM called, response unparseable → rule-based fallback only.
        self.assertEqual(client.call_count, 1)
        llm_cases = [c for c in matrix if c["source"] == "llm_enhanced"]
        self.assertEqual(len(llm_cases), 0)

    def test_llm_call_raises_falls_back(self):
        # AzureOpenAIClient never raises per spec, but _call_llm must
        # still be defensive.
        client = _FakeLLMClient(configured=True, raise_on_call=RuntimeError("boom"))
        rl = _FakeRateLimiter()
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        matrix = generate_matrix(uts, scenarios)
        # Must NOT raise.
        enhance_with_llm(matrix, uts, scenarios, llm_client=client, rate_limiter=rl)
        self.assertEqual(client.call_count, 1)
        self.assertTrue(all(c["source"] == "rule_based" for c in matrix))


# ── Part 4: coverage report ───────────────────────────────────────────────


class TestCoverageReport(unittest.TestCase):

    def test_full_user_task_coverage(self):
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        cases = generate_matrix(uts, scenarios)
        report = generate_coverage_report(cases, None)
        # All 4 canonical user_task types present → 1.0.
        self.assertEqual(report["user_task_coverage"], 1.0)

    def test_partial_user_task_coverage(self):
        uts = [{"task_type": "run-pass",
                "expected_steps": [], "expected_entities": []}]
        scenarios = extract_scenarios(None)
        cases = generate_matrix(uts, scenarios)
        report = generate_coverage_report(cases, None)
        # Only 1 of 4 canonical types covered → 0.25.
        self.assertEqual(report["user_task_coverage"], 0.25)

    def test_scenario_coverage_with_ontology(self):
        o = _make_minimal_ontology()  # 2 navigation entries
        scenarios = extract_scenarios(o)
        uts = derive_user_tasks(None)
        cases = generate_matrix(uts, scenarios)
        report = generate_coverage_report(cases, o)
        # All navigation target_urls covered → 1.0.
        self.assertEqual(report["scenario_coverage"], 1.0)

    def test_workflow_coverage_with_ontology(self):
        o = _make_minimal_ontology()  # 2 workflow_templates: login, form_submit
        scenarios = extract_scenarios(o)
        uts = derive_user_tasks(None)
        wts = [
            {"id": "login", "name": "Login", "steps": [], "required_data": [],
             "expected_outcome": ""},
            {"id": "form_submit", "name": "Form", "steps": [], "required_data": [],
             "expected_outcome": ""},
        ]
        cases = generate_matrix(uts, scenarios, wts)
        report = generate_coverage_report(cases, o)
        self.assertEqual(report["workflow_coverage"], 1.0)

    def test_coverage_report_by_source_and_kind(self):
        cases = generate_matrix(
            derive_user_tasks(None), extract_scenarios(None),
        )
        report = generate_coverage_report(cases, None)
        self.assertIn("by_source", report)
        self.assertIn("rule_based", report["by_source"])
        self.assertIn("by_boundary_kind", report)
        self.assertIn("normal", report["by_boundary_kind"])
        self.assertEqual(report["total_cases"], len(cases))

    def test_coverage_frac_helper(self):
        self.assertEqual(_coverage_frac({"a", "b"}, {"a"}), 0.5)
        self.assertEqual(_coverage_frac(set(), {"a"}), 0.0)
        self.assertEqual(_coverage_frac({"a", "b"}, {"a", "b"}), 1.0)


# ── Part 5: write_cases manifest ──────────────────────────────────────────


class TestWriteCases(unittest.TestCase):

    def test_write_cases_yaml_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases = [
                {"case_id": "UT-test-001", "user_task": "run-pass",
                 "scenario": "/home", "target_url": "/home",
                 "expected_steps": ["s1"], "expected_entities": [],
                 "source": "rule_based", "boundary_kind": "normal"},
            ]
            report = {"user_task_coverage": 0.25, "total_cases": 1}
            out_path = write_cases(cases, "test_proj", config_dir=tmp, report=report)
            self.assertTrue(out_path.exists())
            self.assertEqual(out_path.name, "test_proj.case_matrix.yaml")
            # Manifest must NEVER be ontology.yaml.
            self.assertNotIn("ontology", out_path.name)
            # Parse back + verify content.
            try:
                import yaml as _yaml
            except ImportError:
                self.skipTest("PyYAML not installed")
            data = _yaml.safe_load(out_path.read_text(encoding="utf-8"))
            self.assertEqual(data["project"], "test_proj")
            self.assertEqual(data["total_cases"], 1)
            self.assertEqual(data["coverage_report"]["total_cases"], 1)
            self.assertEqual(len(data["cases"]), 1)
            self.assertEqual(data["cases"][0]["case_id"], "UT-test-001")

    def test_cases_manifest_path_naming(self):
        p = cases_manifest_path("testing_coworker")
        self.assertEqual(p.name, "testing_coworker.case_matrix.yaml")
        # Sibling to ontology.yaml (same dir).
        self.assertEqual(p.parent.name, "scan_profiles")


# ── Part 6: helper internal functions ─────────────────────────────────────


class TestHelpers(unittest.TestCase):

    def test_make_case_id_stable(self):
        id1 = _make_case_id("run-pass", "/home", "normal")
        id2 = _make_case_id("run-pass", "/home", "normal")
        self.assertEqual(id1, id2)

    def test_make_case_id_distinct_for_different_kinds(self):
        id_normal = _make_case_id("run-pass", "/home", "normal")
        id_empty = _make_case_id("run-pass", "/home", "empty_input")
        self.assertNotEqual(id_normal, id_empty)

    def test_make_case_id_url_slug(self):
        cid = _make_case_id("intent", "/suite/Detail/:id", "normal")
        # Special chars collapsed to dashes — no raw slashes/colons.
        self.assertNotIn("/", cid)
        self.assertNotIn(":", cid)
        self.assertIn("intent", cid)

    def test_normalise_llm_boundary_case_valid(self):
        uts = [{"task_type": "run-pass"}]
        scenarios = [{"target_url": "/home"}]
        raw = {
            "user_task": "run-pass",
            "scenario": "/home",
            "boundary_kind": "empty_input",
            "expected_steps": ["a", "b"],
            "expected_entities": ["TestCase"],
            "description": "test",
        }
        out = _normalise_llm_boundary_case(raw, uts, scenarios)
        self.assertEqual(out["user_task"], "run-pass")
        self.assertEqual(out["boundary_kind"], "empty_input")
        self.assertEqual(out["source"], "llm_enhanced")
        self.assertEqual(out["expected_steps"], ["a", "b"])

    def test_normalise_llm_boundary_case_missing_kind_dropped(self):
        uts = [{"task_type": "run-pass"}]
        raw = {"user_task": "run-pass", "scenario": "/home"}
        # boundary_kind missing → dropped (empty dict).
        self.assertEqual(_normalise_llm_boundary_case(raw, uts, []), {})

    def test_normalise_llm_boundary_case_missing_task_dropped(self):
        raw = {"boundary_kind": "empty_input", "scenario": "/home"}
        self.assertEqual(_normalise_llm_boundary_case(raw, [], []), {})


# ── Part 7: top-level orchestrator ────────────────────────────────────────


class TestGenerateCaseMatrix(unittest.TestCase):
    """Top-level orchestrator (load → derive → matrix → enhance → report)."""

    def test_orchestrator_no_llm_key_uses_rule_fallback(self):
        # No LLM key in env → AzureOpenAIClient.is_configured() False →
        # rule-based fallback. Must not raise.
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AZURE_OPENAI_API_KEY", None)
            os.environ.pop("AZURE_OPENAI_ENDPOINT", None)
            with tempfile.TemporaryDirectory() as tmp:
                result = generate_case_matrix(
                    "definitely_not_a_project_xyz",
                    config_dir=tmp,
                    write_manifest=True,
                )
                # Manifest written + exists while the temp dir is alive.
                self.assertIsNotNone(result["manifest_path"])
                self.assertTrue(Path(result["manifest_path"]).exists())
        self.assertEqual(result["source"], "rule_fallback")
        self.assertGreater(len(result["cases"]), 0)
        self.assertIn("coverage_report", result)
        self.assertEqual(result["coverage_report"]["total_cases"],
                         len(result["cases"]))
        # All cases rule_based.
        self.assertTrue(all(c["source"] == "rule_based" for c in result["cases"]))

    def test_orchestrator_no_write_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = generate_case_matrix(
                "definitely_not_a_project_xyz",
                config_dir=tmp,
                write_manifest=False,
            )
        self.assertIsNone(result["manifest_path"])
        self.assertGreater(len(result["cases"]), 0)


# ── Part 8: smoke test against real testing_coworker ontology ─────────────


class TestRealTestingCoworkerOntology(unittest.TestCase):
    """Smoke test: rule-based matrix from the real testing_coworker ontology.

    Verifies SubTask 2.1 generates a non-trivial matrix from the real
    ontology.yaml WITHOUT an LLM key (the rule-based fallback path). This
    is the spec's core requirement: "rule-based generation is the primary
    path (no LLM key needed for basic matrix)".
    """

    @unittest.skipUnless(
        _REAL_ONT.exists(),
        f"testing_coworker.ontology.yaml not found at {_REAL_ONT}",
    )
    def test_real_ontology_matrix_generation(self):
        # Ensure no LLM key interferes (rule-based path).
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AZURE_OPENAI_API_KEY", None)
            os.environ.pop("AZURE_OPENAI_ENDPOINT", None)
            with tempfile.TemporaryDirectory() as tmp:
                result = generate_case_matrix(
                    "testing_coworker",
                    config_dir=str(_REAL_ONT.parent),
                    write_manifest=True,
                )
        # Rule-based fallback (no LLM key).
        self.assertEqual(result["source"], "rule_fallback")
        cases = result["cases"]
        # Matrix must be non-trivial: ≥4 user_tasks × ≥4 scenarios = ≥16
        # + 3 workflow_templates = ≥19 cases (boundary cases collapse
        # into matrix cases at the first scenario after dedup — see
        # SubTask 2.3 — so they're not counted here).
        self.assertGreaterEqual(
            len(cases), 16,
            f"matrix too small: {len(cases)} cases (expected ≥16)",
        )
        # P-Fix-F3 (2026-09-02): ALL derived user_task types covered.
        # The axis is now project-scoped (authored user_tasks >
        # core_flows-derived flow_* > canonical four) — the real
        # testing_coworker ontology has core_flows, so the derived axis
        # is flow_* tasks, not the canonical four.
        ont = load_ontology("testing_coworker", config_dir=str(_REAL_ONT.parent))
        derived_types = {u["task_type"] for u in derive_user_tasks(ont)}
        covered = {c["user_task"] for c in cases
                   if c["user_task"] != "workflow"}
        for task_type in derived_types:
            self.assertIn(
                task_type, covered,
                f"derived user_task {task_type!r} not covered",
            )
        # Coverage report: user_task_coverage = 1.0 (all 4 covered).
        report = result["coverage_report"]
        self.assertEqual(report["user_task_coverage"], 1.0)
        # Scenario coverage ≥ 0.5 (most navigation entries covered).
        self.assertGreaterEqual(report["scenario_coverage"], 0.5)
        # SubTask 2.3: after dedup, boundary cases at the first scenario
        # collapse into the matrix case at the same signature (the
        # non-boundary case is preferred). So only "normal" survives in
        # the orchestrator output; boundary case generation itself is
        # still verified in TestRuleBasedBoundaryCases / TestEnhanceWithLLM.
        # Dedup stats are present + report removed cases.
        self.assertIn("dedup_stats", report)
        self.assertGreater(
            report["dedup_stats"]["duplicates_removed"], 0,
            "expected dedup to remove boundary cases from real ontology",
        )
        # Workflow coverage cases present (login/form_submit/table_filter).
        wf_cases = [c for c in cases if c["user_task"] == "workflow"]
        self.assertGreaterEqual(len(wf_cases), 1)
        # Manifest written to scan_profiles dir.
        manifest = Path(result["manifest_path"])
        self.assertTrue(manifest.exists())
        self.assertEqual(manifest.parent, _REAL_ONT.parent)
        # Cleanup the manifest so the test is idempotent.
        try:
            manifest.unlink()
        except OSError:
            pass


# ── Part 9: SubTask 2.2 — extract_cross_object_flows ─────────────────────


class TestExtractCrossObjectFlows(unittest.TestCase):
    """Reading cross_object_flows from the ontology."""

    def test_extract_flows_empty_ontology_returns_empty(self):
        self.assertEqual(extract_cross_object_flows(None), [])

    def test_extract_flows_from_ontology(self):
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        # 3 flows authored (including the foreign_key-only one).
        self.assertEqual(len(flows), 3)
        ids = {f["id"] for f in flows}
        self.assertEqual(ids, {
            "batch_to_preprocessing",
            "case_to_test_suite",
            "project_to_environment",
        })

    def test_extract_flows_fields_populated(self):
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        bp = next(f for f in flows if f["id"] == "batch_to_preprocessing")
        self.assertEqual(bp["parent_entity"], "Batch")
        self.assertEqual(bp["child_entity"], "Preprocessing")
        self.assertEqual(bp["parent_page"], "BatchList")
        self.assertEqual(bp["child_page"], "preprocessing")
        self.assertEqual(bp["relationship_type"], "one_to_many")
        # foreign_key-only flow keeps empty pages.
        fk = next(f for f in flows if f["id"] == "project_to_environment")
        self.assertEqual(fk["parent_page"], "")
        self.assertEqual(fk["child_page"], "")

    def test_extract_flows_skips_entries_without_id(self):
        # A flow with empty id is dropped.
        o = Ontology(project="t")
        o.cross_object_flows = [
            CrossObjectFlow(
                id="", parent_entity="A", child_entity="B",
            ),
        ]
        self.assertEqual(extract_cross_object_flows(o), [])


# ── Part 10: SubTask 2.2 — generate_cross_page_cases (rule-based) ──────────


class TestGenerateCrossPageCases(unittest.TestCase):
    """Rule-based cross-page case generation from cross_object_flows."""

    def test_page_bearing_flows_yield_cases(self):
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        cases = generate_cross_page_cases(flows, [])
        # 2 page-bearing flows (foreign_key-only one skipped).
        self.assertEqual(len(cases), 2)
        for c in cases:
            self.assertEqual(c["case_type"], "cross_page")
            self.assertEqual(c["user_task"], "cross_page")
            self.assertEqual(c["source"], "rule_based")
            self.assertEqual(c["boundary_kind"], "normal")
            self.assertTrue(c["flow_id"])
            self.assertTrue(c["parent_entity"])
            self.assertTrue(c["child_entity"])
            self.assertTrue(c["parent_page"])
            self.assertTrue(c["child_page"])

    def test_foreign_key_only_flows_skipped(self):
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        cases = generate_cross_page_cases(flows, [])
        # project_to_environment has empty pages → no case.
        ids = {c["flow_id"] for c in cases}
        self.assertNotIn("project_to_environment", ids)
        self.assertIn("batch_to_preprocessing", ids)
        self.assertIn("case_to_test_suite", ids)

    def test_cross_page_case_steps_and_entities(self):
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        cases = generate_cross_page_cases(flows, [])
        bp = next(c for c in cases if c["flow_id"] == "batch_to_preprocessing")
        self.assertEqual(bp["scenario"], "preprocessing")
        self.assertEqual(bp["target_url"], "preprocessing")
        self.assertEqual(bp["parent_entity"], "Batch")
        self.assertEqual(bp["child_entity"], "Preprocessing")
        self.assertEqual(bp["expected_entities"], ["Batch", "Preprocessing"])
        # Steps: navigate parent → select parent → navigate child → verify.
        self.assertEqual(len(bp["expected_steps"]), 4)
        self.assertTrue(bp["expected_steps"][0].startswith("navigate_to_BatchList"))
        self.assertIn("select_Batch", bp["expected_steps"])
        self.assertIn("navigate_to_preprocessing", bp["expected_steps"])
        self.assertIn("Preprocessing_linked_to_Batch", bp["expected_steps"][3])

    def test_cross_page_case_id_stable_and_distinct(self):
        flows = [
            {"id": "a_to_b", "parent_entity": "A", "child_entity": "B",
             "parent_page": "APage", "child_page": "BPage",
             "relationship_type": "one_to_many"},
        ]
        c1 = generate_cross_page_cases(flows, [])
        c2 = generate_cross_page_cases(flows, [])
        self.assertEqual(c1[0]["case_id"], c2[0]["case_id"])
        # Different flow → different id.
        flows2 = [
            {"id": "c_to_d", "parent_entity": "C", "child_entity": "D",
             "parent_page": "CPage", "child_page": "DPage",
             "relationship_type": "one_to_many"},
        ]
        c3 = generate_cross_page_cases(flows2, [])
        self.assertNotEqual(c1[0]["case_id"], c3[0]["case_id"])

    def test_cross_page_case_id_prefix_is_CP(self):
        flows = [
            {"id": "x_to_y", "parent_entity": "X", "child_entity": "Y",
             "parent_page": "XPage", "child_page": "YPage",
             "relationship_type": "one_to_many"},
        ]
        cases = generate_cross_page_cases(flows, [])
        self.assertTrue(cases[0]["case_id"].startswith("CP-"))

    def test_cross_page_empty_flows_returns_empty(self):
        self.assertEqual(generate_cross_page_cases([], []), [])

    def test_cross_page_all_foreign_key_only_returns_empty(self):
        # All flows lack page info → no cases.
        flows = [
            {"id": "fk1", "parent_entity": "A", "child_entity": "B",
             "parent_page": "", "child_page": "",
             "relationship_type": "one_to_many"},
        ]
        self.assertEqual(generate_cross_page_cases(flows, []), [])


# ── Part 11: SubTask 2.2 — enhance_cross_page_with_llm + fallback ──────────


class TestEnhanceCrossPageWithLLM(unittest.TestCase):
    """LLM cross-page supplementation with rule-based fallback."""

    def test_llm_not_configured_falls_back_to_rule_based(self):
        client = _FakeLLMClient(configured=False)
        rl = _FakeRateLimiter()
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        matrix = generate_matrix(derive_user_tasks(None), extract_scenarios(None))
        before = len(matrix)
        enhance_cross_page_with_llm(matrix, flows, [],
                                   llm_client=client, rate_limiter=rl)
        # No LLM call.
        self.assertEqual(client.call_count, 0)
        # Rule-based cross-page cases appended (2 page-bearing flows).
        cross = [c for c in matrix if c["case_type"] == "cross_page"]
        self.assertEqual(len(cross), 2)
        self.assertGreater(len(matrix), before)
        # All cases remain rule_based.
        self.assertTrue(all(c["source"] == "rule_based" for c in matrix))

    def test_llm_configured_adds_enhanced_cross_page_cases(self):
        llm_response = json.dumps([
            {
                "flow_id": "batch_to_preprocessing",
                "scenario": "preprocessing",
                "expected_steps": ["create_batch", "edit_batch",
                                    "navigate_to_preprocessing",
                                    "verify_preprocessing_linked"],
                "expected_entities": ["Batch", "Preprocessing"],
                "description": "multi-step create→edit→verify",
                "complexity": "multi_step",
            },
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        matrix = []
        enhance_cross_page_with_llm(matrix, flows, [],
                                    llm_client=client, rate_limiter=rl)
        # LLM was called once.
        self.assertEqual(client.call_count, 1)
        # Rule-based cross-page cases (2) + 1 LLM case.
        cross = [c for c in matrix if c["case_type"] == "cross_page"]
        self.assertEqual(len(cross), 3)
        llm_cross = [c for c in cross if c["source"] == "llm_enhanced"]
        self.assertEqual(len(llm_cross), 1)
        self.assertEqual(llm_cross[0]["flow_id"], "batch_to_preprocessing")
        self.assertEqual(llm_cross[0]["complexity"], "multi_step")

    def test_llm_rate_limit_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter(raise_on_acquire=True)
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        matrix = []
        enhance_cross_page_with_llm(matrix, flows, [],
                                   llm_client=client, rate_limiter=rl)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(client.call_count, 0)
        # Only rule-based cross-page cases.
        cross = [c for c in matrix if c["case_type"] == "cross_page"]
        self.assertTrue(all(c["source"] == "rule_based" for c in cross))

    def test_llm_empty_response_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=[""])
        rl = _FakeRateLimiter()
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        matrix = []
        enhance_cross_page_with_llm(matrix, flows, [],
                                    llm_client=client, rate_limiter=rl)
        self.assertEqual(client.call_count, 1)
        llm_cross = [c for c in matrix
                     if c["case_type"] == "cross_page"
                     and c["source"] == "llm_enhanced"]
        self.assertEqual(len(llm_cross), 0)

    def test_llm_unparseable_json_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=["not json"])
        rl = _FakeRateLimiter()
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        matrix = []
        enhance_cross_page_with_llm(matrix, flows, [],
                                    llm_client=client, rate_limiter=rl)
        self.assertEqual(client.call_count, 1)
        llm_cross = [c for c in matrix
                     if c["case_type"] == "cross_page"
                     and c["source"] == "llm_enhanced"]
        self.assertEqual(len(llm_cross), 0)

    def test_llm_call_raises_falls_back(self):
        client = _FakeLLMClient(configured=True, raise_on_call=RuntimeError("boom"))
        rl = _FakeRateLimiter()
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        matrix = []
        # Must NOT raise.
        enhance_cross_page_with_llm(matrix, flows, [],
                                    llm_client=client, rate_limiter=rl)
        self.assertEqual(client.call_count, 1)
        self.assertTrue(all(c["source"] == "rule_based" for c in matrix))


# ── Part 12: SubTask 2.2 — _normalise_llm_cross_page_case ──────────────────


class TestNormaliseLLMCrossPageCase(unittest.TestCase):
    """LLM cross-page case normaliser + hallucination guard."""

    def test_normalise_valid_case(self):
        flows = extract_cross_object_flows(_make_ontology_with_cross_object_flows())
        raw = {
            "flow_id": "batch_to_preprocessing",
            "scenario": "preprocessing",
            "expected_steps": ["s1", "s2"],
            "expected_entities": ["Batch"],
            "description": "multi-step",
            "complexity": "multi_step",
        }
        out = _normalise_llm_cross_page_case(raw, flows)
        self.assertEqual(out["flow_id"], "batch_to_preprocessing")
        self.assertEqual(out["case_type"], "cross_page")
        self.assertEqual(out["source"], "llm_enhanced")
        self.assertEqual(out["complexity"], "multi_step")
        self.assertEqual(out["parent_entity"], "Batch")
        self.assertEqual(out["child_entity"], "Preprocessing")

    def test_normalise_unknown_flow_id_dropped(self):
        flows = extract_cross_object_flows(_make_ontology_with_cross_object_flows())
        raw = {"flow_id": "hallucinated_flow", "scenario": "x"}
        # Unknown flow_id → dropped (empty dict).
        self.assertEqual(_normalise_llm_cross_page_case(raw, flows), {})

    def test_normalise_missing_flow_id_dropped(self):
        flows = extract_cross_object_flows(_make_ontology_with_cross_object_flows())
        raw = {"scenario": "preprocessing", "complexity": "multi_step"}
        self.assertEqual(_normalise_llm_cross_page_case(raw, flows), {})

    def test_normalise_falls_back_to_flow_child_page_when_scenario_missing(self):
        flows = extract_cross_object_flows(_make_ontology_with_cross_object_flows())
        raw = {"flow_id": "case_to_test_suite", "complexity": "conditional"}
        out = _normalise_llm_cross_page_case(raw, flows)
        # scenario missing → falls back to the flow's child_page.
        self.assertEqual(out["scenario"], "TestSuite")
        self.assertEqual(out["child_page"], "TestSuite")

    def test_make_cross_page_case_id_distinct_for_suffix(self):
        # Rule-based (suffix="") vs LLM (suffix="multi_step") → distinct ids.
        base = _make_cross_page_case_id("a_to_b", "BPage")
        llm = _make_cross_page_case_id("a_to_b", "BPage", "multi_step")
        self.assertNotEqual(base, llm)
        # Stable across calls.
        self.assertEqual(
            _make_cross_page_case_id("a_to_b", "BPage", "multi_step"), llm,
        )


# ── Part 13: SubTask 2.2 — coverage report ──────────────────────────────────


class TestCrossPageCoverageReport(unittest.TestCase):

    def test_cross_object_flow_coverage_full(self):
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        cases = generate_cross_page_cases(flows, [])
        report = generate_coverage_report(cases, o)
        # 2 page-bearing flows, both covered → 1.0.
        self.assertEqual(report["cross_object_flow_coverage"], 1.0)

    def test_cross_object_flow_coverage_partial(self):
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        # Only cover ONE of the two page-bearing flows.
        cases = [c for c in generate_cross_page_cases(flows, [])
                 if c["flow_id"] == "batch_to_preprocessing"]
        report = generate_coverage_report(cases, o)
        # 1 of 2 page-bearing flows covered → 0.5.
        self.assertEqual(report["cross_object_flow_coverage"], 0.5)

    def test_cross_object_flow_coverage_excludes_fk_only_flows(self):
        # When NO cross-page cases exist, coverage is 0.0 — but the
        # denominator still excludes the foreign_key-only flow (only
        # page-bearing flows count).
        o = _make_ontology_with_cross_object_flows()
        report = generate_coverage_report([], o)
        self.assertEqual(report["cross_object_flow_coverage"], 0.0)

    def test_coverage_report_by_case_type(self):
        o = _make_ontology_with_cross_object_flows()
        flows = extract_cross_object_flows(o)
        cross = generate_cross_page_cases(flows, [])
        matrix = generate_matrix(derive_user_tasks(None), extract_scenarios(None))
        matrix.extend(cross)
        report = generate_coverage_report(matrix, o)
        self.assertIn("by_case_type", report)
        self.assertIn("matrix", report["by_case_type"])
        self.assertIn("cross_page", report["by_case_type"])
        self.assertEqual(
            report["by_case_type"]["cross_page"], len(cross),
        )

    def test_coverage_report_matrix_case_type_present(self):
        # Matrix cases now carry case_type="matrix".
        cases = generate_matrix(
            derive_user_tasks(None), extract_scenarios(None),
        )
        report = generate_coverage_report(cases, None)
        self.assertEqual(report["by_case_type"].get("matrix"), len(cases))


# ── Part 14: SubTask 2.2 — orchestrator integration ────────────────────────


class TestOrchestratorCrossPage(unittest.TestCase):
    """generate_case_matrix includes cross-page cases."""

    def test_orchestrator_no_cross_flows_no_cross_page_cases(self):
        # Non-existent project → ontology None → no cross_object_flows.
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AZURE_OPENAI_API_KEY", None)
            os.environ.pop("AZURE_OPENAI_ENDPOINT", None)
            with tempfile.TemporaryDirectory() as tmp:
                result = generate_case_matrix(
                    "definitely_not_a_project_xyz",
                    config_dir=tmp, write_manifest=False,
                )
        cross = [c for c in result["cases"] if c["case_type"] == "cross_page"]
        self.assertEqual(len(cross), 0)
        # No cross_object_flow_coverage key absent — it's always present.
        self.assertIn("cross_object_flow_coverage", result["coverage_report"])
        self.assertEqual(result["coverage_report"]["cross_object_flow_coverage"], 0.0)

    def test_orchestrator_with_cross_flows_adds_cross_page_cases(self):
        # Use the fixture ontology by writing it to a temp config dir.
        try:
            import yaml as _yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        o = _make_ontology_with_cross_object_flows()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AZURE_OPENAI_API_KEY", None)
            os.environ.pop("AZURE_OPENAI_ENDPOINT", None)
            with tempfile.TemporaryDirectory() as tmp:
                ont_path = Path(tmp) / "crossproj.ontology.yaml"
                ont_path.write_text(
                    _yaml.safe_dump(o.model_dump(mode="json")),
                    encoding="utf-8",
                )
                result = generate_case_matrix(
                    "crossproj", config_dir=tmp, write_manifest=False,
                )
        cross = [c for c in result["cases"] if c["case_type"] == "cross_page"]
        # 2 page-bearing flows → 2 cross-page cases (rule-based, no LLM key).
        self.assertEqual(len(cross), 2)
        self.assertTrue(all(c["source"] == "rule_based" for c in cross))
        # Coverage: both page-bearing flows covered → 1.0.
        self.assertEqual(
            result["coverage_report"]["cross_object_flow_coverage"], 1.0,
        )
        # Cross-page cases are ADDED to the matrix (matrix cases still present).
        matrix_cases = [c for c in result["cases"] if c["case_type"] == "matrix"]
        self.assertGreater(len(matrix_cases), 0)


# ── Part 15: SubTask 2.2 — smoke test on real testing_coworker ontology ────


class TestRealTestingCoworkerCrossObjectFlows(unittest.TestCase):
    """Smoke test: cross-page cases from the real testing_coworker ontology.

    Verifies SubTask 2.2 generates non-trivial cross-page cases from the
    real ontology.yaml WITHOUT an LLM key (rule-based fallback path).
    """

    @unittest.skipUnless(
        _REAL_ONT.exists(),
        f"testing_coworker.ontology.yaml not found at {_REAL_ONT}",
    )
    def test_real_ontology_cross_page_cases(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AZURE_OPENAI_API_KEY", None)
            os.environ.pop("AZURE_OPENAI_ENDPOINT", None)
            with tempfile.TemporaryDirectory() as tmp:
                result = generate_case_matrix(
                    "testing_coworker",
                    config_dir=str(_REAL_ONT.parent),
                    write_manifest=True,
                )
        cases = result["cases"]
        cross = [c for c in cases if c["case_type"] == "cross_page"]
        # Real ontology has many page-bearing cross_object_flows
        # (route_param / navigation_chain) → cross-page cases MUST exist.
        self.assertGreater(len(cross), 0,
                           "expected cross-page cases from real ontology")
        # All cross-page cases reference a flow_id + carry parent/child entity.
        for c in cross:
            self.assertTrue(c["flow_id"])
            self.assertTrue(c["parent_entity"])
            self.assertTrue(c["child_entity"])
            self.assertEqual(c["case_type"], "cross_page")
            self.assertEqual(c["source"], "rule_based")
        # Coverage report: cross_object_flow_coverage > 0 (page-bearing flows
        # covered) — rule-based path covers all page-bearing flows.
        report = result["coverage_report"]
        self.assertGreater(report["cross_object_flow_coverage"], 0.0)
        self.assertEqual(report["cross_object_flow_coverage"], 1.0)
        self.assertIn("cross_page", report["by_case_type"])
        # Cleanup the manifest so the test is idempotent.
        manifest = Path(result["manifest_path"])
        try:
            manifest.unlink()
        except OSError:
            pass


# ── Part 16: SubTask 2.3 — compute_case_signature ──────────────────────────


class TestComputeCaseSignature(unittest.TestCase):
    """Signature computation for case deduplication."""

    def test_matrix_case_signature_uses_target_url(self):
        # Matrix cases: primary_selector = target_url.
        case = {
            "user_task": "run-pass",
            "scenario": "/home",
            "target_url": "/home",
            "case_type": "matrix",
            "boundary_kind": "normal",
            "source": "rule_based",
        }
        sig = compute_case_signature(case)
        self.assertEqual(sig, ("run-pass", "/home", "/home", "matrix"))

    def test_workflow_case_signature_uses_target_url(self):
        # Workflow cases: primary_selector = target_url (empty for workflows).
        case = {
            "user_task": "workflow",
            "scenario": "login",
            "target_url": "",
            "case_type": "workflow",
            "boundary_kind": "normal",
            "source": "rule_based",
        }
        sig = compute_case_signature(case)
        self.assertEqual(sig, ("workflow", "login", "", "workflow"))

    def test_cross_page_case_signature_uses_flow_id(self):
        # Cross-page cases: primary_selector = flow_id (NOT target_url) —
        # two flows sharing the same child_page still produce distinct
        # signatures since their flow_ids differ.
        case = {
            "user_task": "cross_page",
            "scenario": "Problems",
            "target_url": "Problems",
            "case_type": "cross_page",
            "boundary_kind": "normal",
            "source": "rule_based",
            "flow_id": "batch_to_problems",
        }
        sig = compute_case_signature(case)
        self.assertEqual(
            sig, ("cross_page", "Problems", "batch_to_problems", "cross_page"),
        )

    def test_cross_page_cases_distinct_sigs_for_shared_child_page(self):
        # Two cross-page flows sharing child_page="Problems" → distinct
        # signatures (different flow_id) → NOT duplicates.
        c1 = {
            "user_task": "cross_page", "scenario": "Problems",
            "target_url": "Problems", "case_type": "cross_page",
            "flow_id": "batch_to_problems",
        }
        c2 = {
            "user_task": "cross_page", "scenario": "Problems",
            "target_url": "Problems", "case_type": "cross_page",
            "flow_id": "env_to_problems",
        }
        self.assertNotEqual(compute_case_signature(c1),
                           compute_case_signature(c2))

    def test_signature_is_hashable(self):
        # Signature must be usable as a dict key (hashable tuple).
        case = {"user_task": "a", "scenario": "b", "target_url": "b",
                "case_type": "matrix"}
        sig = compute_case_signature(case)
        d = {sig: 1}
        self.assertEqual(d[sig], 1)

    def test_signature_defaults_for_missing_fields(self):
        # Missing fields default to empty strings + "matrix" case_type.
        sig = compute_case_signature({})
        self.assertEqual(sig, ("", "", "", "matrix"))


# ── Part 17: SubTask 2.3 — deduplicate_cases ────────────────────────────────


class TestDeduplicateCases(unittest.TestCase):
    """Case deduplication + preference rules + stats."""

    def test_no_duplicates_returns_same_count(self):
        cases = [
            {"user_task": "a", "scenario": "/x", "target_url": "/x",
             "case_type": "matrix", "source": "rule_based",
             "boundary_kind": "normal"},
            {"user_task": "b", "scenario": "/x", "target_url": "/x",
             "case_type": "matrix", "source": "rule_based",
             "boundary_kind": "normal"},
        ]
        deduped, stats = deduplicate_cases(cases)
        self.assertEqual(len(deduped), 2)
        self.assertEqual(stats["duplicates_removed"], 0)
        self.assertEqual(stats["total_before_dedup"], 2)
        self.assertEqual(stats["total_after_dedup"], 2)

    def test_empty_list_returns_empty(self):
        deduped, stats = deduplicate_cases([])
        self.assertEqual(deduped, [])
        self.assertEqual(stats["duplicates_removed"], 0)
        self.assertEqual(stats["total_before_dedup"], 0)

    def test_removes_exact_duplicates(self):
        c = {"user_task": "a", "scenario": "/x", "target_url": "/x",
             "case_type": "matrix", "source": "rule_based",
             "boundary_kind": "normal"}
        deduped, stats = deduplicate_cases([dict(c), dict(c), dict(c)])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(stats["duplicates_removed"], 2)

    def test_prefers_rule_based_over_llm_enhanced(self):
        # Same signature; one rule_based, one llm_enhanced → keep rule_based.
        rule = {"user_task": "a", "scenario": "/x", "target_url": "/x",
                "case_type": "matrix", "source": "rule_based",
                "boundary_kind": "normal", "case_id": "RULE"}
        llm = {"user_task": "a", "scenario": "/x", "target_url": "/x",
               "case_type": "matrix", "source": "llm_enhanced",
               "boundary_kind": "normal", "case_id": "LLM"}
        deduped, stats = deduplicate_cases([rule, llm])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["case_id"], "RULE")
        self.assertEqual(deduped[0]["source"], "rule_based")
        self.assertEqual(stats["duplicates_removed"], 1)

    def test_prefers_rule_based_regardless_of_order(self):
        # Order shouldn't matter: rule_based wins whether it's first or last.
        rule = {"user_task": "a", "scenario": "/x", "target_url": "/x",
                "case_type": "matrix", "source": "rule_based",
                "boundary_kind": "normal", "case_id": "RULE"}
        llm = {"user_task": "a", "scenario": "/x", "target_url": "/x",
               "case_type": "matrix", "source": "llm_enhanced",
               "boundary_kind": "normal", "case_id": "LLM"}
        # LLM first, rule second.
        deduped, _ = deduplicate_cases([llm, rule])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["case_id"], "RULE")

    def test_prefers_non_boundary_over_boundary(self):
        # Same signature + same source (both rule_based); one normal, one
        # boundary → keep the non-boundary (normal) case.
        normal = {"user_task": "a", "scenario": "/x", "target_url": "/x",
                  "case_type": "matrix", "source": "rule_based",
                  "boundary_kind": "normal", "case_id": "NORMAL"}
        boundary = {"user_task": "a", "scenario": "/x", "target_url": "/x",
                    "case_type": "matrix", "source": "rule_based",
                    "boundary_kind": "empty_input", "case_id": "BOUND"}
        deduped, _ = deduplicate_cases([normal, boundary])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["case_id"], "NORMAL")
        self.assertEqual(deduped[0]["boundary_kind"], "normal")

    def test_rule_based_boundary_preferred_over_llm_normal(self):
        # source preference (rule_based) outranks boundary_kind preference
        # (non-boundary). Rule-based boundary wins over LLM normal.
        rule_b = {"user_task": "a", "scenario": "/x", "target_url": "/x",
                  "case_type": "matrix", "source": "rule_based",
                  "boundary_kind": "empty_input", "case_id": "RULE_B"}
        llm_n = {"user_task": "a", "scenario": "/x", "target_url": "/x",
                 "case_type": "matrix", "source": "llm_enhanced",
                 "boundary_kind": "normal", "case_id": "LLM_N"}
        deduped, _ = deduplicate_cases([rule_b, llm_n])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["case_id"], "RULE_B")
        self.assertEqual(deduped[0]["source"], "rule_based")

    def test_different_boundary_kinds_at_same_axis_collapse(self):
        # The signature is (user_task, scenario, primary_selector,
        # case_type) WITHOUT boundary_kind. So 3 boundary cases at the
        # same (user_task, scenario, target_url, matrix) + 1 matrix case
        # all share the same signature → collapse to 1 (matrix wins by
        # the non-boundary preference).
        matrix = {"user_task": "a", "scenario": "/x", "target_url": "/x",
                  "case_type": "matrix", "source": "rule_based",
                  "boundary_kind": "normal", "case_id": "M"}
        b1 = {"user_task": "a", "scenario": "/x", "target_url": "/x",
              "case_type": "matrix", "source": "rule_based",
              "boundary_kind": "empty_input", "case_id": "B1"}
        b2 = {"user_task": "a", "scenario": "/x", "target_url": "/x",
              "case_type": "matrix", "source": "rule_based",
              "boundary_kind": "abnormal_value", "case_id": "B2"}
        b3 = {"user_task": "a", "scenario": "/x", "target_url": "/x",
              "case_type": "matrix", "source": "rule_based",
              "boundary_kind": "permission_denied", "case_id": "B3"}
        deduped, stats = deduplicate_cases([matrix, b1, b2, b3])
        # All 4 share the same signature → collapse to 1.
        self.assertEqual(len(deduped), 1)
        # Matrix case (non-boundary) wins.
        self.assertEqual(deduped[0]["case_id"], "M")
        self.assertEqual(stats["duplicates_removed"], 3)
        self.assertEqual(stats["duplicates_removed_by_case_type"].get("matrix"), 3)

    def test_cross_page_cases_not_collapsed_by_shared_child_page(self):
        # Two cross-page cases sharing child_page but with different
        # flow_ids → distinct signatures → NOT collapsed.
        c1 = {"user_task": "cross_page", "scenario": "Problems",
              "target_url": "Problems", "case_type": "cross_page",
              "source": "rule_based", "boundary_kind": "normal",
              "flow_id": "batch_to_problems", "case_id": "CP1"}
        c2 = {"user_task": "cross_page", "scenario": "Problems",
              "target_url": "Problems", "case_type": "cross_page",
              "source": "rule_based", "boundary_kind": "normal",
              "flow_id": "env_to_problems", "case_id": "CP2"}
        deduped, stats = deduplicate_cases([c1, c2])
        self.assertEqual(len(deduped), 2)
        self.assertEqual(stats["duplicates_removed"], 0)

    def test_cross_page_llm_duplicate_of_rule_based_is_removed(self):
        # LLM cross-page case duplicating a rule-based one (same flow_id)
        # → keep rule-based.
        rule = {"user_task": "cross_page", "scenario": "P",
                "target_url": "P", "case_type": "cross_page",
                "source": "rule_based", "boundary_kind": "normal",
                "flow_id": "f1", "case_id": "RULE_CP"}
        llm = {"user_task": "cross_page", "scenario": "P",
               "target_url": "P", "case_type": "cross_page",
               "source": "llm_enhanced", "boundary_kind": "normal",
               "flow_id": "f1", "case_id": "LLM_CP"}
        deduped, _ = deduplicate_cases([rule, llm])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["case_id"], "RULE_CP")
        self.assertEqual(deduped[0]["source"], "rule_based")

    def test_does_not_mutate_input(self):
        # deduplicate_cases must NOT mutate the input list.
        c1 = {"user_task": "a", "scenario": "/x", "target_url": "/x",
              "case_type": "matrix", "source": "rule_based",
              "boundary_kind": "normal"}
        c2 = {"user_task": "a", "scenario": "/x", "target_url": "/x",
              "case_type": "matrix", "source": "rule_based",
              "boundary_kind": "normal"}
        original = [c1, c2]
        original_len = len(original)
        deduplicate_cases(original)
        self.assertEqual(len(original), original_len)
        # The dicts inside are unchanged too.
        self.assertEqual(c1["user_task"], "a")

    def test_preserves_first_occurrence_order(self):
        # When no preference applies (same source + same boundary_kind),
        # the FIRST occurrence in input order is kept.
        c1 = {"user_task": "a", "scenario": "/x", "target_url": "/x",
              "case_type": "matrix", "source": "rule_based",
              "boundary_kind": "normal", "case_id": "FIRST"}
        c2 = {"user_task": "a", "scenario": "/x", "target_url": "/x",
              "case_type": "matrix", "source": "rule_based",
              "boundary_kind": "normal", "case_id": "SECOND"}
        deduped, _ = deduplicate_cases([c1, c2])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["case_id"], "FIRST")

    def test_stats_by_case_type_breakdown(self):
        # Mix of matrix duplicates + cross_page duplicates → by_case_type
        # breakdown reports each case_type's removed count.
        m1 = {"user_task": "a", "scenario": "/x", "target_url": "/x",
              "case_type": "matrix", "source": "rule_based",
              "boundary_kind": "normal"}
        m2 = dict(m1)  # duplicate matrix case
        cp1 = {"user_task": "cross_page", "scenario": "P",
               "target_url": "P", "case_type": "cross_page",
               "source": "rule_based", "boundary_kind": "normal",
               "flow_id": "f1"}
        cp2 = {"user_task": "cross_page", "scenario": "P",
               "target_url": "P", "case_type": "cross_page",
               "source": "llm_enhanced", "boundary_kind": "normal",
               "flow_id": "f1"}  # duplicate cross_page case
        _, stats = deduplicate_cases([m1, m2, cp1, cp2])
        self.assertEqual(stats["duplicates_removed"], 2)
        by_type = stats["duplicates_removed_by_case_type"]
        self.assertEqual(by_type.get("matrix"), 1)
        self.assertEqual(by_type.get("cross_page"), 1)

    def test_real_matrix_dedup_collapses_boundary_cases(self):
        # Real-world behaviour: rule-based boundary cases are generated
        # at the FIRST scenario, which is also a matrix case → they share
        # the signature with the matrix case → collapse.
        uts = [{"task_type": "run-pass",
                "expected_steps": ["s1"], "expected_entities": []}]
        scenarios = [{"target_url": "/home"}, {"target_url": "/library"}]
        matrix = generate_matrix(uts, scenarios)  # 2 matrix cases
        boundary = generate_rule_based_boundary_cases(uts, scenarios)  # 3
        all_cases = matrix + boundary  # 5 cases
        deduped, stats = deduplicate_cases(all_cases)
        # Boundary cases are at /home (first scenario) → same signature
        # as the matrix case at (run-pass, /home, /home, matrix) → collapse.
        # The matrix case at /library is unique → survives.
        self.assertEqual(len(deduped), 2)
        self.assertEqual(stats["duplicates_removed"], 3)
        self.assertEqual(
            stats["duplicates_removed_by_case_type"].get("matrix"), 3,
        )
        # No boundary_kind survives (only normal matrix cases remain).
        boundary_kinds = {c["boundary_kind"] for c in deduped}
        self.assertEqual(boundary_kinds, {"normal"})


# ── Part 18: SubTask 2.3 — coverage report with dedup_stats ────────────────


class TestCoverageReportDedupStats(unittest.TestCase):

    def test_coverage_report_includes_dedup_stats_when_provided(self):
        cases = generate_matrix(
            derive_user_tasks(None), extract_scenarios(None),
        )
        stats = {
            "total_before_dedup": 100,
            "total_after_dedup": 80,
            "duplicates_removed": 20,
            "duplicates_removed_by_case_type": {"matrix": 20},
        }
        report = generate_coverage_report(cases, None, dedup_stats=stats)
        self.assertIn("dedup_stats", report)
        self.assertEqual(report["dedup_stats"]["duplicates_removed"], 20)
        self.assertEqual(
            report["dedup_stats"]["total_before_dedup"], 100,
        )
        self.assertEqual(
            report["dedup_stats"]["duplicates_removed_by_case_type"],
            {"matrix": 20},
        )

    def test_coverage_report_omits_dedup_stats_by_default(self):
        # Backward compat: when dedup_stats is None, the report does NOT
        # include the dedup_stats key (existing callers are unaffected).
        cases = generate_matrix(
            derive_user_tasks(None), extract_scenarios(None),
        )
        report = generate_coverage_report(cases, None)
        self.assertNotIn("dedup_stats", report)

    def test_coverage_report_with_real_dedup_stats(self):
        # End-to-end: generate matrix + boundary cases → dedup → report
        # carries the dedup_stats.
        uts = derive_user_tasks(None)
        scenarios = extract_scenarios(None)
        matrix = generate_matrix(uts, scenarios)
        boundary = generate_rule_based_boundary_cases(uts, scenarios)
        all_cases = matrix + boundary
        deduped, stats = deduplicate_cases(all_cases)
        report = generate_coverage_report(deduped, None, dedup_stats=stats)
        self.assertIn("dedup_stats", report)
        self.assertEqual(
            report["dedup_stats"]["total_after_dedup"], len(deduped),
        )
        self.assertEqual(
            report["dedup_stats"]["total_before_dedup"], len(all_cases),
        )
        # Sanity: total_cases in report == deduped count.
        self.assertEqual(report["total_cases"], len(deduped))


# ── Part 19: SubTask 2.3 — orchestrator integration ────────────────────────


class TestOrchestratorDedup(unittest.TestCase):
    """generate_case_matrix calls deduplicate_cases + embeds dedup_stats."""

    def test_orchestrator_includes_dedup_stats_in_report(self):
        # Non-existent project → ontology None → 4 user_tasks × 4 scenarios
        # matrix + 12 boundary cases (collapse to 0) → dedup_stats present.
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AZURE_OPENAI_API_KEY", None)
            os.environ.pop("AZURE_OPENAI_ENDPOINT", None)
            with tempfile.TemporaryDirectory() as tmp:
                result = generate_case_matrix(
                    "definitely_not_a_project_xyz",
                    config_dir=tmp, write_manifest=False,
                )
        report = result["coverage_report"]
        self.assertIn("dedup_stats", report)
        stats = report["dedup_stats"]
        self.assertEqual(stats["total_before_dedup"], stats["total_after_dedup"] + stats["duplicates_removed"])
        # Boundary cases collapse into matrix cases at /home. The exact
        # count depends on LLM availability: ≥12 rule-based (4 tasks × 3
        # kinds) + up to 12 more llm_enhanced when a key is configured
        # (both marked case_type="matrix", both collapse the same way).
        self.assertGreaterEqual(stats["duplicates_removed"], 12)
        self.assertEqual(stats["total_after_dedup"], len(result["cases"]))
        self.assertGreater(stats["duplicates_removed"], 0)
        # by_case_type breakdown reports the matrix duplicates.
        self.assertIn("matrix", stats["duplicates_removed_by_case_type"])

    def test_orchestrator_total_cases_matches_deduped(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AZURE_OPENAI_API_KEY", None)
            os.environ.pop("AZURE_OPENAI_ENDPOINT", None)
            with tempfile.TemporaryDirectory() as tmp:
                result = generate_case_matrix(
                    "definitely_not_a_project_xyz",
                    config_dir=tmp, write_manifest=False,
                )
        self.assertEqual(
            result["coverage_report"]["total_cases"],
            len(result["cases"]),
        )
        self.assertEqual(
            result["coverage_report"]["dedup_stats"]["total_after_dedup"],
            len(result["cases"]),
        )


# ── Part 20: SubTask 2.3 — smoke test on real testing_coworker ontology ────


class TestRealTestingCoworkerDedup(unittest.TestCase):
    """Smoke test: dedup stats from the real testing_coworker ontology.

    Verifies SubTask 2.3 removes non-trivial duplicates from the real
    ontology.yaml's matrix output WITHOUT an LLM key (rule-based path).
    """

    @unittest.skipUnless(
        _REAL_ONT.exists(),
        f"testing_coworker.ontology.yaml not found at {_REAL_ONT}",
    )
    def test_real_ontology_dedup_stats(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AZURE_OPENAI_API_KEY", None)
            os.environ.pop("AZURE_OPENAI_ENDPOINT", None)
            with tempfile.TemporaryDirectory() as tmp:
                result = generate_case_matrix(
                    "testing_coworker",
                    config_dir=str(_REAL_ONT.parent),
                    write_manifest=True,
                )
        cases = result["cases"]
        report = result["coverage_report"]
        self.assertIn("dedup_stats", report)
        stats = report["dedup_stats"]
        # Dedup MUST have removed cases (boundary cases collapse into
        # matrix cases at the first scenario).
        self.assertGreater(stats["duplicates_removed"], 0,
                           "expected dedup to remove cases from real ontology")
        self.assertEqual(stats["total_after_dedup"], len(cases))
        # All surviving cases are rule_based (no LLM key).
        self.assertTrue(all(c["source"] == "rule_based" for c in cases))
        # Cleanup the manifest so the test is idempotent.
        manifest = Path(result["manifest_path"])
        try:
            manifest.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    unittest.main()
