"""Scenario-First Case Generation Router.

Routes pages to 1-N scenario templates (P1-P27) based on ``element_registry``
contents. Replaces the element-driven aggregation in ``element_case_builder.py``
with scenario-first routing that produces complete business flows
(Navigate -> Precondition -> Action -> Verify -> Cleanup).

Spec: ``.trae/specs/scenario-first-case-generation-refactor/spec.md``

element_registry.json format (list of element dicts):
    - ``element_id``: str
    - ``element_type``: "button" | "table_column" | "form_field" |
      "search_input" | "tab"
    - ``label``: str (visible text)
    - ``page``: str (page name, e.g. "Home", "Library")
    - ``container``: str
    - ``container_anchor``: str
    - ``field_name``: str
    - ``field_type``: str (for form_field: "text", "number", ...)
    - ``preconditions``: dict
    - ``validators``: list
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from dataclasses import dataclass
from typing import Any, Dict, List, NotRequired, Optional, TypedDict, Union

import yaml

from semantic_harness._00_common.label_lint import has_non_english_letters

logger = logging.getLogger(__name__)


# ── Typed Scenario Params ─────────────────────────────────────────────────
# Each scenario declares an explicit params type so the scenario_pX_*
# function signatures can declare exactly which elements they need.
# Spec: scenario-first-case-generation-refactor/spec.md "Typed ScenarioParams".

class P1Params(TypedDict):
    add_button: str
    form_fields: List[str]
    submit_button: str
    verify_field: str
    # delete_button is optional — None when the page has no Delete/Remove
    # button. P1's cleanup step self-skips when delete_button is None
    # (created entity is left in the table; static audit won't flag a
    # phantom 'Delete' button label). Added 2026-08-02: previously P1
    # cleanup hardcoded "Click 'Delete' button" which falsely failed
    # audit check 2/10 on pages without a Delete button (e.g. Terminology
    # only has Reset/Search/Cancel/Save).
    delete_button: Optional[str]


class P2Params(TypedDict):
    edit_button: str
    form_fields: List[str]
    submit_button: str
    verify_field: str
    # P2-InlineEditModel (2026-09-11): True when the page's EDIT flow is
    # row-inline (see _EDIT_INLINE_PAGES) — P2 fills the row-anchored input
    # by census column and clicks the row-level Save instead of form fields.
    edit_inline: NotRequired[bool]


class P3Params(TypedDict):
    delete_button: str
    table_columns: List[str]


class P4Params(TypedDict):
    search_input: str
    table_columns: List[str]


class P5Params(TypedDict):
    trigger_button: str
    modal_actions: List[str]


# ── Phase 1 Task 5 (spec §2.3): NEW scenario params ──────────────────────
# P10 Form Submit + Verify — Navigate → Fill → Submit → Verify success msg
# P-Fix-FormOpenStage (2026-09-03): add_button carries the modal opener
# (e.g. "+ New Reference"); the template injects a "Click opener" stage
# when it is DISTINCT from submit_button (inline forms have no open stage).
class P10Params(TypedDict):
    form_fields: List[str]
    submit_button: str
    add_button: NotRequired[str]


# P18 Empty State — Navigate → Fill search → Verify empty state msg → Clear
class P18Params(TypedDict):
    search_input: str


# P19 Error State — Navigate → Fill invalid → Submit → Verify validation error
# P-Fix-FormOpenStage (2026-09-03): add_button — same semantics as P10Params.
class P19Params(TypedDict):
    form_fields: List[str]
    submit_button: str
    add_button: NotRequired[str]


# P26 Navigation Breadcrumb — Navigate deep → Verify breadcrumb → Click parent
class P26Params(TypedDict):
    breadcrumb_segments: List[str]


# P28 Modal CRUD — Navigate → Open modal → Fill → Submit → Verify row → Close
class P28Params(TypedDict):
    add_button: str
    form_fields: List[str]
    submit_button: str


# P29 Bulk Select + Action — Select row1+row2 → Click bulk action → Verify
class P29Params(TypedDict):
    bulk_action_button: str


class P9Params(TypedDict):
    table_columns: List[str]


class P11Params(TypedDict):
    tabs: List[str]


class P15Params(TypedDict):
    add_button: str
    submit_button: str
    form_fields: List[str]


class P16Params(TypedDict):
    add_button: str
    cancel_button: str
    form_fields: List[str]


class P17Params(TypedDict):
    table_columns: List[str]


# ── Phase 4: Cross-Object Scenario Params ─────────────────────────────────
# Spec Phase 4 Task 12: P50/P51/P52 span two entities (parent + child).
# Phase 4 extension: P53/P54/P55 verify cross-page data consistency over the
# same flows (create in A verify in B / update in B verify in A / delete in
# B verify gone in A).
# Params carry concrete labels for BOTH pages (extracted from
# element_registry by case_generator_v2, or defaulted by
# _route_cross_object from ontology cross_object_flows).

class P50Params(TypedDict):
    """P50 Cross-Object Create Parent+Child params.

    Carries concrete labels for BOTH parent and child pages so the
    scenario function can generate steps that navigate + create on each.
    """
    parent_page: str
    child_page: str
    parent_add_button: str
    child_add_button: str
    parent_form_fields: List[str]
    child_form_fields: List[str]
    parent_submit_button: str
    child_submit_button: str
    parent_table_columns: List[str]
    child_table_columns: List[str]
    parent_navigate_label: str
    child_navigate_label: str


class P51Params(TypedDict):
    """P51 Cross-Object Delete Cascade params.

    Carries labels for the parent page (where delete happens) + child page
    (referenced for cascade verification).
    """
    parent_page: str
    child_page: str
    parent_add_button: str
    child_add_button: str
    parent_delete_button: str
    parent_table_columns: List[str]


class P52Params(TypedDict):
    """P52 Cross-Object Navigate Parent to Child params.

    Carries labels for the parent page + the navigation link that triggers
    parent-to-child navigation (detected via navigation_chain source).
    """
    parent_page: str
    child_page: str
    parent_add_button: str
    parent_navigate_to_child_label: str


# ── Phase 4 extension: Cross-page journey scenarios (P53-P55) ────────────
# P53/P54/P55 verify cross-page DATA CONSISTENCY across a cross_object_flow:
# create in A → verify in B, update in B → verify in A, delete in B →
# verify gone in A. Navigation targets always come from the ontology flow
# (parent_page / child_page) — never hardcoded.

class P53Params(TypedDict):
    """P53 Cross-Object Create in A Verify in B params.

    Carries labels for the create-form on page A (parent_page) + the
    navigation target for page B (child_page) where the new entity is
    verified. ``child_search_input`` is optional — when present the
    verify uses a search check, otherwise a direct list check.
    """
    parent_page: str
    child_page: str
    parent_add_button: str
    parent_form_fields: List[str]
    parent_submit_button: str
    parent_table_columns: List[str]
    child_table_columns: List[str]
    parent_navigate_label: str
    child_navigate_label: str
    child_search_input: NotRequired[str]


class P54Params(TypedDict):
    """P54 Cross-Object Update in B Verify in A params.

    Carries labels for the update flow on page B (child_page: edit
    button + form fields + submit) + the navigation target for page A
    (parent_page) where the aggregate/list is verified.
    """
    parent_page: str
    child_page: str
    child_edit_button: str
    child_form_fields: List[str]
    child_submit_button: str
    child_table_columns: List[str]
    parent_table_columns: List[str]
    parent_navigate_label: str
    child_navigate_label: str


class P55Params(TypedDict):
    """P55 Cross-Object Delete in B Verify Gone in A params.

    Carries labels for the create+delete flow on page B (child_page) +
    the navigation target for page A (parent_page) where the entity is
    verified to no longer appear.
    """
    parent_page: str
    child_page: str
    child_add_button: str
    child_form_fields: List[str]
    child_submit_button: str
    child_delete_button: str
    parent_navigate_label: str
    child_navigate_label: str


# ── Phase P3: Fault-injection write scenarios (P56-P59) ──────────────────
# Spec add-journey-e2e-cases-project-overview-verdict-taxonomy Phase P3:
# duplicate-name create / required-field empty submit / boundary value /
# illegal format. All four consume the SAME create-form elements as P1/P15
# (add_button opens the form, submit_button fires the fault submission,
# form_fields carry the fault target + required markers). Spec's "P30
# series" numbering was already taken by the Phase 3D element-level
# scenarios — the free contiguous slots are P56-P59.

class P56Params(TypedDict):
    """P56 Duplicate-Name Create params (create with an existing value)."""
    add_button: str
    form_fields: List[str]
    submit_button: str


class P57Params(TypedDict):
    """P57 Required-Field Empty Submit params (required field left empty)."""
    add_button: str
    form_fields: List[str]
    submit_button: str


class P58Params(TypedDict):
    """P58 Boundary Value Submit params (overlong/negative fault value)."""
    add_button: str
    form_fields: List[str]
    submit_button: str


class P59Params(TypedDict):
    """P59 Illegal Format Submit params (malformed email/date/number).

    ``table_columns`` is the landing-variant switch (P59-Landing-Rotate,
    2026-09-11): a non-empty surface keeps the table-anchored precondition /
    negative verify; a table-less page compiles the form-anchored variant.
    Hand-built params without the key behave as table-anchored (legacy).
    """
    add_button: str
    form_fields: List[str]
    submit_button: str
    table_columns: List[str]


# Union for dispatcher typing.
ScenarioParams = Optional[
    Union[P1Params, P2Params, P3Params, P4Params, P5Params,
          P9Params, P10Params, P11Params, P15Params, P16Params, P17Params,
          P18Params, P19Params, P26Params, P28Params, P29Params,
          P50Params, P51Params, P52Params, P53Params, P54Params, P55Params,
          P56Params, P57Params, P58Params, P59Params]
]


# ── Scenario Assignment ───────────────────────────────────────────────────

@dataclass
class ScenarioAssignment:
    """A page -> scenario routing decision.

    Attributes:
        scenario_id: P1, P2, P3, ... (key into SCENARIO_REGISTRY).
        params: Concrete element labels extracted from element_registry
            (or supplied by override). Passed to the scenario_pX_* function.
        source: ``"auto"`` (auto-detected from element_registry) or
            ``"override"`` (from scenario_overrides.yaml).
    """
    scenario_id: str
    params: dict
    source: str = "auto"


# ── Button Classification ─────────────────────────────────────────────────
# Classify buttons by keyword in label (case-insensitive). Used to detect
# submit/add/edit/delete/cancel/search/export buttons without an explicit
# ``button_role`` field in element_registry.

_SUBMIT_KEYWORDS = ("save", "submit")
_ADD_KEYWORDS = ("new", "add", "create")
_EDIT_KEYWORDS = ("edit", "modify")
_DELETE_KEYWORDS = ("delete", "remove")
_CANCEL_KEYWORDS = ("cancel", "close")
_SEARCH_KEYWORDS = ("search", "filter")
_EXPORT_KEYWORDS = ("export", "download")

_BUTTON_CATEGORIES = (
    "submit_button",
    "add_button",
    "edit_button",
    "delete_button",
    "cancel_button",
    "search_button",
    "export_button",
    "other_button",
)


def _classify_button(label: str) -> str:
    """Classify a button by keyword in label (case-insensitive).

    Returns one of: ``submit_button``, ``add_button``, ``edit_button``,
    ``delete_button``, ``cancel_button``, ``search_button``,
    ``export_button``, ``other_button``.

    Order matters: ``submit`` is checked before ``add`` so that "Save"
    doesn't get caught by an "av" substring in some other keyword set
    (defensive — current keyword sets have no overlap).
    """
    text = (label or "").lower()
    if any(k in text for k in _SUBMIT_KEYWORDS):
        return "submit_button"
    if any(k in text for k in _ADD_KEYWORDS):
        return "add_button"
    if any(k in text for k in _EDIT_KEYWORDS):
        return "edit_button"
    if any(k in text for k in _DELETE_KEYWORDS):
        return "delete_button"
    if any(k in text for k in _CANCEL_KEYWORDS):
        return "cancel_button"
    if any(k in text for k in _SEARCH_KEYWORDS):
        return "search_button"
    if any(k in text for k in _EXPORT_KEYWORDS):
        return "export_button"
    return "other_button"


def _classify_buttons(labels: List[str]) -> Dict[str, List[str]]:
    """Group button labels by category.

    Returns a dict mapping each category (in ``_BUTTON_CATEGORIES``) to a
    list of labels. Categories with no matching buttons are present as
    empty lists.
    """
    classified: Dict[str, List[str]] = {cat: [] for cat in _BUTTON_CATEGORIES}
    for label in labels:
        classified[_classify_button(label)].append(label)
    return classified


# ── Element Extraction ───────────────────────────────────────────────────

def _extract_elements_by_page(element_registry: list, page: str) -> dict:
    """Extract elements for a specific page from element_registry.

    Returns dict with keys: ``form_fields``, ``buttons``,
    ``table_columns``, ``search_inputs``, ``tabs``. Each value is a list of
    labels (strings). Elements with no label fall back to ``field_name``
    (used by ``form_field`` rows where ``label`` may be absent).

    P-Fix-CrossFormMixing: Also returns ``form_fields_meta`` and
    ``buttons_meta`` — lists of dicts with ``label``, ``source_file``, and
    ``container`` for each element. Used by ``_extract_params`` to filter
    form_fields by the same entity/component as the add_button, preventing
    cross-form mixing (e.g., Environment Name from EnvironmentPanel leaking
    into AccountFormModal cases).

    Evidence: 2026-08-09 runGuid=1abfbd59, TestCaseId=1006496144303460352
    "Environment & Account - Create Entity (P1) - Cancel" — Step5 tried to
    fill 'Environment Name' on AccountFormModal (which only has Extension
    Secret), because form_fields contained fields from ALL 3 components on
    the /account page (AccountFormModal + EnvironmentPanel + SearchPanel).
    """
    result: Dict[str, Any] = {
        "form_fields": [],
        "buttons": [],
        "table_columns": [],
        "search_inputs": [],
        "tabs": [],
        # P-Fix-CrossFormMixing: meta lists with source_file/container info
        "form_fields_meta": [],
        "buttons_meta": [],
        # P-Fix-P17SortableGate: sort-related buttons (labels containing
        # "sort"). Used by _route_from_elements to gate P17 Bidirectional
        # Sort — only generate sort cases when sort buttons/icons are
        # detected in the element registry. Without this gate, P17 is
        # generated for ANY page with table_columns, including pages where
        # the table has no sort icons at runtime (e.g., Home dashboard
        # cards incorrectly classified as table_columns, or Library page
        # with 0 data rows where sort icons aren't rendered).
        # Evidence: batch run 2026-08-18 — 5/10 P17 cases failed with
        # "Icon 'Consumer'/'Changed' not found" because the element
        # registry had table_column entries for Home page, but Home has
        # no sortable table at runtime.
        "sort_buttons": [],
    }
    if not page:
        return result
    for element in element_registry or []:
        if not isinstance(element, dict):
            continue
        if element.get("page") != page:
            continue
        element_type = element.get("element_type")
        label = element.get("label") or element.get("field_name") or ""
        if not label:
            continue
        # Skip labels with non-English letters (e.g., Chinese tab labels) —
        # they violate the English-only rule and would be rejected by
        # supervision Check 7. P-Fix-EmojiMenuLabels (2026-09-04): aligns
        # with Check 7 (P-Fix-UnicodeLabels) — non-ASCII LETTERS fail,
        # symbols/emoji pass (e.g. "✓ Approve", "Submit Scorecard →",
        # "🔍 Search" are real UI labels quoted verbatim for runtime
        # matching; the old pure-ASCII filter dropped 32/147 DealForce
        # registry elements).
        if has_non_english_letters(label):
            continue
        # P-Fix-CrossFormMixing: capture source_file + container for filtering
        source_file = element.get("source_file") or ""
        container = element.get("container") or ""
        # P-OntologyCascade (2026-08-24): Capture preconditions from
        # element_registry so they propagate through routing → params →
        # inject_required_state_steps. Without this, preconditions stored in
        # element_registry.json (populated by P1+P2+P3) never reach the
        # consumer (P4 data-driven injection). See spec Phase P3.5.
        preconditions = element.get("preconditions") or {}
        meta = {
            "label": label,
            "source_file": source_file,
            "container": container,
            "preconditions": preconditions,
        }
        if element_type == "form_field":
            result["form_fields"].append(label)
            result["form_fields_meta"].append(meta)
        elif element_type == "button":
            result["buttons"].append(label)
            result["buttons_meta"].append(meta)
            # P-Fix-P17SortableGate: collect sort-related buttons.
            # Sort icons may be classified as buttons with "sort" in
            # the label (e.g., "Sort by Name", "Sort Ascending").
            if "sort" in label.lower():
                result["sort_buttons"].append(label)
        elif element_type == "table_column":
            result["table_columns"].append(label)
            # P-Fix-P17SortableGate: collect columns explicitly marked
            # sortable by the FE probe (column header has sort icon).
            if element.get("sortable") is True:
                result["sort_buttons"].append(label)
        elif element_type == "search_input":
            result["search_inputs"].append(label)
        elif element_type == "tab":
            result["tabs"].append(label)

    # Fix F (batch 61e5e391 cluster 9): page-field binding — drop census
    # non-fill fields (labels that LOOK like form fields but are restricted
    # display data on the live page, e.g. ReferencePage 'TCV (restricted ·
    # L2)') so fill scenarios never target them. form_fields and
    # form_fields_meta are appended in lockstep (1:1), so an index filter
    # keeps them aligned. No census section → no-op (zero regression).
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            get_non_fill_form_fields,
        )
        from semantic_harness._00_config.nav_menu_config import get_current_project
        _non_fill = set(
            (get_non_fill_form_fields(get_current_project()) or {}).get(page) or []
        )
    except Exception:
        _non_fill = set()
    if _non_fill and result["form_fields"]:
        _keep = [
            i for i, lbl in enumerate(result["form_fields"])
            if lbl not in _non_fill
        ]
        if len(_keep) < len(result["form_fields"]):
            logger.info(
                "[router] page %r: dropped %d census non-fill form field(s): %s",
                page, len(result["form_fields"]) - len(_keep),
                sorted(set(result["form_fields"]) & _non_fill),
            )
            result["form_fields"] = [result["form_fields"][i] for i in _keep]
            result["form_fields_meta"] = [result["form_fields_meta"][i] for i in _keep]
    return result


# ── Params Extraction (per scenario) ──────────────────────────────────────

def _first_or_none(items: List[str]) -> Optional[str]:
    """Return the first item or None if the list is empty."""
    return items[0] if items else None


def _find_button_source(buttons_meta: list, button_label: str) -> str:
    """Find the source_file of a button by its label.

    P-Fix-CrossFormMixing: Used by _extract_params P1/P15/P16 to find the
    add_button's source_file, which is then used to filter form_fields by
    the same entity. Without this, P1 cannot determine which component
    owns the add_button → cross-form mixing occurs.

    Args:
        buttons_meta: List of {"label", "source_file", "container",
                              "preconditions"} dicts.
        button_label: The button label to find (e.g., "Add Account").

    Returns:
        The source_file of the matching button, or "" if not found.
    """
    if not button_label or not buttons_meta:
        return ""
    for btn in buttons_meta:
        if btn.get("label") == button_label:
            return btn.get("source_file") or ""
    return ""


def _first_meta_for_button(
    button_label: Optional[str], buttons_meta: list,
) -> Optional[dict]:
    """Find the buttons_meta entry matching a button label.

    P-OntologyCascade (2026-08-24): Used by _extract_params P1/P2/P3/P16
    to look up the preconditions dict for a given button, so it can be
    propagated into the returned params dict. Without this, preconditions
    stored in element_registry.json (populated by P1+P2+P3) never reach
    the consumer (P4 data-driven injection in inject_required_state_steps).
    See spec Phase P3.5.

    Args:
        button_label: The button label to find (e.g., "Delete").
        buttons_meta: List of {"label", "source_file", "container",
                              "preconditions"} dicts.

    Returns:
        The matching meta dict, or None if not found.
    """
    if not button_label or not buttons_meta:
        return None
    for meta in buttons_meta:
        if meta.get("label") == button_label:
            return meta
    return None


def _preconditions_for_button(
    button_label: Optional[str], buttons_meta: list,
) -> Dict[str, bool]:
    """Extract the preconditions dict for a button from buttons_meta.

    Convenience wrapper around _first_meta_for_button that returns {} when
    the button is not found or has no preconditions (backward compat).

    Args:
        button_label: The button label to find.
        buttons_meta: List of meta dicts from _route_from_elements.

    Returns:
        Dict of precondition_key → True, or {} if not found.
    """
    meta = _first_meta_for_button(button_label, buttons_meta)
    if not meta:
        return {}
    return meta.get("preconditions") or {}


def _extract_entity_keyword_from_source(source_file: str) -> str:
    """Extract entity name from a component source_file path.

    P-Fix-CrossFormMixing: Used to filter form_fields by the same entity as
    the add_button, preventing cross-form mixing on pages with multiple
    forms (e.g., /account has AccountFormModal + EnvironmentPanel + SearchPanel).

    Examples:
        "...\\AccountTable\\AccountTable.tsx" → "Account"
        "...\\AccountFormModal\\AccountFormModal.tsx" → "Account"
        "...\\EnvironmentPanel\\EnvironmentPanel.tsx" → "Environment"
        "...\\SearchPanel\\SearchPanel.tsx" → "Search"

    This ensures "Add Account" button (in AccountTable) only picks form
    fields from AccountFormModal (entity="Account"), NOT EnvironmentPanel
    fields (entity="Environment").
    """
    if not source_file:
        return ""
    # Extract the file name without extension (e.g., "AccountTable.tsx" → "AccountTable")
    import os
    basename = os.path.basename(source_file).rsplit(".", 1)[0]
    # Strip common component suffixes (longest first to avoid partial matches)
    suffixes = ["FormModal", "Table", "List", "Page", "Panel",
                "Form", "Modal", "Component", "Wrapper", "Section"]
    result = basename
    for suffix in suffixes:
        if result.endswith(suffix):
            result = result[:-len(suffix)]
            break
    return result


def _filter_form_fields_by_entity(
    form_fields_meta: list,
    entity_keyword: str,
) -> List[str]:
    """Filter form_fields to only include those from the same entity component.

    P-Fix-CrossFormMixing: When a page has multiple forms (e.g., /account has
    AccountFormModal + EnvironmentPanel + SearchPanel), unfiltered form_fields
    would mix fields from different forms → Step "Fill 'Environment Name'"
    fails because the field is on a DIFFERENT modal than the one opened by
    the add_button.

    P-Fix-CrossFormMixing v1.1: This function ONLY checks the ``container``
    field (the component name, e.g., "AccountFormModal"), NOT the
    ``source_file`` field. Production ``element_registry.json`` stores full
    paths in source_file (e.g.,
    "D:\\\\...\\\\pages\\\\Account\\\\components\\\\AccountFormModal\\\\AccountFormModal.tsx").
    The entity_keyword (e.g., "Account" extracted from "AccountTable.tsx")
    would match the page directory name "Account" in EVERY field's
    source_file under pages\\\\Account\\\\..., causing over-matching that
    defeats cross-form isolation (EnvironmentPanel + SearchPanel fields leak
    through). The ``container`` field is the component name (e.g.,
    "AccountFormModal", "EnvironmentPanel", "SearchPanel") which is precise
    and does not include page directory names.

    Falls back to ALL form_fields when:
      - entity_keyword is empty (source_file missing)
      - No form_fields match the entity keyword (avoid over-filtering when
        container attribution is incomplete — modals hidden at probe time
        may have fields attributed to the wrong component)

    Args:
        form_fields_meta: List of {"label", "source_file", "container"} dicts.
        entity_keyword: Entity name extracted from add_button's source_file
                        (e.g., "Account", "Environment", "Library").

    Returns:
        List of filtered form_field labels (strings).
    """
    if not entity_keyword or not form_fields_meta:
        return [m["label"] for m in form_fields_meta]
    kw_lower = entity_keyword.lower()
    # P-Fix-CrossFormMixing v1.1: ONLY check `container` (component name),
    # NOT `source_file` (full path). See docstring for the over-match bug.
    filtered = [
        m["label"] for m in form_fields_meta
        if kw_lower in (m.get("container") or "").lower()
    ]
    if not filtered:
        # Fallback: no fields match the entity keyword. This happens when
        # container attribution is incomplete (modal hidden at probe time).
        # Return all fields rather than self-skipping, to avoid losing cases.
        return [m["label"] for m in form_fields_meta]
    return filtered


def _filter_form_fields_for_button(
    form_fields: List[str],
    form_fields_meta: list,
    buttons_meta: list,
    button_label: str,
) -> List[str]:
    """Filter form_fields to only include those from the same entity component as the given button.

    P-Fix-CrossFormMixing v1.2: Extracted from P1 branch so P2/P15/P16 can reuse.
    P1 uses add_button, P2 uses edit_button, P15/P16 use add_button as the
    entity source.

    Args:
        form_fields: Original form_fields list (used as fallback when filtering returns empty).
        form_fields_meta: List of {label, source_file, container} dicts.
        buttons_meta: List of {label, source_file, container} dicts.
        button_label: The button label (e.g., "Add Account" or "Edit") to filter by.

    Returns:
        Filtered form_fields list. Falls back to original form_fields when:
        - button_label is empty
        - buttons_meta is empty
        - entity_keyword cannot be extracted
        - filtered list is empty (avoids over-filtering scenario self-skip)
    """
    if not button_label or not buttons_meta or not form_fields_meta:
        return list(form_fields)
    add_source = _find_button_source(buttons_meta, button_label)
    entity_kw = _extract_entity_keyword_from_source(add_source)
    if not entity_kw:
        return list(form_fields)
    filtered = _filter_form_fields_by_entity(form_fields_meta, entity_kw)
    return filtered if filtered else list(form_fields)


def _page_has_typed_fault_target(page: str, form_fields: List[str]) -> bool:
    """P59-Landing-Rotate gate (2026-09-11): census-backed format fault target.

    True when the page exposes a TYPED-CENSUS (number/date) form field —
    the live-probed ``form_field_input_types`` truth (e.g. dealforce
    NewDealPage: Estimated Headcount / Estimated ACV ($) = number, RFP
    Deadline = date, probe _tmp_probe_newdeal_form.json).

    Deliberately census-ONLY — NO email-label heuristic: a label merely
    CONTAINING 'email' (TeamsView 'Member email') is an unprobed affordance,
    not evidence of input[type] semantics, and the P59-Landing-Gate evidence
    already established TeamsView must not route fault scenarios (no table,
    read-only writes). The census is the opt-in mechanism: a page becomes
    P59-eligible when a live probe records its typed inputs (A1 follows the
    same evidence standard for TeamsView 'Member email').

    Label matching strips the trailing required marker '*' — census keys
    are stored unmarked.
    """
    if not page:
        return False
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            get_form_field_input_types,
        )
        from semantic_harness._00_config.nav_menu_config import (
            get_current_project,
        )
        ftypes = ((get_form_field_input_types(get_current_project()) or {})
                  .get(page) or {})
    except Exception:
        return False
    if not ftypes:
        return False
    for field in form_fields:
        base = str(field).strip()
        if base.endswith("*"):
            base = base[:-1].strip()
        if ftypes.get(base) in ("number", "date"):
            return True
    return False


def _extract_params(scenario_id: str, elements: dict,
                    page: str = "") -> dict:
    """Extract concrete params for a scenario from page elements.

    Returns an empty dict when a required element is missing — the caller
    treats empty dict as "scenario self-skips" (no assignment added).

    P-Fix-CrossFormMixing v1.2: ALL form-field scenarios (P1/P2/P15/P16)
    filter form_fields by the same entity as the trigger button (add_button
    for P1/P15/P16, edit_button for P2). This prevents cross-form mixing on
    pages with multiple forms (e.g., /account has AccountFormModal +
    EnvironmentPanel + SearchPanel). See _filter_form_fields_for_button.
    """
    form_fields = elements["form_fields"]
    buttons = elements["buttons"]
    table_columns = elements["table_columns"]
    search_inputs = elements["search_inputs"]
    tabs = elements["tabs"]
    # P-Fix-CrossFormMixing: meta lists with source_file for entity filtering
    form_fields_meta = elements.get("form_fields_meta") or []
    buttons_meta = elements.get("buttons_meta") or []
    classified = _classify_buttons(buttons)

    if scenario_id == "P1":
        add_button = _first_or_none(classified["add_button"])
        submit_button = _first_or_none(classified["submit_button"])
        if not add_button or not submit_button or not form_fields:
            return {}
        # delete_button is optional (P1 cleanup self-skips when None).
        # Check both delete_button and other_button categories — some pages
        # label the row-level delete action as "Remove" (classified as
        # delete_button via _DELETE_KEYWORDS).
        delete_button = _first_or_none(classified["delete_button"])
        # P-Fix-CrossFormMixing v1.2: use shared helper (replaces inline filter)
        form_fields = _filter_form_fields_for_button(
            form_fields, form_fields_meta, buttons_meta, add_button,
        )
        # P-OntologyCascade (2026-08-24): Propagate preconditions from
        # element_registry through routing → params → inject_required_state_steps.
        # Without this, P4 data-driven path never fires. See spec Phase P3.5.
        add_preconditions = _preconditions_for_button(add_button, buttons_meta)
        return {
            "add_button": add_button,
            "form_fields": list(form_fields),
            "submit_button": submit_button,
            "verify_field": form_fields[0],
            "delete_button": delete_button,
            "preconditions": add_preconditions,
        }
    if scenario_id == "P2":
        edit_button = _first_or_none(classified["edit_button"])
        submit_button = _first_or_none(classified["submit_button"])
        if not edit_button or not submit_button or not form_fields:
            return {}
        # P-Fix-CrossFormMixing v1.2: filter form_fields by edit_button's entity
        # (e.g., "Edit" in AccountTable → only AccountFormModal fields)
        form_fields = _filter_form_fields_for_button(
            form_fields, form_fields_meta, buttons_meta, edit_button,
        )
        # P-OntologyCascade (2026-08-24): Propagate preconditions.
        edit_preconditions = _preconditions_for_button(edit_button, buttons_meta)
        return {
            "edit_button": edit_button,
            "form_fields": list(form_fields),
            "submit_button": submit_button,
            "verify_field": form_fields[0],
            # Fix A (batch 61e5e391 cluster 3): census table columns so P2's
            # verify step targets a column the live table actually renders.
            "table_columns": list(table_columns),
            "preconditions": edit_preconditions,
        }
    if scenario_id == "P3":
        delete_button = _first_or_none(classified["delete_button"])
        if not delete_button or not table_columns:
            return {}
        # P-OntologyCascade (2026-08-24): Propagate preconditions.
        delete_preconditions = _preconditions_for_button(delete_button, buttons_meta)
        return {
            "delete_button": delete_button,
            "table_columns": list(table_columns),
            "preconditions": delete_preconditions,
        }
    if scenario_id == "P4":
        search_input = _first_or_none(search_inputs)
        if not search_input or not table_columns:
            return {}
        return {
            "search_input": search_input,
            "table_columns": list(table_columns),
        }
    if scenario_id == "P5":
        # P5 (Modal Operation) is not auto-routed — there is no
        # ``modal_trigger`` element_type in element_registry. This branch
        # supports override-driven param extraction only.
        trigger_button = _first_or_none(classified["other_button"])
        if not trigger_button:
            return {}
        return {
            "trigger_button": trigger_button,
            "modal_actions": list(buttons),
        }
    if scenario_id == "P9":
        if not table_columns:
            return {}
        return {"table_columns": list(table_columns)}
    if scenario_id == "P11":
        if not tabs:
            return {}
        return {"tabs": list(tabs)}
    if scenario_id == "P15":
        # P15 (Progressive Validation) uses the same elements as P1:
        # add_button to open form, submit_button to trigger validation,
        # form_fields to fill after each validation error. P15 self-skips
        # at runtime when no validation rules exist for the page, so it is
        # safe to route whenever P1 is routeable.
        add_button = _first_or_none(classified["add_button"])
        submit_button = _first_or_none(classified["submit_button"])
        if not add_button or not submit_button or not form_fields:
            return {}
        # P-Fix-CrossFormMixing v1.2: filter form_fields by add_button's entity
        form_fields = _filter_form_fields_for_button(
            form_fields, form_fields_meta, buttons_meta, add_button,
        )
        return {
            "add_button": add_button,
            "submit_button": submit_button,
            "form_fields": list(form_fields),
        }
    if scenario_id == "P16":
        add_button = _first_or_none(classified["add_button"])
        cancel_button = _first_or_none(classified["cancel_button"])
        if not add_button or not cancel_button or not form_fields:
            return {}
        # P-Fix-CrossFormMixing v1.2: filter form_fields by add_button's entity
        # (regression fix — batch runGuid=99872ab4 had 34 "Input not found
        # (Environment Name)" failures in P16 cases)
        form_fields = _filter_form_fields_for_button(
            form_fields, form_fields_meta, buttons_meta, add_button,
        )
        # P-OntologyCascade (2026-08-24): Propagate preconditions.
        add_preconditions = _preconditions_for_button(add_button, buttons_meta)
        return {
            "add_button": add_button,
            "cancel_button": cancel_button,
            "form_fields": list(form_fields),
            "preconditions": add_preconditions,
        }
    if scenario_id == "P17":
        if not table_columns:
            return {}
        return {"table_columns": list(table_columns)}
    if scenario_id in ("P56", "P57", "P58", "P59"):
        # Phase P3 fault injection consumes the same create-form elements as
        # P1/P15 (opener + submit + fields). The P56Params..P59Params shape
        # is exactly this triple; each template self-skips at generation time
        # when its resolvability gate (error-feedback affordance) or its
        # fault target field is missing — the router stays permissive.
        add_button = _first_or_none(classified["add_button"])
        submit_button = _first_or_none(classified["submit_button"])
        # P59-Landing-Rotate (2026-09-11): P59 is the typed-format fault —
        # its fault target is an email-labeled or typed-census (number/date)
        # field, so it does NOT need the table surface P56-P58 anchor on.
        # Two P59-only adjustments:
        #   1. Gate on a detectable fault target — without one the template
        #      self-skips anyway ("no field with detectable format
        #      semantics"); fail here so no doomed assignment is emitted.
        #   2. Direct-form pages classify their only action button as add
        #      (NewDealPage 'Create Deal & Proceed to Scoring' matches
        #      _ADD_KEYWORDS 'create') and have NO dedicated submit — the
        #      opener doubles as the submit (opener==submit inline rule;
        #      templates emit no opener click when the labels are equal).
        if scenario_id == "P59":
            if not _page_has_typed_fault_target(page, form_fields):
                return {}
            if not submit_button and add_button:
                submit_button = add_button
        if not add_button or not submit_button or not form_fields:
            return {}
        # P-Fix-CrossFormMixing v1.2: filter form_fields by add_button's entity
        form_fields = _filter_form_fields_for_button(
            form_fields, form_fields_meta, buttons_meta, add_button,
        )
        params = {
            "add_button": add_button,
            "submit_button": submit_button,
            "form_fields": list(form_fields),
        }
        if scenario_id == "P59":
            # Landing-variant switch: non-empty surface → table-anchored
            # precondition/negative verify; table-less → form-anchored.
            params["table_columns"] = list(table_columns)
        return params
    # Unknown scenario_id — no params.
    return {}


def route_fault_injection_scenarios(page: str, elements: dict) -> List[ScenarioAssignment]:
    """Route a page to P56-P59 fault-injection scenarios (spec Phase P3).

    Shared by BOTH generation paths so fault coverage cannot silently drop
    to 0 on one of them (2026-09-11 finding: the fault block lived only in
    :func:`_auto_route`, so the test_points-driven primary path — used by
    dealforce — never routed P56-P59 and generated 0 fault cases).

    Gates (conservative, same as the previous _auto_route inline block):
      - page gate: form fields + at least one action button (submit or add)
        — direct-form pages classify their only button as add;
      - P56-P58 REQUIRE a table surface (their shared anti-vacuous guard is
        table-anchored — routing them table-less produces a case whose
        precondition can never pass, see P59-Landing-Gate note below);
      - P59 rotates OFF the table gate onto typed-form pages
        (P59-Landing-Rotate): the census gate in ``_extract_params``
        additionally requires a typed fault target (form_field_input_types)
        and falls back to opener==submit for direct-form pages.

    The templates still self-skip at generation time when the page lacks a
    detectable error-feedback affordance (resolvability gate) — the router
    stays permissive, the template decides (same pattern as P15).
    """
    buttons = elements.get("buttons") or []
    classified = _classify_buttons(buttons)
    has_form = bool(elements.get("form_fields"))
    has_submit = bool(classified["submit_button"])
    has_add = bool(classified["add_button"])
    has_table = bool(elements.get("table_columns"))
    if not has_form:
        # De-silence (spec §4.3): record every page-level rejection.
        record_fault_skip(
            "P56-P59", page, "no_form_fields",
            f"element registry page exposes no form_fields "
            f"(buttons={buttons!r})",
        )
        return []
    if not (has_submit or has_add):
        record_fault_skip(
            "P56-P59", page, "no_action_button",
            f"no submit/add-classified action button (buttons={buttons!r})",
        )
        return []
    _fault_sids = ("P56", "P57", "P58", "P59") if has_table else ("P59",)
    assignments: List[ScenarioAssignment] = []
    for _fault_sid in _fault_sids:
        params = _extract_params(_fault_sid, elements, page)
        if params:
            # P-Fix-InlineCreateSubmit (2026-09-11): the registry-classified
            # submit is the ROW-EDIT submit on inline-create pages
            # (DictionaryPage 'Save' only renders in row-EDIT mode —
            # probe _tmp_probe_addoption_* 2026-09-04). The CREATE flow
            # submits via the live-probed create_form_submit button.
            # Mirrored from case_generator_v2's _CREATE_FLOW_SIDS handling so
            # router-level consumers (dry-run, batch validate) see the
            # corrected label. The override label must be present in the
            # page's buttons — never fabricate a phantom.
            try:
                from semantic_harness._00_config.live_ui_overrides import (
                    get_create_form_submit,
                )
                from semantic_harness._00_config.nav_menu_config import (
                    get_current_project,
                )
                _override = (get_create_form_submit(get_current_project())
                             or {}).get(page) or ""
                if _override and _override in elements["buttons"]:
                    params["submit_button"] = _override
            except Exception:
                pass
            assignments.append(ScenarioAssignment(_fault_sid, params))
        else:
            # De-silence (spec §4.3): per-sid self-skip at param extraction.
            if _fault_sid == "P59" and not _page_has_typed_fault_target(
                    page, elements.get("form_fields") or []):
                record_fault_skip(
                    _fault_sid, page, "no_typed_fault_target",
                    "no census-backed (number/date) form field for the "
                    "typed-format fault target",
                )
            else:
                record_fault_skip(
                    _fault_sid, page,
                    "missing_required_create_form_elements",
                    "page gate passed but param extraction found no "
                    "add/submit opener or no form fields",
                )
    return assignments


# ── Auto Routing ──────────────────────────────────────────────────────────

# P2-InlineEditModel (2026-09-11): pages whose EDIT flow is row-inline —
# clicking the row 'Edit' swaps the row cell for an INPUT (pre-filled with
# the current value, no label/placeholder) and renders row-level
# Save/Cancel; there is NO edit form/modal. Live-probe evidence:
#   - notes/dealforce/harness/_p40_dict_rowedit_probe.json (2026-09-11:
#     DictionaryPage row 'Amazon' Edit → row text 'Save Cancel' + row INPUT
#     value='Amazon'; the top 'New client option…' input + 'Add Option'
#     belong to the CREATE flow)
#   - live_ui_overrides dealforce.json: "'Save' only renders in row-EDIT
#     mode"; create flow = fill 'New client option…' + click 'Add Option'
# For these pages P2 must fill the row input (census 'Value' column) and
# click the row-level Save — the form-field model is a guaranteed no-op
# there (13 privileged P2 batch failures, fill_stuck + disabled 'Add Option').
_EDIT_INLINE_PAGES = {"DictionaryPage"}


def _auto_route(page: str, elements: dict) -> List[ScenarioAssignment]:
    """Auto-route a page to 1-N scenarios based on its elements.

    Conservative: when in doubt, don't route. A page can route to MULTIPLE
    scenarios (e.g., form + search + tabs -> P1 + P4 + P11). Each candidate
    scenario's params are extracted; if a required element is missing the
    scenario self-skips (no assignment added).

    Routing rules (spec section 5):
        - form_field + submit_button -> P1
        - edit_button + table_column -> P2
        - delete_button + table_column -> P3 (SKIP if table_columns empty)
        - search_input + table_column -> P4
        - tab -> P11
        - sortable table_column -> P17
        - table_column only (no CRUD) -> P9
        - cancel_button + form_field -> P16
        - table (any) -> P12 + P24 (empty params — both are intents-driven;
          their base templates and variant generators self-skip at
          generation time when the page lacks the controls)
    """
    assignments: List[ScenarioAssignment] = []
    form_fields = elements["form_fields"]
    buttons = elements["buttons"]
    table_columns = elements["table_columns"]
    search_inputs = elements["search_inputs"]
    tabs = elements["tabs"]
    classified = _classify_buttons(buttons)

    has_submit = bool(classified["submit_button"])
    has_add = bool(classified["add_button"])
    has_edit = bool(classified["edit_button"])
    has_delete = bool(classified["delete_button"])
    has_cancel = bool(classified["cancel_button"])
    has_table = bool(table_columns)
    has_search = bool(search_inputs)
    has_form = bool(form_fields)
    has_tabs = bool(tabs)

    # P1: form_field + submit_button (self-skips if add_button missing —
    # the precondition injector needs add_button to open the form).
    if has_form and has_submit:
        params = _extract_params("P1", elements)
        if params:
            assignments.append(ScenarioAssignment("P1", params))

    # P15: Progressive Validation — route alongside P1 when form + submit.
    # P15 self-skips at runtime when no validation rules exist for the page
    # (returns []), so it is safe to route whenever P1 is routeable. This
    # ensures validation-rule coverage is attempted on every create-form page.
    if has_form and has_submit:
        params = _extract_params("P15", elements)
        if params:
            assignments.append(ScenarioAssignment("P15", params))

    # P56-P59 (spec Phase P3 fault injection): duplicate-name create /
    # required-field empty submit / boundary value / illegal format. Each
    # template self-skips at generation time when the page lacks a
    # detectable error-feedback affordance (resolvability gate) or a
    # suitable fault target field — the router stays permissive, the
    # template decides (same pattern as P15's rule-less self-skip).
    #
    # Routing (page gate / table gate / P59-Landing-Rotate rotation) lives in
    # route_fault_injection_scenarios (2026-09-11) — shared with the
    # test_points-driven path in case_generator_v2 so fault coverage cannot
    # silently drop to 0 on one generation path (see that function's
    # docstring for the full gate rationale and evidence links).
    assignments.extend(
        route_fault_injection_scenarios(page, elements),
    )

    # P2: edit_button + table_column.
    if has_edit and has_table:
        params = _extract_params("P2", elements)
        if params:
            # P2-InlineEditModel (2026-09-11): mark row-inline-edit pages.
            # The page set is sourced from live probes (DictionaryPage:
            # _p40_dict_rowedit_probe.json). On these pages the EDIT flow is
            # row-inline, so P2 emits row-anchored fill/save steps. The
            # form/modal EDIT flow is the default (edit_inline=False).
            if page in _EDIT_INLINE_PAGES:
                params["edit_inline"] = True
                # Row-level submit is always "Save" on inline-edit rows
                # (probe: row Save/Cancel). The form-flow submit_button
                # extracted from element_registry ("Add Option") belongs to
                # the CREATE flow and is disabled in edit state.
                params["submit_button"] = "Save"
            assignments.append(ScenarioAssignment("P2", params))

    # P3: delete_button + table_column (SKIP if table_columns empty).
    if has_delete and has_table:
        params = _extract_params("P3", elements)
        if params:
            assignments.append(ScenarioAssignment("P3", params))

    # P4: search_input + table_column.
    if has_search and has_table:
        params = _extract_params("P4", elements)
        if params:
            assignments.append(ScenarioAssignment("P4", params))

    # P11: tabs.
    if has_tabs:
        params = _extract_params("P11", elements)
        if params:
            assignments.append(ScenarioAssignment("P11", params))

    # P17: sortable table_column. P-Fix-P17SortableGate: only route when
    # sort buttons/icons are detected in the element registry. Without this
    # gate, P17 is generated for ANY page with table_columns, including
    # pages where the table has no sort icons at runtime (e.g., Home
    # dashboard cards incorrectly classified as table_columns, or Library
    # page with 0 data rows where sort icons aren't rendered).
    # Evidence: batch run 2026-08-18 — 5/10 P17 cases failed with
    # "Icon 'Consumer'/'Changed' not found" because the element registry
    # had table_column entries for Home page, but Home has no sortable
    # table at runtime.
    # sort_buttons is populated by _extract_elements_by_page from:
    #   1. button elements with "sort" in the label, OR
    #   2. table_column entries with sortable=True flag (FE probe)
    has_sort = bool(elements.get("sort_buttons"))
    if has_table and has_sort:
        params = _extract_params("P17", elements)
        if params:
            assignments.append(ScenarioAssignment("P17", params))

    # P9: table_column only (no CRUD). Fallback for tables without
    # Create/Update/Delete buttons — emit a Table Interaction case so the
    # page still produces verifiable cell-level coverage.
    if has_table and not (has_submit and has_add) and not has_edit and not has_delete:
        params = _extract_params("P9", elements)
        if params:
            assignments.append(ScenarioAssignment("P9", params))

    # P16: cancel_button + form_field (Cancel is only meaningful when a
    # form/modal is open, which requires an add_button to open).
    if has_cancel and has_form:
        params = _extract_params("P16", elements)
        if params:
            assignments.append(ScenarioAssignment("P16", params))

    # P12/P24 (variant-routing fix 2026-09-06): P12 (Pagination) and P24
    # (Copy/Clone) have NO typed params — their base templates and their
    # variant generators (P12-Pagination-Boundary / P24-Clone-Then-Edit in
    # scenario_variants.py) resolve every label from page intent hints and
    # self-skip when the page lacks the controls (pagination buttons /
    # copy+save buttons). Offer them with empty params on any table page so
    # their variants fire through the normal router→dispatcher path —
    # previously _extract_params had no P12/P24 branch and the empty result
    # was dropped, so these variants were systematically under-routed
    # (generate_variants_for_scenario never saw an assignment for them).
    if has_table:
        assignments.append(ScenarioAssignment("P12", {}))
        assignments.append(ScenarioAssignment("P24", {}))

    # ── Phase 5: Composite scenarios (P60-P62) ────────────────────────────
    # Composites chain 2-3 primitive capabilities into one flow (P60
    # search+sort, P61 filter+export, P62 filter+paginate+bulk select).
    # Gated by:
    #   (a) module-level COMPOSITES_ENABLED flag in scenario_composition
    #       (kill-switch via env SEMANTIC_HARNESS_COMPOSITES=0) — mirrors how
    #       P50-P52 are gated on ontology cross_object_flows presence
    #       (data-driven, no per-scenario override yaml);
    #   (b) capability match — each composite declares required capabilities
    #       in scenario_composition.COMPOSITE_CAPABILITIES; pages missing one
    #       (e.g. no export button for P61, no pagination control for P62)
    #       get NO assignment. The composite functions also self-skip as a
    #       second guard — steps that cannot resolve are never emitted.
    try:
        from semantic_harness._50_scenarios.scenario_composition import (
            composites_enabled,
            route_composite_scenarios,
        )
        if composites_enabled():
            assignments.extend(route_composite_scenarios(page, elements))
    except ImportError:  # pragma: no cover — defensive (module ships with harness)
        logger.debug(
            "scenario_composition not importable — composite scenarios "
            "skipped for page %r", page,
        )

    return assignments


# ── Cross-Object Routing (Phase 4 Task 12) ────────────────────────────────
# Routes pages to cross-object scenarios (P50-P55) based on ontology
# cross_object_flows. Each flow links a parent entity/page to a child
# entity/page (e.g., Suite -> TestCase). Cross-object scenarios test the
# parent-child dependency across TWO pages (navigate parent + navigate child).

def _normalize_detection_source(detection_source: Any) -> List[str]:
    """Normalize detection_source (str or list) to a list of strings."""
    if not detection_source:
        return []
    if isinstance(detection_source, str):
        return [detection_source]
    if isinstance(detection_source, (list, tuple)):
        return [str(s) for s in detection_source if s]
    return []


def _extract_cross_page_capabilities(
    element_registry: Optional[list],
) -> Optional[Dict[str, Dict[str, bool]]]:
    """Build a per-page write-capability map for P53-P55 gating.

    Returns ``None`` when ``element_registry`` is None (flow-only routing —
    no capability evidence available). Otherwise returns
    ``{page: {"create": bool, "update": bool, "delete": bool}}`` where:

      - ``create``: create-form capability — the page has form fields AND
        an add/submit button (mirrors the _auto_route P1 entry condition).
      - ``update``: the page has an edit button.
      - ``delete``: the page has a delete button.

    Buttons are classified via :func:`_classify_button` (same keyword sets
    used by auto-routing, so gating stays consistent with P1/P2/P3).
    """
    if element_registry is None:
        return None
    caps: Dict[str, Dict[str, bool]] = {}
    for element in element_registry or []:
        if not isinstance(element, dict):
            continue
        page = element.get("page") or ""
        if not page:
            continue
        entry = caps.setdefault(page, {
            "has_form_field": False,
            "has_create_button": False,
            "update": False,
            "delete": False,
        })
        element_type = element.get("element_type")
        label = element.get("label") or element.get("field_name") or ""
        if not label:
            continue
        if element_type == "form_field":
            entry["has_form_field"] = True
        elif element_type == "button":
            category = _classify_button(label)
            if category in ("add_button", "submit_button"):
                entry["has_create_button"] = True
            elif category == "edit_button":
                entry["update"] = True
            elif category == "delete_button":
                entry["delete"] = True
    for entry in caps.values():
        entry["create"] = bool(entry["has_form_field"] and entry["has_create_button"])
    return caps


def _page_supports(
    capabilities: Optional[Dict[str, Dict[str, bool]]],
    page: str,
    capability: str,
) -> bool:
    """Check a page's write capability for P53-P55 gating.

    When ``capabilities`` is None (no element registry — flow-only routing),
    returns True: the ontology flow itself is the only evidence, mirroring
    P50/P51 which route without any capability check. Otherwise the page
    must explicitly declare the capability in the element registry.
    """
    if capabilities is None:
        return True
    return bool(capabilities.get(page, {}).get(capability))


# ── P70 journey routing (spec add-journey-e2e-cases Phase P4 J1) ────────────
#
# Journeys are 19-step cases — the most expensive case class the harness
# emits — so routing is the strictest of all scenarios:
#   Tier 1  default account can write (matrix ``default-writable`` / ``pass``)
#   Tier 2  default account 403 but a privileged role exists (``dualized``) —
#           the wall twin + privileged twin are stamped downstream
#           (with_privileged_variants + case_generator_v2's journey-aware
#           rewrite → "P70-Wall").
# ``wall-only`` (every known role 403) and ``legacy-fallback`` (legacy
# read-only list) page pairs are NEVER routed: a journey would burn ~15 steps
# to die at the create leg as environment_blocked. Instead each skipped page
# pair produces an EXPLICIT skip record (spec Phase P4: "无可用可写页对时不
# 静默产出 0，而是输出显式 skip 记录（页对清单 + 权限原因）") — drained by
# case_generator_v2 into journey_skip_records.json for the project overview's
# "journeys blocked by permissions" inventory.

_JOURNEY_SKIP_LOCK = threading.Lock()
_JOURNEY_SKIP_RECORDS: List[Dict[str, Any]] = []


def record_journey_skip(
    scenario_id: str,
    parent_page: str,
    child_page: str,
    reason: str,
    detail: str,
) -> None:
    """Append one explicit journey-skip record (page pair + reason)."""
    with _JOURNEY_SKIP_LOCK:
        _JOURNEY_SKIP_RECORDS.append({
            "scenario_id": scenario_id,
            "parent_page": parent_page,
            "child_page": child_page,
            "reason": reason,
            "detail": detail,
        })


def drain_journey_skip_records() -> List[Dict[str, Any]]:
    """Return and clear accumulated journey-skip records (generator hand-off)."""
    with _JOURNEY_SKIP_LOCK:
        records = list(_JOURNEY_SKIP_RECORDS)
        _JOURNEY_SKIP_RECORDS.clear()
        # Per-run caches reset WITH the records: the FK-backfill resolution is
        # only valid for the element registry of the run that produced it, and
        # the unresolvable-flow dedup must re-record on the next generation
        # run (each run gets its own explicit skip inventory).
        _FLOW_PAGE_CACHE.clear()
        _UNRESOLVABLE_FLOW_SKIPS.clear()
    return records


# ── P56-P59 fault-injection skip records (spec unify-min-steps §4.3) ────────
# Mirror of the journey skip ledger above. Fault routing has several
# conservative rejection branches (no form fields, no typed fault target,
# read-only filtering, template error-feedback-affordance self-skip) that all
# surface as "0 fault cases" with zero trace (2026-09-12 dealforce batch:
# P56-P59 yielded 0 cases silently). Each page-level rejection records an
# explicit (scenario_id, page, reason, detail) so the generator can drain
# them into fault_skip_records.json — de-silenced like the P70 journey skips.
_FAULT_SKIP_LOCK = threading.Lock()
_FAULT_SKIP_RECORDS: List[Dict[str, Any]] = []


def record_fault_skip(
    scenario_id: str,
    page: str,
    reason: str,
    detail: str,
) -> None:
    """Append one explicit fault-skip record (page + reason)."""
    with _FAULT_SKIP_LOCK:
        _FAULT_SKIP_RECORDS.append({
            "scenario_id": scenario_id,
            "page": page,
            "reason": reason,
            "detail": detail,
        })


def drain_fault_skip_records() -> List[Dict[str, Any]]:
    """Return and clear accumulated fault-skip records (generator hand-off)."""
    with _FAULT_SKIP_LOCK:
        records = list(_FAULT_SKIP_RECORDS)
        _FAULT_SKIP_RECORDS.clear()
    return records


# ── FK backfill of page-less cross-object flows (spec Task 3.1) ────────────
# foreign_key-detected flows carry parent_entity/child_entity but EMPTY
# parent_page/child_page — the majority of ontology cross_object_flows in the
# wild (25/27 on the 2026-09-12 dealforce batch). Without backfill such flows
# never even reach P50-P55/P70 routing (the per-page loop needs concrete page
# names to match against). Resolution maps each entity name to registry pages
# by token evidence and is CONSERVATIVE: only unambiguous single-candidate
# matches are accepted; everything else is recorded as an explicit skip, never
# fabricated.
_FLOW_PAGE_CACHE: Dict[tuple, tuple] = {}
# Dedup for unresolvable-flow skip records: _route_cross_object runs once per
# routed page, so an unresolvable flow would otherwise spam one identical
# record per page. Keyed by flow identity; cleared by drain (per-run).
_UNRESOLVABLE_FLOW_SKIPS: set = set()

# Generic tokens that carry NO entity identity — stripped before matching so
# "Deal Name" (column) links to entity "Deal" rather than every page with a
# "Name"-something label.
_ENTITY_STOPWORDS = frozenset({
    "page", "new", "add", "create", "edit", "delete", "update", "save",
    "submit", "cancel", "search", "list", "view", "detail", "details",
    "form", "table", "column", "the", "and", "of", "a", "an", "for", "to",
    "in", "on", "name", "id", "no", "number", "code", "actions",
})


_CAMEL_SPLIT = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _entity_tokens(text: str) -> set:
    """Lowercase alphanumeric tokens of ``text`` minus generic stopwords.

    camelCase/PascalCase boundaries are split first ("NewDealPage" →
    new/deal/page) so entity tokens can match against component page names.
    Tokens shorter than 3 chars are dropped (no entity identity). Used by
    both the FK backfill (entity → page) and the create-flow surface matcher
    (parent ↔ surface linkage evidence).
    """
    spaced = _CAMEL_SPLIT.sub(" ", str(text or ""))
    return {
        tok for tok in re.findall(r"[a-z0-9]+", spaced.lower())
        if len(tok) >= 3 and tok not in _ENTITY_STOPWORDS
    }


def _tok_related(a: str, b: str) -> bool:
    """Conservative token identity: exact match or prefix relation (len>=4).

    The prefix relation covers morphological variants ("user" page token ↔
    "users" entity token) without opening the door to substring noise.
    """
    if a == b:
        return True
    return len(a) >= 4 and b.startswith(a) or len(b) >= 4 and a.startswith(b)


def _registry_pages(element_registry: list) -> List[str]:
    """Distinct page keys present in the element registry (sorted, stable)."""
    return sorted({
        str(e.get("page") or "").strip()
        for e in (element_registry or [])
        if isinstance(e, dict) and str(e.get("page") or "").strip()
    })


def _match_pages_for_entity(
    element_registry: list,
    entity: str,
    page_elements: Dict[str, dict],
) -> List[str]:
    """Registry pages whose name/menu-label/element labels match ``entity``.

    A page matches when ANY of its identity tokens (page name, matrix menu
    alias) or element-label tokens (form fields, buttons, table columns,
    tabs, search inputs) is related to one of the entity's tokens. Returns
    ALL matches — the caller enforces the single-candidate conservatism.
    """
    entity_toks = _entity_tokens(entity)
    if not entity_toks:
        return []
    matches: List[str] = []
    for pg in _registry_pages(element_registry):
        identity_toks = _entity_tokens(pg) | _entity_tokens(_matrix_page_name(pg))
        elements = page_elements.get(pg)
        if elements is None:
            elements = _extract_elements_by_page(element_registry, pg)
            page_elements[pg] = elements
        for lbl in (
            elements["form_fields"] + elements["buttons"]
            + elements["table_columns"] + elements["search_inputs"]
            + elements["tabs"]
        ):
            identity_toks |= _entity_tokens(lbl)
        if any(
            _tok_related(et, ht) for et in entity_toks for ht in identity_toks
        ):
            matches.append(pg)
    return matches


def resolve_flow_pages(flow: Any, element_registry: Optional[list]) -> tuple:
    """Backfill EMPTY parent_page/child_page on a cross-object flow (Task 3.1).

    FK-detected flows carry ``parent_entity``/``child_entity`` but often no
    pages. This resolves each EMPTY side against the element registry: the
    entity name is tokenized and matched against registry pages' names,
    menu-label aliases (:func:`_matrix_page_name`) and element labels.

    Conservative by design:
      - both sides present → returned as-is (no resolution, no risk);
      - each empty side must resolve to EXACTLY ONE registry page — zero or
        multiple candidates stay unresolved;
      - the two sides must resolve to DIFFERENT pages (same page = not a
        cross-page flow).

    Returns:
        ``(parent_page, child_page, detail)`` — ``detail`` is "" when both
        pages are known (declared or backfilled); on failure returns
        ``(None_or_partial, None_or_partial, reason_detail)`` so the caller
        can record an explicit skip with the unresolved slot named.

    Cache: keyed by flow identity (id + entity names) in ``_FLOW_PAGE_CACHE``
    — ``_route_cross_object`` runs once per routed page, so without the cache
    the same flow would be re-resolved (and re-scanned) for every page.
    Cleared by :func:`drain_journey_skip_records` (per-generation-run scope).
    """
    parent = str(getattr(flow, "parent_page", "") or "").strip()
    child = str(getattr(flow, "child_page", "") or "").strip()
    if parent and child:
        return parent, child, ""

    cache_key = (
        str(getattr(flow, "id", "") or ""),
        str(getattr(flow, "parent_entity", "") or ""),
        str(getattr(flow, "child_entity", "") or ""),
    )
    if cache_key in _FLOW_PAGE_CACHE:
        cached_parent, cached_child, cached_detail = _FLOW_PAGE_CACHE[cache_key]
        # A side already declared on the flow always wins over the cache.
        return (
            parent or cached_parent,
            child or cached_child,
            cached_detail if (not parent or not child) else "",
        )

    detail = ""
    if not element_registry:
        detail = "fk-backfill needs an element registry — flow carries no pages to match"
    else:
        parent_entity = str(getattr(flow, "parent_entity", "") or "").strip()
        child_entity = str(getattr(flow, "child_entity", "") or "").strip()
        if not parent_entity or not child_entity:
            detail = (
                f"fk-backfill impossible — flow has no pages and incomplete "
                f"entity names (parent_entity={parent_entity!r}, "
                f"child_entity={child_entity!r})"
            )
        else:
            page_elements: Dict[str, dict] = {}
            if not parent:
                p_matches = _match_pages_for_entity(
                    element_registry, parent_entity, page_elements,
                )
                if len(p_matches) == 1:
                    parent = p_matches[0]
                else:
                    detail = (
                        f"parent_entity {parent_entity!r} matched "
                        f"{p_matches or 'no'} registry pages (need exactly 1)"
                    )
            if not child:
                c_matches = _match_pages_for_entity(
                    element_registry, child_entity, page_elements,
                )
                if len(c_matches) == 1:
                    child = c_matches[0]
                else:
                    c_detail = (
                        f"child_entity {child_entity!r} matched "
                        f"{c_matches or 'no'} registry pages (need exactly 1)"
                    )
                    detail = f"{detail}; {c_detail}" if detail else c_detail
            if parent and child and parent == child:
                detail = (
                    f"both entities resolved to the same page {parent!r} — "
                    "not a cross-page flow"
                )
                parent, child = "", ""

    if parent and child:
        detail = (
            f"fk-backfilled pages {parent!r}/{child!r} from entities "
            f"{cache_key[1]!r}/{cache_key[2]!r}"
        )
    _FLOW_PAGE_CACHE[cache_key] = (parent, child, detail)
    return parent, child, detail


def _record_unresolvable_flow_skip(
    flow: Any, parent_page: str, child_page: str, detail: str,
) -> None:
    """Record ONE explicit skip per unresolvable flow (deduped per run).

    The parent/child slots carry the flow's entity names (or the literal
    "<unresolved>") so the skip inventory identifies the pair even though no
    page could be attached to it.
    """
    key = (str(getattr(flow, "id", "") or ""), parent_page, child_page)
    with _JOURNEY_SKIP_LOCK:
        if key in _UNRESOLVABLE_FLOW_SKIPS:
            return
        _UNRESOLVABLE_FLOW_SKIPS.add(key)
    record_journey_skip(
        "P70",
        parent_page or (str(getattr(flow, "parent_entity", "") or "").strip()
                        or "<unresolved>"),
        child_page or (str(getattr(flow, "child_entity", "") or "").strip()
                       or "<unresolved>"),
        "unresolvable_flow_pages",
        detail or "flow pages could not be backfilled from FK entity evidence",
    )


# ── Create-flow surface resolution (spec Task 3.2, two-tier) ───────────────
# A parent page may be a pure data/list surface whose CREATE flow lives on a
# dedicated create page (the "create flow surface": add button + form fields
# + submit button). P70 journey resolution substitutes that surface as page-A
# for the create leg. Project-agnostic by construction: tier ① infers the
# surface from registry evidence only, tier ② reads an explicit per-project
# mapping (``create_flow_surfaces`` in the project's ontology.yaml). Zero
# project-specific page names may ever appear in this module (guarded by
# tests/semantic_harness/test_p70_lifecycle_journey.py).

def _find_create_flow_surface(
    element_registry: list,
    parent_page: str,
    child_page: str,
    parent_entity: str = "",
) -> tuple:
    """Tier ① — evidence-driven create-flow surface lookup.

    A registry page qualifies as a candidate surface when it carries the
    create trio (add/create button + ≥1 form field + submit button). A
    candidate is LINKED to the parent page when its identity/form tokens
    overlap the parent's entity evidence (parent page-name tokens, menu alias
    tokens, table-column tokens, FK entity tokens) — e.g. a column
    "Deal Name" on the parent list matching a "Deal Name" form field on the
    create page. Accepted ONLY when exactly one unambiguous candidate exists.

    Returns:
        ``(surface_page, detail)`` — surface_page is None when zero or
        multiple candidates exist (ambiguous → tier ② config decides).
    """
    parent_keys = {parent_page, _matrix_page_name(parent_page)}
    child_keys = {child_page, _matrix_page_name(child_page)}
    parent_elements = _extract_elements_by_page(element_registry, parent_page)
    parent_toks = (
        _entity_tokens(parent_page)
        | _entity_tokens(_matrix_page_name(parent_page))
        | _entity_tokens(parent_entity)
    )
    for lbl in parent_elements["table_columns"]:
        parent_toks |= _entity_tokens(lbl)
    if not parent_toks:
        return None, f"parent page {parent_page!r} carries no entity tokens to link a surface"

    candidates: List[str] = []
    for pg in _registry_pages(element_registry):
        if pg in parent_keys or pg in child_keys:
            continue
        elements = _extract_elements_by_page(element_registry, pg)
        classified = _classify_buttons(elements["buttons"])
        if not (
            _first_or_none(classified["add_button"])
            and _first_or_none(classified["submit_button"])
            and elements["form_fields"]
        ):
            continue  # not a create surface (no add/submit/form trio)
        cand_toks = (
            _entity_tokens(pg) | _entity_tokens(_matrix_page_name(pg))
        )
        for lbl in elements["form_fields"]:
            cand_toks |= _entity_tokens(lbl)
        if parent_toks & cand_toks:
            candidates.append(pg)

    if len(candidates) == 1:
        return (
            candidates[0],
            f"unique create-flow surface {candidates[0]!r} linked to "
            f"{parent_page!r} by shared entity tokens",
        )
    if len(candidates) > 1:
        return (
            None,
            f"ambiguous create-flow surface candidates {candidates} for "
            f"parent {parent_page!r} (need exactly 1)",
        )
    return (
        None,
        f"no registry page with add+form+submit affordances linked to "
        f"{parent_page!r}",
    )


def _config_create_flow_surface(
    parent_page: str, create_flow_surfaces: dict,
) -> tuple:
    """Tier ② — config override lookup in ``create_flow_surfaces``.

    ``parent_page -> create_surface_page`` mapping from the project's
    ontology.yaml (loaded onto the Ontology model). Keys are matched against
    both the raw page name and its matrix menu alias. Returns
    ``(surface_page, detail)``.
    """
    cfg = {
        str(k or "").strip(): str(v or "").strip()
        for k, v in (create_flow_surfaces or {}).items()
        if str(k or "").strip() and str(v or "").strip()
    }
    if not cfg:
        return None, "no create_flow_surfaces configured in the project ontology"
    for key in (parent_page, _matrix_page_name(parent_page)):
        surface = cfg.get(key)
        if surface:
            return (
                surface,
                f"create_flow_surfaces config override {key!r} -> {surface!r}",
            )
    return (
        None,
        f"create_flow_surfaces has no entry for {parent_page!r} "
        f"(keys: {sorted(cfg)})",
    )


def _resolve_create_flow_surface(
    element_registry: list,
    parent_page: str,
    child_page: str,
    parent_entity: str,
    create_flow_surfaces: dict,
) -> tuple:
    """Two-tier create-flow surface resolution — precedence is FIXED.

    Precedence (documented per spec Task 3.2): tier ① evidence-driven match
    WINS whenever it is unambiguous (a unique registry candidate is trusted
    over declarations that may drift); tier ② ``create_flow_surfaces`` config
    decides when evidence is absent OR ambiguous (an explicit project
    declaration resolves ambiguity). Both tiers miss → ``(None, detail)`` and
    the caller keeps today's ``missing_write_affordances`` skip.
    """
    surface, detail = _find_create_flow_surface(
        element_registry, parent_page, child_page, parent_entity,
    )
    if surface:
        return surface, detail
    cfg_surface, cfg_detail = _config_create_flow_surface(
        parent_page, create_flow_surfaces,
    )
    if cfg_surface:
        return cfg_surface, cfg_detail
    return None, f"{detail}; {cfg_detail}"


def _page_as_form_journey_params(
    parent_page: str,
    child_page: str,
    surface: str,
    parent_elements: Dict[str, Any],
    surface_elements: Dict[str, Any],
    child_elements: Dict[str, Any],
) -> tuple:
    """Compose PAGE-AS-FORM degraded journey params (spec Task 7.1).

    A create-flow surface may be a "page-as-form": navigating to it opens
    the create form directly, a SINGLE create button doubles as the submit
    ('Create …' classifies as add, not submit — ``_SUBMIT_KEYWORDS`` never
    matches), and no edit/delete buttons exist. The full five-affordance
    gate can never pass there; instead of skipping, compose the degraded
    journey from the CREATE TRIO evidence only:

      entry    — the ROOT page's add-classified button (e.g. a list page's
                 'New …' button that opens the create page)
      fields   — the surface's form fields (cross-form filtered against the
                 create button, same filter as P1/P15)
      create   — the surface's add-classified button, doubling as submit

    Any trio member missing → ``(None, why)`` and the caller keeps the
    honest ``missing_write_affordances`` skip. Labels are never guessed.

    Returns ``(params, "")`` or ``(None, why)``.
    """
    surface_classified = _classify_buttons(surface_elements["buttons"])
    create_btn = _first_or_none(surface_classified["add_button"])
    fields = list(surface_elements["form_fields"])
    if create_btn:
        fields = _filter_form_fields_for_button(
            fields,
            surface_elements.get("form_fields_meta") or [],
            surface_elements.get("buttons_meta") or [],
            create_btn,
        )
    entry = _first_or_none(
        _classify_buttons(parent_elements["buttons"])["add_button"]
    )
    need = (
        "root entry (add) button" if not entry
        else "surface create button" if not create_btn
        else "surface form fields" if not fields
        else ""
    )
    if need:
        return None, (
            f"page-as-form degradation needs an entry (add) button on the "
            f"root page, a create button and >=1 form field on the surface "
            f"— missing: {need}"
        )
    # P-Fix-P70NavLabel (2026-09-12): the ontology child_page id can be a
    # SOURCE-code page name (dealforce: 'WinLossView') which supervision
    # check 19 (Code-identifier label filter) rejects once quoted into the
    # cross-page navigation leg. Resolve the human-readable nav-menu label
    # the same way the P71 narrative builder does; fall back to the raw id
    # only when the lookup itself fails (fail-visible downstream instead of
    # guessing a label).
    try:
        from semantic_harness._00_config import nav_menu_config
        child_nav_label = nav_menu_config.get_menu_label(child_page) or child_page
    except Exception as exc:  # noqa: BLE001 — menu lookup degrades to raw id
        logger.warning(
            "P70: nav-menu lookup failed for child page %r: %s", child_page, exc,
        )
        child_nav_label = child_page
    return ({
        "parent_page": parent_page,  # journey root — the entry button lives here
        "child_page": child_page,
        "create_flow_surface": surface,
        "surface_mode": "page_as_form",
        # Navigate to the ROOT first; the entry button opens the surface form.
        "parent_navigate_label": parent_page,
        "parent_entry_button": entry,
        "parent_add_button": entry,  # shape compat: leg-2 opener label
        "parent_form_fields": fields,
        # The single create button doubles as the form submit.
        "parent_submit_button": create_btn,
        # No edit/delete evidence — the degraded template OMITS those legs.
        "parent_edit_button": "",
        "parent_delete_button": "",
        "parent_table_columns": list(surface_elements["table_columns"]),
        "child_table_columns": list(child_elements["table_columns"]),
        "child_navigate_label": child_nav_label,
    }, "")


def _wall_only_privileged_role(page: str) -> str:
    """Matrix-evidence privileged role for a wall-only page (P70 dualization).

    The gate's ``find_min_privileged_role`` only scans the environment role
    domain (AgentAccountSecret roles) — when that domain is empty/unavailable
    (e.g. pipeline runs without DB access) the gate lands on wall-only even
    though the matrix seed may already carry forensics-backed
    ``probed_writable`` role cells for the page. This helper surfaces that
    evidence: roles in the environment role domain are preferred (execution-
    safe), otherwise the first evidenced role is returned so the privileged
    journey twin can be emitted following the SAME convention as
    :func:`with_privileged_variants` (params carry ``privileged_role``; the
    downstream builder stamps the " (Privileged)" name + role_handle).
    Returns "" when no role evidence exists (skip behavior unchanged).
    """
    matrix = _load_gate_matrix()
    if matrix is None:
        return ""
    page_name = _matrix_page_name(page)
    try:
        from semantic_harness._00_config.permission_matrix import MatrixState
        probed_writable = MatrixState.PROBED_WRITABLE.value
    except Exception:  # noqa: BLE001 — non-blocking, defensive
        return ""
    cells = [
        cell for cell in (getattr(matrix, "role_capabilities", None) or [])
        if str(getattr(cell, "page", "") or "") == page_name
        and str(getattr(getattr(cell, "capability", None), "value", "") or "")
        == probed_writable
    ]
    if not cells:
        return ""
    try:
        from semantic_harness._00_config.nav_menu_config import get_current_project
        domain = set(_gate_allowed_roles(get_current_project()))
    except Exception:  # noqa: BLE001 — non-blocking, defensive
        domain = set()
    for cell in cells:
        if str(getattr(cell, "role", "") or "") in domain:
            return str(cell.role)
    return str(cells[0].role)


def _resolve_p70_journey_params(
    element_registry: Optional[list],
    parent_page: str,
    child_page: str,
    create_flow_surfaces: Optional[dict] = None,
    parent_entity: str = "",
):
    """Resolve CONCRETE page-A write affordances for the P70 journey.

    Unlike P53-P55 (which fall back to generic "Name" labels when the
    registry lacks evidence), a 19-step journey never guesses labels — a
    phantom "Name" fill would die mid-journey at execution time after 10+
    wasted steps. When any of the five write affordances (add button, form
    field, submit button, edit button, delete button) cannot be resolved
    from the element registry, returns ``(None, reason, detail)`` so the
    caller records an explicit skip.

    Create-flow surface substitution (spec Task 3.2): when the parent page
    itself lacks the write affordances (it may be a pure data/list surface
    whose CREATE flow lives on a dedicated create page), the two-tier
    surface resolution (:func:`_resolve_create_flow_surface`) runs — ①
    evidence-driven unique registry candidate, ② ``create_flow_surfaces``
    config override (evidence wins when unambiguous; config decides when
    evidence is absent/ambiguous). The chosen surface substitutes as page-A:
    all five affordances are re-resolved from THAT page and
    ``parent_navigate_label`` points at it (the create/edit/delete legs must
    operate where the buttons live), while ``parent_page`` stays the journey
    root for the cross-page data-verification legs. ``create_flow_surface``
    is set in params as an observability marker. If the surface also lacks
    affordances (or no surface resolves), the original
    ``missing_write_affordances`` skip stands — never guess labels.

    Returns:
        ``(params, "", "")`` on success — params match the P70Params shape
        from scenario_templates (parent_page/child_page + concrete labels
        for both pages). ``(None, reason, detail)`` when the journey must
        skip.
    """
    if element_registry is None:
        return (
            None, "no_element_registry",
            "element registry unavailable — P70 never guesses labels",
        )

    def _elements_for(page_name: str) -> Dict[str, Any]:
        elements = _extract_elements_by_page(element_registry, page_name)
        if not any(
            elements.get(k) for k in ("form_fields", "buttons", "table_columns")
        ):
            # Registry may key pages by menu label — retry the reverse
            # ROUTE_TO_MENU form ("⚙️Configuration" ↔ "DictionaryPage").
            elements = _extract_elements_by_page(
                element_registry, _matrix_page_name(page_name),
            )
        return elements

    def _missing_affordances(elements: Dict[str, Any]) -> List[str]:
        classified = _classify_buttons(elements["buttons"])
        add = _first_or_none(classified["add_button"])
        submit = _first_or_none(classified["submit_button"])
        edit = _first_or_none(classified["edit_button"])
        delete = _first_or_none(classified["delete_button"])
        fields = list(elements["form_fields"])
        if add:
            # Same cross-form filter as P1/P15 — keep the journey's
            # create-form fields on the add_button's entity component.
            fields = _filter_form_fields_for_button(
                fields,
                elements.get("form_fields_meta") or [],
                elements.get("buttons_meta") or [],
                add,
            )
        missing = [
            name for name, value in (
                ("parent_add_button", add),
                ("parent_form_fields[0]", fields[0] if fields else ""),
                ("parent_submit_button", submit),
                ("parent_edit_button", edit),
                ("parent_delete_button", delete),
            ) if not value
        ]
        if missing:
            return missing
        # Stash the resolved values for the caller via a closure side-channel
        # (keeps the single-resolution-per-call shape).
        elements["_resolved"] = {
            "add": add, "submit": submit, "edit": edit, "delete": delete,
            "fields": fields,
        }
        return []

    parent_elements = _elements_for(parent_page)
    child_elements = _elements_for(child_page)

    missing = _missing_affordances(parent_elements)
    if missing:
        # ── Create-flow surface substitution (Task 3.2) ───────────────────
        surface, surface_note = _resolve_create_flow_surface(
            element_registry, parent_page, child_page, parent_entity,
            create_flow_surfaces or {},
        )
        if surface:
            surface_elements = _elements_for(surface)
            surface_missing = _missing_affordances(surface_elements)
            if not surface_missing:
                resolved = surface_elements["_resolved"]
                return ({
                    "parent_page": parent_page,  # journey root (verify legs)
                    "child_page": child_page,
                    "create_flow_surface": surface,
                    "parent_add_button": resolved["add"],
                    "parent_form_fields": resolved["fields"],
                    "parent_submit_button": resolved["submit"],
                    "parent_edit_button": resolved["edit"],
                    "parent_delete_button": resolved["delete"],
                    "parent_table_columns": list(surface_elements["table_columns"]),
                    "child_table_columns": list(child_elements["table_columns"]),
                    # Create/edit/delete legs navigate to the surface page —
                    # the buttons live THERE, not on the parent list page.
                    "parent_navigate_label": surface,
                    "child_navigate_label": child_page,
                }, "", "")
            # ── PAGE-AS-FORM degradation (spec Task 7.1) ────────────────────
            # The surface may be a page-as-form: navigating there opens the
            # create form and a single 'Create …' button doubles as the
            # submit ('Create …' classifies as add, so ``_SUBMIT_KEYWORDS``
            # never matches it — the five-affordance gate can never pass).
            # Attempt the degraded journey from the CREATE TRIO (root entry
            # button + surface fields + surface create button); any trio
            # member missing → the honest skip stands, enriched with the
            # degradation why for yield-matrix forensics.
            degraded, degrade_why = _page_as_form_journey_params(
                parent_page, child_page, surface,
                parent_elements, surface_elements, child_elements,
            )
            if degraded:
                return degraded, "", ""
            return (
                None, "missing_write_affordances",
                f"parent page {parent_page!r} lacks concrete write "
                f"affordance(s) {missing} and its create-flow surface "
                f"{surface!r} also lacks {surface_missing} in the element "
                f"registry ({surface_note}) — journeys never guess labels "
                f"(page-as-form degradation unavailable: {degrade_why})",
            )
        return (
            None, "missing_write_affordances",
            f"parent page {parent_page!r} lacks concrete write affordance(s) "
            f"{missing} in the element registry and no create-flow surface "
            f"resolves ({surface_note}) — journeys never guess labels",
        )

    resolved = parent_elements["_resolved"]
    return ({
        "parent_page": parent_page,
        "child_page": child_page,
        "parent_add_button": resolved["add"],
        "parent_form_fields": resolved["fields"],
        "parent_submit_button": resolved["submit"],
        "parent_edit_button": resolved["edit"],
        "parent_delete_button": resolved["delete"],
        "parent_table_columns": list(parent_elements["table_columns"]),
        "child_table_columns": list(child_elements["table_columns"]),
        "parent_navigate_label": parent_page,
        "child_navigate_label": child_page,
    }, "", "")


def _route_cross_object(
    page: str,
    ontology: Any,
    element_registry: Optional[list] = None,
) -> List[ScenarioAssignment]:
    """Route a page to cross-object scenarios (P50-P55) based on ontology flows.

    Spec Phase 4 Task 12: reads ``cross_object_flows`` from the ontology and
    returns assignments when the page is the parent_page or child_page of a
    flow.

    Routing rules (per spec Phase 4 Task 12 SubTask 12.1):
      - P50 (Create Parent+Child): assigned to BOTH parent_page and child_page.
        Since routing is per-page, P50 is assigned to THIS page and the
        other page is noted in params. Deduplicates by (scenario_id, page)
        so a page that is parent in one flow and child in another gets P50
        only once.
      - P51 (Delete Cascade): assigned to parent_page ONLY (delete happens
        on the parent page).
      - P52 (Navigate Parent to Child): assigned to parent_page ONLY, and
        ONLY when the flow's ``detection_source`` includes
        ``"navigation_chain"`` (parent-to-child navigation detected in
        source code).

    Phase 4 extension — cross-page data-consistency journeys (P53-P55):
      - P53 (Create in A Verify in B): assigned to parent_page ONLY — the
        entity is created on page A (parent_page), then the case navigates
        to page B (child_page, the ontology-declared related page) and
        verifies the new entity appears.
      - P54 (Update in B Verify in A): assigned to parent_page ONLY — the
        entity is updated on page B, then the case navigates back to page A
        and verifies the aggregate/list reflects the change.
      - P55 (Delete in B Verify Gone in A): assigned to parent_page ONLY —
        the entity is deleted on page B, then the case navigates to page A
        and verifies it no longer appears.

    Phase P4 extension — full-lifecycle journey (P70, spec
    add-journey-e2e-cases):
      - P70 (19-step entity lifecycle journey): assigned to parent_page
        ONLY. Strictest routing of all scenarios — two-tier permission gate
        (Tier 1 default account probed_writable / Tier 2 dualized via
        :func:`resolve_write_gate_for_project`) + concrete page-A write
        affordances resolved from the element registry
        (:func:`_resolve_p70_journey_params` — a journey never guesses
        labels). Skipped page pairs (wall-only / legacy read-only / missing
        affordances) are recorded via :func:`record_journey_skip` and
        drained by case_generator_v2 into journey_skip_records.json —
        never silently dropped (spec Phase P4: "不静默产出 0").

    Task 3 extensions (spec unify-min-steps-and-restore-e2e-case-yield):
      - FK backfill: flows with EMPTY parent_page/child_page (foreign_key
        detection) are resolved against the element registry via
        :func:`resolve_flow_pages` (entity-name token evidence, a single
        unambiguous candidate per side) and route like declared pairs;
        unresolvable flows get ONE deduplicated explicit skip record
        (reason ``unresolvable_flow_pages``).
      - Create-flow surface: when the parent page lacks write affordances,
        :func:`_resolve_p70_journey_params` substitutes a create-flow
        surface page (tier ① registry evidence, tier ② ontology
        ``create_flow_surfaces`` config override).
      - Wall-only dualization: wall-only gate + matrix ``probed_writable``
        role evidence (:func:`_wall_only_privileged_role`) emits the
        privileged P70 twin (params ``privileged_role`` — same convention
        as :func:`with_privileged_variants`); no evidence keeps the skip.

      Gating (conservative, mirrors the P50-P52 data-driven style — flows
      carry no per-operation metadata, so the needed-operation check comes
      from the element_registry when one is available):
        - P53 requires a create-form capability on page A (form fields +
          an add/submit button).
        - P54 requires an update capability on page B (edit button).
        - P55 requires a delete capability on page B (delete button).
        When ``element_registry`` is None (flow-only routing — e.g. the
        case_generator_v2 test-point path), the flow itself is the only
        evidence and all three route, exactly like P50/P51 which carry no
        capability check and use default labels.

    Args:
        page: Page name (normalized menu label or route name).
        ontology: Ontology object (from _PIPELINE_CONTEXT or loaded). May
            be None — returns ``[]`` in that case.
        element_registry: Optional element-registry list. When provided,
            enables the conservative per-page capability gating for
            P53/P54/P55 (see above). P50-P52 routing is unchanged.

    Returns:
        List of :class:`ScenarioAssignment` for cross-object scenarios.
        Each assignment's ``params`` carries parent_page + child_page +
        default labels. The case_generator_v2 enriches params with concrete
        element labels from element_registry for both pages.
    """
    if ontology is None:
        return []
    flows = getattr(ontology, "cross_object_flows", None) or []
    if not flows:
        return []

    # Per-page write capabilities (only computed when an element registry is
    # available) — used to gate P53/P54/P55 on the operations the flow's
    # pages actually support.
    capabilities = _extract_cross_page_capabilities(element_registry)

    assignments: List[ScenarioAssignment] = []
    # Dedup key = (scenario_id, page). Prevents double-assigning P50 when
    # the same page appears in multiple flows (e.g., page is child in
    # flow1 and parent in flow2).
    seen: set = set()

    for flow in flows:
        parent_page = getattr(flow, "parent_page", "") or ""
        child_page = getattr(flow, "child_page", "") or ""
        if not parent_page or not child_page:
            # FK backfill (spec Task 3.1): foreign_key-only flows carry entity
            # names but EMPTY pages — resolve BOTH sides against the element
            # registry so the pair can route like a declared one (P50-P55/P70).
            # Conservative: only unambiguous single-candidate matches proceed;
            # everything else gets ONE explicit skip record (never fabricated,
            # never silently dropped).
            parent_page, child_page, backfill_detail = resolve_flow_pages(
                flow, element_registry,
            )
            if not parent_page or not child_page:
                _record_unresolvable_flow_skip(
                    flow, parent_page, child_page, backfill_detail,
                )
                continue

        sources = _normalize_detection_source(
            getattr(flow, "detection_source", "")
        )
        has_nav_chain = "navigation_chain" in sources
        # P70 create-flow surface inputs (Task 3.2): the tier ② config
        # mapping rides on the ontology object (create_flow_surfaces in the
        # project's ontology.yaml; empty when absent) and the flow's parent
        # entity name feeds the tier ① linkage evidence.
        surfaces = getattr(ontology, "create_flow_surfaces", None) or {}
        flow_parent_entity = str(getattr(flow, "parent_entity", "") or "")

        # ── P50: assign to THIS page (whether it's parent or child) ────
        # The params reference both parent and child. Dedup by (P50, page)
        # so a page in multiple flows gets P50 only once.
        p50_key = ("P50", page)
        if p50_key not in seen and page in (parent_page, child_page):
            seen.add(p50_key)
            p50_params: dict = {
                "parent_page": parent_page,
                "child_page": child_page,
                # Default labels — case_generator_v2 enriches these from
                # element_registry for both pages when available.
                "parent_add_button": "Add",
                "child_add_button": "Add",
                "parent_form_fields": [],
                "child_form_fields": [],
                "parent_submit_button": "Save",
                "child_submit_button": "Save",
                "parent_table_columns": [],
                "child_table_columns": [],
                "parent_navigate_label": parent_page,
                "child_navigate_label": child_page,
            }
            assignments.append(
                ScenarioAssignment("P50", p50_params, source="cross_object")
            )

        # ── P51: assign to parent_page ONLY ────────────────────────────
        # Delete cascade happens on the parent page.
        p51_key = ("P51", page)
        if p51_key not in seen and page == parent_page:
            seen.add(p51_key)
            p51_params: dict = {
                "parent_page": parent_page,
                "child_page": child_page,
                "parent_add_button": "Add",
                "child_add_button": "Add",
                "parent_delete_button": "Delete",
                "parent_table_columns": [],
            }
            assignments.append(
                ScenarioAssignment("P51", p51_params, source="cross_object")
            )

        # ── P52: assign to parent_page ONLY + requires navigation_chain ─
        # P52 tests the navigation chain from parent to child, so it only
        # applies when the flow was detected via navigation_chain source.
        p52_key = ("P52", page)
        if p52_key not in seen and has_nav_chain and page == parent_page:
            seen.add(p52_key)
            p52_params: dict = {
                "parent_page": parent_page,
                "child_page": child_page,
                "parent_add_button": "Add",
                "parent_navigate_to_child_label": child_page,
            }
            assignments.append(
                ScenarioAssignment("P52", p52_params, source="cross_object")
            )

        # ── P53: Create in A (parent) → Verify in B (child) ────────────
        # Rooted at parent_page (case_generator_v2 generates cross-object
        # cases only from the parent page). Requires a create-form
        # capability on page A when capability evidence exists.
        p53_key = ("P53", page)
        if (
            p53_key not in seen
            and page == parent_page
            and _page_supports(capabilities, parent_page, "create")
        ):
            seen.add(p53_key)
            p53_params: dict = {
                "parent_page": parent_page,
                "child_page": child_page,
                "parent_add_button": "Add",
                "parent_form_fields": [],
                "parent_submit_button": "Save",
                "parent_table_columns": [],
                "child_table_columns": [],
                "parent_navigate_label": parent_page,
                "child_navigate_label": child_page,
            }
            assignments.append(
                ScenarioAssignment("P53", p53_params, source="cross_object")
            )

        # ── P54: Update in B (child) → Verify in A (parent) ────────────
        # Requires an update capability (edit button) on page B when
        # capability evidence exists.
        p54_key = ("P54", page)
        if (
            p54_key not in seen
            and page == parent_page
            and _page_supports(capabilities, child_page, "update")
        ):
            seen.add(p54_key)
            p54_params: dict = {
                "parent_page": parent_page,
                "child_page": child_page,
                "child_edit_button": "Edit",
                "child_form_fields": [],
                "child_submit_button": "Save",
                "child_table_columns": [],
                "parent_table_columns": [],
                "parent_navigate_label": parent_page,
                "child_navigate_label": child_page,
            }
            assignments.append(
                ScenarioAssignment("P54", p54_params, source="cross_object")
            )

        # ── P55: Delete in B (child) → Verify gone in A (parent) ───────
        # Requires a delete capability (delete button) on page B when
        # capability evidence exists.
        p55_key = ("P55", page)
        if (
            p55_key not in seen
            and page == parent_page
            and _page_supports(capabilities, child_page, "delete")
        ):
            seen.add(p55_key)
            p55_params: dict = {
                "parent_page": parent_page,
                "child_page": child_page,
                "child_add_button": "Add",
                "child_form_fields": [],
                "child_submit_button": "Save",
                "child_delete_button": "Delete",
                "parent_navigate_label": parent_page,
                "child_navigate_label": child_page,
            }
            assignments.append(
                ScenarioAssignment("P55", p55_params, source="cross_object")
            )

        # ── P70: Full-Lifecycle Journey (spec add-journey-e2e-cases P4 J1) ─
        # Rooted at parent_page like P53. Two-tier permission gate FIRST
        # (Tier 1 default account probed_writable / Tier 2 dualized), then
        # concrete page-A write affordances from the element registry — a
        # journey never guesses labels and never lands on a 403-doomed page
        # pair. Every skip is RECORDED, never silent (spec Phase P4).
        p70_key = ("P70", page)
        if p70_key not in seen and page == parent_page:
            gate = resolve_write_gate_for_project(parent_page, ["P70"])
            if gate.branch in ("wall-only", "legacy-fallback"):
                # Wall-only dualization (spec Task 3.3): the gate's role-domain
                # scan may come up empty while the matrix seed still carries
                # forensics-backed probed_writable role evidence for the page.
                # When such evidence exists, emit the privileged journey twin
                # following the SAME convention as with_privileged_variants —
                # params carry ``privileged_role`` only; the downstream case
                # builder stamps the " (Privileged)" name and
                # RoleHandleStatus=role_privileged. No evidence → today's
                # explicit skip record.
                role = (
                    _wall_only_privileged_role(parent_page)
                    if gate.branch == "wall-only" else ""
                )
                dual_params = None
                dual_reason = dual_detail = ""
                if role:
                    dual_params, dual_reason, dual_detail = (
                        _resolve_p70_journey_params(
                            element_registry, parent_page, child_page,
                            create_flow_surfaces=surfaces,
                            parent_entity=flow_parent_entity,
                        )
                    )
                if role and dual_params is not None:
                    seen.add(p70_key)
                    assignments.append(ScenarioAssignment(
                        "P70",
                        {**dual_params, "privileged_role": role},
                        source="cross_object",
                    ))
                    logger.info(
                        "[Journey] P70 wall-only dualized for %r -> %r: "
                        "matrix role evidence %r — privileged twin emitted",
                        parent_page, child_page, role,
                    )
                else:
                    if role:
                        # Role evidence existed but the journey could not be
                        # grounded — record the grounding failure instead.
                        skip_reason, skip_detail = dual_reason, dual_detail
                    else:
                        skip_reason = (
                            "wall_only_no_privileged_role"
                            if gate.branch == "wall-only" else "legacy_read_only"
                        )
                        skip_detail = (
                            f"write gate branch={gate.branch!r} "
                            f"source={gate.source!r} — journeys never land "
                            "on 403-doomed page pairs"
                        )
                    record_journey_skip(
                        "P70", parent_page, child_page, skip_reason, skip_detail,
                    )
                    logger.info(
                        "[Journey] P70 skipped for %r -> %r: gate branch=%s "
                        "(source=%s) — skip recorded",
                        parent_page, child_page, gate.branch, gate.source,
                    )
            else:
                p70_params, p70_reason, p70_detail = _resolve_p70_journey_params(
                    element_registry, parent_page, child_page,
                    create_flow_surfaces=surfaces,
                    parent_entity=flow_parent_entity,
                )
                if p70_params is None:
                    record_journey_skip(
                        "P70", parent_page, child_page, p70_reason, p70_detail,
                    )
                    logger.info(
                        "[Journey] P70 skipped for %r -> %r: %s (%s)",
                        parent_page, child_page, p70_reason, p70_detail,
                    )
                else:
                    seen.add(p70_key)
                    assignments.append(
                        ScenarioAssignment(
                            "P70", p70_params, source="cross_object",
                        )
                    )

    return assignments


def _dedup_assignments(
    assignments: List[ScenarioAssignment],
) -> List[ScenarioAssignment]:
    """Deduplicate ScenarioAssignments by (scenario_id, source).

    Merges ontology-driven, auto-routed, and cross-object assignments.
    When the same scenario_id appears for the same page from multiple
    sources, the first occurrence wins (ontology-driven entries are added
    first, so they take priority over auto-routed and override entries).

    Args:
        assignments: Combined list from _route_from_core_flows +
            _auto_route + _route_cross_object + override fallback.

    Returns:
        Deduplicated list preserving first-occurrence order.
    """
    seen: set = set()
    result: List[ScenarioAssignment] = []
    for a in assignments:
        key = (a.scenario_id, a.source)
        if key in seen:
            continue
        seen.add(key)
        result.append(a)
    return result


# ── Ontology-Driven Routing (Phase 1 Task 3 — reverses K7) ────────────────
#
# Maps ontology.core_flows (detected from frontend action buttons) to
# scenario templates P1-P7. This is the PRIMARY routing source — overrides
# and element_registry auto-routing are FALLBACK when ontology has no
# core_flow entry for a page.
#
# Action → scenario mapping (based on actual SCENARIO_NAMES in
# scenario_templates.py):
#   create  → P1 (Create Entity)
#   edit    → P2 (Update Entity)
#   delete  → P3 (Delete Entity)
#   search  → P4 (Search/Filter)
#   filter  → P4 (Search/Filter — same scenario, different action verb)
#   export  → P13 (Export/Download)

_CORE_FLOW_ACTION_TO_SCENARIO: Dict[str, str] = {
    "create": "P1",
    "edit": "P2",
    "delete": "P3",
    "search": "P4",
    "filter": "P4",
    "export": "P13",
}


def _route_from_core_flows(
    page: str,
    ontology: Any,
) -> List[ScenarioAssignment]:
    """Route a page to scenarios based on ontology.core_flows (PRIMARY source).

    Spec Phase 1 Task 3: reads ``core_flows`` from the ontology and maps
    each flow's ``action`` field to a scenario template (P1-P7/P13).
    Returns assignments with params derived from the core_flow's
    ``ui_selector`` (button label).

    Only core_flows whose ``pages`` list includes ``page`` (or whose
    ``pages`` is empty — legacy entries) are considered. core_flows without
    an ``action`` field are skipped (they predate the action-aware schema
    and are handled by the auto-routing fallback).

    Args:
        page: Page name (normalized menu label or route name).
        ontology: Ontology object. May be None — returns ``[]``.

    Returns:
        List of :class:`ScenarioAssignment` with ``source="ontology"``.
        Each assignment's ``params`` carries the ``ui_selector`` from the
        core_flow as the relevant button label. The case_generator_v2
        enriches params with concrete element labels from element_registry.
    """
    if ontology is None:
        return []
    core_flows = getattr(ontology, "core_flows", None) or []
    if not core_flows:
        return []

    assignments: List[ScenarioAssignment] = []
    seen_scenarios: set = set()  # dedup by scenario_id for this page

    for flow in core_flows:
        action = getattr(flow, "action", None)
        if not action:
            continue  # legacy core_flow without action — handled by auto-route

        # Check if this core_flow applies to the requested page
        flow_pages = getattr(flow, "pages", None) or []
        if flow_pages and page not in flow_pages:
            continue  # core_flow is for a different page

        scenario_id = _CORE_FLOW_ACTION_TO_SCENARIO.get(action)
        if not scenario_id:
            continue  # action not in the mapping (e.g., "navigate")

        if scenario_id in seen_scenarios:
            continue  # already routed this scenario for this page

        # Build minimal params from the core_flow's ui_selector.
        # The case_generator_v2 enriches these from element_registry.
        ui_selector = getattr(flow, "ui_selector", "") or ""
        entity = getattr(flow, "entity", "") or ""

        params: dict = {}
        if scenario_id == "P1":
            # P-Fix-PhantomCRUDButton (2026-09-02): when the core_flow has no
            # ui_selector, resolve the page's REAL create button from
            # element_registry; when that fails, SKIP the assignment — a
            # generic "Add" produced phantom buttons (75/127 DealForce batch
            # failures). Lazy import avoids a module-load cycle with
            # _60_generator.element_case_builder.
            add_label = ui_selector
            if not add_label:
                try:
                    from semantic_harness._60_generator.element_case_builder import (
                        _resolve_page_create_button_label,
                    )
                    add_label = _resolve_page_create_button_label(page)
                except Exception:
                    add_label = None
            if not add_label:
                continue
            params = {
                "add_button": add_label,
                "form_fields": [],
                "submit_button": "Save",
                "verify_field": "",
                "delete_button": None,
            }
        elif scenario_id == "P2":
            params = {
                "edit_button": ui_selector or "Edit",
                "form_fields": [],
                "submit_button": "Save",
                "verify_field": "",
            }
        elif scenario_id == "P3":
            params = {
                "delete_button": ui_selector or "Delete",
                "table_columns": [],
            }
        elif scenario_id == "P4":
            # P4 requires an accurate search input label. If ontology's
            # ui_selector is empty, skip — auto-route will pick it up from
            # element_registry/search_inventory with the correct label.
            # Using "Search" as a fallback is WRONG because many pages have
            # search inputs labeled differently (e.g. Terminology="Words"),
            # and "Search" is often the BUTTON label, not the input label.
            if not ui_selector:
                continue
            params = {
                "search_input": ui_selector,
                "table_columns": [],
            }
        elif scenario_id == "P13":
            params = {
                "export_button": ui_selector or "Export",
            }

        seen_scenarios.add(scenario_id)
        assignments.append(
            ScenarioAssignment(scenario_id, params, source="ontology")
        )

    return assignments


def _route_from_overrides_fallback(
    page: str,
    overrides: Optional[dict],
    element_registry: list,
) -> List[ScenarioAssignment]:
    """Route a page using overrides as a FALLBACK (when ontology has no entry).

    Spec Phase 1 Task 3 SubTask 3.4: overrides are used ONLY when the
    ontology has no core_flow entry for the page. This reverses the old
    K7 behavior where overrides took priority over auto-routing.

    If the override has ``skip: true``, returns ``[]`` (page is skipped).
    If the override has a ``scenario``, returns a single assignment with
    ``source="override"``.
    If the override has no scenario, falls through to return ``[]`` (caller
    continues to auto-routing).

    Args:
        page: Page name.
        overrides: Optional dict ``{page_name: override_dict}``.
        element_registry: List of element dicts (used to extract params when
            the override specifies a scenario but no params).

    Returns:
        List of :class:`ScenarioAssignment` (0 or 1 entries), or ``None``
        to signal "no override applies — continue to auto-routing".
    """
    if not overrides or page not in overrides:
        return []  # no override for this page — continue to auto-routing

    ov = overrides[page] or {}
    if ov.get("skip"):
        logger.info(
            "Page %r: SKIPPED via override fallback (reason: %s)",
            page, ov.get("reason", "(no reason given)"),
        )
        return []  # skip — empty list signals "do not auto-route either"

    scenario_id = ov.get("scenario")
    if not scenario_id:
        return []  # override has no scenario — continue to auto-routing

    params = ov.get("params")
    if not params:
        elements = _extract_elements_by_page(element_registry, page)
        # P59-Landing-Rotate: page is required for the P59 typed-census gate
        # + opener==submit fallback (direct-form pages).
        params = _extract_params(scenario_id, elements, page)
    if not params:
        logger.warning(
            "Page %r: override scenario %s has no params and none "
            "could be auto-extracted — skipping", page, scenario_id,
        )
        return []

    logger.info(
        "Page %r: routed to %s via override FALLBACK (reason: %s)",
        page, scenario_id, ov.get("reason", "(no reason given)"),
    )
    return [ScenarioAssignment(scenario_id, params, source="override")]


# S5h-Fix-ReadOnlyPages (2026-09-05): scenario ids that attempt a data WRITE.
# Dropped on pages listed in live_ui_overrides read_only_pages — the test
# account's writes 403 there (live-probed: dealforce DictionaryPage
# _probe_dict_write_20260905.py POST/PATCH/DELETE → 403, read-only RBAC).
# P10 added 2026-09-09 (batch rerun root cause, case TC-CONFIGURATION_UPDATE_
# 69F6D0 trace): Form Submit + Verify ends in a success-toast/row verify that
# can never appear when the POST 403s — same doom chain as P2 (expected
# 'updated_*', actual unchanged cell 'Amazon').
WRITE_SCENARIO_SIDS = frozenset({
    "P1",   # Create Entity
    "P2",   # Update Entity
    "P3",   # Delete Entity
    "P10",  # Form Submit + Verify (success verify needs the write to land)
    "P15",  # Progressive Validation
    "P19",  # Error State (submit attempt)
    "P22",  # kept from S5h evidence list (see note: P28 is Modal CRUD today)
    "P23",  # Confirmation Both Paths
    "P28",  # Modal CRUD
    "P29",  # Bulk Select + Action
    # P62 (Filter + Paginate + BulkSelect) mutates rows via its bulk action —
    # dropped on read-only pages like P29.
    "P62",
    # P24-Clone-Then-Edit (2026-09-09): Copy (POST) + edit save (PATCH) are
    # writes; the AUTO-ROUTE fallback assigns P24 to every table page, so
    # without it here the gate leaked new doomed clone cases onto read-only
    # pages (dry check: DictionaryPage routed P3/P12/P24 — only P3 dropped).
    # NOTE: variant case names carry "Copy/Clone", not the P24 token, so the
    # R6 detector's name-based extraction cannot flag them — the gate is the
    # only defense for this scenario id.
    "P24",
    # P70 (spec add-journey-e2e-cases Phase P4, 2026-09-11): full-lifecycle
    # journey — the create leg is a write, so the journey is permission-gated
    # in _route_cross_object (Tier 1 default-writable / Tier 2 dualized) and
    # dualized pages yield the wall twin via with_privileged_variants +
    # case_generator_v2's journey-aware rewrite ("P70-Wall", 7 steps — the
    # wall variant never routes directly, hence not listed here itself).
    "P70",
    # P56-P59 (spec Phase P3 fault injection, 2026-09-11): fault fill +
    # submit IS a write attempt — without membership here the read-only gate
    # (filter_write_scenarios_for_read_only) would pass them through even on
    # legacy read-only pages. On matrix wall-only pages they are kept as
    # negative cases (submit → 403 → data unchanged = the fault's own
    # "data unchanged" expectation, classified wall_held by the verdict
    # layer), consistent with P1/P10 wall semantics.
    "P56",
    "P57",
    "P58",
    "P59",
})


def _legacy_read_only_lookup(page: str) -> bool:
    """Legacy read-only decision — pre-matrix behavior, kept as the fallback layer.

    True when ``page`` is listed in live_ui_overrides read_only_pages for the
    current project. ``page`` may be a component page name ("DictionaryPage")
    or a nav menu label ("⚙️Configuration") — the label is reverse-mapped via
    ROUTE_TO_MENU so both forms match. Non-blocking: any lookup failure
    returns False (generation must not crash on census gaps).
    """
    try:
        from semantic_harness._00_config.live_ui_overrides import get_read_only_pages
        from semantic_harness._00_config.nav_menu_config import (
            ROUTE_TO_MENU, get_current_project,
        )
        _ro = {p.strip().lower() for p in get_read_only_pages(get_current_project())}
        if not _ro:
            return False
        _label_to_page = {v: k for k, v in ROUTE_TO_MENU.items()}
        _page_name = _label_to_page.get(page) or page
        return (
            page.strip().lower() in _ro or _page_name.strip().lower() in _ro
        )
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        logger.warning(
            "[ReadOnlyPages] read-only lookup failed for page %r (non-blocking): %s",
            page, exc,
        )
        return False


# Warn ONCE per process when the permission-matrix path is unavailable (e.g.
# the module is not importable in some sys.path setups) so the gate degrades
# to pure legacy behavior (= pre-matrix behavior) without log spam.
_MATRIX_UNAVAILABLE_WARNED = False


def _warn_matrix_unavailable_once(reason: Exception) -> None:
    """Emit the matrix-unavailable warning at most once per process."""
    global _MATRIX_UNAVAILABLE_WARNED
    if not _MATRIX_UNAVAILABLE_WARNED:
        _MATRIX_UNAVAILABLE_WARNED = True
        logger.warning(
            "[ReadOnlyPages] permission matrix unavailable — gate falls back "
            "to the legacy read-only list for the rest of this process: %s",
            reason,
        )


def _load_gate_matrix():
    """Load the current project's write-permission matrix (non-blocking).

    Returns None (→ whole-project legacy fallback) when the permission_matrix
    module cannot be imported or the load itself raises unexpectedly. A
    missing matrix file returns None silently inside ``load_matrix`` — the
    normal state for projects without a seed. Successful loads are cached
    in-process by the loader, so the per-call cost here is a dict lookup.
    """
    try:
        from semantic_harness._00_config.nav_menu_config import get_current_project
        from semantic_harness._00_config.permission_matrix import load_matrix
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        _warn_matrix_unavailable_once(exc)
        return None
    try:
        return load_matrix(get_current_project())
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        _warn_matrix_unavailable_once(exc)
        return None


def is_read_only_page(page: str) -> bool:
    """True when ``page`` is read-only for the test account (matrix-first).

    Permission Matrix Phase P0 — decision source, in priority order:
      1. Matrix cell with an authoritative probe state — probed_readonly_403
         → True; probed_writable / probed_write_noop / drift_suspected →
         False (probe evidence may override a stale legacy entry). The
         decision is logged with ``source=matrix``.
      2. Page unknown/unlisted in the matrix, or no (valid) matrix for the
         project → the legacy live_ui_overrides read_only_pages list decides.
         Logged with ``source=legacy-fallback``.

    ``page`` may be a component page name ("DictionaryPage") or a nav menu
    label ("⚙️Configuration") — both forms are matched (legacy reverse lookup
    via ROUTE_TO_MENU). Non-blocking: the matrix layer degrades to the legacy
    list on any failure, and a legacy lookup failure returns False
    (generation must not crash on census gaps). Every decision is logged
    (page, result, source) so a dry-run can prove which path fired.
    """
    try:
        from semantic_harness._00_config.permission_matrix import (
            resolve_read_only_with_source,
        )
        # role-aware-matrix-v2 (Task 8): callers pass either the component
        # page name ("TeamsView") or the nav menu label ("👥 Teams") — the
        # matrix is keyed by page names only. resolve_write_gate normalizes
        # via _matrix_page_name (line ~1876); this lookup MUST do the same
        # or label-form callers silently miss the matrix cell and degrade to
        # the legacy list (observed: TeamsView fallback gate logged
        # source=legacy-fallback while the pairing gate logged
        # matrix-dualized for the same page).
        readonly, source = resolve_read_only_with_source(
            _load_gate_matrix(), _matrix_page_name(page),
            _legacy_read_only_lookup,
        )
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        _warn_matrix_unavailable_once(exc)
        readonly = _legacy_read_only_lookup(page)
        source = "legacy-fallback"
    logger.info(
        "[ReadOnlyPages] read-only gate: page=%r read_only=%s source=%s",
        page, readonly, source,
    )
    return readonly


# ── Permission matrix v2 gate (spec role-aware-case-execution-matrix-v2) ────
#
# The matrix is a ROLE capability table, not a case life-or-death table:
# "权限系统决定用例以什么身份执行（RoleId），不决定用例的生死". The four
# branches below replace P0's unconditional drop of write scenarios on
# read-only pages (the semantics bug that led to the 2026-09-09 hard delete
# of 59 positive write cases).

# Naming convention (dualization spec, reused verbatim): the wall negative
# case keeps the scenario's original name; the privileged twin appends this
# suffix. Distinct names ⇒ the importer's TestName upsert never collapses the
# twins, and Library's Role Handling stats filter them by RoleHandleStatus.
PRIVILEGED_NAME_SUFFIX = " (Privileged)"


def privileged_case_name(case_name: str) -> str:
    """Name of the privileged twin of a wall/original case (single source)."""
    name = str(case_name or "").strip()
    if name.endswith(PRIVILEGED_NAME_SUFFIX):
        return name
    return f"{name}{PRIVILEGED_NAME_SUFFIX}"


@dataclass(frozen=True)
class WriteGateDecision:
    """Outcome of the v2 write-scenario gate for one (page, sids) query.

    Attributes:
        branch: one of ``pass`` / ``default-writable`` / ``write-noop-kept``
            / ``dualized`` / ``wall-only`` / ``legacy-fallback``.
        kept_sids: scenario ids the generator should produce (order
            preserved). On ``dualized``/``wall-only`` the WRITE sids are
            kept — they generate the wall negative cases.
        privileged: ``((sid, role), ...)`` — the wall→privileged twin pairs
            (non-empty only on ``dualized``).
        source: decision source label (``matrix`` / ``legacy-fallback``).
        needs_role_evidence: True on ``wall-only`` — the caller must record
            the page for role forensics (``needs_role_evidence``).
    """
    branch: str
    kept_sids: tuple
    privileged: tuple = ()
    source: str = ""
    needs_role_evidence: bool = False


def _matrix_page_name(page: str, page_alias_map=None) -> str:
    """Normalize a nav-menu label to the component page name the matrix uses.

    Matrix cells (v1 ``pages`` and v2 ``role_capabilities`` alike) are keyed
    by component page names ("DictionaryPage") while call sites pass either
    that or the menu label ("⚙️Configuration") — the same reverse ROUTE_TO_MENU
    mapping the legacy lookup uses. Non-blocking: unknown mappings pass
    through unchanged.
    """
    name = str(page or "").strip()
    if not name:
        return name
    mapping = page_alias_map
    if mapping is None:
        try:
            from semantic_harness._00_config.nav_menu_config import ROUTE_TO_MENU
            mapping = {v: k for k, v in ROUTE_TO_MENU.items()}
        except Exception:  # noqa: BLE001 — non-blocking, defensive
            mapping = {}
    return mapping.get(name) or name


# Role domain (allowed_roles) cache per project slug — one DB query per
# project per process. HARNESS_ROLE_DOMAIN (comma-separated) overrides the
# DB lookup, e.g. pipeline runs without DB access.
_ROLE_DOMAIN_CACHE: Dict[str, List[str]] = {}


def _gate_allowed_roles(project_slug: str) -> List[str]:
    """Environment role domain for the v2 gate — the AgentAccountSecret set.

    Spec §2: ``find_min_privileged_role`` receives ``allowed_roles`` from the
    consumer (this gate); the loader stays project- and DB-agnostic. Roles
    are read as ``SELECT DISTINCT RoleId WHERE ProjectId = <config project_id>``
    (project-level union of the per-environment accounts — role NAME domain;
    the per-environment account match itself happens at runtime via
    AgentAccountSecretService priority-2). Non-blocking: any failure returns
    [] (→ read-only pages take the wall-only branch) and empty results are
    cached to avoid repeated DB hits within a generation run.
    """
    override = os.environ.get("HARNESS_ROLE_DOMAIN", "")
    if override.strip():
        roles = [r.strip() for r in override.split(",") if r.strip()]
        if roles:
            return roles
    slug = str(project_slug or "").strip()
    if not slug:
        return []
    cached = _ROLE_DOMAIN_CACHE.get(slug)
    if cached is not None:
        return cached
    roles: List[str] = []
    try:
        from semantic_harness._00_config.project_config import ProjectConfig
        project_id = ProjectConfig.load(slug).project_id
        if project_id:
            from semantic_harness._90_pipeline import case_importer
            if case_importer.DEFAULT_CONN_STR:
                conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
                try:
                    cursor = conn.cursor()
                    # AgentAccountSecret has NO ProjectId column (schema:
                    # Id/AccountName/EnvironmentId/RoleId/…) — the project
                    # scope comes from the account's Environment row
                    # (Environment.ProjectId, same join the backend's
                    # AgentAccountSecretService uses for per-environment
                    # account matching).
                    case_importer._execute(
                        cursor,
                        "SELECT DISTINCT a.RoleId FROM AgentAccountSecret a "
                        "INNER JOIN Environment e ON e.Id = a.EnvironmentId "
                        "AND e.BaseIsDelete = 0 "
                        "WHERE a.BaseIsDelete = 0 AND e.ProjectId = %s "
                        "AND a.RoleId IS NOT NULL AND a.RoleId <> ''",
                        (int(project_id),), conn,
                    )
                    roles = [
                        str(r[0] or "").strip()
                        for r in cursor.fetchall() if r[0]
                    ]
                finally:
                    conn.close()
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        logger.warning(
            "[ReadOnlyPages] role-domain lookup failed for project %r "
            "(non-blocking): %s", slug, exc,
        )
        roles = []
    _ROLE_DOMAIN_CACHE[slug] = roles
    return roles


def resolve_write_gate(
    page: str,
    sids,
    matrix,
    *,
    allowed_roles=None,
    legacy_lookup=None,
    page_alias_map=None,
) -> WriteGateDecision:
    """Pure four-branch gate resolution (tests inject matrix/roles/legacy).

    See :func:`filter_write_scenarios_for_read_only` for the branch table.
    ``matrix=None`` ⇒ ``legacy-fallback`` (whole-project pre-matrix
    behavior). Non-branching cases (no write sids, writable pages) return
    ``pass`` with all sids kept.
    """
    clean = tuple(str(s or "").strip() for s in (sids or []) if str(s or "").strip())
    legacy = legacy_lookup or _legacy_read_only_lookup
    if matrix is None:
        if clean and legacy(page):
            kept = tuple(s for s in clean if s not in WRITE_SCENARIO_SIDS)
            dropped = [s for s in clean if s in WRITE_SCENARIO_SIDS]
            if dropped:
                logger.info(
                    "[ReadOnlyPages] legacy-fallback: page %r read-only per "
                    "legacy list — dropped %d write-scenario id(s): %s",
                    page, len(dropped), dropped,
                )
            return WriteGateDecision(
                "legacy-fallback", kept, (), source="legacy-fallback",
            )
        return WriteGateDecision("pass", clean)
    try:
        from semantic_harness._00_config.permission_matrix import (
            MatrixState,
            find_min_privileged_role,
            get_page_capability,
            resolve_read_only_with_source,
        )
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        _warn_matrix_unavailable_once(exc)
        return resolve_write_gate(
            page, clean, None, legacy_lookup=legacy,
        )
    page_name = _matrix_page_name(page, page_alias_map)
    # guarded_ui_noaccess (2026-09-14): the deployed app renders a client-side
    # guard screen INSTEAD of the page UI — no table, no inputs. Wall cases
    # (fill + expect rejection) can never reach their assert here and read
    # scenarios that expect the page surface are equally doomed, so ALL sids
    # are dropped; route_page_to_scenarios emits ONE guard-assert case
    # (P71-Guard) instead. Checked BEFORE the read-only branch so the
    # wall-only semantics (which keep write sids) never fire on a guarded
    # page.
    if get_page_capability(matrix, page_name) == \
            MatrixState.GUARDED_UI_NOACCESS.value:
        logger.info(
            "[ReadOnlyPages] matrix-guarded: page %r renders a client guard "
            "screen (no page UI for the test account) — %d scenario(s) "
            "dropped, one guard-assert case (P71-Guard) emitted instead",
            page, len(clean),
        )
        return WriteGateDecision("guarded", (), source="matrix")
    readonly, source = resolve_read_only_with_source(matrix, page_name, legacy)
    if not readonly:
        capability = get_page_capability(matrix, page_name)
        if capability == MatrixState.PROBED_WRITE_NOOP.value:
            logger.info(
                "[ReadOnlyPages] matrix-write-noop-kept: page %r writes are "
                "probed no-ops (product bug) — write scenarios kept as "
                "product-bug signal", page,
            )
            return WriteGateDecision("write-noop-kept", clean, (), source="matrix")
        if capability == MatrixState.PROBED_WRITABLE.value:
            logger.debug(
                "[ReadOnlyPages] matrix-default-writable: page %r — default "
                "account can write, no role injection", page,
            )
            return WriteGateDecision("default-writable", clean, (), source="matrix")
        return WriteGateDecision("pass", clean, (), source=source)
    # Read-only for the default account (matrix 403 cell or legacy list).
    write_sids = [s for s in clean if s in WRITE_SCENARIO_SIDS]
    if not write_sids:
        return WriteGateDecision("pass", clean, (), source=source)
    role = find_min_privileged_role(matrix, page_name, list(allowed_roles or []))
    if role:
        logger.info(
            "[ReadOnlyPages] matrix-dualized: page %r is read-only for the "
            "default account but role %r can write — %d write scenario(s) "
            "dual-produced (wall + '%s' privileged twin): %s",
            page, role, len(write_sids), PRIVILEGED_NAME_SUFFIX.strip(),
            write_sids,
        )
        return WriteGateDecision(
            "dualized", clean, tuple((s, role) for s in write_sids),
            source=source,
        )
    logger.info(
        "[ReadOnlyPages] matrix-wall-only: page %r is read-only and no "
        "probed_writable role exists in the role domain %s — write "
        "scenario(s) kept as negative wall cases + needs_role_evidence: %s",
        page, list(allowed_roles or []) or "[]", write_sids,
    )
    return WriteGateDecision(
        "wall-only", clean, (), source=source, needs_role_evidence=True,
    )


def resolve_write_gate_for_project(page: str, sids) -> WriteGateDecision:
    """Project-wired variant: loads the current project's matrix + role domain."""
    matrix = _load_gate_matrix()
    allowed: List[str] = []
    if matrix is not None:
        try:
            from semantic_harness._00_config.nav_menu_config import (
                get_current_project,
            )
            allowed = _gate_allowed_roles(get_current_project())
        except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
            logger.warning(
                "[ReadOnlyPages] role domain unavailable (non-blocking): %s", exc,
            )
            allowed = []
    return resolve_write_gate(page, sids, matrix, allowed_roles=allowed)


def _record_needs_role_evidence(page: str, decision: WriteGateDecision) -> None:
    """Persist a wall-only page into the matrix seed (monkeypatch seam for tests)."""
    write_sids = sorted({s for s in decision.kept_sids if s in WRITE_SCENARIO_SIDS})
    try:
        from semantic_harness._00_config.nav_menu_config import get_current_project
        from semantic_harness._00_config.permission_matrix import (
            upsert_needs_role_evidence,
        )
        slug = get_current_project()
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        logger.warning(
            "[ReadOnlyPages] needs_role_evidence recording skipped for %r: %s",
            page, exc,
        )
        return
    upsert_needs_role_evidence(
        slug, _matrix_page_name(page),
        reason=(
            f"write scenario(s) {','.join(write_sids) or '?'} generated as "
            "wall-only: no probed_writable role in the environment role "
            "domain (all known roles 403/unknown — forensics pending)"
        ),
    )


def _cut_write_sids_for_page(page: str) -> set:
    """T2 cut-list lookup — ``live_ui_overrides.cut_write_scenarios``.

    Returns the scenario ids to CUT for ``page`` ({}, normally). ``page``
    may be a component page name ("DictionaryPage") or a nav menu label
    ("⚙️Configuration") — the label is reverse-mapped so both forms match.
    Non-blocking: any lookup failure returns {} (generation must not crash).
    """
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            get_cut_write_scenarios,
        )
        from semantic_harness._00_config.nav_menu_config import (
            ROUTE_TO_MENU, get_current_project,
        )
        cut = get_cut_write_scenarios(get_current_project())
        if not cut:
            return set()
        _label_to_page = {v: k for k, v in ROUTE_TO_MENU.items()}
        page_name = _label_to_page.get(page) or page
        return set(cut.get(page_name) or cut.get(page) or [])
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        logger.warning(
            "[ReadOnlyPages] cut_write_scenarios lookup failed for page %r "
            "(non-blocking): %s", page, exc,
        )
        return set()


def filter_write_scenarios_for_read_only(page: str, sids) -> list:
    """Gate WRITE scenarios through the permission matrix v2 (four branches).

    Spec role-aware-case-execution-matrix-v2 §2 — the matrix is a *role
    capability table*, not a case life-or-death table: the permission system
    decides WHICH ROLE executes a write scenario (RoleId), never whether the
    scenario is generated. Signature unchanged (callers zero-change); the
    internal semantics upgraded from P0's "drop write scenarios on read-only
    pages" to:

      - ``cut_write_scenarios``      data-driven pre-branch (T2, 2026-09-13):
        sids listed for the page in ``live_ui_overrides`` are cut BEFORE the
        matrix branches run — for pages where wall retention is explicitly
        unwanted (dealforce DictionaryPage P2: 13 duplicate row-inline Edit
        wall cases the registry cannot model, all roles 403 →
        environment-blocked via needs_role_evidence instead).
      - ``matrix-default-writable``  default account can write → pass-through
        (single case, no role injection).
      - ``matrix-dualized``          default account 403 + a minimal
        privileged role exists (v2 ``role_capabilities``) → the write sid is
        KEPT (it becomes the wall negative case under the default account)
        and :func:`privileged_write_variants` exposes the ``(sid, role)``
        pair so generators emit the privileged twin
        (``privileged_case_name`` suffix + explicit role).
      - ``matrix-wall-only``         default account 403 + no privileged role
        in the environment role domain → the write sid is STILL kept (the
        403 rejection is a valid negative test) and the page is recorded in
        the matrix seed's ``needs_role_evidence`` (idempotent) — never
        silently dropped.
      - ``legacy-fallback``          no/invalid matrix → pre-matrix behavior:
        write sids dropped on legacy read-only pages (P0 row 4).
      - ``matrix-write-noop-kept``   ``probed_write_noop`` page → kept (a
        silent no-op write is a product-bug signal for the diagnosis layer).
      - ``matrix-guarded``           ``guarded_ui_noaccess`` page → ALL sids
        dropped (the deployed app renders a client guard screen instead of
        the page UI: no table, no inputs — neither wall nor read cases can
        run); ``route_page_to_scenarios`` emits ONE guard-assert case
        (P71-Guard) instead (2026-09-14).

    Single source of truth shared by route_page_to_scenarios,
    case_generator_v2 test_points pairing, and _build_fallback_steps.
    """
    sids = list(sids)
    if not sids:
        return sids
    cut = _cut_write_sids_for_page(page)
    if cut:
        kept = [s for s in sids if s not in cut]
        dropped = [s for s in sids if s in cut]
        if dropped:
            logger.info(
                "[ReadOnlyPages] cut_write_scenarios: page %r — cut %d "
                "scenario id(s) per live_ui_overrides config: %s",
                page, len(dropped), dropped,
            )
        if not kept:
            return []
        sids = kept
    decision = resolve_write_gate_for_project(page, sids)
    if decision.needs_role_evidence:
        _record_needs_role_evidence(page, decision)
    return list(decision.kept_sids)


def privileged_write_variants(page: str, sids=None) -> Dict[str, str]:
    """Map ``{write_sid: privileged_role}`` for scenarios the gate dualized.

    Empty dict unless the v2 gate's ``matrix-dualized`` branch fired for
    ``page`` (default account 403 + a minimal privileged role exists in the
    environment role domain). Generators call this to emit the privileged
    twin case (name + ``privileged_role`` in params → ``case["role"]`` →
    importer → ``TestCaseEntity.RoleId``).
    """
    if sids is None:
        sids = sorted(WRITE_SCENARIO_SIDS)
    decision = resolve_write_gate_for_project(page, list(sids))
    if decision.branch != "dualized":
        return {}
    return {sid: role for sid, role in decision.privileged}


def with_privileged_variants(page: str, assignments) -> list:
    """Append a privileged twin assignment per dualized write assignment.

    The twin shares the wall assignment's params (plus ``privileged_role``)
    so the generator builds two cases from one (page, scenario) pair: the
    wall case (original name, default account) and the privileged case
    (``" (Privileged)"`` suffix, forensics-backed role). Scenario-first
    generation paths call this right after :func:`route_page_to_scenarios`.
    """
    out = list(assignments or [])
    if not out:
        return out
    variants = privileged_write_variants(
        page, [a.scenario_id for a in assignments],
    )
    if not variants:
        return out
    for a in assignments:
        role = variants.get(a.scenario_id)
        if role:
            out.append(ScenarioAssignment(
                a.scenario_id,
                {**(a.params or {}), "privileged_role": role},
                source=a.source,
            ))
    return out


def _guarded_page_assignment(page: str) -> Optional[ScenarioAssignment]:
    """Single P71-Guard assignment for a matrix-guarded page, else None.

    A ``guarded_ui_noaccess`` page renders a client-side guard screen
    instead of the page UI (probe evidence lives in the matrix cell), so
    the only honest case is navigate → assert guard message. The probed
    guard title comes from live_ui_overrides ``guarded_pages`` (UI truth);
    a matrix-guarded page absent from that mapping still gets the generic
    'No access' assert (the guard family shares that wording). Non-blocking:
    any lookup failure returns None (generation degrades to normal routing).
    """
    try:
        from semantic_harness._00_config.permission_matrix import (
            MatrixState,
            get_page_capability,
        )
        matrix = _load_gate_matrix()
        if matrix is None:
            return None
        page_name = _matrix_page_name(page)
        if get_page_capability(matrix, page_name) != \
                MatrixState.GUARDED_UI_NOACCESS.value:
            return None
        guard_title = ""
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                get_guarded_pages,
            )
            from semantic_harness._00_config.nav_menu_config import (
                get_current_project,
            )
            cells = get_guarded_pages(get_current_project())
            cell = cells.get(page) or cells.get(page_name) or {}
            guard_title = str(cell.get("guard_title") or "").strip()
        except Exception:  # noqa: BLE001 — generic assert is still honest
            guard_title = ""
        params = {"guard_title": guard_title} if guard_title else {}
        logger.info(
            "[ReadOnlyPages] guarded page %r — routing to P71-Guard "
            "(guard_title=%r)", page, guard_title or "<generic 'No access'>",
        )
        return ScenarioAssignment(
            "P71-Guard", params, source="permission_guard",
        )
    except Exception as exc:  # noqa: BLE001 — non-blocking, defensive
        _warn_matrix_unavailable_once(exc)
        return None


def route_page_to_scenarios(
    page: str,
    element_registry: list,
    intent_hints: list,
    overrides: Optional[dict] = None,
    ontology: Any = None,
) -> List[ScenarioAssignment]:
    """Route a page to 1-N scenarios, dropping WRITE scenarios on read-only pages.

    Thin S5h-Fix-ReadOnlyPages (2026-09-05) wrapper around
    :func:`_route_page_to_scenarios_impl` — see that function for the routing
    priority (ontology primary → auto-route → overrides). After routing,
    assignments for WRITE scenarios (:data:`WRITE_SCENARIO_SIDS`) are dropped
    when the page is listed in ``live_ui_overrides.read_only_pages``
    (live-probed 403-write evidence — e.g. dealforce DictionaryPage,
    ``_probe_dict_write_20260905.py``). Read scenarios (P4/P9/P17/P27/…)
    are kept.

    Accepts ``page`` as EITHER a component page name ("DictionaryPage") or a
    nav menu label ("⚙️Configuration") — call sites pass both forms; the
    read-only set is matched against both.
    """
    # guarded_ui_noaccess (2026-09-14): a guarded page yields EXACTLY ONE
    # guard-assert case — normal routing (ontology P1/P2/P3/P4 or auto-route)
    # would only produce doomed cases (the page UI does not exist). Checked
    # before the impl so even registry-less pages emit the guard case.
    guard = _guarded_page_assignment(page)
    if guard is not None:
        return [guard]
    assignments = _route_page_to_scenarios_impl(
        page, element_registry, intent_hints, overrides=overrides, ontology=ontology,
    )
    if not assignments:
        return assignments
    # S5h-Fix-ReadOnlyPages — gate extracted into a shared helper (2026-09-09)
    # so the test_points-driven generator path and the fallback builder apply
    # the same rule (previously only this scenario-first wrapper did, and the
    # test_points path kept producing doomed write cases on read-only pages).
    kept_ids = set(filter_write_scenarios_for_read_only(
        page, (a.scenario_id for a in assignments),
    ))
    kept = [a for a in assignments if a.scenario_id in kept_ids]
    return kept


def _route_page_to_scenarios_impl(
    page: str,
    element_registry: list,
    intent_hints: list,
    overrides: Optional[dict] = None,
    ontology: Any = None,
) -> List[ScenarioAssignment]:
    """Route a page to 1-N scenarios — ontology primary, overrides fallback.

    Phase 1 Task 3 REWRITE (reverses K7): the routing priority is now:
      1. **Ontology core_flows** → P1/P2/P3/P4/P13 (PRIMARY)
      2. **Ontology cross_object_flows** → P50-P55 (PRIMARY)
      3. **Auto-routing** from element_registry → P1-P27 (SECONDARY — when
         ontology has no core_flow entry for the page)
      4. **Overrides** from scenario_overrides.yaml (FALLBACK — when both
         ontology and auto-routing produce no assignments for the page)

    This replaces the old K7 behavior where overrides took priority over
    auto-routing, suppressing ontology-driven routing entirely.

    Args:
        page: Page name (e.g., "Home", "Library").
        element_registry: List of element dicts (see module docstring).
        intent_hints: List of intent hint dicts (reserved for future use).
        overrides: Optional dict ``{page_name: override_dict}`` loaded from
            ``scenario_overrides.yaml``. Used as FALLBACK ONLY when ontology
            has no entry for the page.
        ontology: Optional Ontology object. When provided, core_flows and
            cross_object_flows drive routing (PRIMARY). When None, falls
            back to auto-routing + overrides.

    Returns:
        List of :class:`ScenarioAssignment`. An empty list means the page is
        skipped (no scenarios apply).
    """
    assignments: List[ScenarioAssignment] = []

    # ── 1. Ontology core_flows → P1-P7/P13 (PRIMARY) ─────────────────────
    ontology_assignments: List[ScenarioAssignment] = []
    if ontology is not None:
        ontology_assignments = _route_from_core_flows(page, ontology)

    # ── 2. Ontology cross_object_flows → P50-P55 (PRIMARY) ───────────────
    # element_registry is forwarded so P53-P55 can gate on the flow pages'
    # write capabilities (create-form on A, update/delete on B). When the
    # registry has no entries for a flow page, P53-P55 stay unrouted
    # (conservative) while P50-P52 keep routing on flow presence alone.
    if ontology is not None:
        cross_assignments = _route_cross_object(
            page, ontology, element_registry=element_registry,
        )
        if cross_assignments:
            ontology_assignments.extend(cross_assignments)

    if ontology_assignments:
        # Ontology has entries for this page — use them (PRIMARY).
        # Dedup ontology assignments (core_flows + cross_object don't
        # overlap in scenario IDs, but dedup is a safety net).
        assignments = _dedup_assignments(ontology_assignments)
        logger.info(
            "Page %r: routed to %d scenarios via ONTOLOGY (primary): %s",
            page, len(assignments),
            [a.scenario_id for a in assignments],
        )
        return assignments

    # ── 3. Auto-routing from element_registry (SECONDARY) ────────────────
    # Ontology has no entry for this page — fall back to element_registry
    # auto-detection.
    elements = _extract_elements_by_page(element_registry, page)
    assignments = _auto_route(page, elements)

    if assignments:
        logger.info(
            "Page %r: routed to %d scenarios via AUTO-ROUTE (secondary, "
            "ontology had no entry): %s",
            page, len(assignments),
            [a.scenario_id for a in assignments],
        )
        return assignments

    # ── 4. Overrides FALLBACK (when ontology + auto-routing produce nothing) ─
    if overrides and page in overrides:
        override_assignments = _route_from_overrides_fallback(
            page, overrides, element_registry,
        )
        if override_assignments:
            return override_assignments

    # No routing applied — log warning for visibility.
    element_count = sum(len(v) for v in elements.values())
    logger.warning(
        "Page %r: routed to 0 scenarios (%d elements: %s)",
        page, element_count,
        {k: len(v) for k, v in elements.items()},
    )
    return []


# ── Required-State Precondition Injection ─────────────────────────────────

def _make_step(action: str, expected: str, scenario_id: str) -> Dict[str, Any]:
    """Build a minimal step dict matching scenario_templates.py step schema."""
    try:
        from semantic_harness._50_scenarios.scenario_templates import (
            SCENARIO_NAMES,
        )
        scenario_name = SCENARIO_NAMES.get(scenario_id, "")
    except ImportError:
        scenario_name = ""
    return {
        "step_no": 0,  # renumbered by caller
        "action": action,
        "expected": expected,
        "scenario_id": scenario_id,
        "scenario_name": scenario_name,
        "covers_rules": [],
        "parameter": "",
        "contractType": 0,
    }


def _renumber_steps(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Renumber ``step_no`` sequentially starting at 1 (in place)."""
    for idx, step in enumerate(steps, start=1):
        step["step_no"] = idx
    return steps


def _find_first_step_index(
    steps: List[Dict[str, Any]],
    predicate,
) -> int:
    """Return index of the first step matching ``predicate``, or -1."""
    for idx, step in enumerate(steps):
        if predicate(step):
            return idx
    return -1


def _action_starts_with(step: Dict[str, Any], prefix: str) -> bool:
    """Check if step's action starts with prefix (case-insensitive)."""
    action = (step.get("action") or "").lower()
    return action.startswith(prefix.lower())


def _action_contains(step: Dict[str, Any], keyword: str) -> bool:
    """Check if step's action contains keyword (case-insensitive)."""
    action = (step.get("action") or "").lower()
    return keyword.lower() in action


def _has_action(steps: List[Dict[str, Any]], action_text: str) -> bool:
    """Check if any step's action exactly matches ``action_text`` (case-insensitive).

    Used to make :func:`inject_required_state_steps` idempotent — if the
    precondition step is already present, no duplicate is inserted.
    """
    target = action_text.lower()
    return any((step.get("action") or "").lower() == target for step in steps)


def _inject_opener_for_precondition(
    steps: List[Dict[str, Any]],
    preconditions: Dict[str, bool],
    table_columns: List[str],
    scenario_id: str,
) -> List[Dict[str, Any]]:
    """Generic opener-step injection based on element_registry preconditions.

    P-OntologyCascade (2026-08-24): Data-driven replacement for P-Fix-Topic
    hardcoded patches. Reads preconditions from element_registry (populated
    by P1+P2+P3 — handler guards + JSX disabled attrs) and injects the
    appropriate opener step before the main action.

    Supported preconditions → opener steps:
      requires_row_selected → "Click 'first row' in the '{col}' column"
      requires_form_open     → "Click 'Add' button" (if not already present)
      requires_data_loaded   → (no opener — data setup is environment-level)

    Args:
        steps: list of step dicts (mutated in place)
        preconditions: from element_registry for the target button
        table_columns: for row selection column anchor
        scenario_id: for step metadata

    Returns:
        Renumbered steps with opener injected, or original steps if
        no precondition matches.
    """
    # requires_row_selected → inject select-row step before main Click button
    if preconditions.get("requires_row_selected") and table_columns:
        first_column = table_columns[0]
        select_row_action = f"Click 'first row' in the '{first_column}' column"
        if not _has_action(steps, select_row_action):
            # Find the main action: first step starting with "Click '"
            # that contains "button" (matches Delete/Add/Edit/Remove etc.)
            idx = _find_first_step_index(
                steps,
                lambda s: _action_starts_with(s, "Click '")
                and "button" in s.get("action", "").lower(),
            )
            if idx >= 0:
                steps.insert(
                    idx,
                    _make_step(select_row_action, "Row is selected", scenario_id),
                )
        return _renumber_steps(steps)

    # requires_form_open → inject "Click 'Add' button" before cancel/submit/save
    if preconditions.get("requires_form_open"):
        add_action = "Click 'Add' button"
        if not _has_action(steps, add_action):
            idx = _find_first_step_index(
                steps,
                lambda s: (
                    _action_contains(s, "cancel")
                    or _action_contains(s, "submit")
                    or _action_contains(s, "save")
                ),
            )
            if idx >= 0:
                steps.insert(
                    idx,
                    _make_step(
                        add_action,
                        "Create form is displayed and visible",
                        scenario_id,
                    ),
                )
        return _renumber_steps(steps)

    # requires_data_loaded: no opener step — data setup is environment-level
    # (handled by precheck env_snapshot, not by case step injection).
    return _renumber_steps(steps)


def inject_required_state_steps(
    scenario_id: str,
    steps: List[Dict[str, Any]],
    params: dict,
) -> List[Dict[str, Any]]:
    """Inject precondition steps when a scenario requires specific page state.

    - P1/P2: insert ``Click '{add_button}' button`` before the first Fill
      step (opens the form/modal — currently missing causes
      Save-button-not-found at execution time).
    - P3: insert ``Click first row in the '{table_columns[0]}' column``
      before the Delete click. If ``table_columns`` is empty, return ``[]``
      (skip the scenario) — there is no safe way to select a row.
    - P16: insert ``Click '{add_button}' button`` before the Cancel click
      (Cancel only makes sense when a form/modal is open).

    Idempotent: if the precondition step already exists in ``steps``, no
    duplicate is inserted. Step numbers are renumbered after insertion so
    the returned list is contiguous starting at 1.
    """
    if not steps:
        return steps

    if scenario_id == "P1":
        # P1: insert "Click '{add_button}' button" before the first Fill step
        # (opens the form/modal — currently missing causes
        # Save-button-not-found at execution time).
        # P-Fix-PhantomCRUDButton (2026-09-02): when params has NO add_button,
        # do NOT fall back to a generic "Add" — that label usually doesn't
        # exist on the page (75/127 DealForce batch failures: "Button 'Add'
        # not found in form"). Skip the injection here; the precondition
        # audit path (element_case_builder._inject_opener_steps) resolves the
        # page's REAL create button label from element_registry and injects
        # the opener with the correct label.
        add_button = params.get("add_button") or ""
        if not add_button:
            return _renumber_steps(steps)
        action = f"Click '{add_button}' button"
        if _has_action(steps, action):
            return _renumber_steps(steps)
        idx = _find_first_step_index(
            steps, lambda s: _action_starts_with(s, "Fill")
        )
        if idx < 0:
            # No Fill step in the scenario — nothing to anchor the
            # precondition to. Leave steps unchanged.
            return _renumber_steps(steps)
        new_step = _make_step(action, "Form appears", scenario_id)
        steps.insert(idx, new_step)
        return _renumber_steps(steps)

    if scenario_id == "P2":
        # P2: the Edit click (Step 2) already opens the form — do NOT inject
        # an "Add" button step. Injecting "Add" here would create a phantom
        # button click that doesn't exist on the page (audit Check 2/10
        # failure: 'Add' not in intent_hints). P2's form-open is the Edit
        # button, not the Add button.
        #
        # P-Fix-Topic8-P2 (2026-08-24 audit): KEEP DISABLED with evidence.
        # The P2 scenario generator at scenario_templates.py:1367 emits
        # `Click '{edit_label}' button on the first row` (INLINE Edit —
        # row context embedded in the action itself), NOT a toolbar Edit.
        # Toolbar-Edit-needs-select-row is handled SEPARATELY by the Domain
        # B2 case generator (case_matrix_generators.py:1769-1783), which
        # calls _build_select_row_step at L1773 before the toolbar Edit.
        # Injecting select-row here for P2 would be redundant AND would
        # insert a step that the inline-Edit action already implies.
        return _renumber_steps(steps)

    if scenario_id == "P3":
        # P-OntologyCascade (2026-08-24): Data-driven opener injection.
        # Reads requires_row_selected from element_registry (populated by
        # fe_probe JSX disabled scanning + handler_logic_probe guard scanning).
        # Falls back to P-Fix-Topic8-P3-v2 hardcoded logic only when
        # element_registry has no precondition data (legacy/missing probe).
        #
        # History (preserved for context):
        # P-Fix-Topic8-P3 (2026-08-24 RESTORED): Re-enable select-row injection
        # before the Delete click. The previous disable (2026-08-06) was based
        # on a WRONG interpretation: "P3 Step 3 is 'Click '{delete_button}'
        # button on the first row', row selection is already handled."
        # Batch run failure 1012056701630812160 (2026-08-24) proved this wrong:
        # the Delete button is the TOOLBAR Delete (disabled until a row is
        # selected), and "on the first row" is a generator-emitted descriptor,
        # NOT an actual row selection. Without select-row, the click hits a
        # disabled element → modal not opened → L1_VERIFY_FAILED.
        #
        # P-Fix-Topic8-P3-v2 (2026-08-24 EXTENDED): Initial fix only matched
        # the literal "Delete" button label. Real generated cases showed that
        # 2/11 P3 cases used "Remove" as the delete button label (e.g. Test
        # Suite page). These cases had select-row SKIPPED → same original
        # failure (clicking disabled toolbar button).
        table_columns = params.get("table_columns") or []
        if not table_columns:
            return []

        # Data-driven path (primary): use element_registry preconditions
        preconditions = params.get("preconditions") or {}
        if preconditions.get("requires_row_selected"):
            return _inject_opener_for_precondition(
                steps, preconditions, table_columns, scenario_id,
            )

        # P-Fix-Topic8-P3-v2 fallback (deprecated — log when active)
        logger.debug(
            "[P3] element_registry has no requires_row_selected precondition, "
            "falling back to P-Fix-Topic8-P3-v2 hardcoded matcher"
        )
        first_column = table_columns[0]
        select_row_action = f"Click 'first row' in the '{first_column}' column"
        if _has_action(steps, select_row_action):
            return _renumber_steps(steps)

        # Build list of button-label prefixes to try.
        # Priority: params.delete_button (actual label from element_registry)
        # → _DELETE_KEYWORDS (semantic aliases).
        delete_button_label = params.get("delete_button") or ""
        candidate_labels = []
        if delete_button_label:
            candidate_labels.append(delete_button_label)
        for kw in _DELETE_KEYWORDS:
            if kw not in [lbl.lower() for lbl in candidate_labels]:
                candidate_labels.append(kw)

        idx = -1
        for label in candidate_labels:
            idx = _find_first_step_index(
                steps,
                lambda s, _lbl=label: _action_starts_with(s, f"Click '{_lbl}'"),
            )
            if idx >= 0:
                break
        if idx < 0:
            return _renumber_steps(steps)
        new_step = _make_step(select_row_action, "Row is selected", scenario_id)
        steps.insert(idx, new_step)
        return _renumber_steps(steps)

    if scenario_id == "P16":
        # P-Fix-PhantomCRUDButton (2026-09-02): same as P1 — no generic "Add"
        # fallback; skip injection when params has no real add_button.
        add_button = params.get("add_button") or ""
        if not add_button:
            return _renumber_steps(steps)
        action = f"Click '{add_button}' button"
        if _has_action(steps, action):
            return _renumber_steps(steps)
        idx = _find_first_step_index(
            steps, lambda s: _action_contains(s, "cancel")
        )
        if idx < 0:
            return _renumber_steps(steps)
        new_step = _make_step(action, "Form appears", scenario_id)
        steps.insert(idx, new_step)
        return _renumber_steps(steps)

    return steps


# ── Per-Project Overrides Loading ─────────────────────────────────────────

def load_overrides(project: str) -> Optional[dict]:
    """Load ``scenario_overrides.yaml`` for a project.

    Path: ``scripts/semantic_harness/_00_config/projects/{project}/scenario_overrides.yaml``

    Returns:
        Dict ``{page_name: override_dict}`` or ``None`` if the file doesn't
        exist (or is empty / invalid). ``override_dict`` has keys:
        ``scenario`` (str), ``params`` (optional dict), ``reason`` (optional
        str), ``skip`` (optional bool).
    """
    here = os.path.dirname(os.path.abspath(__file__))
    sem_harness_dir = os.path.dirname(here)  # _50_scenarios/.. -> semantic_harness
    overrides_path = os.path.join(
        sem_harness_dir, "_00_config", "projects", project,
        "scenario_overrides.yaml",
    )
    if not os.path.isfile(overrides_path):
        return None
    try:
        with open(overrides_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as exc:
        logger.error(
            "Failed to parse scenario_overrides.yaml at %s: %s",
            overrides_path, exc,
        )
        return None

    if not isinstance(data, dict):
        logger.error(
            "scenario_overrides.yaml at %s: top-level is not a mapping (got %s)",
            overrides_path, type(data).__name__,
        )
        return None

    overrides_list = data.get("overrides") or []
    result: Dict[str, dict] = {}
    for entry in overrides_list:
        if not isinstance(entry, dict):
            continue
        page = entry.get("page")
        if not page:
            continue
        result[page] = {k: v for k, v in entry.items() if k != "page"}
    if not result:
        return None
    logger.info(
        "Loaded %d scenario override(s) for project %r from %s",
        len(result), project, overrides_path,
    )
    return result


# ── Scenario Assignment JSON Output ──────────────────────────────────────

def _summarize_params(params: dict) -> str:
    """Build a compact one-line summary of scenario params."""
    if not params:
        return "(no params)"
    parts: List[str] = []
    for key, value in params.items():
        if isinstance(value, list):
            parts.append(f"{key}={len(value)}")
        elif isinstance(value, str) and value:
            short = value if len(value) <= 24 else value[:21] + "..."
            parts.append(f"{key}={short}")
        else:
            parts.append(f"{key}={value}")
    return ", ".join(parts)


def _count_elements_in_params(params: dict) -> int:
    """Count distinct element labels referenced in params.

    Lists contribute their length; non-empty strings contribute 1.
    """
    count = 0
    for value in params.values():
        if isinstance(value, list):
            count += len(value)
        elif isinstance(value, str) and value:
            count += 1
    return count


def write_scenario_assignment_json(
    assignments: dict,
    output_path: str,
) -> None:
    """Write a human-reviewable ``scenario_assignment.json``.

    Output format: a JSON list of objects, one per (page, scenario)
    assignment, with fields: ``page``, ``scenario_id``,
    ``scenario_name``, ``params_summary``, ``element_count``, ``source``.

    Args:
        assignments: ``{page: [ScenarioAssignment, ...]}`` mapping.
        output_path: Path to write the JSON file. Parent directories are
            created if missing.
    """
    try:
        from semantic_harness._50_scenarios.scenario_templates import (
            SCENARIO_NAMES,
        )
    except ImportError:
        SCENARIO_NAMES = {}

    rows: List[Dict[str, Any]] = []
    for page, page_assignments in (assignments or {}).items():
        if not isinstance(page_assignments, list):
            continue
        for assignment in page_assignments:
            params = assignment.params or {}
            rows.append({
                "page": page,
                "scenario_id": assignment.scenario_id,
                "scenario_name": SCENARIO_NAMES.get(assignment.scenario_id, ""),
                "params_summary": _summarize_params(params),
                "element_count": _count_elements_in_params(params),
                "source": assignment.source,
            })

    output_dir = os.path.dirname(os.path.abspath(output_path))
    if output_dir and not os.path.isdir(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
    logger.info(
        "Wrote scenario_assignment.json (%d assignments) to %s",
        len(rows), output_path,
    )


__all__ = [
    "P1Params", "P2Params", "P3Params", "P4Params", "P5Params",
    "P9Params", "P10Params", "P11Params", "P15Params", "P16Params", "P17Params",
    "P18Params", "P19Params", "P26Params", "P28Params", "P29Params",
    "P50Params", "P51Params", "P52Params",
    "P56Params", "P57Params", "P58Params", "P59Params",
    "ScenarioParams",
    "ScenarioAssignment",
    "route_page_to_scenarios",
    # P56-P59 fault-injection routing (shared by both generation paths)
    "route_fault_injection_scenarios",
    "inject_required_state_steps",
    "load_overrides",
    "write_scenario_assignment_json",
    # Phase 1 Task 3 — ontology-driven routing (reverses K7)
    "_route_from_core_flows",
    "_route_from_overrides_fallback",
    "_CORE_FLOW_ACTION_TO_SCENARIO",
]
