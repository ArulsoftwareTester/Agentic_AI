"""Unit tests for B7 — Workflow Templates / Executors (Task 3.2).

Verifies the four B7 deliverables per spec §3 (ontology-combat-map-breakpoint-closure):

  1. ``WorkflowTemplate`` (ontology_schema.py) carries the spec's
     ``id`` / ``steps`` / ``required_data`` / ``expected_outcome``
     quartet (added in B7; backward compatible — legacy fields remain).
  2. ``Executor`` (ontology_schema.py) carries the spec's
     ``action_type`` / ``required_fields`` / ``produces_fields`` trio
     (added in B7; backward compatible — legacy fields remain).
  3. ``ExecutorContract`` (ontology_schema.py) is a NEW B7 model with
     ``action_type`` / ``required_fields`` / ``produces_fields`` /
     ``description``; ``Ontology.executor_contracts`` is a NEW B7 field.
  4. testing_coworker.ontology.yaml is populated with 3 core
     workflow_templates (login / form_submit / table_filter) carrying
     the spec's quartet.
  5. ``DomainO`` (case_matrix_generators.py) consumes
     workflow_templates and emits one workflow-coverage case per
     template — each step in the template's ``steps`` list becomes a
     case step, and ``required_data`` surfaces as the case's
     intent_hint value list. ``DomainO`` is registered in
     ``DOMAIN_GENERATORS``.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._05_ontology.test_b7_workflow_templates -v

Or as a standalone script::

    python scripts/semantic_harness/_05_ontology/test_b7_workflow_templates.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    Executor,
    ExecutorContract,
    Ontology,
    WorkflowKind,
    WorkflowParameter,
    WorkflowTemplate,
)
from semantic_harness._60_generator.case_matrix_generators import (  # noqa: E402
    DOMAIN_GENERATORS,
    DomainO,
    _load_workflow_templates,
)


# ── Part 1: WorkflowTemplate B7 fields ──────────────────────────────────────


class TestWorkflowTemplateB7Fields(unittest.TestCase):
    """WorkflowTemplate carries the spec's id/steps/required_data/expected_outcome."""

    def test_b7_fields_default_empty(self):
        """WorkflowTemplate constructed minimally has all B7 fields empty."""
        w = WorkflowTemplate(name="login", kind=WorkflowKind.LOGIN)
        self.assertEqual(w.id, "")
        self.assertEqual(w.steps, [])
        self.assertEqual(w.required_data, [])
        self.assertEqual(w.expected_outcome, "")

    def test_b7_fields_roundtrip_preserved(self):
        """model_dump → model_validate roundtrip preserves the four B7 fields."""
        w = WorkflowTemplate(
            name="User Login",
            kind=WorkflowKind.LOGIN,
            id="login",
            steps=["navigate_to_login", "fill_credentials",
                   "click_submit", "verify_redirect"],
            required_data=["username", "password"],
            expected_outcome="redirected to home page",
        )
        dumped = w.model_dump(mode="json")
        self.assertEqual(dumped["id"], "login")
        self.assertEqual(dumped["steps"], ["navigate_to_login",
                                           "fill_credentials",
                                           "click_submit",
                                           "verify_redirect"])
        self.assertEqual(dumped["required_data"], ["username", "password"])
        self.assertEqual(dumped["expected_outcome"], "redirected to home page")

        restored = WorkflowTemplate.model_validate(dumped)
        self.assertEqual(restored, w)
        self.assertEqual(restored.id, "login")
        self.assertEqual(restored.expected_outcome, "redirected to home page")

    def test_b7_fields_coexist_with_legacy_fields(self):
        """B7 fields coexist with legacy name/kind/parameters/applies_to_flows."""
        w = WorkflowTemplate(
            name="standard_login",
            kind=WorkflowKind.LOGIN,
            parameters=[
                WorkflowParameter(name="username", description="user"),
                WorkflowParameter(name="password", description="pass"),
            ],
            applies_to_flows=["UserAuth"],
            description="Standard login workflow",
            # B7 fields
            id="login",
            steps=["navigate_to_login", "fill_credentials",
                   "click_submit", "verify_redirect"],
            required_data=["username", "password"],
            expected_outcome="redirected to home page",
        )
        # Legacy fields still present
        self.assertEqual(w.name, "standard_login")
        self.assertEqual(w.kind, WorkflowKind.LOGIN)
        self.assertEqual(len(w.parameters), 2)
        self.assertEqual(w.applies_to_flows, ["UserAuth"])
        self.assertEqual(w.description, "Standard login workflow")
        # B7 fields present
        self.assertEqual(w.id, "login")
        self.assertEqual(len(w.steps), 4)
        self.assertEqual(w.required_data, ["username", "password"])
        self.assertEqual(w.expected_outcome, "redirected to home page")

    def test_b7_fields_independent_default_per_instance(self):
        """default_factory=list yields a fresh list per instance (no shared alias)."""
        a = WorkflowTemplate(name="a", kind=WorkflowKind.LOGIN)
        b = WorkflowTemplate(name="b", kind=WorkflowKind.LOGIN)
        a.steps.append("step1")
        a.required_data.append("data1")
        self.assertEqual(b.steps, [])
        self.assertEqual(b.required_data, [])

    def test_legacy_ontology_without_b7_fields_loads_clean(self):
        """A legacy ontology dict without B7 fields deserializes without error.

        Zero regression: ontology.yaml files authored before B7 still load.
        """
        ont = Ontology.model_validate({
            "project": "demo",
            "workflow_templates": [
                {"name": "login", "kind": "login"},
            ],
        })
        w = ont.workflow_templates[0]
        self.assertEqual(w.name, "login")
        self.assertEqual(w.id, "")
        self.assertEqual(w.steps, [])
        self.assertEqual(w.required_data, [])
        self.assertEqual(w.expected_outcome, "")


# ── Part 2: Executor B7 fields ─────────────────────────────────────────────


class TestExecutorB7Fields(unittest.TestCase):
    """Executor carries the spec's action_type/required_fields/produces_fields."""

    def test_b7_fields_default_empty(self):
        """Executor constructed minimally has all B7 fields empty."""
        e = Executor(name="login_executor")
        self.assertEqual(e.action_type, "")
        self.assertEqual(e.required_fields, [])
        self.assertEqual(e.produces_fields, [])

    def test_b7_fields_roundtrip_preserved(self):
        """model_dump → model_validate roundtrip preserves the B7 trio."""
        e = Executor(
            name="login_executor",
            action_type="click_submit",
            required_fields=["username", "password"],
            produces_fields=["auth_token", "user_id"],
        )
        dumped = e.model_dump(mode="json")
        self.assertEqual(dumped["action_type"], "click_submit")
        self.assertEqual(dumped["required_fields"], ["username", "password"])
        self.assertEqual(dumped["produces_fields"], ["auth_token", "user_id"])

        restored = Executor.model_validate(dumped)
        self.assertEqual(restored, e)
        self.assertEqual(restored.action_type, "click_submit")
        self.assertEqual(restored.produces_fields, ["auth_token", "user_id"])

    def test_b7_fields_coexist_with_legacy_bindings(self):
        """B7 fields coexist with legacy name/bindings/description."""
        e = Executor(
            name="login_executor",
            bindings=[],  # legacy bindings still accepted
            description="Login executor",
            action_type="click_submit",
            required_fields=["username", "password"],
            produces_fields=["auth_token"],
        )
        self.assertEqual(e.name, "login_executor")
        self.assertEqual(e.bindings, [])
        self.assertEqual(e.description, "Login executor")
        self.assertEqual(e.action_type, "click_submit")
        self.assertEqual(e.required_fields, ["username", "password"])
        self.assertEqual(e.produces_fields, ["auth_token"])


# ── Part 3: ExecutorContract model ──────────────────────────────────────────


class TestExecutorContractModel(unittest.TestCase):
    """ExecutorContract is a NEW B7 model with action_type/required/produces."""

    def test_executor_contract_required_fields_present(self):
        """ExecutorContract has action_type (required) + required/produces."""
        c = ExecutorContract(action_type="click_submit")
        self.assertEqual(c.action_type, "click_submit")
        self.assertEqual(c.required_fields, [])
        self.assertEqual(c.produces_fields, [])
        self.assertIsNone(c.description)

    def test_executor_contract_full_construction(self):
        """ExecutorContract accepts all spec fields."""
        c = ExecutorContract(
            action_type="fill_form_submit",
            required_fields=["form_data"],
            produces_fields=["saved_entity_id"],
            description="Form submit contract",
        )
        self.assertEqual(c.action_type, "fill_form_submit")
        self.assertEqual(c.required_fields, ["form_data"])
        self.assertEqual(c.produces_fields, ["saved_entity_id"])
        self.assertEqual(c.description, "Form submit contract")

    def test_executor_contract_roundtrip(self):
        """model_dump → model_validate roundtrip preserves the contract."""
        c = ExecutorContract(
            action_type="click_submit",
            required_fields=["username", "password"],
            produces_fields=["auth_token"],
        )
        dumped = c.model_dump(mode="json")
        restored = ExecutorContract.model_validate(dumped)
        self.assertEqual(restored, c)
        self.assertEqual(restored.required_fields, ["username", "password"])

    def test_executor_contract_action_type_required(self):
        """action_type is required — construction without it raises."""
        with self.assertRaises(Exception):
            ExecutorContract()


# ── Part 4: Ontology.executor_contracts + helpers ──────────────────────────


class TestOntologyB7Helpers(unittest.TestCase):
    """Ontology.executor_contracts field + workflow_by_id/contract_for_action_type."""

    def test_ontology_executor_contracts_default_empty(self):
        """Ontology constructed without executor_contracts has empty list."""
        ont = Ontology(project="demo")
        self.assertEqual(ont.executor_contracts, [])

    def test_ontology_with_executor_contracts_roundtrip(self):
        """Ontology with executor_contracts roundtrips correctly."""
        ont = Ontology(
            project="demo",
            executors=[
                Executor(name="login_executor", action_type="click_submit"),
            ],
            executor_contracts=[
                ExecutorContract(
                    action_type="click_submit",
                    required_fields=["username", "password"],
                    produces_fields=["auth_token"],
                ),
            ],
        )
        dumped = ont.model_dump(mode="json")
        self.assertEqual(len(dumped["executor_contracts"]), 1)
        self.assertEqual(
            dumped["executor_contracts"][0]["required_fields"],
            ["username", "password"],
        )
        restored = Ontology.model_validate(dumped)
        self.assertEqual(len(restored.executor_contracts), 1)
        self.assertEqual(
            restored.executor_contracts[0].action_type, "click_submit"
        )

    def test_workflow_by_id_returns_matching_template(self):
        """workflow_by_id looks up by the B7 id field."""
        ont = Ontology(
            project="demo",
            workflow_templates=[
                WorkflowTemplate(
                    name="User Login", kind=WorkflowKind.LOGIN, id="login",
                ),
                WorkflowTemplate(
                    name="Form Submit", kind=WorkflowKind.FORM_SUBMIT,
                    id="form_submit",
                ),
            ],
        )
        login = ont.workflow_by_id("login")
        self.assertIsNotNone(login)
        self.assertEqual(login.name, "User Login")
        form = ont.workflow_by_id("form_submit")
        self.assertIsNotNone(form)
        self.assertEqual(form.name, "Form Submit")

    def test_workflow_by_id_returns_none_when_missing(self):
        """workflow_by_id returns None when no template carries that id."""
        ont = Ontology(
            project="demo",
            workflow_templates=[
                WorkflowTemplate(name="x", kind=WorkflowKind.LOGIN, id="x"),
            ],
        )
        self.assertIsNone(ont.workflow_by_id("nonexistent"))
        # Empty id never matches (defensive — legacy templates have id="")
        self.assertIsNone(ont.workflow_by_id(""))

    def test_executor_contract_for_action_type_returns_match(self):
        """executor_contract_for_action_type looks up by action_type."""
        ont = Ontology(
            project="demo",
            executor_contracts=[
                ExecutorContract(action_type="click_submit",
                                 required_fields=["username"]),
                ExecutorContract(action_type="fill_form",
                                 required_fields=["form_data"]),
            ],
        )
        c = ont.executor_contract_for_action_type("click_submit")
        self.assertIsNotNone(c)
        self.assertEqual(c.required_fields, ["username"])
        # Unknown action_type → None
        self.assertIsNone(ont.executor_contract_for_action_type("unknown"))


# ── Part 5: testing_coworker.ontology.yaml population ──────────────────────


_CMP_ROOT = Path(__file__).resolve().parents[3]
_ONTOLOGY_YAML = _CMP_ROOT / "config" / "scan_profiles" / "testing_coworker.ontology.yaml"


class TestTestingCoworkerOntologyWorkflowTemplates(unittest.TestCase):
    """testing_coworker.ontology.yaml is populated with 3 core workflow_templates."""

    def test_yaml_file_exists(self):
        """The canonical ontology.yaml file exists."""
        self.assertTrue(_ONTOLOGY_YAML.is_file(),
                        f"ontology.yaml missing at {_ONTOLOGY_YAML}")

    def _load_ontology(self) -> Ontology:
        """Load the canonical testing_coworker ontology.yaml into Ontology."""
        import yaml
        raw = yaml.safe_load(_ONTOLOGY_YAML.read_text(encoding="utf-8"))
        return Ontology.model_validate(raw)

    def test_three_workflow_templates_loaded(self):
        """The ontology loads 3 workflow_templates (login/form_submit/table_filter)."""
        ont = self._load_ontology()
        self.assertEqual(len(ont.workflow_templates), 3)
        ids = {w.id for w in ont.workflow_templates}
        self.assertEqual(ids, {"login", "form_submit", "table_filter"})

    def test_login_template_carries_spec_quartet(self):
        """The login template carries id/steps/required_data/expected_outcome."""
        ont = self._load_ontology()
        login = ont.workflow_by_id("login")
        self.assertIsNotNone(login)
        self.assertEqual(login.name, "User Login")
        self.assertEqual(login.kind, WorkflowKind.LOGIN)
        self.assertEqual(login.steps, [
            "navigate_to_login", "fill_credentials",
            "click_submit", "verify_redirect",
        ])
        self.assertEqual(login.required_data, ["username", "password"])
        self.assertEqual(login.expected_outcome, "redirected to home page")

    def test_form_submit_template_carries_spec_quartet(self):
        """The form_submit template carries the spec quartet."""
        ont = self._load_ontology()
        fs = ont.workflow_by_id("form_submit")
        self.assertIsNotNone(fs)
        self.assertEqual(fs.name, "Form Submit")
        self.assertEqual(fs.kind, WorkflowKind.FORM_SUBMIT)
        self.assertEqual(fs.steps, ["fill_form", "click_save",
                                    "verify_success_toast"])
        self.assertEqual(fs.required_data, ["form_data"])
        self.assertEqual(fs.expected_outcome, "success toast displayed")

    def test_table_filter_template_carries_spec_quartet(self):
        """The table_filter template carries the spec quartet."""
        ont = self._load_ontology()
        tf = ont.workflow_by_id("table_filter")
        self.assertIsNotNone(tf)
        self.assertEqual(tf.name, "Table Filter")
        self.assertEqual(tf.kind, WorkflowKind.TABLE_FILTER)
        self.assertEqual(tf.steps, ["enter_filter_text",
                                    "verify_filtered_results"])
        self.assertEqual(tf.required_data, ["filter_keyword"])
        self.assertEqual(tf.expected_outcome, "table shows only matching rows")


# ── Part 6: DomainO consumes workflow_templates ────────────────────────────


class TestDomainOConsumesWorkflowTemplates(unittest.TestCase):
    """DomainO reads workflow_templates and emits one coverage case per template."""

    def setUp(self):
        self.gen = DomainO()

    def test_domain_o_registered_in_domain_generators(self):
        """DomainO is in the DOMAIN_GENERATORS list (auto-consumed by pipeline)."""
        self.assertIn(DomainO, DOMAIN_GENERATORS)

    def test_load_workflow_templates_returns_three(self):
        """_load_workflow_templates returns the 3 templates from the YAML."""
        templates = _load_workflow_templates()
        self.assertEqual(len(templates), 3)
        ids = {t.get("id") for t in templates}
        self.assertEqual(ids, {"login", "form_submit", "table_filter"})

    def test_generate_emits_one_case_per_template(self):
        """DomainO.generate() returns 3 cases (one per template)."""
        cases = self.gen.generate()
        self.assertEqual(len(cases), 3)
        case_ids = {c["case_id"] for c in cases}
        self.assertEqual(case_ids, {"O-login", "O-form_submit", "O-table_filter"})

    def test_login_case_has_four_steps_matching_template(self):
        """The login case has 4 steps matching the template's steps list."""
        cases = self.gen.generate()
        login_case = next(c for c in cases if c["case_id"] == "O-login")
        self.assertEqual(len(login_case["steps"]), 4)
        # Step numbers must be contiguous starting at 1
        self.assertEqual([s["step_no"] for s in login_case["steps"]],
                         [1, 2, 3, 4])
        # First step is the navigate step (login → Account page)
        first_action = login_case["steps"][0]["action"]
        # The navigate step must NOT be the generic "Navigate to {page} page"
        # fallback (it would be filtered by _has_unreachable_nav_step). It
        # must be a real "Click header menu 'X'" step OR at minimum not
        # match the "Navigate to X page" pattern.
        self.assertFalse(
            first_action.startswith("Navigate to ") and first_action.endswith(" page"),
            f"login nav step must use real nav menu click, got: {first_action!r}",
        )

    def test_login_case_required_data_surfaces_in_intent_hint(self):
        """required_data surfaces as intent_hint value list on each workflow step.

        The navigate step (built via _build_navigate_step) uses its own
        intent_hint structure (target.type='menu_item', wait_navigation),
        so required_data surfaces on the non-navigate workflow steps —
        the fill / click / verify phases where the executor needs the
        injected fixtures.
        """
        cases = self.gen.generate()
        login_case = next(c for c in cases if c["case_id"] == "O-login")
        workflow_steps = [
            s for s in login_case["steps"]
            if not s["action"].lower().startswith("click header menu")
        ]
        self.assertTrue(workflow_steps, "login case must have non-navigate steps")
        for step in workflow_steps:
            value = step.get("intent_hint", {}).get("value", [])
            self.assertEqual(value, ["username", "password"],
                             f"step {step['step_no']} value mismatch: {value}")

    def test_login_case_expected_outcome_carried_to_verify_step(self):
        """expected_outcome surfaces as the verify step's expectation."""
        cases = self.gen.generate()
        login_case = next(c for c in cases if c["case_id"] == "O-login")
        # The last step is 'verify_redirect' — its expectation carries the
        # template's expected_outcome.
        verify_steps = [s for s in login_case["steps"]
                        if s["action"].lower().startswith("verify")]
        self.assertTrue(verify_steps, "login case must have at least one verify step")
        self.assertEqual(
            verify_steps[-1]["expectation"], "redirected to home page"
        )

    def test_table_filter_case_two_steps_matching_template(self):
        """The table_filter case has 2 steps matching the template's steps list."""
        cases = self.gen.generate()
        tf_case = next(c for c in cases if c["case_id"] == "O-table_filter")
        self.assertEqual(len(tf_case["steps"]), 2)
        self.assertEqual([s["step_no"] for s in tf_case["steps"]], [1, 2])
        # The filter_keyword surfaces as the intent_hint value
        for step in tf_case["steps"]:
            self.assertEqual(step.get("intent_hint", {}).get("value", []),
                             ["filter_keyword"])

    def test_form_submit_case_three_steps_matching_template(self):
        """The form_submit case has 3 steps matching the template's steps list."""
        cases = self.gen.generate()
        fs_case = next(c for c in cases if c["case_id"] == "O-form_submit")
        self.assertEqual(len(fs_case["steps"]), 3)
        self.assertEqual([s["step_no"] for s in fs_case["steps"]], [1, 2, 3])
        # form_data surfaces as the intent_hint value
        for step in fs_case["steps"]:
            self.assertEqual(step.get("intent_hint", {}).get("value", []),
                             ["form_data"])

    def test_cases_carry_domain_metadata(self):
        """Each case carries the standard domain metadata (domain_id='O')."""
        cases = self.gen.generate()
        for case in cases:
            self.assertEqual(case["domain_id"], "O")
            self.assertEqual(case["domain_name"], "Workflow Templates")
            self.assertIn("page_name", case)
            self.assertIn("template_type", case)
            self.assertIn("description", case)
            self.assertIn("steps", case)

    def test_generate_returns_empty_when_yaml_missing(self):
        """DomainO.generate() returns [] when the ontology.yaml is missing.

        Defensive: the loader returns [] on FileNotFoundError, and
        DomainO.generate() returns [] when no templates are loaded
        (legacy behavior — no workflow_templates → no cases).
        """
        # Monkey-patch the loader to simulate a missing YAML.
        import semantic_harness._60_generator.case_matrix_generators as cmg
        original = cmg._load_workflow_templates
        cmg._load_workflow_templates = lambda: []
        try:
            cases = self.gen.generate()
        finally:
            cmg._load_workflow_templates = original
        self.assertEqual(cases, [])

    def test_case_id_deduplicated_when_duplicate_workflow_ids(self):
        """Duplicate workflow_ids produce deduped case_ids (suffix -2, -3, ...)."""
        # Build a template list with a duplicate id
        tmpl = {
            "id": "dup_id", "name": "Dup", "kind": "login",
            "steps": ["navigate_to_login", "fill_credentials"],
            "required_data": ["username"], "expected_outcome": "ok",
        }
        seen_ids: set = set()
        case_id_1 = self.gen._make_case_id("dup_id", seen_ids)
        case_id_2 = self.gen._make_case_id("dup_id", seen_ids)
        self.assertEqual(case_id_1, "O-dup_id")
        self.assertEqual(case_id_2, "O-dup_id-2")


if __name__ == "__main__":
    unittest.main()
