"""P1-Task9 (2026-08-07): Extend container_anchor to other table-context step builders.

Audit findings (per Task 9 spec):

1. case_matrix_generators.py:
   - ``_build_select_row_step`` is the ONLY table-context step builder that
     targets a table element (``target.type="row"``). It was already handled
     by Task 8 (populates ``container_anchor`` when ``page_name`` is provided).
   - Other builders are GENERIC and do NOT target table content:
     * ``_build_verify_step``   -> ``target.type="text"``  (text visibility check)
     * ``_build_click_step``    -> ``target.type="button"`` (generic button click)
     * ``_build_fill_step``     -> ``target.type="input"``  (form fill)
     * ``_build_navigate_step`` -> ``target.type="menu"``   (navigation)
   - Per conservative guidance ("only modify builders that clearly target
     TABLE content"), NO changes are needed beyond Task 8.
   - The "edit on first row" (A2) and "delete on first row" (A3) domain
     methods route their row-selection through ``_build_select_row_step``,
     so the container_anchor from Task 8 propagates automatically.

2. element_case_builder.py (added by Task 9 v2, 2026-08-07):
   - ``_build_table_column_steps`` builds steps for table_column operations
     (sort_asc / sort_desc / verify_cell / filter_by) using
     ``_build_intent_hint_from_operation``.
   - ``_build_intent_hint_from_operation`` was previously using the
     technical ``container_anchor: "TableModal"`` string from
     operation_registry, which is INVISIBLE at runtime and cannot be
     matched against DOM ``<th>`` text.
   - Task 9 fix: when ``element_type == "table_column"``, the helper
     ``_resolve_first_column_anchor_for_page`` overrides the technical
     container_anchor with the user-visible
     ``{"first_column": "<label>"}`` derived from element_registry.

3. scenario_templates.py:
   - Has its OWN ``_step()`` builder with a DIFFERENT schema (no
     ``intent_hint`` field — only ``action``/``expected``/``scenario_id``/
     ``scenario_name``/``covers_rules``/``parameter``/``contractType``).
   - Functions are MODULE-LEVEL (not DomainGenerator methods) and have no
     access to ``_has_table_on_page`` / ``_resolve_table_container_anchor``.
   - ``container_anchor`` lives inside ``intent_hint.target.semantic_locator``,
     which scenario_templates steps do NOT carry. The intent_hint (including
     container_anchor) is generated LATER by the backend's
     ``StandardizeTestSteps`` from action text — out of scope for the harness
     generation layer.
   - P2/P3 do NOT call ``_build_select_row_step`` internally; they emit
     "Click 'Edit'/'Delete' button on the first row" as action TEXT.

This test verifies:
  - The "edit on first row" (A2) and "delete on first row" (A3) domain
    methods produce steps with container_anchor via ``_build_select_row_step``
    propagation (Task 8 fix covers them).
  - Cross-domain propagation (DomainB B2 edit / B3 delete on Site page).
  - The other case_matrix_generators builders are NOT table-context (they
    produce non-row target types), documenting why no extension was needed.
  - element_case_builder's ``_build_intent_hint_from_operation`` overrides
    the technical ``container_anchor="TableModal"`` with the user-visible
    ``{"first_column": "<label>"}`` for table_column operations (Task 9 v2).
  - scenario_templates.py P2/P3 use a different schema without intent_hint,
    so container_anchor is not present at generation time (architectural
    finding, not a bug).
"""
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

# Ensure scripts/ is on sys.path for semantic_harness imports
_CMP_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _CMP_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._60_generator.case_matrix_generators import (
    DomainA,
    DomainB,
    DomainGenerator,
)
from semantic_harness._60_generator.element_case_builder import (
    _build_intent_hint_from_operation,
    _resolve_first_column_anchor_for_page,
    _FIRST_COLUMN_CACHE,
)
from semantic_harness._50_scenarios.scenario_templates import (
    scenario_p2_update_entity,
    scenario_p3_delete_entity,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


def _patch_table_helpers(gen: DomainGenerator, monkeypatch, anchor_label: str):
    """Patch _has_table_on_page=True and _resolve_table_container_anchor to
    return a fixed first_column label.

    This isolates the propagation tests from element_registry.json (which may
    be absent in the test environment).
    """
    monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
    monkeypatch.setattr(
        gen,
        "_resolve_table_container_anchor",
        lambda _page, _entity=None: {"first_column": anchor_label},
    )


@pytest.fixture
def gen_a() -> DomainA:
    """Fresh DomainA instance with a clean element-registry cache."""
    DomainGenerator._element_registry_cache = None
    yield DomainA()
    DomainGenerator._element_registry_cache = None


@pytest.fixture
def gen_b() -> DomainB:
    """Fresh DomainB instance with a clean element-registry cache."""
    DomainGenerator._element_registry_cache = None
    yield DomainB()
    DomainGenerator._element_registry_cache = None


def _find_select_row_step(steps: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Find the select-row step in a case's step list.

    The select-row step is the one whose intent_hint.target.type == "row".
    Raises AssertionError if not found (the case must include a select-row step
    for the edit/delete pattern to work).
    """
    for step in steps:
        if not isinstance(step, dict):
            continue
        target = (step.get("intent_hint") or {}).get("target") or {}
        if target.get("type") == "row":
            return step
    raise AssertionError(
        "No select-row step (intent_hint.target.type='row') found in steps: "
        f"{[s.get('action') for s in steps if isinstance(s, dict)]}"
    )


# ── Task 9: "edit on first row" / "delete on first row" propagation ────────


class TestEditOnFirstRowPropagatesAnchor:
    """A2 (edit testcase on Library) routes row-selection through
    _build_select_row_step, so container_anchor propagates from Task 8."""

    def test_a2_edit_testcase_select_row_has_container_anchor(
        self, gen_a, monkeypatch
    ):
        """DomainA._a2_edit_testcase ('edit on first row') produces a
        select-row step with container_anchor when the page has a table."""
        _patch_table_helpers(gen_a, monkeypatch, anchor_label="Test Case ID")
        case = gen_a._a2_edit_testcase()
        assert case is not None
        select_step = _find_select_row_step(case["steps"])
        locator = select_step["intent_hint"]["target"]["semantic_locator"]
        assert locator["context"] == "table"
        assert locator["container_anchor"] == {"first_column": "Test Case ID"}

    def test_a2_edit_testcase_action_text_mentions_first_row(
        self, gen_a, monkeypatch
    ):
        """The select-row step action text references 'first row' (the
        edit-on-first-row pattern)."""
        _patch_table_helpers(gen_a, monkeypatch, anchor_label="Test Case ID")
        case = gen_a._a2_edit_testcase()
        select_step = _find_select_row_step(case["steps"])
        assert "first row" in select_step["action"].lower()

    def test_b2_edit_testsuite_propagates_anchor_cross_domain(
        self, gen_b, monkeypatch
    ):
        """DomainB._b2_edit_testsuite ('edit on first row' on Site page)
        also propagates container_anchor — cross-domain verification."""
        _patch_table_helpers(gen_b, monkeypatch, anchor_label="Test Suite Name")
        case = gen_b._b2_edit_testsuite()
        assert case is not None
        select_step = _find_select_row_step(case["steps"])
        locator = select_step["intent_hint"]["target"]["semantic_locator"]
        assert locator["context"] == "table"
        assert locator["container_anchor"] == {"first_column": "Test Suite Name"}


class TestDeleteOnFirstRowPropagatesAnchor:
    """A3 (delete testcase on Library) routes row-selection through
    _build_select_row_step, so container_anchor propagates from Task 8."""

    def test_a3_delete_testcase_select_row_has_container_anchor(
        self, gen_a, monkeypatch
    ):
        """DomainA._a3_delete_testcase ('delete on first row') produces a
        select-row step with container_anchor when the page has a table."""
        _patch_table_helpers(gen_a, monkeypatch, anchor_label="Test Case ID")
        case = gen_a._a3_delete_testcase()
        assert case is not None
        select_step = _find_select_row_step(case["steps"])
        locator = select_step["intent_hint"]["target"]["semantic_locator"]
        assert locator["context"] == "table"
        assert locator["container_anchor"] == {"first_column": "Test Case ID"}

    def test_a3_delete_testcase_action_text_mentions_first_row(
        self, gen_a, monkeypatch
    ):
        """The select-row step action text references 'first row' (the
        delete-on-first-row pattern)."""
        _patch_table_helpers(gen_a, monkeypatch, anchor_label="Test Case ID")
        case = gen_a._a3_delete_testcase()
        select_step = _find_select_row_step(case["steps"])
        assert "first row" in select_step["action"].lower()

    def test_b3_delete_testsuite_propagates_anchor_cross_domain(
        self, gen_b, monkeypatch
    ):
        """DomainB._b3_delete_testsuite ('delete on first row' on Site page)
        also propagates container_anchor — cross-domain verification."""
        _patch_table_helpers(gen_b, monkeypatch, anchor_label="Test Suite Name")
        case = gen_b._b3_delete_testsuite()
        assert case is not None
        select_step = _find_select_row_step(case["steps"])
        locator = select_step["intent_hint"]["target"]["semantic_locator"]
        assert locator["context"] == "table"
        assert locator["container_anchor"] == {"first_column": "Test Suite Name"}


# ── Task 9: table-less page degrades gracefully (edit/delete patterns) ────


class TestEditDeleteDegradesOnTablelessPage:
    """When the page has NO table, _build_select_row_step returns None and
    _build_case filters it out — the edit/delete case still generates but
    without a select-row step (graceful degradation, no 'No row found'
    failure at execution time)."""

    def test_a3_delete_on_tableless_page_skips_select_row(
        self, gen_a, monkeypatch
    ):
        """On a table-less page, the select-row step is filtered out but the
        rest of the delete case survives."""
        # _build_select_row_step gates on _get_tables_on_page (NOT
        # _has_table_on_page) when page_name is provided — Task 8 reads
        # the table list directly to count tables for action text
        # disambiguation. Patch _get_tables_on_page to return [] so
        # _build_select_row_step returns None and _build_case filters it out.
        monkeypatch.setattr(gen_a, "_get_tables_on_page", lambda _page: [])
        case = gen_a._a3_delete_testcase()
        assert case is not None
        # No select-row step (filtered out because page has no table).
        with pytest.raises(AssertionError):
            _find_select_row_step(case["steps"])
        # But the Delete click + OK + verify steps remain.
        actions = [s["action"] for s in case["steps"] if isinstance(s, dict)]
        assert any("Delete" in a for a in actions)


# ── Task 9: other case_matrix_generators builders are NOT table-context ───


class TestOtherBuildersAreNotTableContext:
    """Document WHY no extension was needed: the other step builders in
    case_matrix_generators.py produce non-table target types, so
    container_anchor (which disambiguates TABLES) does not apply to them.

    Per Task 9 conservative guidance: "only modify builders that clearly
    target TABLE content" — these do not.
    """

    def test_build_verify_step_target_type_is_text(self, gen_a):
        """_build_verify_step produces target.type='text' (generic text
        visibility check), NOT a table cell/column/row verify."""
        step = gen_a._build_verify_step(1, "Some Label", "Label is visible")
        assert step["intent_hint"]["target"]["type"] == "text"

    def test_build_click_step_target_type_is_button(self, gen_a):
        """_build_click_step produces target.type='button' (generic button
        click), NOT a table-row action."""
        step = gen_a._build_click_step(1, "Save")
        assert step["intent_hint"]["target"]["type"] == "button"

    def test_build_fill_step_target_type_is_input(self, gen_a):
        """_build_fill_step produces target.type='input' (form fill), NOT a
        table-cell edit."""
        step = gen_a._build_fill_step(1, "Name", "value")
        assert step["intent_hint"]["target"]["type"] == "input"

    def test_build_navigate_step_target_type_is_menu(self, gen_a):
        """_build_navigate_step produces target.type='menu' (navigation),
        NOT a table-context step."""
        step = gen_a._build_navigate_step(1, "Library", "Test Case Library")
        assert step["intent_hint"]["target"]["type"] == "menu"

    def test_select_row_step_is_the_only_table_context_builder(self, gen_a):
        """_build_select_row_step is the ONLY builder producing
        target.type='row' (table-context). This is why Task 8's fix covers
        all table-row cases in case_matrix_generators.py."""
        step = gen_a._build_select_row_step(1)
        assert step["intent_hint"]["target"]["type"] == "row"


# ── Task 9: scenario_templates.py architectural finding ────────────────────


class TestScenarioTemplatesDifferentSchema:
    """scenario_templates.py P2/P3 use a DIFFERENT step schema (no
    intent_hint field). container_anchor lives inside
    intent_hint.target.semantic_locator, so it CANNOT be added at this layer.

    The intent_hint (including container_anchor) is generated LATER by the
    backend's StandardizeTestSteps from action text — out of scope for the
    harness generation layer.

    P2/P3 do NOT call _build_select_row_step internally; they emit
    "Click 'Edit'/'Delete' button on the first row" as action TEXT.
    """

    def test_p2_update_entity_steps_have_no_intent_hint(self):
        """P2 (Update Entity = 'edit on first row') produces steps WITHOUT
        an intent_hint field — different schema from case_matrix_generators."""
        steps = scenario_p2_update_entity(
            page="Library",
            intents=[],
            rules=None,
            locators=None,
            params={
                "edit_button": "Edit",
                "form_fields": ["Name"],
                "submit_button": "Save",
            },
        )
        assert len(steps) > 0
        for step in steps:
            assert "intent_hint" not in step, (
                "scenario_templates steps use action/expected schema, not "
                "intent_hint — container_anchor cannot live here"
            )

    def test_p2_edit_action_text_mentions_first_row(self):
        """P2 emits 'Click 'Edit' button on the first row' as action text
        (the edit-on-first-row pattern), NOT via _build_select_row_step."""
        steps = scenario_p2_update_entity(
            page="Library",
            intents=[],
            rules=None,
            locators=None,
            params={
                "edit_button": "Edit",
                "form_fields": ["Name"],
                "submit_button": "Save",
            },
        )
        edit_step = next(s for s in steps if "Edit" in s.get("action", ""))
        assert "first row" in edit_step["action"].lower()

    def test_p3_delete_entity_steps_have_no_intent_hint(self):
        """P3 (Delete Entity = 'delete on first row') produces steps WITHOUT
        an intent_hint field — different schema from case_matrix_generators."""
        steps = scenario_p3_delete_entity(
            page="Library",
            intents=[],
            rules=None,
            locators=None,
            search_inventory=None,
            params={"delete_button": "Delete"},
        )
        assert len(steps) > 0
        for step in steps:
            assert "intent_hint" not in step, (
                "scenario_templates steps use action/expected schema, not "
                "intent_hint — container_anchor cannot live here"
            )

    def test_p3_delete_action_text_mentions_first_row(self):
        """P3 emits 'Click 'Delete' button on the first row' as action text
        (the delete-on-first-row pattern), NOT via _build_select_row_step."""
        steps = scenario_p3_delete_entity(
            page="Library",
            intents=[],
            rules=None,
            locators=None,
            search_inventory=None,
            params={"delete_button": "Delete"},
        )
        delete_step = next(s for s in steps if "Delete" in s.get("action", ""))
        assert "first row" in delete_step["action"].lower()

    def test_p2_step_schema_has_expected_not_expectation(self):
        """scenario_templates uses 'expected' key (spec §13.24.3), while
        case_matrix_generators uses 'expectation'. Confirms different schemas."""
        steps = scenario_p2_update_entity(
            page="Library",
            intents=[],
            rules=None,
            locators=None,
            params={
                "edit_button": "Edit",
                "form_fields": ["Name"],
                "submit_button": "Save",
            },
        )
        for step in steps:
            assert "expected" in step
            assert "expectation" not in step


# ── Task 9 v2: element_case_builder.py table_column anchor override ────────


class TestResolveFirstColumnAnchorForPage:
    """P1-Task9 v2: ``_resolve_first_column_anchor_for_page`` reads
    element_registry.json and returns ``{"first_column": "<label>"}`` for
    pages with a table. Returns ``None`` for table-less pages or when
    element_registry is unavailable.

    This is the helper that overrides the technical ``container_anchor``
    string from operation_registry (e.g. "TableModal") with the user-visible
    first-column header text (e.g. "Test Case ID").
    """

    def setup_method(self):
        # Clear the per-page cache so each test re-reads element_registry.
        _FIRST_COLUMN_CACHE.clear()

    def test_table_page_returns_first_column_label(self):
        """Library page (testing_coworker) has a table whose first column
        is 'Test Case ID' — the helper returns this user-visible label."""
        result = _resolve_first_column_anchor_for_page("Library")
        assert result is not None
        assert result == {"first_column": "Test Case ID"}

    def test_table_page_returns_string_label_not_technical_id(self):
        """The returned first_column is a USER-VISIBLE label, NOT a
        technical id like 'TableModal' / 'table_TestID' / 'MainTable'."""
        result = _resolve_first_column_anchor_for_page("Library")
        assert result is not None
        label = result.get("first_column", "")
        # Sanity: technical ids contain 'table' / 'Modal' / are PascalCase
        # multi-word identifiers. The user-visible label "Test Case ID"
        # is a human-readable column header.
        assert label == "Test Case ID"
        assert "Modal" not in label
        assert "table_" not in label.lower()

    def test_table_less_page_returns_none(self):
        """Intent page (testing_coworker) has no table — the helper returns
        None so the caller falls back to the legacy _infer_container_anchor
        result (no false anchor injected)."""
        result = _resolve_first_column_anchor_for_page("Intent")
        assert result is None

    def test_empty_page_name_returns_none(self):
        """Empty page_name short-circuits to None (no file I/O)."""
        assert _resolve_first_column_anchor_for_page("") is None

    def test_unknown_page_returns_none(self):
        """A page not in any element_registry returns None."""
        result = _resolve_first_column_anchor_for_page("NoSuchPage_XYZ")
        assert result is None

    def test_helper_is_cached_per_page(self):
        """Repeated calls for the same page return the cached result without
        re-reading element_registry.json (perf: file I/O only on first call)."""
        first = _resolve_first_column_anchor_for_page("Library")
        # Inject a sentinel into the cache to prove the second call uses it.
        _FIRST_COLUMN_CACHE["Library"] = {"first_column": "CACHE_SENTINEL"}
        second = _resolve_first_column_anchor_for_page("Library")
        assert second == {"first_column": "CACHE_SENTINEL"}
        # Restore for any later tests.
        _FIRST_COLUMN_CACHE.clear()
        assert first == {"first_column": "Test Case ID"}


class TestBuildIntentHintOverridesTechnicalAnchor:
    """P1-Task9 v2: ``_build_intent_hint_from_operation`` overrides the
    technical ``container_anchor="TableModal"`` with the user-visible
    ``{"first_column": "<label>"}`` for table_column operations.

    Covers all 4 table_column actions:
      - sort_asc, sort_desc (verb=click)
      - verify_cell (verb=verify)
      - filter_by (verb=fill)
    """

    def setup_method(self):
        _FIRST_COLUMN_CACHE.clear()

    @staticmethod
    def _make_op(action: str, label: str = "Test Case ID",
                 page: str = "Library") -> Dict[str, Any]:
        """Build a minimal table_column operation dict mimicking
        operation_registry.json structure."""
        return {
            "operation_id": "test-op",
            "element_id": "test-el",
            "page": page,
            "element_type": "table_column",
            "label": label,
            "action": action,
            "intent_hint": {
                "action": "sort" if action.startswith("sort") else
                          ("verify" if action == "verify_cell" else "fill"),
                "target_type": "table_column",
                "label": label,
                # Technical ID from operation_registry_builder — the bug we fix.
                "container_anchor": "TableModal",
                "value": "",
                "field_type": "",
            },
            "applicable": True,
            "skip_reason": "",
        }

    def test_verify_cell_uses_first_column_anchor(self):
        """verify_cell operation on Library produces container_anchor
        ``{"first_column": "Test Case ID"}``, NOT the technical "TableModal"."""
        op = self._make_op("verify_cell")
        hint = _build_intent_hint_from_operation(op)
        anchor = hint["target"]["semantic_locator"]["container_anchor"]
        assert anchor == {"first_column": "Test Case ID"}
        # Technical anchor MUST be overridden (not leak through).
        assert anchor != {"container": "TableModal"}
        assert "TableModal" not in str(anchor)

    def test_sort_asc_uses_first_column_anchor(self):
        """sort_asc operation on Library also uses the first_column anchor."""
        op = self._make_op("sort_asc")
        hint = _build_intent_hint_from_operation(op)
        anchor = hint["target"]["semantic_locator"]["container_anchor"]
        assert anchor == {"first_column": "Test Case ID"}

    def test_sort_desc_uses_first_column_anchor(self):
        """sort_desc operation on Library also uses the first_column anchor."""
        op = self._make_op("sort_desc")
        hint = _build_intent_hint_from_operation(op)
        anchor = hint["target"]["semantic_locator"]["container_anchor"]
        assert anchor == {"first_column": "Test Case ID"}

    def test_filter_by_uses_first_column_anchor(self):
        """filter_by operation on Library also uses the first_column anchor."""
        op = self._make_op("filter_by")
        hint = _build_intent_hint_from_operation(op)
        anchor = hint["target"]["semantic_locator"]["container_anchor"]
        assert anchor == {"first_column": "Test Case ID"}

    def test_table_column_context_is_table(self):
        """table_column operations set semantic_locator.context='table'."""
        op = self._make_op("verify_cell")
        hint = _build_intent_hint_from_operation(op)
        assert hint["target"]["semantic_locator"]["context"] == "table"

    def test_table_less_page_falls_back_to_legacy_anchor(self):
        """When the page has NO table (e.g. Intent), the helper returns None
        and the legacy _infer_container_anchor result is kept (graceful
        degradation — no override, no crash)."""
        op = self._make_op("verify_cell", page="Intent")
        hint = _build_intent_hint_from_operation(op)
        anchor = hint["target"]["semantic_locator"]["container_anchor"]
        # _infer_container_anchor("TableModal") returns
        # {"container": "TableModal", "container_type": "table"} because the
        # name ends with "table" (case-insensitive). The legacy fallback
        # keeps this technical anchor when no user-visible first_column is
        # resolvable.
        assert anchor.get("container") == "TableModal"


class TestBuildIntentHintPreservesNonTableAnchor:
    """P1-Task9 v2 regression guard: non-table-column operations (form_field,
    button, tab, search_input, etc.) MUST keep their original container_anchor
    (form/modal/page context). The Task 9 override applies ONLY to
    table_column operations."""

    def setup_method(self):
        _FIRST_COLUMN_CACHE.clear()

    def test_form_field_keeps_modal_anchor(self):
        """form_field operation with container_anchor='UserForm' keeps
        ``{"container": "UserForm", "container_type": "form"}`` — Task 9
        override does NOT apply to form_field context."""
        op = {
            "page": "Account",
            "element_type": "form_field",
            "label": "Name",
            "action": "fill",
            "intent_hint": {
                "action": "fill",
                "target_type": "form_field",
                "label": "Name",
                "container_anchor": "UserForm",
                "value": "",
                "field_type": "",
            },
        }
        hint = _build_intent_hint_from_operation(op)
        anchor = hint["target"]["semantic_locator"]["container_anchor"]
        # Legacy _infer_container_anchor result preserved (NOT overridden
        # by the first_column helper, which only fires for table_column).
        assert anchor.get("container") == "UserForm"
        assert anchor.get("container_type") == "form"

    def test_button_keeps_page_context(self):
        """button operation on Library keeps page context (no
        container_anchor override)."""
        op = {
            "page": "Library",
            "element_type": "button",
            "label": "New",
            "action": "click",
            "intent_hint": {
                "action": "click",
                "target_type": "button",
                "label": "New",
                "container_anchor": "",
                "value": "",
                "field_type": "",
            },
        }
        hint = _build_intent_hint_from_operation(op)
        # button has no container_anchor in this op — semantic_locator has
        # no container_anchor field (page context, no overlay container).
        assert "container_anchor" not in hint["target"]["semantic_locator"]
        assert hint["target"]["semantic_locator"]["context"] == "page"

