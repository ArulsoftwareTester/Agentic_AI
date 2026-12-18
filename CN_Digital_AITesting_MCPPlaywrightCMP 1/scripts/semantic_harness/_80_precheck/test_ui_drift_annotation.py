"""Unit tests for P5-UiDrift annotation in runtime_executability_precheck.

Covers the 2026-09-04 MCPPlaywright-Harness-Button-Chain-And-Drift-Spec P5
work: per-case UI-drift verdicts stamped on precheck results by
``RuntimeExecutabilityPrecheck._annotate_ui_drift`` (step IntentHint labels
vs the live_ui_overrides ``element_remap`` / ``element_remove`` tables).

Critical regression pin (2026-09-04 08:42 run): a broken intermediate
version of the annotation REPLACED every result with
``_make_skipped_result({"case_name": "<unknown>"})`` — 91 verdicts became
"skipped/<unknown>" AFTER the per-case log lines showed real verdicts, and
the P0-3 write-back matched 0 cases. These tests pin that the annotation
PRESERVES ``case_name`` and ``precheck_result`` in every branch.

Page-key resolution (``_resolve_override_page_key``): DB cases reference
pages with EITHER the registry key ("NewDealPage") or the display/menu
label ("New Deal" — 15/91 cases in the 2026-09-04 dealforce batch). Both
must resolve to the overrides page key.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._80_precheck.test_ui_drift_annotation -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._80_precheck.runtime_executability_precheck import (
    RuntimeExecutabilityPrecheck,
)

# Controlled overrides fixtures (never touch the real dealforce.json).
_OVERRIDES = {
    "element_remap": {
        "NewDealPage": {
            "Client Tier": "Client Tier *",
            "+ New Reference": "＋ New Case",
        },
    },
    "element_remove": {
        "NewDealPage": ["Status"],
    },
}

# menu-label → registry-key truth, mirroring route_to_menu.json shape.
# (ROUTE_TO_MENU is registry key → menu label.)
_ROUTE_TO_MENU = {
    "NewDealPage": "New Deal",
    "ReferencePage": "Reference Library",
}


def _make_precheck() -> RuntimeExecutabilityPrecheck:
    p = RuntimeExecutabilityPrecheck.__new__(RuntimeExecutabilityPrecheck)
    p.project = "dealforce"
    p.depth = 5
    return p


def _case(page_name: str, labels) -> dict:
    steps = [
        {"action": "fill", "intent_hint": {"target": {"label": label}}}
        for label in labels
    ]
    return {"case_name": "UT case", "page_name": page_name, "steps": steps}


def _result(verdict: str = "passed") -> dict:
    return {
        "case_name": "UT case",
        "precheck_result": verdict,
        "precheck_failed_step": None,
        "precheck_failed_reason": None,
    }


class _OverridesPatcher:
    """Patch load_overrides + ROUTE_TO_MENU for the duration of a test."""

    def __init__(self):
        import semantic_harness._00_config.live_ui_overrides as luo
        import semantic_harness._00_config.nav_menu_config as nmc
        self._p1 = patch.object(
            luo, "load_overrides", return_value=_OVERRIDES,
        )
        self._p2 = patch.object(nmc, "ROUTE_TO_MENU", _ROUTE_TO_MENU)

    def __enter__(self):
        self._p1.start()
        self._p2.start()

    def __exit__(self, *exc):
        self._p1.stop()
        self._p2.stop()


class TestResolveOverridePageKey(unittest.TestCase):
    """Case page_name → overrides page key (both DB naming forms)."""

    def setUp(self):
        self.p = _make_precheck()
        self.keys = {"ReferencePage", "NewDealPage"}

    def test_raw_registry_key(self):
        with _OverridesPatcher():
            self.assertEqual(
                self.p._resolve_override_page_key("NewDealPage", self.keys),
                "NewDealPage",
            )

    def test_display_name_via_menu_label(self):
        with _OverridesPatcher():
            self.assertEqual(
                self.p._resolve_override_page_key("New Deal", self.keys),
                "NewDealPage",
            )

    def test_normalized_fallback_matches_despite_case_and_spaces(self):
        with _OverridesPatcher():
            self.assertEqual(
                self.p._resolve_override_page_key("newdeal page", self.keys),
                "NewDealPage",
            )

    def test_unknown_page_returns_empty(self):
        with _OverridesPatcher():
            self.assertEqual(
                self.p._resolve_override_page_key("Dashboard", self.keys), "",
            )

    def test_empty_page_name_returns_empty(self):
        self.assertEqual(
            self.p._resolve_override_page_key("", self.keys), "",
        )


class TestAnnotateUiDrift(unittest.TestCase):

    def setUp(self):
        self.p = _make_precheck()

    def test_renamed_label_marks_drifted(self):
        case = _case("New Deal", ["Client Tier", "Status"])
        with _OverridesPatcher():
            out = self.p._annotate_ui_drift(_result("failed"), case)
        self.assertEqual(out["ui_drift_status"], "drifted")
        self.assertIn("step 1: 'Client Tier' → 'Client Tier *'", out["ui_drift_detail"])
        self.assertIn("(renamed in live UI)", out["ui_drift_detail"])

    def test_removed_label_marks_drifted(self):
        case = _case("NewDealPage", ["Status"])
        with _OverridesPatcher():
            out = self.p._annotate_ui_drift(_result("failed"), case)
        self.assertEqual(out["ui_drift_status"], "drifted")
        self.assertIn("step 1: 'Status' (removed from live UI)", out["ui_drift_detail"])

    def test_live_labels_mark_clean(self):
        # Steps already use the LIVE labels (remap values) — no drift.
        case = _case("New Deal", ["Client Tier *", "＋ New Case"])
        with _OverridesPatcher():
            out = self.p._annotate_ui_drift(_result("passed"), case)
        self.assertEqual(out["ui_drift_status"], "clean")
        self.assertIsNone(out["ui_drift_detail"])

    def test_page_without_overrides_marks_not_checked(self):
        case = _case("DashboardPage", ["Client Tier"])
        with _OverridesPatcher():
            out = self.p._annotate_ui_drift(_result("passed"), case)
        self.assertEqual(out["ui_drift_status"], "not_checked")
        self.assertIsNone(out["ui_drift_detail"])

    def test_overrides_load_failure_degrades_to_not_checked(self):
        import semantic_harness._00_config.live_ui_overrides as luo
        case = _case("NewDealPage", ["Client Tier"])
        with patch.object(
            luo, "load_overrides",
            side_effect=OSError("overrides unreadable"),
        ):
            out = self.p._annotate_ui_drift(_result("passed"), case)
        self.assertEqual(out["ui_drift_status"], "not_checked")

    def test_drift_detail_capped_at_500_chars(self):
        # Many drifted steps — detail must respect the NVARCHAR(500) column.
        case = _case("New Deal", ["Status"] * 40)
        with _OverridesPatcher():
            out = self.p._annotate_ui_drift(_result("failed"), case)
        self.assertEqual(out["ui_drift_status"], "drifted")
        self.assertLessEqual(len(out["ui_drift_detail"]), 500)

    # ── Regression pin (2026-09-04 08:42 run) ─────────────────────────────

    def test_annotation_preserves_case_name_and_verdict(self):
        """The annotation must NEVER replace the result dict.

        An intermediate version returned a fresh skipped result, so all 91
        verdicts in precheck_results.json became "skipped/<unknown>" AFTER
        the log lines showed real verdicts, and the P0-3 write-back matched
        0 of 5 batch cases. Pin every branch's identity contract.
        """
        scenarios = [
            (_result("failed"), _case("New Deal", ["Client Tier"])),   # drifted
            (_result("passed"), _case("New Deal", ["Client Tier *"])),  # clean
            (_result("passed"), _case("DashboardPage", ["X"])),         # not_checked
        ]
        with _OverridesPatcher():
            for res, case in scenarios:
                out = self.p._annotate_ui_drift(res, case)
                self.assertIs(out, res, "must mutate + return the SAME dict")
                self.assertEqual(out["case_name"], "UT case")
                self.assertIn(out["precheck_result"], ("passed", "failed"))
                self.assertNotEqual(out["case_name"], "<unknown>")

    def test_annotation_respects_depth_limit(self):
        # depth=5 — steps beyond it are out of the precheck's scope.
        self.p.depth = 1
        case = _case("New Deal", ["Client Tier *", "Status"])
        with _OverridesPatcher():
            out = self.p._annotate_ui_drift(_result("passed"), case)
        # Step 2's removed label is beyond depth 1 → clean.
        self.assertEqual(out["ui_drift_status"], "clean")


if __name__ == "__main__":
    unittest.main()
