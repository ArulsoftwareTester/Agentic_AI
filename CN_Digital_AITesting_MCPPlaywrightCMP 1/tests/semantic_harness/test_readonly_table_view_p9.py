"""T3 read-only table view (2026-09-13, 47-real-gaps plan) unit tests.

Root cause (G4 coverage gaps, _diag_real_gaps_analysis.py): census-
table_column-only READ-ONLY pages (dealforce UsersView: User/Email/
Global role; RolesView: Role/Kind/Data scope/...) generated ZERO cases:

  - ``table_column`` maps to P12/P17/P29 (``_TYPE_TO_SCENARIOS``)
  - P12 self-skips (no Next/Previous pagination buttons in census)
  - P17 is dropped by P17EvidenceGate (plain ``th``, no sort icons)
  - P29 self-skips (no bulk action button)
  - the P12/P29 fallbacks are type-incompatible (always skip)

The only honest interaction left on such a table is the READ VIEW, so
the test_points pairing path now routes P9 (Table Interaction) as well
for table_column test points on read-only pages. P9's template has no
row value / row-action evidence on these pages → self-skips → the
type-compatible fallback emits the 5-step column-visibility view case
from real census labels (never a write or phantom click).

Writable pages are untouched: the P9 add-on is scoped to
``is_read_only_page(page)``.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/semantic_harness/test_readonly_table_view_p9.py -v --tb=short
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._00_config import nav_menu_config
from semantic_harness._50_scenarios import scenario_router
from semantic_harness._60_generator.case_generator_v2 import (
    _generate_cases_from_test_points,
)

_SEED = (
    Path(__file__).resolve().parents[2] / "scripts" / "semantic_harness"
    / "_00_config" / "live_ui_overrides" / "data" / "dealforce.json"
)


@pytest.fixture()
def dealforce_context(monkeypatch):
    """Point the gate at dealforce: project slug + live ROUTE_TO_MENU map.

    Mirrors tests/adhoc/test_permission_matrix_gate_equivalence.py: the
    read-only page set is read from the bundled live_ui_overrides seed via
    the normal lookup; ``_record_needs_role_evidence`` is neutralized so
    tests never write the real seed file.
    """
    overrides = json.loads(_SEED.read_text(encoding="utf-8"))
    monkeypatch.setattr(nav_menu_config, "CURRENT_PROJECT", "dealforce")
    monkeypatch.setattr(
        nav_menu_config, "ROUTE_TO_MENU", dict(overrides.get("nav_menu") or {}),
    )
    monkeypatch.setattr(
        scenario_router, "_record_needs_role_evidence",
        lambda page, decision: None,
    )
    return overrides


def _table_tp(page: str, label: str) -> dict:
    return {
        "page": page,
        "label": label,
        "type": "table_column",
        "action_verb": "Filter",
        "container": f"{page}Table",
    }


_USERS_TPS = [
    _table_tp("UsersView", "User"),
    _table_tp("UsersView", "Email"),
    _table_tp("UsersView", "Global role"),
]


def _run(tps, target_pages):
    return _generate_cases_from_test_points(
        tps, "dealforce", {}, [], {}, None, set(), None,
        target_pages=target_pages,
    )


class TestReadonlyTableViewP9:

    def test_readonly_table_column_page_generates_p9_view_cases(
        self, dealforce_context,
    ):
        """UsersView (3 table_column tps, read-only) → 3 P9 view cases.

        Before T3 this page generated ZERO cases (P12/P29 self-skip +
        fallback-refused, P17 gate-dropped). After T3 each column test
        point produces one Table Interaction view case.
        """
        cases = _run(_USERS_TPS, {"UsersView"})

        assert cases, "read-only table page must not generate 0 cases"
        p9 = [c for c in cases if c.get("scenario_id") == "P9"]
        assert len(p9) == 3, (
            f"expected one P9 view case per column test point, got "
            f"{len(p9)}: {[c.get('case_name') for c in cases]}"
        )
        # Per-test-point name suffix → unique case names.
        names = [c.get("case_name", "") for c in p9]
        assert len(set(names)) == len(names), f"duplicate case names: {names}"
        joined = " | ".join(names)
        for label in ("User", "Email", "Global role"):
            assert label in joined, f"column {label!r} missing from {names}"

    def test_p9_view_case_steps_are_read_only_and_meet_min_steps(
        self, dealforce_context,
    ):
        """P9 view steps: navigate + column verifies only — never a
        write or a phantom row click; >= MIN_STEPS['P9'] (5) steps so
        supervision Check 2 accepts the fallback case."""
        from semantic_harness._50_scenarios.scenario_templates import MIN_STEPS

        cases = _run(_USERS_TPS, {"UsersView"})
        p9 = [c for c in cases if c.get("scenario_id") == "P9"]
        assert p9

        for case in p9:
            steps = case.get("steps") or []
            assert len(steps) >= MIN_STEPS.get("P9", 5), (
                f"{case.get('case_name')}: {len(steps)} steps < "
                f"MIN_STEPS[P9]={MIN_STEPS.get('P9', 5)}"
            )
            for step in steps:
                action = (step.get("action") or "").strip()
                assert action, f"{case.get('case_name')}: empty action"
                starts_ok = (
                    action.startswith("Verify")
                    or action.startswith("Navigate")
                    or action.startswith("Click header menu")
                    or action.startswith("Hover ")
                    or action.startswith("Access page url")
                )
                assert starts_ok, (
                    f"{case.get('case_name')}: read-only view case must not "
                    f"emit interaction actions, got {action!r}"
                )
            # Across the 3 cases, all census column labels are covered by
            # real verify actions (the read-view evidence). NOTE: per-case
            # label extraction from the name is unreliable — the generator
            # skips the "- {label}" suffix when the label is already a
            # substring of the base name ("User" ⊂ "👤 Users").
            all_actions = " | ".join(
                (s.get("action") or "")
                for case_ in p9 for s in (case_.get("steps") or [])
            )
            for label in ("User", "Email", "Global role"):
                assert label in all_actions, (
                    f"column {label!r} not referenced by any P9 view step"
                )

    def test_writable_table_page_does_not_get_p9(self, dealforce_context):
        """Regression guard: the P9 add-on is scoped to read-only pages.

        HistoricalPage is writable (not in the seed read_only_pages) —
        its table_column test points keep the pre-T3 routing
        (P12/P17/P29, no P9).
        """
        tps = [
            _table_tp("HistoricalPage", "Deal name"),
            _table_tp("HistoricalPage", "Amount"),
        ]
        cases = _run(tps, {"HistoricalPage"})
        assert all(c.get("scenario_id") != "P9" for c in cases), (
            "writable pages must keep the pre-T3 table routing (no P9)"
        )
