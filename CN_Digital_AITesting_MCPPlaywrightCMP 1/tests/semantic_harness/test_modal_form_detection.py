"""Unit tests for modal/conditional form field detection — Task 5 (2026-08-02).

Background:
    fe_probe.py statically scans form_field elements from .tsx source, but
    could not recognize whether a form_field lives inside a <Modal>/<Drawer>.
    The Account page registers an "Environment Name" form_field that is
    actually inside a modal — at case execution time the fill step failed
    because the input was not in the DOM until the modal was opened.

Task 5 adds:
  - fe_probe._is_inside_modal: checks whether a Form.Item position is within
    a <Modal>...</Modal> or <Drawer>...</Drawer> block.
  - LabelEntry.requires_interaction: set True by fe_probe when the form_field
    is inside a modal/drawer.
  - element_case_builder._build_form_field_steps: when requires_interaction=True,
    inserts a precondition step ("Click the 'X' button to open the modal")
    before the fill step; when the modal trigger label cannot be inferred,
    skips the case and logs a WARNING.

Tests cover:
  1. form_field inside <Modal> → requires_interaction=True
  2. form_field inside <Drawer> → requires_interaction=True
  3. form_field NOT inside Modal/Drawer → requires_interaction=False
  4. element_case_builder: requires_interaction=True + modal_trigger_label →
     precondition step inserted before fill
  5. element_case_builder: requires_interaction=True + no modal_trigger_label →
     case skipped + WARNING logged
  6. element_case_builder: requires_interaction=False → no precondition step
     (regression guard, behavior unchanged)
  7. _is_inside_modal / _find_modal_drawer_blocks edge cases (self-closing
     modal, multiple modals, position outside blocks)
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict

import pytest

from semantic_harness._10_source_probe.fe_probe import (
    _find_modal_drawer_blocks,
    _is_inside_modal,
    probe_page_component,
)
from semantic_harness._60_generator.element_case_builder import (
    _build_form_field_steps,
    build_element_case_steps,
)


# ── Test helpers ────────────────────────────────────────────────────────────

def _make_form_field_op(
    page: str = "Account",
    label: str = "Environment Name",
    action: str = "fill",
    field_type: str = "text",
    requires_interaction: bool = False,
    modal_trigger_label: str = "",
    submit_button_label: str = "Save",
    applicable: bool = True,
) -> Dict[str, Any]:
    """Build a minimal form_field operation dict for testing."""
    return {
        "operation_id": f"op-form_field-{action}",
        "element_id": f"elem-form_field-{label}",
        "page": page,
        "element_type": "form_field",
        "label": label,
        "action": action,
        "intent_hint": {
            "action": action,
            "target_type": "form_field",
            "label": label,
            "container_anchor": "",
            "value": "",
            "field_type": field_type,
        },
        "applicable": applicable,
        "skip_reason": "",
        "requires_interaction": requires_interaction,
        "modal_trigger_label": modal_trigger_label,
        "submit_button_label": submit_button_label,
    }


# ── Test 1: form_field inside <Modal> → requires_interaction=True ───────────

class TestFormFieldInsideModal:
    """form_field inside <Modal>...</Modal> → requires_interaction=True."""

    def test_form_field_inside_modal_gets_requires_interaction(self, tmp_path):
        """Form.Item inside <Modal> → LabelEntry.requires_interaction=True.

        Reproduces the Account page scenario from the task description: the
        "Environment Name" form_field is inside the "Add Environment" modal.
        """
        page_file = tmp_path / "Account.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input, Modal } from 'antd';

const Account = () => (
    <Modal title="Add Environment" visible={true}>
        <Form>
            <Form.Item label="Environment Name" name="environmentName">
                <Input />
            </Form.Item>
        </Form>
    </Modal>
);
export default Account;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Account", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1, (
            f"Expected 1 form_field, got {len(form_fields)}"
        )
        assert form_fields[0].label == "Environment Name"
        assert form_fields[0].requires_interaction is True, (
            f"form_field inside <Modal> should have requires_interaction=True, "
            f"got {form_fields[0].requires_interaction}"
        )

    def test_form_field_inside_modal_with_attributes(self, tmp_path):
        """Form.Item inside <Modal> with multi-line attributes (visible, onCancel, footer)."""
        page_file = tmp_path / "Account.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input, Modal } from 'antd';

const Account = () => (
    <Modal
        title="Edit Account"
        visible={visible}
        onCancel={handleCancel}
        footer={[<Button key="save">Save</Button>]}
    >
        <Form>
            <Form.Item label="Account Name" name="accountName">
                <Input />
            </Form.Item>
        </Form>
    </Modal>
);
export default Account;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Account", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        assert form_fields[0].requires_interaction is True

    def test_multiple_form_fields_inside_modal_all_marked(self, tmp_path):
        """Multiple Form.Item elements inside the same <Modal> → all marked."""
        page_file = tmp_path / "Account.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input, Modal } from 'antd';

const Account = () => (
    <Modal title="Add Environment" visible={true}>
        <Form>
            <Form.Item label="Environment Name" name="envName"><Input /></Form.Item>
            <Form.Item label="Description" name="description"><Input /></Form.Item>
            <Form.Item label="URL" name="url"><Input /></Form.Item>
        </Form>
    </Modal>
);
export default Account;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Account", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 3
        for f in form_fields:
            assert f.requires_interaction is True, (
                f"form_field '{f.label}' inside <Modal> should have "
                f"requires_interaction=True, got {f.requires_interaction}"
            )


# ── Test 2: form_field inside <Drawer> → requires_interaction=True ──────────

class TestFormFieldInsideDrawer:
    """form_field inside <Drawer>...</Drawer> → requires_interaction=True."""

    def test_form_field_inside_drawer_gets_requires_interaction(self, tmp_path):
        """Form.Item inside <Drawer> → LabelEntry.requires_interaction=True."""
        page_file = tmp_path / "Account.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input, Drawer } from 'antd';

const Account = () => (
    <Drawer title="Filter Accounts" visible={true}>
        <Form>
            <Form.Item label="Account Name" name="accountName">
                <Input />
            </Form.Item>
        </Form>
    </Drawer>
);
export default Account;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Account", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        assert form_fields[0].requires_interaction is True, (
            f"form_field inside <Drawer> should have requires_interaction=True, "
            f"got {form_fields[0].requires_interaction}"
        )

    def test_form_field_inside_drawer_with_attributes(self, tmp_path):
        """Form.Item inside <Drawer> with placement/width attributes."""
        page_file = tmp_path / "Account.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input, Drawer } from 'antd';

const Account = () => (
    <Drawer title="Advanced Filter" placement="right" width={400} visible={true}>
        <Form>
            <Form.Item label="Status" name="status">
                <Input />
            </Form.Item>
        </Form>
    </Drawer>
);
export default Account;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Account", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        assert form_fields[0].requires_interaction is True


# ── Test 3: form_field NOT inside Modal/Drawer → requires_interaction=False ─

class TestFormFieldOutsideModal:
    """form_field NOT inside Modal/Drawer → requires_interaction=False."""

    def test_form_field_in_plain_form(self, tmp_path):
        """Form.Item inside <Form> (no Modal/Drawer) → requires_interaction=False."""
        page_file = tmp_path / "Account.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input } from 'antd';

const Account = () => (
    <Form>
        <Form.Item label="Environment Name" name="environmentName">
            <Input />
        </Form.Item>
    </Form>
);
export default Account;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Account", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        assert form_fields[0].requires_interaction is False, (
            f"form_field outside Modal/Drawer should have "
            f"requires_interaction=False, got {form_fields[0].requires_interaction}"
        )

    def test_form_field_after_modal_closed(self, tmp_path):
        """Form.Item AFTER </Modal> (outside the block) → requires_interaction=False.

        Guards against a regex bug where the modal block end is miscalculated,
        causing form_fields after the modal to be wrongly marked.
        """
        page_file = tmp_path / "Account.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input, Modal } from 'antd';

const Account = () => (
    <div>
        <Modal title="Add Environment" visible={true}>
            <Form>
                <Form.Item label="Modal Field" name="modalField">
                    <Input />
                </Form.Item>
            </Form>
        </Modal>
        <Form>
            <Form.Item label="Page Field" name="pageField">
                <Input />
            </Form.Item>
        </Form>
    </div>
);
export default Account;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Account", tmp_path)
        form_fields = {l.label: l for l in labels if l.element_type == "form_field"}
        assert "Modal Field" in form_fields
        assert "Page Field" in form_fields
        assert form_fields["Modal Field"].requires_interaction is True, (
            "form_field inside <Modal> should be marked requires_interaction=True"
        )
        assert form_fields["Page Field"].requires_interaction is False, (
            "form_field OUTSIDE <Modal> (after </Modal>) should be "
            "requires_interaction=False"
        )

    def test_form_field_before_modal(self, tmp_path):
        """Form.Item BEFORE <Modal> (outside the block) → requires_interaction=False."""
        page_file = tmp_path / "Account.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input, Modal } from 'antd';

const Account = () => (
    <div>
        <Form>
            <Form.Item label="Page Field" name="pageField">
                <Input />
            </Form.Item>
        </Form>
        <Modal title="Add Environment" visible={true}>
            <Form>
                <Form.Item label="Modal Field" name="modalField">
                    <Input />
                </Form.Item>
            </Form>
        </Modal>
    </div>
);
export default Account;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Account", tmp_path)
        form_fields = {l.label: l for l in labels if l.element_type == "form_field"}
        assert form_fields["Page Field"].requires_interaction is False
        assert form_fields["Modal Field"].requires_interaction is True


# ── Test 4: _is_inside_modal / _find_modal_drawer_blocks edge cases ─────────

class TestIsInsideModalEdgeCases:
    """Unit tests for _is_inside_modal and _find_modal_drawer_blocks."""

    def test_position_inside_modal_block(self):
        """Position between <Modal> and </Modal> → True."""
        content = "<Modal title='X'>some content here</Modal>"
        # Position of 's' in 'some' (inside the modal block)
        pos = content.find("some")
        assert _is_inside_modal(pos, content) is True

    def test_position_before_modal_block(self):
        """Position before <Modal> → False."""
        content = "before content <Modal title='X'>inside</Modal>"
        pos = content.find("before")
        assert _is_inside_modal(pos, content) is False

    def test_position_after_modal_block(self):
        """Position after </Modal> → False."""
        content = "<Modal title='X'>inside</Modal> after content"
        pos = content.find("after")
        assert _is_inside_modal(pos, content) is False

    def test_position_inside_drawer_block(self):
        """Position between <Drawer> and </Drawer> → True."""
        content = "<Drawer title='X'>drawer content</Drawer>"
        pos = content.find("drawer")
        assert _is_inside_modal(pos, content) is True

    def test_self_closing_modal_not_a_block(self):
        """Self-closing <Modal /> has no body → no blocks detected.

        A self-closing modal cannot contain a Form.Item, so it should not
        produce a block range.
        """
        content = "<Modal title='X' />"
        blocks = _find_modal_drawer_blocks(content)
        assert blocks == [], (
            f"Self-closing <Modal /> should produce no blocks, got {blocks}"
        )

    def test_multiple_modals_detected(self):
        """Two <Modal> blocks → two ranges returned."""
        content = (
            "<Modal title='A'>first</Modal>"
            "<Modal title='B'>second</Modal>"
        )
        blocks = _find_modal_drawer_blocks(content)
        assert len(blocks) == 2, (
            f"Expected 2 modal blocks, got {len(blocks)}: {blocks}"
        )

    def test_mixed_modal_and_drawer(self):
        """One <Modal> + one <Drawer> → two blocks returned."""
        content = (
            "<Modal title='A'>modal content</Modal>"
            "<Drawer title='B'>drawer content</Drawer>"
        )
        blocks = _find_modal_drawer_blocks(content)
        assert len(blocks) == 2

    def test_no_modal_or_drawer_returns_empty(self):
        """Content with no <Modal>/<Drawer> → empty list."""
        content = "<div><Form><Form.Item label='X'><Input /></Form.Item></Form></div>"
        blocks = _find_modal_drawer_blocks(content)
        assert blocks == []

    def test_word_boundary_excludes_custom_modal(self):
        """<CustomModal> should NOT be matched as <Modal> (word boundary).

        _MODAL_OPEN_RE uses <Modal\b which requires a non-word char after
        'Modal'. <CustomModal> starts with '<Custom', so '<Modal' is not
        present as a substring at the '<' position.
        """
        content = "<CustomModal title='X'>content</CustomModal>"
        blocks = _find_modal_drawer_blocks(content)
        # <CustomModal is NOT matched by <Modal\b, so no blocks.
        # (The close tag </CustomModal> also doesn't match </Modal>.)
        assert blocks == [], (
            f"<CustomModal> should not be matched as <Modal>, got {blocks}"
        )

    def test_unmatched_close_tag_skipped(self):
        """<Modal> without </Modal> → block skipped (no crash)."""
        content = "<Modal title='X'>content without close tag"
        blocks = _find_modal_drawer_blocks(content)
        assert blocks == [], (
            f"Unclosed <Modal> should produce no blocks, got {blocks}"
        )


# ── Test 5: element_case_builder precondition step for requires_interaction ─

class TestFormFieldRequiresInteractionPrecondition:
    """element_case_builder: requires_interaction=True form_field gets a
    precondition step before the fill step, OR is skipped when the modal
    trigger label cannot be inferred.
    """

    def test_requires_interaction_with_trigger_label_inserts_precondition(self):
        """requires_interaction=True + modal_trigger_label='Add' → 4 steps:
        nav(1), precondition(2), fill(3), verify(4).
        """
        op = _make_form_field_op(
            requires_interaction=True,
            modal_trigger_label="Add",
        )
        steps = _build_form_field_steps(op, "fill", "P1", "Create Entity")
        assert len(steps) == 4, (
            f"Expected 4 steps (nav + precondition + fill + verify), "
            f"got {len(steps)}: {steps}"
        )
        # Step 1: navigate
        assert steps[0]["step_no"] == 1
        assert "Click header menu" in steps[0]["action"] or "Navigate" in steps[0]["action"]
        # Step 2: precondition — open the modal
        assert steps[1]["step_no"] == 2
        assert steps[1]["action"] == "Click the 'Add' button to open the modal", (
            f"Expected precondition step 'Click the 'Add' button to open the modal', "
            f"got '{steps[1]['action']}'"
        )
        assert steps[1]["expected"] == "Modal dialog opens"
        # Step 3: fill
        assert steps[2]["step_no"] == 3
        assert "Fill '" in steps[2]["action"]
        assert "Environment Name" in steps[2]["action"]
        # Step 4: verify
        assert steps[3]["step_no"] == 4
        assert "Verify" in steps[3]["action"]
        assert "Environment Name" in steps[3]["action"]

    def test_requires_interaction_without_trigger_label_skips_with_warning(self, caplog):
        """requires_interaction=True + no modal_trigger_label → return [] +
        WARNING logged."""
        op = _make_form_field_op(
            requires_interaction=True,
            modal_trigger_label="",  # cannot infer precondition
        )
        with caplog.at_level(logging.WARNING):
            steps = _build_form_field_steps(op, "fill", "P1", "Create Entity")
        assert steps == [], (
            f"Expected empty steps (skip) when modal_trigger_label is missing, "
            f"got {len(steps)} steps"
        )
        assert any(
            "cannot infer precondition step" in record.message
            and "Environment Name" in record.message
            for record in caplog.records
        ), (
            f"Expected WARNING about 'cannot infer precondition step' for "
            f"'Environment Name', got logs: {[r.message for r in caplog.records]}"
        )

    def test_requires_interaction_false_no_precondition_step(self):
        """requires_interaction=False → 3 steps: nav(1), fill(2), verify(3).
        Regression guard: behavior unchanged from before Task 5.
        """
        op = _make_form_field_op(
            requires_interaction=False,
            modal_trigger_label="Add",  # should be IGNORED when requires_interaction=False
        )
        steps = _build_form_field_steps(op, "fill", "P1", "Create Entity")
        assert len(steps) == 3, (
            f"Expected 3 steps (nav + fill + verify) for non-modal form_field, "
            f"got {len(steps)}: {steps}"
        )
        # No step should mention "open the modal"
        for step in steps:
            assert "open the modal" not in step["action"], (
                f"Non-modal form_field should NOT have a precondition step, "
                f"but found '{step['action']}'"
            )
        # Step 1: navigate
        assert steps[0]["step_no"] == 1
        # Step 2: fill
        assert steps[1]["step_no"] == 2
        assert "Fill '" in steps[1]["action"]
        # Step 3: verify
        assert steps[2]["step_no"] == 3
        assert "Verify" in steps[2]["action"]

    def test_requires_interaction_default_no_precondition_step(self):
        """Operation dict without requires_interaction field → no precondition.
        Backward compat: old operation dicts (pre-Task 5) still work.
        """
        op = _make_form_field_op()
        # Remove the field entirely to simulate a pre-Task 5 operation dict
        op.pop("requires_interaction", None)
        op.pop("modal_trigger_label", None)
        steps = _build_form_field_steps(op, "fill", "P1", "Create Entity")
        assert len(steps) == 3
        for step in steps:
            assert "open the modal" not in step["action"]

    def test_precondition_step_for_verify_value_action(self):
        """requires_interaction=True + action=verify_value → 3 steps:
        nav(1), precondition(2), verify(3).
        """
        op = _make_form_field_op(
            action="verify_value",
            requires_interaction=True,
            modal_trigger_label="Add",
        )
        steps = _build_form_field_steps(op, "verify_value", "P34", "Field Verify Format")
        assert len(steps) == 3, (
            f"Expected 3 steps (nav + precondition + verify), got {len(steps)}"
        )
        assert steps[1]["action"] == "Click the 'Add' button to open the modal"
        assert "Verify" in steps[2]["action"]

    def test_precondition_step_for_boundary_action(self):
        """requires_interaction=True + action=boundary_empty → 5 steps:
        nav(1), precondition(2), fill(3), submit(4), verify(5).
        """
        op = _make_form_field_op(
            action="boundary_empty",
            requires_interaction=True,
            modal_trigger_label="Add",
        )
        steps = _build_form_field_steps(op, "boundary_empty", "P30", "Field Boundary Empty")
        assert len(steps) == 5, (
            f"Expected 5 steps (nav + precondition + fill + submit + verify), "
            f"got {len(steps)}"
        )
        assert steps[1]["action"] == "Click the 'Add' button to open the modal"
        # Step 3: fill boundary value
        assert "Fill '" in steps[2]["action"]
        # Step 4: click submit
        assert "Click 'Save' button" in steps[3]["action"]
        # Step 5: verify boundary handling
        assert "Verify" in steps[4]["action"]

    def test_build_element_case_steps_dispatches_precondition(self):
        """build_element_case_steps (public dispatcher) also inserts precondition
        when requires_interaction=True.

        Verifies the precondition logic is reachable through the public API,
        not just _build_form_field_steps directly.
        """
        op = _make_form_field_op(
            requires_interaction=True,
            modal_trigger_label="Add Environment",
        )
        steps = build_element_case_steps(op)
        assert len(steps) == 4, (
            f"Expected 4 steps via build_element_case_steps, got {len(steps)}"
        )
        # The precondition step should be present (step 2)
        precondition_actions = [
            s["action"] for s in steps
            if "open the modal" in s.get("action", "")
        ]
        assert len(precondition_actions) == 1, (
            f"Expected exactly 1 precondition step, got {precondition_actions}"
        )
        assert "Add Environment" in precondition_actions[0]

    def test_build_element_case_steps_skips_when_no_trigger_label(self, caplog):
        """build_element_case_steps skips the case when requires_interaction=True
        but modal_trigger_label is missing."""
        op = _make_form_field_op(
            requires_interaction=True,
            modal_trigger_label="",
        )
        with caplog.at_level(logging.WARNING):
            steps = build_element_case_steps(op)
        assert steps == [], (
            f"Expected empty steps when modal_trigger_label is missing, "
            f"got {len(steps)} steps"
        )


# ── Test 6: Step numbering is sequential (no gaps) ──────────────────────────

class TestStepNumberingWithPrecondition:
    """When a precondition step is inserted, step_no must be sequential
    (1, 2, 3, 4) with no gaps — not (1, 0, 0, 0) or (1, 2, 2, 3).
    """

    def test_step_numbers_sequential_with_precondition(self):
        """4 steps with precondition → step_no = [1, 2, 3, 4]."""
        op = _make_form_field_op(
            requires_interaction=True,
            modal_trigger_label="Add",
        )
        steps = _build_form_field_steps(op, "fill", "P1", "Create Entity")
        step_nos = [s["step_no"] for s in steps]
        assert step_nos == [1, 2, 3, 4], (
            f"Expected step_no [1, 2, 3, 4], got {step_nos}"
        )

    def test_step_numbers_sequential_without_precondition(self):
        """3 steps without precondition → step_no = [1, 2, 3]."""
        op = _make_form_field_op(requires_interaction=False)
        steps = _build_form_field_steps(op, "fill", "P1", "Create Entity")
        step_nos = [s["step_no"] for s in steps]
        assert step_nos == [1, 2, 3], (
            f"Expected step_no [1, 2, 3], got {step_nos}"
        )
