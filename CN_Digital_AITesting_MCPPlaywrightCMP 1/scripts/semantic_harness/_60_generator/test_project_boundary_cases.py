"""Unit tests for project-agnostic boundary case generation (P-Fix-F3).

Covers the 2026-09-02 gap: boundary tests were ONLY generated for
testing_coworker via ``--scale large`` (hardcoded platform scenarios).
``generate_project_boundary_cases`` derives the scenario axis from the
PROJECT's own element_registry.json so external SUT projects (DealForce)
get evidence-based boundary cases too.

Tests (all against a synthetic temp harness dir — no real project data):
  1. URL navigation fallback when the page has no nav menu entry.
  2. Menu-click navigation preferred when get_menu_label resolves.
  3. Real field label used as the fill target (not the generic axis name).
  4. Verify-text evidence: validator message preferred; observable
     fallback for fields with no validation evidence (non-permission
     classes only).
  5. Form-open cascade: fields inside Modal/Drawer get opener + closer
     steps with sequential step_no.
  6. Page with neither menu label nor route URL is skipped (no honest
     navigation path).
  7. Missing element_registry → 0 cases (graceful, no exception).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._60_generator.test_project_boundary_cases -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import semantic_harness._60_generator.case_matrix_generators as cmg
from semantic_harness._60_generator.case_matrix_generators import (
    generate_project_boundary_cases,
)
from semantic_harness._00_config import nav_menu_config

_PROJECT = "f3_test_project"

_ELEMENT_REGISTRY = [
    # Fillable text field, NO validation evidence (native-HTML style —
    # DealForce case) → observable fallback verify text.
    {
        "element_type": "form_field", "page": "NewDealPage",
        "label": "Deal Name", "field_type": "text",
        "validators": [], "error_messages": [],
        "container_anchor": "", "container": "", "preconditions": {},
    },
    # Field with a validator message → real error text in verify step.
    {
        "element_type": "form_field", "page": "NewDealPage",
        "label": "CRM ID", "field_type": "text",
        "validators": [{"rule": "required", "message": "CRM ID is required"}],
        "error_messages": [],
        "container_anchor": "", "container": "", "preconditions": {},
    },
    # Field inside a Modal container → form-open cascade expected.
    # The required validator gives the page validation evidence so the
    # S5g-FixE2 required-field gate keeps ReferencesPage cases (a page with
    # no required fields and no evidence is skipped entirely).
    {
        "element_type": "form_field", "page": "ReferencesPage",
        "label": "Reference Name", "field_type": "text",
        "validators": [{"rule": "required", "message": "Reference Name is required"}],
        "error_messages": [],
        "container_anchor": "", "container": "ReferenceFormModal",
        "preconditions": {},
    },
    # Form-open button for the ReferencesPage cascade.
    {
        "element_type": "button", "page": "ReferencesPage",
        "label": "+ New Reference",
    },
    # Page with a field but NO navigation path (no menu, no route).
    {
        "element_type": "form_field", "page": "OrphanPage",
        "label": "Orphan Name", "field_type": "text",
        "validators": [], "error_messages": [],
        "container_anchor": "", "container": "", "preconditions": {},
    },
    # Platform-scale page consumed by _generate_boundary_expansion_cases
    # (scenario /account → page "Account"). Field WITH error evidence so
    # _get_verify_text returns a concrete message; label contains "name"
    # so the boundary axis field "name" matches via _get_field_meta.
    {
        "element_type": "form_field", "page": "Account",
        "label": "Account Name", "field_type": "text",
        "validators": [], "error_messages": ["Account name is required"],
        "container_anchor": "", "container": "", "preconditions": {},
    },
]

_ROUTE_INVENTORY = {
    "route_inventory": [
        {"page_name": "NewDealPage", "path": "/apps/dealforce/new-deal"},
        {"page_name": "ReferencesPage", "path": "/apps/dealforce/references"},
        # OrphanPage deliberately absent → no URL navigation either.
    ],
}


class _HarnessFixture:
    """Create notes/<project>/harness under a temp CMP root."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="f3_boundary_")
        self.root = Path(self._tmp.name)
        harness = self.root / "notes" / _PROJECT / "harness"
        harness.mkdir(parents=True)
        (harness / "element_registry.json").write_text(
            json.dumps(_ELEMENT_REGISTRY), encoding="utf-8",
        )
        (harness / "static_probe_results.json").write_text(
            json.dumps(_ROUTE_INVENTORY), encoding="utf-8",
        )

    def cleanup(self) -> None:
        self._tmp.cleanup()


class TestGenerateProjectBoundaryCases(unittest.TestCase):

    def setUp(self) -> None:
        self._fixture = _HarnessFixture()
        # Save + restore every module-global that set_harness_project
        # mutates, so tests never leak state into other test modules.
        self._saved = (
            cmg._CMP_ROOT, cmg._HARNESS_DIR,
            cmg._BUSINESS_FLOWS_PATH, cmg._STATIC_PROBE_PATH,
            cmg._PAGE_URL_CACHE, cmg._PAGE_FORM_FIELDS_CACHE,
            cmg._PAGE_BUTTONS_CACHE,
        )
        # Patch configure_for_project (no-op) so real nav_menu_config
        # state is never mutated by these tests.
        patcher_cfg = patch.object(
            nav_menu_config, "configure_for_project", lambda p: None,
        )
        patcher_cfg.start()
        self.addCleanup(patcher_cfg.stop)

    def tearDown(self) -> None:
        (
            cmg._CMP_ROOT, cmg._HARNESS_DIR,
            cmg._BUSINESS_FLOWS_PATH, cmg._STATIC_PROBE_PATH,
            cmg._PAGE_URL_CACHE, cmg._PAGE_FORM_FIELDS_CACHE,
            cmg._PAGE_BUTTONS_CACHE,
        ) = self._saved
        self._fixture.cleanup()

    def _generate(self, menu_labels: dict):
        """Run the generator with a fake get_menu_label lookup."""
        with patch.object(cmg, "_CMP_ROOT", self._fixture.root), \
             patch.object(
                 nav_menu_config, "get_menu_label",
                 lambda page: menu_labels.get(page),
             ):
            return generate_project_boundary_cases(_PROJECT)

    # ── 1. URL navigation fallback ────────────────────────────────────

    def test_url_navigation_when_no_menu_label(self):
        cases = self._generate(menu_labels={})
        self.assertGreater(len(cases), 0)
        new_deal = [c for c in cases if c["page_name"] == "NewDealPage"]
        self.assertGreater(len(new_deal), 0)
        for case in new_deal:
            self.assertEqual(
                case["steps"][0]["action"],
                "Access page url /apps/dealforce/new-deal",
            )
        # Standard schema so downstream stages recognize them.
        for case in cases:
            self.assertEqual(case["template_type"], "boundary")
            self.assertEqual(case["variant_type"], "boundary")
            self.assertEqual(case["source"], "boundary_expansion")
            self.assertIn("case_id", case)
            self.assertIn("case_name", case)

    # ── 2. Menu-click navigation preferred ────────────────────────────

    def test_menu_navigation_preferred_over_url(self):
        cases = self._generate(
            menu_labels={"NewDealPage": "Deal Force"},
        )
        new_deal = [c for c in cases if c["page_name"] == "NewDealPage"]
        self.assertGreater(len(new_deal), 0)
        for case in new_deal:
            self.assertEqual(
                case["steps"][0]["action"],
                "Click header menu 'Deal Force'",
            )

    # ── 3. Real field label used as fill target ───────────────────────

    def test_real_field_label_used_in_fill_step(self):
        cases = self._generate(menu_labels={})
        fill_steps = [
            s for c in cases if c["page_name"] == "NewDealPage"
            for s in c["steps"] if s["action"].startswith("Fill '")
        ]
        self.assertGreater(len(fill_steps), 0)
        targets = {s["target"] for s in fill_steps}
        # Real registry labels (loader lowercases them), not axis names.
        self.assertIn("deal name", targets)
        self.assertIn("crm id", targets)
        # Generic boundary axis labels must NOT leak into the fill action.
        for s in fill_steps:
            self.assertNotIn("'name'", s["action"])

    # ── 4. Verify-text evidence ───────────────────────────────────────

    def test_verify_text_validator_message_and_fallback(self):
        cases = self._generate(menu_labels={})
        new_deal = [c for c in cases if c["page_name"] == "NewDealPage"]
        verify_actions = [
            s["action"] for c in new_deal
            for s in c["steps"] if s.get("intent") == "verify"
        ]
        self.assertGreater(len(verify_actions), 0)
        # CRM ID has a validator message → real error text.
        self.assertTrue(
            any("CRM ID is required" in a for a in verify_actions),
            f"expected validator message in verify steps: {verify_actions[:5]}",
        )
        # Deal Name has no evidence → GROUNDED fallback (RC5-fix) naming the
        # real field label: "the 'deal name' input field is visible".
        self.assertTrue(
            any(
                "deal name" in a and "input field is visible" in a
                for a in verify_actions
            ),
            f"expected grounded fallback in verify steps: {verify_actions[:5]}",
        )

    # ── 5. Form-open cascade ──────────────────────────────────────────

    def test_form_open_cascade_injects_opener_and_closer(self):
        cases = self._generate(menu_labels={})
        refs = [c for c in cases if c["page_name"] == "ReferencesPage"]
        self.assertGreater(len(refs), 0)
        for case in refs:
            actions = [s["action"] for s in case["steps"]]
            self.assertIn(
                "Click '+ New Reference' button to open form", actions,
            )
            self.assertIn("Click 'Cancel' button to close form", actions)
            # Sequential step numbering (no gaps/duplicates).
            step_nos = [s["step_no"] for s in case["steps"]]
            self.assertEqual(step_nos, list(range(1, len(step_nos) + 1)))

    # ── 6. Page with no navigation path is skipped ────────────────────

    def test_page_without_nav_path_skipped(self):
        cases = self._generate(menu_labels={})
        orphan = [c for c in cases if c["page_name"] == "OrphanPage"]
        self.assertEqual(len(orphan), 0)

    # ── 7. Missing registry → 0 cases, no exception ───────────────────

    def test_missing_registry_returns_empty(self):
        # Point the harness dir at an empty temp dir (no registry file),
        # then ask for a project whose notes/ dir does NOT exist under
        # the fake root — set_harness_project keeps the empty dir.
        empty_tmp = tempfile.TemporaryDirectory(prefix="f3_empty_")
        self.addCleanup(empty_tmp.cleanup)
        empty_harness = Path(empty_tmp.name) / "harness"
        empty_harness.mkdir()
        saved = (
            cmg._HARNESS_DIR, cmg._BUSINESS_FLOWS_PATH,
            cmg._STATIC_PROBE_PATH, cmg._PAGE_URL_CACHE,
            cmg._PAGE_FORM_FIELDS_CACHE, cmg._PAGE_BUTTONS_CACHE,
        )
        cmg._HARNESS_DIR = empty_harness
        cmg._BUSINESS_FLOWS_PATH = empty_harness / "business_flows_raw.json"
        cmg._STATIC_PROBE_PATH = empty_harness / "static_probe_results.json"
        cmg._PAGE_URL_CACHE = None
        cmg._PAGE_FORM_FIELDS_CACHE = None
        cmg._PAGE_BUTTONS_CACHE = None
        try:
            with patch.object(
                cmg, "_CMP_ROOT", self._fixture.root,
            ), patch.object(
                nav_menu_config, "get_menu_label", lambda page: None,
            ):
                cases = generate_project_boundary_cases("f3_missing_project")
            self.assertEqual(cases, [])
        finally:
            (
                cmg._HARNESS_DIR, cmg._BUSINESS_FLOWS_PATH,
                cmg._STATIC_PROBE_PATH, cmg._PAGE_URL_CACHE,
                cmg._PAGE_FORM_FIELDS_CACHE, cmg._PAGE_BUTTONS_CACHE,
            ) = saved

    # ── 8. Verify steps carry a concrete intent_hint target ──────────
    # P-Fix-BoundaryVerifyHint (2026-09-06): targetless verify hints made the
    # runtime verify engine text-search a generic noun ("Text not found:
    # field", batch 7d832e33). Every boundary verify step must embed an
    # intent_hint whose target is concrete.

    def test_no_verify_hint_lacks_target_across_all_variants(self):
        cases = self._generate(menu_labels={})
        self.assertGreater(len(cases), 0)
        verify_steps = [
            s for c in cases for s in c["steps"] if s.get("intent") == "verify"
        ]
        self.assertGreater(len(verify_steps), 0)
        for step in verify_steps:
            hint = step.get("intent_hint")
            self.assertIsInstance(
                hint, dict, f"verify step without intent_hint: {step['action']}",
            )
            self.assertEqual(
                hint.get("action"), "verify",
                f"hint action mismatch: {step['action']} -> {hint}",
            )
            target = hint.get("target")
            self.assertIsInstance(
                target, dict, f"hint without target dict: {step['action']}",
            )
            self.assertTrue(
                target.get("type"), f"target without type: {step['action']}",
            )
            self.assertTrue(
                target.get("label"), f"target without label: {step['action']}",
            )
            # The generic noun behind the runtime failures must never leak.
            self.assertNotEqual(
                str(target["label"]).strip().lower(), "field",
                f"generic-noun target leaked: {step['action']}",
            )

    def test_fallback_verify_hint_targets_the_filled_field(self):
        """Field-visibility fallback verifies target the fill step's field.

        For fields with NO validation evidence (Deal Name) the verify
        observable is the grounded "the '<label>' input field is visible" —
        its hint target must reuse the preceding fill step's target
        (type=input, same label).
        """
        cases = self._generate(menu_labels={})
        checked = 0
        for case in cases:
            steps = case["steps"]
            for i, step in enumerate(steps):
                if step.get("intent") != "verify":
                    continue
                if "input field is visible" not in step["action"]:
                    continue
                fill = steps[i - 1]
                self.assertTrue(
                    fill["action"].startswith("Fill '"),
                    f"verify step not preceded by fill: {step['action']}",
                )
                hint = step["intent_hint"]
                self.assertEqual(hint["target"]["type"], "input")
                self.assertEqual(hint["target"]["label"], fill["target"])
                self.assertEqual(hint.get("assertion"), {"type": "visible"})
                checked += 1
        self.assertGreater(
            checked, 0, "no field-visibility fallback verify step found",
        )

    def test_evidence_verify_hint_targets_message_text(self):
        """Evidence-backed verifies target the error message TEXT.

        Fields with validation evidence verify "error message '<msg>'
        appears" — a legitimate text-verify; the hint target must carry the
        message text (type=text), never a generic noun.
        """
        cases = self._generate(menu_labels={})
        checked = 0
        for case in cases:
            for step in case["steps"]:
                if step.get("intent") != "verify":
                    continue
                action = step["action"]
                if "error message '" not in action:
                    continue
                msg = action.split("error message '", 1)[1].split("' appears", 1)[0]
                hint = step["intent_hint"]
                self.assertEqual(hint["target"]["type"], "text")
                self.assertEqual(hint["target"]["label"], msg)
                checked += 1
        self.assertGreater(
            checked, 0, "no evidence-backed verify step found",
        )


class TestBoundaryExpansionVerifyHints(unittest.TestCase):
    """Verify-hint contract for the --scale-large platform boundary generator.

    ``_generate_boundary_expansion_cases`` builds the same fill+verify shape
    for the hardcoded platform scenarios; its verify steps must carry the
    same concrete-target intent_hint contract (P-Fix-BoundaryVerifyHint).
    """

    def setUp(self) -> None:
        self._fixture = _HarnessFixture()
        self._saved = (
            cmg._CMP_ROOT, cmg._HARNESS_DIR,
            cmg._BUSINESS_FLOWS_PATH, cmg._STATIC_PROBE_PATH,
            cmg._PAGE_URL_CACHE, cmg._PAGE_FORM_FIELDS_CACHE,
            cmg._PAGE_BUTTONS_CACHE,
        )

    def tearDown(self) -> None:
        (
            cmg._CMP_ROOT, cmg._HARNESS_DIR,
            cmg._BUSINESS_FLOWS_PATH, cmg._STATIC_PROBE_PATH,
            cmg._PAGE_URL_CACHE, cmg._PAGE_FORM_FIELDS_CACHE,
            cmg._PAGE_BUTTONS_CACHE,
        ) = self._saved
        self._fixture.cleanup()

    def test_verify_steps_carry_concrete_target(self):
        with patch.object(cmg, "_CMP_ROOT", self._fixture.root):
            cmg.set_harness_project(_PROJECT)
            cases = cmg._generate_boundary_expansion_cases()
        # The fixture's "Account Name" field (error evidence, label contains
        # "name") matches the /account scenario's "name" boundary variants.
        account = [c for c in cases if c["page_name"] == "Account"]
        self.assertGreater(len(account), 0)
        verify_steps = [
            s for c in account for s in c["steps"] if s.get("intent") == "verify"
        ]
        self.assertGreater(len(verify_steps), 0)
        for step in verify_steps:
            hint = step["intent_hint"]
            self.assertEqual(hint["action"], "verify")
            target = hint["target"]
            self.assertTrue(target.get("type"))
            self.assertTrue(target.get("label"))
            self.assertNotEqual(str(target["label"]).strip().lower(), "field")
            # The fixture field has error evidence → message text target.
            self.assertEqual(target["type"], "text")
            self.assertIn(target["label"], step["action"])


if __name__ == "__main__":
    unittest.main()
