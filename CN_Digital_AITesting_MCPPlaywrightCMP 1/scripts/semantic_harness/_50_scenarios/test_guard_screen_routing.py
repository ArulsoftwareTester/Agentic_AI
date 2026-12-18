"""Unit tests for guarded_ui_noaccess → P71-Guard routing (2026-09-14).

The deployed dealforce app renders client-side guard screens ("No access to
Configuration/Members/Users/Roles") on DictionaryPage/TeamsView/UsersView/
RolesView for the test account (probe evidence:
notes/dealforce/harness/_guard_shape_probe_20260914.json — inputs=0,
tables=0 on every probed view). Write-wall cases that fill page inputs can
never reach their wall assert there, so:

  1. permission_matrix schema carries the ``guarded_ui_noaccess`` state and
     the loader treats it as read-only (``resolve_read_only_with_source``)
     and maps it to "denied_403" (``derive_flow_verdict``).
  2. ``resolve_write_gate`` returns the ``guarded`` branch (ALL sids dropped).
  3. ``route_page_to_scenarios`` emits EXACTLY ONE P71-Guard assignment per
     guarded page with the probed ``guard_title`` from live_ui_overrides
     ``guarded_pages``.
  4. ``scenario_templates.scenario_p71_guard_screen`` compiles 3 steps
     (navigate → guard message assert → no-page-surface assert) and is
     registered (SCENARIO_REGISTRY / SCENARIO_NAMES / MIN_STEPS).

These tests are project-independent: they build synthetic matrices instead
of reading dealforce data files (the end-to-end dealforce shape is verified
by the dry-run logged in the regen notes).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._50_scenarios.test_guard_screen_routing -v
"""
from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

# parents: [_50_scenarios, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._00_config.permission_matrix import (  # noqa: E402
    MatrixState,
)
from semantic_harness._00_config.permission_matrix.loader import (  # noqa: E402
    derive_flow_verdict,
    resolve_read_only_with_source,
)
from semantic_harness._00_config.permission_matrix.schema import (  # noqa: E402
    PageCapability,
    PermissionMatrix,
)
from semantic_harness._50_scenarios import scenario_templates  # noqa: E402
from semantic_harness._50_scenarios.scenario_router import (  # noqa: E402
    _guarded_page_assignment,
    resolve_write_gate,
    route_page_to_scenarios,
)


GUARD_STATE = MatrixState.GUARDED_UI_NOACCESS.value


def _make_matrix(pages: dict) -> PermissionMatrix:
    """Build a v2 PermissionMatrix from {page: capability_state} cells."""
    return PermissionMatrix(
        project="unit_test",
        version="test-guard-1",
        generated_at="2026-09-14T00:00:00Z",
        pages=[
            PageCapability(page=p, capability=cap, evidence={
                "artifact": "unit-test", "timestamp": "2026-09-14",
                "notes": "synthetic",
            })
            for p, cap in pages.items()
        ],
    )


GUARDED_MATRIX = _make_matrix({
    "DictionaryPage": GUARD_STATE,
    "TeamsView": GUARD_STATE,
    "WritablePage": MatrixState.PROBED_WRITABLE.value,
    "WallPage": MatrixState.PROBED_READONLY_403.value,
})


# ── Part 1: loader semantics ────────────────────────────────────────────────


class TestLoaderGuardedSemantics(unittest.TestCase):
    """guarded_ui_noaccess is read-only and displays denied_403."""

    def test_resolve_read_only_guarded_matrix(self):
        readonly, source = resolve_read_only_with_source(
            GUARDED_MATRIX, "DictionaryPage", lambda p: False,
        )
        self.assertTrue(readonly)
        self.assertEqual(source, "matrix")

    def test_resolve_read_only_writable_matrix(self):
        readonly, source = resolve_read_only_with_source(
            GUARDED_MATRIX, "WritablePage", lambda p: True,
        )
        self.assertFalse(readonly)
        self.assertEqual(source, "matrix")

    def test_derive_flow_verdict_guarded_create_is_denied(self):
        self.assertEqual(derive_flow_verdict(GUARD_STATE, "create"), "denied_403")

    def test_derive_flow_verdict_guarded_non_write_is_na(self):
        self.assertEqual(derive_flow_verdict(GUARD_STATE, "verify"), "n/a")

    def test_matrix_state_enum_has_guarded(self):
        self.assertEqual(MatrixState.GUARDED_UI_NOACCESS.value, GUARD_STATE)


# ── Part 2: write gate guarded branch ──────────────────────────────────────


class TestWriteGateGuardedBranch(unittest.TestCase):
    """resolve_write_gate drops ALL sids on a guarded page (branch='guarded')."""

    def test_guarded_page_drops_everything(self):
        decision = resolve_write_gate(
            "DictionaryPage", ("P1", "P2", "P4"), GUARDED_MATRIX,
        )
        self.assertEqual(decision.branch, "guarded")
        self.assertEqual(decision.kept_sids, ())
        self.assertEqual(decision.source, "matrix")

    def test_wall_page_keeps_read_sids(self):
        decision = resolve_write_gate(
            "WallPage", ("P4", "P9"), GUARDED_MATRIX,
        )
        self.assertNotEqual(decision.branch, "guarded")


# ── Part 3: P71-Guard assignment (monkeypatched project scope) ─────────────


class TestGuardedPageAssignment(unittest.TestCase):
    """_guarded_page_assignment returns a single P71-Guard (matrix-decided)."""

    def setUp(self):
        # Patch _load_gate_matrix + project scope so the assignment does not
        # depend on the dealforce data files / project context.
        self._patches = [
            unittest.mock.patch(
                "semantic_harness._50_scenarios.scenario_router._load_gate_matrix",
                return_value=GUARDED_MATRIX,
            ),
            unittest.mock.patch(
                "semantic_harness._00_config.nav_menu_config.CURRENT_PROJECT",
                "dealforce",
            ),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def test_guarded_page_gets_p71_assignment(self):
        assignment = _guarded_page_assignment("DictionaryPage")
        self.assertIsNotNone(assignment)
        self.assertEqual(assignment.scenario_id, "P71-Guard")
        self.assertEqual(assignment.source, "permission_guard")

    def test_writable_page_gets_none(self):
        self.assertIsNone(_guarded_page_assignment("WritablePage"))

    def test_route_page_to_scenarios_guard_only(self):
        # Even with a rich registry, a guarded page yields EXACTLY ONE case.
        registry = [{"label": f"Col{i}", "type": "table_column"} for i in range(5)]
        assignments = route_page_to_scenarios("DictionaryPage", registry, [])
        self.assertEqual(len(assignments), 1)
        self.assertEqual(assignments[0].scenario_id, "P71-Guard")


# ── Part 4: P71-Guard template shape ───────────────────────────────────────


class TestP71GuardTemplate(unittest.TestCase):
    """scenario_p71_guard_screen compiles navigate → guard assert → surface."""

    def test_registered(self):
        self.assertIn("P71-Guard", scenario_templates.SCENARIO_REGISTRY)
        self.assertIn("P71-Guard", scenario_templates.SCENARIO_NAMES)
        self.assertEqual(scenario_templates.MIN_STEPS.get("P71-Guard"), 3)

    def test_three_steps_with_probed_title(self):
        steps = scenario_templates.scenario_p71_guard_screen(
            "DictionaryPage", [],
            params={"guard_title": "No access to Configuration"},
        )
        self.assertEqual(len(steps), 3)
        flat = " ".join(
            str(s.get("action", "")) + " " + str(s.get("expected", ""))
            for s in steps
        )
        self.assertIn("No access to Configuration", flat)
        # Step 2 asserts the guard message; step 3 asserts no page surface.
        # (Wording note: step 3 must NOT mention "data table" — the verify
        # engine inverts the negation into "table must have rows" and fails
        # on the guard screen's empty table shell. 2026-09-17 run.)
        self.assertIn("guard", flat.lower())
        self.assertIn("interactive", flat.lower())
        self.assertNotIn("table", flat.lower())

    def test_generic_title_fallback(self):
        steps = scenario_templates.scenario_p71_guard_screen("SomePage", [])
        flat = " ".join(
            str(s.get("action", "")) + " " + str(s.get("expected", ""))
            for s in steps
        )
        self.assertIn("No access", flat)


if __name__ == "__main__":
    unittest.main()
