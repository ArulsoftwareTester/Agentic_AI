"""Unit tests for the SubTask 4.5 placeholder-label guardrail (regen-20260920).

Covers the dealforce regen work order SubTask 4.5: a fill/verify target whose
label is placeholder-like (starts with 'e.g,'/'e.g. ', or ends with U+2026
'…') must be REJECTED by the dry-run gate with a clear, visible message.
Live evidence: dealforce_verdicts.json verdict_e — 'Number of resources' and
'e.g., 1200000' are placeholder-only identities; cases targeting them fail at
runtime once the placeholder no longer matches the field's real identity.

Tests:
  1. is_placeholder_like_label predicate — prefix variants, ellipsis suffix,
     real labels pass.
  2. Fill with a placeholder-like label is rejected with the explicit
     guardrail root_cause (visible in gate output).
  3. Verify with a placeholder-like label is rejected the same way.
  4. search_input exemption: the same label passes when the intent_hint
     declares a search_input target (placeholder IS the registry identity).
  5. Real-label fill with intent_hint.target.placeholder fallback passes
     even when the real label is absent from element_registry (verdict_e:
     "target via get_by_placeholder or real label").

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._65_dryrun.test_placeholder_label_guardrail -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import semantic_harness._65_dryrun.mock_runner as mr


def _vdom(*labels):
    """Minimal virtual DOM with form_field elements for the given labels."""
    return {
        "elements": [
            {
                "element_id": f"el_{lbl}",
                "label": lbl,
                "element_type": "form_field",
                "field_type": "number",
                "visible": True,
                "enabled": True,
                "value": "",
                "container_anchor": "TestPage",
            }
            for lbl in labels
        ],
        "modal_state": {"open": False, "name": ""},
        "url_state": {"current_path": "", "params": {}},
        "table_state": {"rows": [], "sorted_by": "", "filter": {}},
    }


class TestPlaceholderLikePredicate(unittest.TestCase):

    def test_prefix_e_g_comma(self):
        self.assertTrue(mr.is_placeholder_like_label("e.g., 1200000"))

    def test_prefix_e_g_space(self):
        self.assertTrue(mr.is_placeholder_like_label("e.g. Core Payment Routing Modernization"))

    def test_prefix_case_insensitive(self):
        self.assertTrue(mr.is_placeholder_like_label("E.G., 500"))

    def test_ellipsis_suffix(self):
        self.assertTrue(mr.is_placeholder_like_label("Number of resources\u2026"))
        self.assertTrue(mr.is_placeholder_like_label("Enter the complete CRM ID…"))

    def test_real_labels_pass(self):
        for label in ("Estimated Headcount *", "Estimated ACV ($)",
                      "CRM ID", "Opportunity Name *", "TCV (restricted · L2)",
                      "No deals match the current filters."):
            self.assertFalse(mr.is_placeholder_like_label(label), label)

    def test_empty_label(self):
        self.assertFalse(mr.is_placeholder_like_label(""))


class TestFillGuardrail(unittest.TestCase):

    def test_fill_placeholder_label_rejected(self):
        # 'Enter the complete CRM ID…' is placeholder-like (U+2026 suffix).
        # Note: 'Number of resources' alone is NOT placeholder-like by the
        # SubTask 4.5 rule (no e.g. prefix, no ellipsis) — it only travels
        # as intent_hint.target.placeholder next to the real label.
        step = {
            "action": "Fill 'AT-CRM-1' into the input field with label or placeholder 'Enter the complete CRM ID…'",
            "intent_hint": {"action": "fill",
                            "target": {"type": "input", "label": "Enter the complete CRM ID…"}},
        }
        passed, cause = mr._simulate_fill(step, _vdom("Enter the complete CRM ID…"))
        self.assertFalse(passed)
        self.assertIn("SubTask 4.5 guardrail", cause)
        self.assertIn("Enter the complete CRM ID…", cause)

    def test_fill_e_g_prefix_rejected(self):
        step = {
            "action": "Fill '1200000' into the input field with label or placeholder 'e.g., 1200000'",
            "intent_hint": {"action": "fill",
                            "target": {"type": "input", "label": "e.g., 1200000"}},
        }
        passed, cause = mr._simulate_fill(step, _vdom("e.g., 1200000"))
        self.assertFalse(passed)
        self.assertIn("placeholder-like label", cause)

    def test_fill_search_input_exempt(self):
        step = {
            "action": "Fill 'EMC' into the 'Account, project or client…' search field",
            "intent_hint": {"action": "fill",
                            "target": {"type": "search_input",
                                       "label": "Account, project or client…"}},
        }
        # For search inputs the placeholder IS the registry identity
        # (verdict_f: RfpAnalyzerPage search is registered as
        # 'Account, project or client…'). The search_input hint exempts the
        # step from the guardrail, and the element-found path passes.
        vdom = _vdom()
        vdom["elements"].append({
            "element_id": "el_rfp_search",
            "label": "Account, project or client…",
            "element_type": "search_input",
            "field_type": "text",
            "visible": True,
            "enabled": True,
            "value": "",
            "container_anchor": "RfpAnalyzerPage",
        })
        passed, cause = mr._simulate_fill(step, vdom)
        self.assertTrue(passed, cause)

    def test_fill_real_label_with_placeholder_fallback_passes(self):
        # verdict_e: real label 'Estimated Headcount *' is not the registry
        # label ('Number of resources'); the live placeholder travels in
        # intent_hint.target.placeholder → the executor resolves via
        # get_by_placeholder and the gate must not falsely reject.
        step = {
            "action": "Fill '8' into the input field with label or placeholder 'Estimated Headcount *'",
            "intent_hint": {"action": "fill",
                            "target": {"type": "input",
                                       "label": "Estimated Headcount *",
                                       "placeholder": "Number of resources"}},
        }
        passed, cause = mr._simulate_fill(step, _vdom("Number of resources"))
        self.assertTrue(passed, cause)


class TestVerifyGuardrail(unittest.TestCase):

    def test_verify_placeholder_label_rejected(self):
        step = {
            "action": "Verify 'Enter the complete CRM ID…' is visible",
            "intent_hint": {"action": "verify",
                            "target": {"type": "text",
                                       "label": "Enter the complete CRM ID…"}},
        }
        passed, cause = mr._simulate_verify(step, _vdom("Enter the complete CRM ID…"))
        self.assertFalse(passed)
        self.assertIn("SubTask 4.5 guardrail", cause)

    def test_verify_real_label_passes(self):
        step = {
            "action": "Verify 'No access to Roles' is displayed",
            "intent_hint": {"action": "verify",
                            "target": {"type": "text", "label": "No access to Roles"}},
        }
        passed, cause = mr._simulate_verify(step, _vdom())
        self.assertTrue(passed, cause)


if __name__ == "__main__":
    unittest.main()
