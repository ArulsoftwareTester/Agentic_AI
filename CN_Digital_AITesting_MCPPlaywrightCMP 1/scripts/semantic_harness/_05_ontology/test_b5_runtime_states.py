"""B5 — Runtime State Dimension: RuntimeState schema + executor precondition tests.

Verifies (spec §2.3):
  1. RuntimeState schema (name/detect/affects defaults).
  2. PageRuntimeStates (page + runtime_states list).
  3. Ontology.runtime_states defaults to empty list (zero regression).
  4. Stage 0 infer_runtime_states produces table_has_data / modal_opened
     from element_registry component usage.
  5. Executor precondition check (page_template.py.tpl): the B5 block is
     present in the template and aborts an affected action when the detect
     expression matches 0 elements (simulated, no browser needed).
"""
import asyncio
import sys
from pathlib import Path

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_schema import (
    Ontology,
    PageRuntimeStates,
    RuntimeState,
)


# ── Schema tests ────────────────────────────────────────────────────────────


class TestRuntimeStateSchema:
    """RuntimeState model field defaults + types."""

    def test_default_empty_runtime_state(self):
        rs = RuntimeState()
        assert rs.name == ""
        assert rs.detect == ""
        assert rs.affects == []

    def test_runtime_state_full_construction(self):
        rs = RuntimeState(
            name="table_has_data",
            detect="table tbody tr",
            affects=["delete_row", "edit_row", "row_select"],
        )
        assert rs.name == "table_has_data"
        assert rs.detect == "table tbody tr"
        assert rs.affects == ["delete_row", "edit_row", "row_select"]

    def test_page_runtime_states_default(self):
        prs = PageRuntimeStates()
        assert prs.page == ""
        assert prs.runtime_states == []

    def test_page_runtime_states_with_states(self):
        prs = PageRuntimeStates(
            page="CasePage",
            runtime_states=[
                RuntimeState(name="modal_opened", detect=".ant-modal-content",
                             affects=["modal_submit", "modal_cancel"]),
            ],
        )
        assert prs.page == "CasePage"
        assert len(prs.runtime_states) == 1
        assert prs.runtime_states[0].name == "modal_opened"


class TestOntologyRuntimeStates:
    """Ontology.runtime_states default + assignment."""

    def test_default_empty(self):
        o = Ontology(project="test")
        assert o.runtime_states == []

    def test_assign_runtime_states(self):
        o = Ontology(project="test")
        o.runtime_states = [
            PageRuntimeStates(
                page="CasePage",
                runtime_states=[
                    RuntimeState(name="table_has_data", detect="table tbody tr",
                                 affects=["delete_row"]),
                ],
            ),
        ]
        assert len(o.runtime_states) == 1
        assert o.runtime_states[0].page == "CasePage"
        assert o.runtime_states[0].runtime_states[0].name == "table_has_data"


# ── infer_runtime_states tests (spec §2.3.2) ────────────────────────────────


def _make_element_entry(element_id, page, element_type, label="", requires_interaction=False):
    """Build a real ElementEntry for the inference test."""
    from semantic_harness._15_semantic_model.element_registry_builder import ElementEntry
    return ElementEntry(
        element_id=element_id,
        page=page,
        element_type=element_type,
        label=label,
        requires_interaction=requires_interaction,
    )


class TestInferRuntimeStates:
    """Stage 0 infer_runtime_states: table/modal detection from element_registry."""

    def test_infers_table_and_modal_states(self):
        from semantic_harness._05_ontology.ontology_manager import infer_runtime_states

        o = Ontology(project="test")
        entries = [
            _make_element_entry("1", "CasePage", "table_column", label="Case ID"),
            _make_element_entry("2", "CasePage", "modal_trigger", label="Add Case"),
        ]

        added = infer_runtime_states(o, entries)

        assert added == 1
        assert len(o.runtime_states) == 1
        prs = o.runtime_states[0]
        assert prs.page == "CasePage"
        names = {rs.name for rs in prs.runtime_states}
        assert names == {"table_has_data", "modal_opened"}
        # Verify detect expressions + affects.
        table_state = next(rs for rs in prs.runtime_states if rs.name == "table_has_data")
        assert table_state.detect == "table tbody tr"
        assert "delete_row" in table_state.affects
        modal_state = next(rs for rs in prs.runtime_states if rs.name == "modal_opened")
        assert modal_state.detect == ".ant-modal-content"
        assert "modal_submit" in modal_state.affects

    def test_modal_detected_via_requires_interaction_flag(self):
        from semantic_harness._05_ontology.ontology_manager import infer_runtime_states

        o = Ontology(project="test")
        # A button (not modal_trigger) but with requires_interaction=True → modal.
        entries = [
            _make_element_entry("1", "FormPage", "button", label="Submit",
                                requires_interaction=True),
        ]

        added = infer_runtime_states(o, entries)

        assert added == 1
        prs = o.runtime_states[0]
        assert prs.page == "FormPage"
        assert prs.runtime_states[0].name == "modal_opened"

    def test_no_states_for_plain_form_page(self):
        from semantic_harness._05_ontology.ontology_manager import infer_runtime_states

        o = Ontology(project="test")
        entries = [
            _make_element_entry("1", "FormPage", "form_field", label="Name"),
            _make_element_entry("2", "FormPage", "button", label="Save"),
        ]

        added = infer_runtime_states(o, entries)

        assert added == 0
        assert o.runtime_states == []

    def test_empty_registry_is_no_op(self):
        from semantic_harness._05_ontology.ontology_manager import infer_runtime_states

        o = Ontology(project="test")
        added = infer_runtime_states(o, [])
        assert added == 0
        assert o.runtime_states == []

    def test_accepts_dict_entries(self):
        """infer_runtime_states also accepts plain dicts (robustness)."""
        from semantic_harness._05_ontology.ontology_manager import infer_runtime_states

        o = Ontology(project="test")
        entries = [
            {"page": "DictPage", "element_type": "table_column", "label": "Col"},
            {"page": "DictPage", "element_type": "modal_trigger", "label": "Open"},
        ]

        added = infer_runtime_states(o, entries)

        assert added == 1
        prs = o.runtime_states[0]
        assert prs.page == "DictPage"
        assert {rs.name for rs in prs.runtime_states} == {"table_has_data", "modal_opened"}

    def test_multiple_pages_get_separate_entries(self):
        from semantic_harness._05_ontology.ontology_manager import infer_runtime_states

        o = Ontology(project="test")
        entries = [
            _make_element_entry("1", "TablePage", "table_column", label="Col"),
            _make_element_entry("2", "ModalPage", "modal_trigger", label="Open"),
        ]

        added = infer_runtime_states(o, entries)

        assert added == 2
        pages = {prs.page for prs in o.runtime_states}
        assert pages == {"TablePage", "ModalPage"}


# ── Executor precondition check tests (spec §2.3.3) ─────────────────────────


class TestExecutorPreconditionCheck:
    """Verify the B5 runtime_state check is present in the executor template
    and behaves correctly (aborts affected action when detect count == 0).

    The template is a .tpl (not importable as a module), so we (a) assert the
    B5 block string is present in the template file, and (b) simulate the
    exact precondition logic against a fake async page to verify behavior.
    """

    _TEMPLATE_PATH = (
        Path(__file__).resolve().parents[3]
        / "src" / "mcp_server" / "projects" / "testing_coworker"
        / "templates" / "page_template.py.tpl"
    )

    def test_template_contains_b5_block(self):
        """The executor template must contain the B5 runtime_state check."""
        assert self._TEMPLATE_PATH.exists(), f"template missing: {self._TEMPLATE_PATH}"
        text = self._TEMPLATE_PATH.read_text(encoding="utf-8")
        assert "B5-RuntimeState" in text, "B5-RuntimeState marker missing"
        assert "_runtime_states = target.get(\"runtime_states\")" in text
        assert "precondition {_rs_name} not met" in text
        # The check must run BEFORE the main action dispatch.
        b5_idx = text.index("B5-RuntimeState")
        main_idx = text.index("# Main execution")
        assert b5_idx < main_idx, "B5 check must precede the action dispatch"

    def test_precondition_aborts_when_detect_count_zero(self):
        """Simulated executor logic: affected action aborts when detect==0."""
        target = {
            "runtime_states": [
                {
                    "name": "table_has_data",
                    "detect": "table tbody tr",
                    "affects": ["delete_row", "edit_row"],
                },
            ],
        }
        action = "delete_row"
        fake_page = _FakePage(locator_count=0)

        ok, err = _simulate_b5_check(target, action, fake_page)

        assert ok is False
        assert "table_has_data" in err

    def test_precondition_passes_when_detect_count_nonzero(self):
        """Simulated executor logic: action proceeds when detect>0."""
        target = {
            "runtime_states": [
                {
                    "name": "table_has_data",
                    "detect": "table tbody tr",
                    "affects": ["delete_row"],
                },
            ],
        }
        action = "delete_row"
        fake_page = _FakePage(locator_count=3)

        ok, err = _simulate_b5_check(target, action, fake_page)

        assert ok is True
        assert err is None

    def test_precondition_skips_unaffected_action(self):
        """Action not in affects list → no precondition verification."""
        target = {
            "runtime_states": [
                {
                    "name": "table_has_data",
                    "detect": "table tbody tr",
                    "affects": ["delete_row"],
                },
            ],
        }
        action = "fill"  # not in affects
        fake_page = _FakePage(locator_count=0)  # would abort if checked

        ok, err = _simulate_b5_check(target, action, fake_page)

        assert ok is True
        assert err is None

    def test_no_runtime_states_is_no_op(self):
        """Empty runtime_states (legacy) → no precondition check, proceeds."""
        target = {}
        action = "click"
        fake_page = _FakePage(locator_count=0)

        ok, err = _simulate_b5_check(target, action, fake_page)

        assert ok is True
        assert err is None


class _FakeLocator:
    """Fake Playwright locator returning a configurable count()."""

    def __init__(self, count_value):
        self._count_value = count_value

    async def count(self):
        return self._count_value


class _FakePage:
    """Fake Playwright Page whose locator(selector) returns a _FakeLocator."""

    def __init__(self, locator_count):
        self._locator_count = locator_count

    def locator(self, selector):
        return _FakeLocator(self._locator_count)


def _simulate_b5_check(target, action, page):
    """Replicate the page_template.py.tpl B5-RuntimeState block exactly.

    Returns (ok, err) where ok=False and err set when a precondition is not
    met (detect count == 0 for an affected action). Mirrors the template
    logic so the behavior is unit-testable without a browser. The fake
    locator's count() coroutine has no real I/O, so asyncio.run() suffices.
    """
    _action = action
    _runtime_states = target.get("runtime_states") if isinstance(target, dict) else None
    if _runtime_states:
        for _rs in _runtime_states:
            _rs_name = _rs.get("name", "") if isinstance(_rs, dict) else getattr(_rs, "name", "")
            _affects = _rs.get("affects", []) if isinstance(_rs, dict) else getattr(_rs, "affects", [])
            if _action in _affects:
                _detect = _rs.get("detect", "") if isinstance(_rs, dict) else getattr(_rs, "detect", "")
                if _detect:
                    _count = asyncio.run(page.locator(_detect).count())
                    if _count == 0:
                        return False, f"precondition {_rs_name} not met"
    return True, None


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
