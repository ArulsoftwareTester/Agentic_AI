"""Unit tests for S5g fixes A/B (dealforce, 2026-09-05).

Fix A — ``_load_element_registry`` applies live_ui_overrides at LOAD time:
    A ``--from case_generator`` pipeline resume reads the DISK
    element_registry.json, which may have been written by an older full run
    BEFORE new override config landed. Load-time application (idempotent,
    no-op without overrides) guarantees the generator always routes against
    current live-UI truth (S5g evidence: 19 PipelinePage cases misrouted to
    form-fill because the stale registry typed the search box as form_field).

Fix B — ``_typed_fill_value`` resolves menu_label → page_name:
    Scenario templates receive the MENU LABEL as ``page`` (case_generator_v2
    passes menu_label, e.g. 'New Deal') but ``form_field_input_types`` keys
    PAGE NAMES ('NewDealPage'). The ROUTE_TO_MENU inverse bridges the two so
    typed fills (number → '42', date → '2026/12/31') actually match.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._60_generator.test_s5g_fixes
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._00_config import nav_menu_config as nmc
from semantic_harness._00_config import live_ui_overrides as lu
from semantic_harness._60_generator.case_generator_v2 import (
    _load_element_registry,
)
from semantic_harness._50_scenarios.scenario_templates import (
    _typed_fill_value,
)
from semantic_harness._65_dryrun.batch_standardizer import (
    _inject_intent_hints_into_cases,
    _restore_structured_verify_fields,
)


def _entry(page: str, label: str, element_type: str = "button") -> dict:
    return {
        "element_id": f"{page}|{label}|{element_type}",
        "page": page,
        "element_type": element_type,
        "label": label,
        "container": page,
    }


class TestFixALoadAppliesOverrides(unittest.TestCase):
    """Fix A: _load_element_registry applies live_ui_overrides on read."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.harness = self.root / "harness"
        self.harness.mkdir()
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        self._orig_data_dir = lu._DATA_DIR
        lu._DATA_DIR = self.data_dir
        self._cfg = SimpleNamespace(output_dir=self.harness)

    def tearDown(self):
        lu._DATA_DIR = self._orig_data_dir
        self._tmp.cleanup()

    def _write_overrides(self, payload: dict) -> None:
        (self.data_dir / "s5gtest.json").write_text(
            json.dumps(payload), encoding="utf-8",
        )

    def _write_registry(self, entries: list) -> None:
        (self.harness / "element_registry.json").write_text(
            json.dumps(entries), encoding="utf-8",
        )

    def test_type_override_applied_on_load(self):
        """A stale form_field search box becomes search_input at load."""
        self._write_overrides({
            "updated_at": "2026-09-05T00:00:00",
            "element_type_override": {
                "ListPage": {"Filter items": "search_input"},
            },
        })
        self._write_registry([
            _entry("ListPage", "Filter items", "form_field"),
            _entry("ListPage", "Submit"),
        ])
        reg = _load_element_registry("s5gtest", self._cfg)
        types = {e["label"]: e["element_type"] for e in reg}
        self.assertEqual(types["Filter items"], "search_input")
        # Untouched entries keep their type.
        self.assertEqual(types["Submit"], "button")

    def test_dead_page_dropped_on_load(self):
        """page_remove entries never reach scenario routing."""
        self._write_overrides({
            "updated_at": "2026-09-05T00:00:00",
            "page_remove": ["DeadPage"],
        })
        self._write_registry([
            _entry("DeadPage", "Go"),
            _entry("ListPage", "Submit"),
        ])
        reg = _load_element_registry("s5gtest", self._cfg)
        pages = {e["page"] for e in reg}
        self.assertEqual(pages, {"ListPage"})

    def test_noop_without_overrides_file(self):
        """Projects without a data file get the registry back unchanged."""
        self._write_registry([
            _entry("ListPage", "Filter items", "form_field"),
        ])
        reg = _load_element_registry("s5gtest", self._cfg)
        self.assertEqual(len(reg), 1)
        self.assertEqual(reg[0]["element_type"], "form_field")

    def test_broken_overrides_file_non_blocking(self):
        """An unreadable overrides file must not break registry loading."""
        (self.data_dir / "s5gtest.json").write_text(
            "{not valid json", encoding="utf-8",
        )
        self._write_registry([_entry("ListPage", "Submit")])
        reg = _load_element_registry("s5gtest", self._cfg)
        self.assertEqual(len(reg), 1)


class TestFixBTypedFillMenuLabel(unittest.TestCase):
    """Fix B: _typed_fill_value resolves menu_label → page_name."""

    FAKE_TYPES = {
        "SyntheticPage": {"Amount": "number", "Due Date": "date"},
    }

    def setUp(self):
        self._orig_types = lu.get_form_field_input_types
        lu.get_form_field_input_types = lambda project: dict(self.FAKE_TYPES)
        self._orig_route = dict(nmc.ROUTE_TO_MENU)
        nmc.ROUTE_TO_MENU.clear()
        nmc.ROUTE_TO_MENU.update({"SyntheticPage": "Synthetic Form"})

    def tearDown(self):
        lu.get_form_field_input_types = self._orig_types
        nmc.ROUTE_TO_MENU.clear()
        nmc.ROUTE_TO_MENU.update(self._orig_route)

    def test_menu_label_resolves_number(self):
        """Menu label + numeric field → typed '42' (was: generic timestamp)."""
        self.assertEqual(
            _typed_fill_value("Synthetic Form", "Amount *"), "42",
        )

    def test_menu_label_resolves_date(self):
        """Menu label + date field → typed '2026/12/31'."""
        self.assertEqual(
            _typed_fill_value("Synthetic Form", "Due Date *"), "2026/12/31",
        )

    def test_menu_label_text_falls_back_to_default(self):
        """Untyped fields keep the generic fill value."""
        self.assertEqual(
            _typed_fill_value("Synthetic Form", "Name*"), "AutoTest-{timestamp}",
        )

    def test_direct_page_name_still_works(self):
        """Backward compat: a real page_name hits the map directly."""
        self.assertEqual(
            _typed_fill_value("SyntheticPage", "Amount *"), "42",
        )


class TestFixCRestoreStructuredVerify(unittest.TestCase):
    """Fix C: standardization keeps structured verify assertions intact."""

    TOAST_ORIGINAL = {
        "action": "verify",
        "target": {"type": "toast"},
        "assertion": {"operator": "visible", "expected": False},
    }
    DEGRADED_FLAT = {
        "context": "page",
        "action": "verify",
        "target_type": "text",
        "label": "",
        "expected": False,
    }

    def test_restore_recovers_target_and_assertion(self):
        """Nested target.type + assertion block are re-added when lost."""
        merged = _restore_structured_verify_fields(
            self.TOAST_ORIGINAL, dict(self.DEGRADED_FLAT),
        )
        self.assertEqual(merged.get("target", {}).get("type"), "toast")
        self.assertEqual(
            merged.get("assertion", {}).get("operator"), "visible",
        )
        # Flat display fields survive the merge untouched.
        self.assertEqual(merged.get("target_type"), "text")
        self.assertEqual(merged.get("context"), "page")

    def test_noop_for_flat_original_hints(self):
        """Flat click/fill originals never trigger a restore."""
        flat_original = {"action": "click", "target_type": "button", "label": "Save"}
        flat_new = {"action": "click", "target_type": "button", "label": "Save"}
        self.assertEqual(
            _restore_structured_verify_fields(flat_original, flat_new), flat_new,
        )

    def test_standardized_assertion_not_overwritten(self):
        """When the LLM hint HAS its own assertion, it is respected."""
        new_with_assertion = {
            "action": "verify", "target_type": "table",
            "assertion": {"operator": "row_count", "expected": "gte_1"},
        }
        merged = _restore_structured_verify_fields(
            self.TOAST_ORIGINAL, dict(new_with_assertion),
        )
        self.assertEqual(
            merged.get("assertion", {}).get("operator"), "row_count",
        )

    def test_injection_preserves_structured_hint(self):
        """End-to-end: _inject_intent_hints_into_cases restores on replace."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Verify no success message or toast notification is displayed",
                    "intent_hint": dict(self.TOAST_ORIGINAL),
                },
            ],
        }
        injected, rejected = _inject_intent_hints_into_cases(
            [case],
            {(1, 1): dict(self.DEGRADED_FLAT)},
        )
        self.assertEqual((injected, rejected), (1, 0))
        hint = case["steps"][0]["intent_hint"]
        self.assertEqual(hint.get("target", {}).get("type"), "toast")
        self.assertEqual(
            hint.get("assertion", {}).get("operator"), "visible",
        )


class TestFixDBoundarySearchExemption(unittest.TestCase):
    """Fix D: boundary generation never targets search inputs."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        # Fake notes/<project>/harness layout for set_harness_project.
        self.project = "s5gtest"
        harness = self.root / "notes" / self.project / "harness"
        harness.mkdir(parents=True)
        # Registry: a form field (with validation evidence) + a search box
        # that a stale registry would type as form_field. The override file
        # corrects it to search_input.
        (harness / "element_registry.json").write_text(json.dumps([
            _entry("FormPage", "Amount", "form_field") | {
                "field_type": "text",
                "error_messages": ["Amount is required"],
            },
            _entry("FormPage", "Filter items", "form_field"),
        ]), encoding="utf-8")
        # nav menu: both pages reachable so navigation never drops the case.
        (harness / "nav_menu_inventory.json").write_text(json.dumps({
            "menu_items": [
                {"label": "Form", "route": "?view=form", "page_name": "FormPage"},
            ],
        }), encoding="utf-8")
        # route_to_menu.json makes the page navigable (menu click) so the
        # generator actually reaches field selection instead of skipping.
        (harness / "route_to_menu.json").write_text(json.dumps({
            "entries": [
                {"page_name": "FormPage", "menu_label": "Form"},
            ],
        }), encoding="utf-8")
        # static_probe route_inventory provides URL navigation for the page
        # (the route_to_menu loader resolves against the real repo root, so
        # the URL path is what makes the synthetic project reachable).
        (harness / "static_probe_results.json").write_text(json.dumps({
            "route_inventory": [
                {"page_name": "FormPage", "path": "?view=form", "in_menu": True},
            ],
        }), encoding="utf-8")
        self._orig_data_dir = lu._DATA_DIR
        lu._DATA_DIR = self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        (self.data_dir / f"{self.project}.json").write_text(json.dumps({
            "updated_at": "2026-09-05T00:00:00",
            "element_type_override": {
                "FormPage": {"Filter items": "search_input"},
            },
        }), encoding="utf-8")
        self._cmg = __import__(
            "semantic_harness._60_generator.case_matrix_generators",
            fromlist=["x"],
        )
        # Point the module's harness dir directly at the temp harness
        # (set_harness_project resolves against the real CMP root and would
        # reject the temp path). Clear the caches keyed on the dir.
        self._orig_harness_dir = self._cmg._HARNESS_DIR
        self._cmg._HARNESS_DIR = harness
        self._cmg._BUSINESS_FLOWS_PATH = harness / "business_flows_raw.json"
        self._cmg._STATIC_PROBE_PATH = harness / "static_probe_results.json"
        self._cmg._PAGE_FORM_FIELDS_CACHE = None
        self._cmg._PAGE_URL_CACHE = None
        self._cmg._PAGE_BUTTONS_CACHE = None
        self._cmg._CENSUS_VISIBLE_LABELS_CACHE = None

    def tearDown(self):
        lu._DATA_DIR = self._orig_data_dir
        self._cmg._HARNESS_DIR = self._orig_harness_dir
        self._cmg._PAGE_FORM_FIELDS_CACHE = None
        self._cmg._PAGE_URL_CACHE = None
        self._cmg._PAGE_BUTTONS_CACHE = None
        self._cmg._CENSUS_VISIBLE_LABELS_CACHE = None
        # Restore the remaining path constants pinned in setUp.
        self._cmg._BUSINESS_FLOWS_PATH = (
            self._orig_harness_dir / "business_flows_raw.json"
        )
        self._cmg._STATIC_PROBE_PATH = (
            self._orig_harness_dir / "static_probe_results.json"
        )
        self._tmp.cleanup()

    def test_search_input_not_a_boundary_target(self):
        """A type-overridden search box yields zero boundary cases."""
        fields = self._cmg._load_page_form_field_labels()
        types = {f["label"]: f["element_type"] for f in fields.get("FormPage", [])}
        self.assertEqual(types.get("filter items"), "search_input")
        self.assertEqual(types.get("amount"), "form_field")
        cases = self._cmg.generate_project_boundary_cases(self.project)
        # Sanity: the page IS reachable and the real form field (with
        # validation evidence) generates cases — proving the search-input
        # gate, not navigation, is what drops the search box.
        self.assertGreater(len(cases), 0, "form field with evidence must generate cases")
        # Every generated case fills a REAL form field, never the search box.
        for c in cases:
            for s in c.get("steps", []):
                self.assertNotIn(
                    "Filter items", s.get("action", ""),
                    "boundary case must not target a search input",
                )


class TestFixERegistryDeadRouteFilter(unittest.TestCase):
    """Fix E1: _resolve_registry_page_names drops page_remove dead routes."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.project = "s5gtest"
        harness = self.root / "notes" / self.project / "harness"
        harness.mkdir(parents=True)
        self.harness = harness
        # route_to_menu.json carries a STALE dead entry (source_probe REUSED
        # never rewrote it): the same menu label maps to a dead route and a
        # live page — the dealforce '📊 Intelligence Hub' situation.
        (harness / "route_to_menu.json").write_text(json.dumps({
            "entries": [
                {"page_name": "DeadPage", "menu_label": "Hub"},
                {"page_name": "LivePage", "menu_label": "Hub"},
            ],
        }), encoding="utf-8")
        # On-disk registry still contains the dead page's create button.
        (harness / "element_registry.json").write_text(json.dumps([
            _entry("DeadPage", "+ New Deal"),
            _entry("LivePage", "⟳ Update Tracker"),
        ]), encoding="utf-8")
        self._orig_data_dir = lu._DATA_DIR
        lu._DATA_DIR = self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        (self.data_dir / f"{self.project}.json").write_text(json.dumps({
            "updated_at": "2026-09-05T00:00:00",
            "page_remove": ["DeadPage"],
        }), encoding="utf-8")
        self._orig_project = nmc.CURRENT_PROJECT
        # _resolve_page_create_button_label derives notes_dir as
        # Path(__file__)/../../.. / "notes" / get_current_project() / "harness".
        # Path's `/` REPLACES the base when the operand is absolute, so an
        # absolute project path redirects notes_dir at the temp harness
        # without touching the real notes/ tree.
        self._abs_project = str(self.root / "notes" / self.project)
        nmc.CURRENT_PROJECT = self._abs_project
        # get_page_remove(project) reads _DATA_DIR/<project>.json — with an
        # absolute project name the join lands outside the temp data dir, so
        # mock it to serve the same override content.
        self._remove_patcher = unittest.mock.patch.object(
            lu, "get_page_remove", return_value=["DeadPage"],
        )
        self._remove_patcher.start()
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_page_create_button_label,
            _resolve_registry_page_names,
        )
        self._resolve_names = _resolve_registry_page_names
        self._resolve_create = _resolve_page_create_button_label
        # Clear the module-level caches so the temp registry is read fresh.
        import semantic_harness._60_generator.element_case_builder as _ecb
        self._ecb = _ecb
        self._orig_cache = dict(_ecb._CREATE_BUTTON_PAGE_CACHE)
        _ecb._CREATE_BUTTON_PAGE_CACHE.clear()

    def tearDown(self):
        self._remove_patcher.stop()
        lu._DATA_DIR = self._orig_data_dir
        nmc.CURRENT_PROJECT = self._orig_project
        self._ecb._CREATE_BUTTON_PAGE_CACHE.clear()
        self._ecb._CREATE_BUTTON_PAGE_CACHE.update(self._orig_cache)
        self._tmp.cleanup()

    def test_dead_route_filtered_from_names(self):
        names = self._resolve_names("Hub", self.harness)
        self.assertNotIn("DeadPage", names, "dead route must be filtered")
        self.assertIn("LivePage", names, "live page must be kept")
        self.assertIn("Hub", names, "original label must be kept")

    def test_dead_route_button_not_resolved_as_create(self):
        """The dead page's '+ New Deal' must NOT become the create button.

        Reproduces the dealforce S5g evidence: 15 HistoricalPage P10/P19
        cases carried "Click '+ New Deal' button" because the resolver
        picked the dead DashboardPage's phantom button.
        """
        label = self._resolve_create("Hub")
        self.assertNotEqual(label, "+ New Deal", "dead-route button leaked")
        # With DeadPage filtered, LivePage has no create-word button —
        # the resolver must return None (no phantom button fabricated).
        self.assertIsNone(label)

    def test_live_pages_unaffected(self):
        """Pages WITHOUT dead-route ambiguity keep resolving create buttons."""
        (self.harness / "route_to_menu.json").write_text(json.dumps({
            "entries": [
                {"page_name": "LivePage", "menu_label": "Hub"},
                {"page_name": "MakerPage", "menu_label": "Maker"},
            ],
        }), encoding="utf-8")
        (self.harness / "element_registry.json").write_text(json.dumps([
            _entry("MakerPage", "+ New Thing"),
        ]), encoding="utf-8")
        self._ecb._CREATE_BUTTON_PAGE_CACHE.clear()
        label = self._resolve_create("Maker")
        self.assertEqual(label, "+ New Thing")


class TestFixEBoundaryRequiredGate(unittest.TestCase):
    """Fix E2: boundary fallback verify skips pages with no required fields."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.project = "s5gtest"
        harness = self.root / "notes" / self.project / "harness"
        harness.mkdir(parents=True)
        # Two pages, both navigable:
        #  - RequiredPage: field carries a required validator → the runtime
        #    leniency branch (input:required:empty → input:invalid) can pass
        #    the fallback verify → cases KEPT.
        #  - PlainPage: field has NO validation evidence and the page has no
        #    required field → fallback verify can NEVER pass → cases SKIPPED
        #    (dealforce TeamsView 'Member email' evidence: 6/6 failed).
        (harness / "element_registry.json").write_text(json.dumps([
            _entry("RequiredPage", "Amount", "form_field") | {
                "field_type": "text",
                "validators": [{"rule": "required", "value": "", "message": "", "source": "fe"}],
                "error_messages": [],
            },
            _entry("PlainPage", "Notes", "form_field") | {
                "field_type": "text",
                "validators": [],
                "error_messages": [],
            },
        ]), encoding="utf-8")
        (harness / "nav_menu_inventory.json").write_text(json.dumps({
            "menu_items": [
                {"label": "Required", "route": "?view=required", "page_name": "RequiredPage"},
                {"label": "Plain", "route": "?view=plain", "page_name": "PlainPage"},
            ],
        }), encoding="utf-8")
        (harness / "route_to_menu.json").write_text(json.dumps({
            "entries": [
                {"page_name": "RequiredPage", "menu_label": "Required"},
                {"page_name": "PlainPage", "menu_label": "Plain"},
            ],
        }), encoding="utf-8")
        (harness / "static_probe_results.json").write_text(json.dumps({
            "route_inventory": [
                {"page_name": "RequiredPage", "path": "?view=required", "in_menu": True},
                {"page_name": "PlainPage", "path": "?view=plain", "in_menu": True},
            ],
        }), encoding="utf-8")
        self._orig_data_dir = lu._DATA_DIR
        lu._DATA_DIR = self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        (self.data_dir / f"{self.project}.json").write_text(json.dumps({
            "updated_at": "2026-09-05T00:00:00",
        }), encoding="utf-8")
        self._cmg = __import__(
            "semantic_harness._60_generator.case_matrix_generators",
            fromlist=["x"],
        )
        self._orig_harness_dir = self._cmg._HARNESS_DIR
        self._cmg._HARNESS_DIR = harness
        self._cmg._BUSINESS_FLOWS_PATH = harness / "business_flows_raw.json"
        self._cmg._STATIC_PROBE_PATH = harness / "static_probe_results.json"
        self._cmg._PAGE_FORM_FIELDS_CACHE = None
        self._cmg._PAGE_URL_CACHE = None
        self._cmg._PAGE_BUTTONS_CACHE = None
        self._cmg._CENSUS_VISIBLE_LABELS_CACHE = None

    def tearDown(self):
        lu._DATA_DIR = self._orig_data_dir
        self._cmg._HARNESS_DIR = self._orig_harness_dir
        self._cmg._PAGE_FORM_FIELDS_CACHE = None
        self._cmg._PAGE_URL_CACHE = None
        self._cmg._PAGE_BUTTONS_CACHE = None
        self._cmg._CENSUS_VISIBLE_LABELS_CACHE = None
        self._cmg._BUSINESS_FLOWS_PATH = (
            self._orig_harness_dir / "business_flows_raw.json"
        )
        self._cmg._STATIC_PROBE_PATH = (
            self._orig_harness_dir / "static_probe_results.json"
        )
        self._tmp.cleanup()

    def test_plain_page_skipped_required_page_kept(self):
        cases = self._cmg.generate_project_boundary_cases(self.project)
        pages = {c.get("page_name") for c in cases}
        self.assertNotIn(
            "PlainPage", pages,
            "page with no required fields and no validation evidence "
            "must generate zero boundary cases",
        )
        self.assertIn(
            "RequiredPage", pages,
            "page with a required field keeps its boundary cases",
        )


if __name__ == "__main__":
    unittest.main()
