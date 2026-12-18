"""Unit tests for the element-level P1 gate and filter_by step labels.

C-fix (2026-09-17, dealforce): element_coverage was 59.05% (62/105) —
below the 75% floor. Two generation-side root causes:

1. P1 no-form gate dropped CLICK-ONLY button cases on read-only pages
   (HistoricalPage pagination/search, PipelinePage Sync CRM, QuoteAnalyzer
   back-navigation, ...). The gate targets Create-Entity flows (fill +
   submit on a page with a creation form), not button behavior cases.
   Fix (P-Fix-P1ClickOnlyExemption): exempt P1 cases without any
   fill/select/input step. The rule is extracted into the pure helper
   ``_p1_gate_drop_reason`` so every branch is unit-testable.

2. filter_by step texts quoted the search VALUE ("{AutoTest-{timestamp}}")
   and the PAGE NAME instead of the registry column label, so the
   executability gate's label extractor never saw a real label and every
   filter_by case was dropped (19 cases: HistoricalPage + TaskBoardPage
   table columns). Fix (P-Fix-FilterByLabelQuoted): the fill step quotes
   the column label as the SECOND quoted string (fill extractor takes the
   2nd), the verify step quotes it as the FIRST quoted string (verify
   extractor takes the 1st); page names stay unquoted.

Evidence: generator output 54 -> 118 cases; P38 (filter_by) 0 -> 21;
per-step probe shows both filter_by steps pass the gate.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._60_generator.test_element_case_gate_fixes
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import semantic_harness._60_generator.element_case_builder as b


def _fill_step(hint_action: str = "fill") -> dict:
    """A fill step whose intent hint marks it as a form interaction."""
    return {
        "step_no": 2,
        "action": "Fill 'v' into the input field",
        "intent_hint": {"action": hint_action,
                        "target": {"type": "form_field", "label": "Field"}},
    }


def _click_step() -> dict:
    """A click step (button behavior, not a form interaction)."""
    return {
        "step_no": 2,
        "action": "Click 'Sync CRM' button",
        "intent_hint": {"action": "click",
                        "target": {"type": "button", "label": "Sync CRM"}},
    }


def _case(sid: str, page: str, steps: list,
          requires_interaction: bool = False) -> dict:
    return {
        "case_name": f"{page} - behavior",
        "scenario_id": sid,
        "page": page,
        "page_name": page,
        "requires_interaction": requires_interaction,
        "steps": steps,
    }


class TestP1GateDropReason(unittest.TestCase):
    """Branch coverage of the extracted P1 no-form gate rule."""

    def test_click_only_p1_on_formless_page_kept(self):
        """THE Fix 1 regression: button cases on read-only pages survive."""
        case = _case("P1", "ReadOnlyPage", [_click_step()])
        self.assertEqual(b._p1_gate_drop_reason(case, set()), "")

    def test_fill_p1_on_formless_page_dropped(self):
        """Create-Entity fill flow without a creation form is still dropped."""
        case = _case("P1", "FormlessPage", [_fill_step()])
        reason = b._p1_gate_drop_reason(case, set())
        self.assertEqual(reason, "p1_fill_flow_on_formless_page")

    def test_fill_p1_on_form_page_kept(self):
        """Pages WITH a creation form keep their P1 fill cases."""
        case = _case("P1", "FormPage", [_fill_step()])
        self.assertEqual(b._p1_gate_drop_reason(case, {"FormPage"}), "")

    def test_modal_fill_p1_on_formless_page_kept(self):
        """P-Fix-ModalP1Gate: modal interactions are exempt (no form gate)."""
        case = _case("P1", "FormlessPage", [_fill_step()],
                     requires_interaction=True)
        self.assertEqual(b._p1_gate_drop_reason(case, set()), "")

    def test_non_p1_fill_on_formless_page_kept(self):
        """The gate only applies to P1 — e.g. P38 filter_by fills survive."""
        case = _case("P38", "FormlessPage", [_fill_step()])
        self.assertEqual(b._p1_gate_drop_reason(case, set()), "")

    def test_select_hint_counts_as_fill(self):
        """'select'/'input' hint actions are create-flow steps too."""
        case = _case("P1", "FormlessPage", [_fill_step(hint_action="select")])
        self.assertEqual(b._p1_gate_drop_reason(case, set()),
                         "p1_fill_flow_on_formless_page")


class TestFilterByStepLabels(unittest.TestCase):
    """P-Fix-FilterByLabelQuoted: filter_by steps must quote the COLUMN
    label (registry-backed), never the page name or the search value."""

    def setUp(self):
        self.op = {
            "operation_id": "op-filter-1",
            "page": "HistoricalPage",
            "element_id": "el-col-client",
            "element_type": "table_column",
            "label": "Client",
            "action": "filter_by",
            "applicable": True,
        }
        fake_nav = {
            "step_no": 1,
            "action": "Click header menu 'HistoricalPage'",
            "expected_result": "HistoricalPage page loads",
            "intent_hint": {"action": "click",
                            "target": {"type": "menu",
                                       "label": "HistoricalPage"}},
        }
        with mock.patch.object(b, "_build_navigate_step",
                               return_value=fake_nav):
            self.steps = b._build_table_column_steps(
                self.op, "filter_by", "P38", "Column Filter")

    def _action_of(self, prefix: str) -> str:
        for s in self.steps:
            a = (s.get("action") or "").strip()
            if a.startswith(prefix):
                return a
        self.fail(f"no step starting with {prefix!r} in {self.steps}")

    def test_fill_step_second_quoted_is_column_label(self):
        """Fill extractor takes the 2nd quoted string — it must be the
        column label, not the '{AutoTest-{timestamp}}' search value."""
        action = self._action_of("Fill ")
        quoted = re.findall(r"'([^']*)'", action)
        self.assertGreaterEqual(len(quoted), 2)
        self.assertEqual(quoted[1], "Client")

    def test_verify_step_first_quoted_is_column_label(self):
        """Verify extractor takes the 1st quoted string — it must be the
        column label. Regression: the old text quoted the page name
        ('HistoricalPage'), which the static dimension could not resolve,
        dropping all 19 filter_by cases."""
        action = self._action_of("Verify ")
        quoted = re.findall(r"'([^']*)'", action)
        self.assertGreaterEqual(len(quoted), 1)
        self.assertEqual(quoted[0], "Client")

    def test_page_name_never_quoted(self):
        """A page name is not a table_column label — it must stay unquoted
        so the extractors never see it."""
        for s in self.steps:
            a = (s.get("action") or "").strip()
            if a.startswith(("Click header menu",)):
                continue  # nav steps legitimately quote menus
            self.assertNotIn("'HistoricalPage'", a)

    def test_label_extractor_contract_on_both_texts(self):
        """End-to-end contract with the gate's label extractor."""
        fill_action = self._action_of("Fill ")
        verify_action = self._action_of("Verify ")
        self.assertEqual(b._parse_label_from_action_text(fill_action), "Client")
        self.assertEqual(
            b._parse_label_from_action_text(verify_action), "Client")


class TestP1GateIntegration(unittest.TestCase):
    """Integration through generate_element_level_cases with a synthetic
    registry (executability gate patched to pass — the P1 gate is the
    behavior under test, not the label index)."""

    def test_click_only_kept_form_fill_kept_formless_fill_dropped(self):
        ops = [
            {"operation_id": "op-btn-1", "page": "ReadOnlyPage",
             "element_id": "el-btn", "element_type": "button",
             "label": "Sync CRM", "action": "click", "applicable": True},
            {"operation_id": "op-ff-formless", "page": "FormlessPage",
             "element_id": "el-ff1", "element_type": "form_field",
             "label": "Mystery Field", "action": "fill", "applicable": True},
            {"operation_id": "op-ff-form", "page": "FormPage",
             "element_id": "el-ff2", "element_type": "form_field",
             "label": "Title", "action": "fill",
             "submit_button_label": "Save", "applicable": True},
        ]
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            (out / "operation_registry.json").write_text(
                json.dumps(ops), encoding="utf-8")
            config = SimpleNamespace(output_dir=out)
            with mock.patch.object(b, "is_nav_menu_page", lambda p: True), \
                 mock.patch.object(b, "get_menu_label", lambda p: p), \
                 mock.patch.object(b, "_validate_step_executability",
                                   lambda step, page, project:
                                   (True, None, [], [])):
                cases = b.generate_element_level_cases("unittest_p1gate",
                                                       config)
        names = [c.get("case_name", "") for c in cases]
        # Fix 1: click-only P1 on a formless page is KEPT.
        self.assertTrue(any("ReadOnlyPage" in n and "Sync CRM" in n
                            for n in names),
                        f"click-only case missing from {names}")
        # Page with a creation form keeps its P1 fill case.
        self.assertTrue(any("FormPage" in n and "Title" in n
                            for n in names),
                        f"form-page fill case missing from {names}")
        # Fill flow on a formless page is still dropped.
        self.assertFalse(any("FormlessPage" in n for n in names),
                         f"formless fill case should be dropped: {names}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
