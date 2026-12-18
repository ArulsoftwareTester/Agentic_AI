"""RC6 unit tests — inline-edit container_anchor injection (P-InlineEditAnchor).

Batch 9a6615ed had 12 P2 Update-Entity failures: after "Click 'Edit' button
on the first row" the row switches to inline edit, but the FOLLOWING
form-context hints carried no container_anchor, so the form template searched
page-wide — the fill hit the top ADD input and the row's Save button was
reported "not found in form".

Covers:
  - inject_inline_edit_anchors (case-dict shape, standardized flat hints)
  - inject_inline_edit_anchors_for_hints (DB IntentHints entry-list shape)
  - reset on navigation, idempotency, no-op without a row click
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._55_semantic_layer.intent_resolver import (  # noqa: E402
    inject_inline_edit_anchors,
    inject_inline_edit_anchors_for_hints,
)


def _p2_case_steps():
    """Standardized flat hint shape (dealforce P2 Update-Entity flow)."""
    return [
        {"step_no": 1, "action": "Click header menu 'TaskBoard'",
         "intent_hint": {"action": "click",
                         "target": {"type": "menu", "label": "TaskBoard"}}},
        {"step_no": 2, "action": "Click 'Edit' button on the first row",
         "intent_hint": {"context": "table", "action": "click",
                         "target_type": "button", "label": "Edit",
                         "row": "first", "llm_fallback_eligible": False}},
        {"step_no": 3,
         "action": "Fill 'updated_{ts}' into the input with label 'Task title'",
         "intent_hint": {"context": "form", "action": "fill",
                         "target_type": "input", "label": "Task title",
                         "value": "updated_{ts}",
                         "llm_fallback_eligible": False}},
        {"step_no": 4, "action": "Click 'Save Task' button",
         "intent_hint": {"context": "form", "action": "click",
                         "target_type": "button", "label": "Save Task",
                         "llm_fallback_eligible": False}},
        {"step_no": 5,
         "action": "Verify the row's 'Task title' equals 'updated_{ts}'",
         "intent_hint": {"context": "table", "action": "verify",
                         "target_type": "cell", "column": "Task title",
                         "row": "first", "value": "updated_{ts}",
                         "expected": True}},
    ]


class TestCaseDictInjection:
    """inject_inline_edit_anchors on the standardized case shape."""

    def test_injects_into_form_steps_only(self):
        case = {"case_name": "TaskBoard P2", "steps": _p2_case_steps()}
        injected = inject_inline_edit_anchors(case)
        assert injected == 2, "fill + Save Task should gain anchors"
        hints = [s["intent_hint"] for s in case["steps"]]
        # Nav and Edit-click steps stay untouched.
        assert "container_anchor" not in hints[0]
        assert "container_anchor" not in hints[1]
        assert "container_anchor" not in hints[4]  # table verify untouched
        # Form steps inherit the clicked row.
        assert hints[2]["container_anchor"] == {"row": "first"}
        assert hints[3]["container_anchor"] == {"row": "first"}

    def test_idempotent_second_pass_noop(self):
        case = {"case_name": "TaskBoard P2", "steps": _p2_case_steps()}
        assert inject_inline_edit_anchors(case) == 2
        assert inject_inline_edit_anchors(case) == 0, (
            "second pass must not re-inject or overwrite"
        )

    def test_nav_resets_pending_row(self):
        steps = [
            {"step_no": 1, "intent_hint": {"context": "table", "action": "click",
                                           "row": "first", "label": "Edit"}},
            # Navigation to another page invalidates the carried row.
            {"step_no": 2, "intent_hint": {"action": "click",
                                           "target": {"type": "menu",
                                                      "label": "Other Page"}}},
            {"step_no": 3, "intent_hint": {"context": "form", "action": "fill",
                                           "label": "Name"}},
        ]
        case = {"case_name": "cross-page", "steps": steps}
        assert inject_inline_edit_anchors(case) == 0
        assert "container_anchor" not in steps[2]["intent_hint"]

    def test_no_row_click_no_injection(self):
        steps = [
            {"step_no": 1, "intent_hint": {"action": "click",
                                           "target": {"type": "menu",
                                                      "label": "Home"}}},
            {"step_no": 2, "intent_hint": {"context": "form", "action": "fill",
                                           "label": "Name"}},
        ]
        case = {"case_name": "plain form", "steps": steps}
        assert inject_inline_edit_anchors(case) == 0
        assert "container_anchor" not in steps[1]["intent_hint"]

    def test_table_click_without_row_sets_nothing(self):
        steps = [
            {"step_no": 1, "intent_hint": {"context": "table",
                                           "action": "click",
                                           "label": "Add"}},
            {"step_no": 2, "intent_hint": {"context": "form", "action": "fill",
                                           "label": "Name"}},
        ]
        case = {"case_name": "no row", "steps": steps}
        assert inject_inline_edit_anchors(case) == 0

    def test_keyed_row_propagates_text_value(self):
        steps = [
            {"step_no": 1, "intent_hint": {"context": "table", "action": "click",
                                           "row": "Acme Corp", "label": "Edit"}},
            {"step_no": 2, "intent_hint": {"context": "form", "action": "fill",
                                           "label": "Name"}},
        ]
        case = {"case_name": "keyed row", "steps": steps}
        assert inject_inline_edit_anchors(case) == 1
        assert steps[1]["intent_hint"]["container_anchor"] == {"row": "Acme Corp"}

    def test_second_row_click_updates_pending(self):
        steps = [
            {"step_no": 1, "intent_hint": {"context": "table", "action": "click",
                                           "row": "first", "label": "Edit"}},
            {"step_no": 2, "intent_hint": {"context": "table", "action": "click",
                                           "row": "Acme", "label": "Delete"}},
            {"step_no": 3, "intent_hint": {"context": "form", "action": "click",
                                           "label": "Confirm"}},
        ]
        case = {"case_name": "two clicks", "steps": steps}
        assert inject_inline_edit_anchors(case) == 1
        assert steps[2]["intent_hint"]["container_anchor"] == {"row": "Acme"}

    def test_existing_anchor_preserved(self):
        steps = [
            {"step_no": 1, "intent_hint": {"context": "table", "action": "click",
                                           "row": "first", "label": "Edit"}},
            {"step_no": 2, "intent_hint": {"context": "form", "action": "fill",
                                           "label": "Name",
                                           "container_anchor":
                                               {"row": "explicit"}}},
        ]
        case = {"case_name": "explicit anchor", "steps": steps}
        assert inject_inline_edit_anchors(case) == 0
        assert steps[1]["intent_hint"]["container_anchor"] == {"row": "explicit"}

    def test_malformed_input_tolerated(self):
        assert inject_inline_edit_anchors(None) == 0
        assert inject_inline_edit_anchors({}) == 0
        assert inject_inline_edit_anchors({"steps": "nope"}) == 0
        case = {"steps": ["not-a-dict", {"no_hint": True},
                          {"intent_hint": {"context": "form",
                                           "action": "fill"}}]}
        assert inject_inline_edit_anchors(case) == 0


class TestHintEntryListInjection:
    """inject_inline_edit_anchors_for_hints on the DB IntentHints shape."""

    def test_db_entry_list_gets_anchors(self):
        entries = [
            {"step_no": 1, "action": "click",
             "target": {"type": "menu", "label": "TaskBoard"}},
            {"step_no": 2, "context": "table", "action": "click",
             "target_type": "button", "label": "Edit", "row": "first"},
            {"step_no": 3, "context": "form", "action": "fill",
             "target_type": "input", "label": "Task title",
             "value": "updated_{ts}"},
            {"step_no": 4, "context": "form", "action": "click",
             "target_type": "button", "label": "Save Task"},
        ]
        injected = inject_inline_edit_anchors_for_hints(entries)
        assert injected == 2
        assert entries[2]["container_anchor"] == {"row": "first"}
        assert entries[3]["container_anchor"] == {"row": "first"}
        assert "container_anchor" not in entries[0]
        assert "container_anchor" not in entries[1]

    def test_nav_entry_resets(self):
        entries = [
            {"step_no": 1, "context": "table", "action": "click",
             "row": "first", "label": "Edit"},
            # Project navigator entry prepended by the hint builder —
            # action navigate must reset the pending row.
            {"step_no": 2, "action": "navigate"},
            {"step_no": 3, "context": "form", "action": "fill",
             "label": "Name"},
        ]
        assert inject_inline_edit_anchors_for_hints(entries) == 0
        assert "container_anchor" not in entries[2]

    def test_malformed_input_tolerated(self):
        assert inject_inline_edit_anchors_for_hints(None) == 0
        assert inject_inline_edit_anchors_for_hints("nope") == 0
        assert inject_inline_edit_anchors_for_hints(
            [None, "x", {"context": "form", "action": "fill"}]) == 0
