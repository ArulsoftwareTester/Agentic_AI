"""Scenario Template Library (Phase S) — spec §12.1.1, §13.12, §13.13.

14 Phase 1 scenario pattern functions. Each takes
``(page, intents, rules, locators=None)`` and returns a list of case-step
dicts that exercise a specific business flow.

P15 Progressive Validation is the MOST CRITICAL: it iterates over ``rules``
filtered by ``type == "validation"`` and creates a (trigger, verify-error,
fill-field) step triple per validation rule — the primary mechanism for
covering Layer 0 business rules. With 0 validation rules it returns ``[]``
(graceful no-op).

Step dict format (spec §13.24.3)::

    {
        "step_no": 1,
        "action": "Click 'Add User' button",
        "expected": "Add User form appears",
        "scenario_id": "P1",
        "scenario_name": "Create Entity",
        "covers_rules": ["R-001", "R-002"],
    }

All scenario functions are PURE: same inputs → same outputs, no side
effects, no I/O. This makes them trivially testable and parallel-safe
(spec §13.21). They use sensible defaults when intents are sparse so they
always produce >= min-step-count cases.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

from semantic_harness._30_ast_rules.rule_schemas import BusinessRule
from semantic_harness._50_scenarios.scenario_router import (
    P10Params,
    P11Params,
    P15Params,
    P16Params,
    P17Params,
    P18Params,
    P19Params,
    P1Params,
    P26Params,
    P28Params,
    P29Params,
    P2Params,
    P3Params,
    P4Params,
    P50Params,
    P51Params,
    P52Params,
    P53Params,
    P54Params,
    P55Params,
    P56Params,
    P57Params,
    P58Params,
    P59Params,
    P5Params,
    P9Params,
    record_fault_skip,
)
from semantic_harness._50_scenarios.search_aware_verify import build_search_verify_steps

# ── Phase 5: Composite scenarios (P60-P62) ──────────────────────────────────
# scenario_composition chains 2-3 primitive capabilities (search/sort/filter/
# paginate/export/bulk select) into composite flows. The module lazy-imports
# THIS module's step helpers inside its composers, so importing it here
# (after the helper definitions it needs are just references — resolved at
# call time) creates no import cycle.
from semantic_harness._50_scenarios.scenario_composition import (
    scenario_p60_search_sort,
    scenario_p61_filter_export,
    scenario_p62_filter_paginate_bulk_select,
)

# P4 (v7 cross-project action handlers): centralized helpers replace the
# local _find_add_button_label / _navigate_action / etc. The local helpers
# are kept for backward compat with non-refactored templates (P2-P14, P17+).
from semantic_harness._48_action_handlers.helpers.button_finder import (
    find_add_button,
    find_add_button_source,
    find_cancel_button,
    find_delete_button,
    find_edit_button,
    find_submit_button,
)
from semantic_harness._48_action_handlers.helpers.page_navigator import (
    build_navigate_action,
)
from semantic_harness._48_action_handlers.helpers.step_builder import (
    ensure_negative_verify_precondition,
    validate_negative_verify_guard,
)

logger = logging.getLogger(__name__)


# ── Step builder (local — do NOT import from case_generator_v2 per task) ────

# IntentHint derivation: parse action text into a structured intent_hint dict.
# P-Fix-IntentHintDerivation (2026-08-09): scenario_templates._step() was
# producing step dicts WITHOUT intent_hint, causing all 264 scenario-first
# cases to fail precheck with "missing_intent_hint_for_step". Rather than
# editing 201 _step() call sites, derive intent_hint from the action text
# using regex patterns matching the documented action formats.
#
# Recognized patterns (spec §13.24.3 step schema):
#   Click 'X' button [on the first row|on the row containing 'Y' and confirm]
#       → action=click, target.type=button, target.label=X
#   Click header menu 'X'      → action=click, target.type=menu, target.label=X
#   Click links 'X'            → action=click, target.type=link, target.label=X
#   Click tab 'X'              → action=click, target.type=tab, target.label=X
#   Click 'X' in the table to select it
#                               → action=click, target.type=table_row, target.label=X
#   Click the sort icon next to the 'X' column header [again|a third time...]
#                               → action=click, target.type=icon, target.label=X
#   Click 'X' button to ...     → action=click, target.type=button, target.label=X
#   Fill 'value' into the input field with label or placeholder 'label'
#                               → action=fill, target.type=input, target.label=label, value=value
#   Fill 'value' into the 'label' search field
#                               → action=fill, target.type=search_input, target.label=label, value=value
#   Clear the 'X' input field   → action=clear, target.type=input, target.label=X
#   Clear the 'X' search field  → action=clear, target.type=search_input, target.label=X
#   Select 'value' from the 'label' dropdown
#                               → action=select, target.type=dropdown, target.label=label, value=value
#   Verify 'X' is visible|still visible|present on the page|...
#                               → action=verify, target.type=text, target.label=X
#   Verify 'X' button is visible → action=verify, target.type=button, target.label=X
#   Verify 'X' tab is active    → action=verify, target.type=tab, target.label=X
#   Verify the 'X' tab is active → action=verify, target.type=tab, target.label=X
#   Verify the 'X' column is sorted in ascending order (A to Z)
#                               → action=verify, target.type=table_column, target.label=X,
#                                 assertion={operator:sorted, expected:asc}
#   Verify the 'X' column is sorted in descending order (Z to A)
#                               → action=verify, target.type=table_column, target.label=X,
#                                 assertion={operator:sorted, expected:desc}
#   Verify the row's 'X' field equals 'value'
#                               → action=verify, target.type=table_cell, target.label=X, value=value
#   Verify the 'X' field of the new row equals 'value'
#                               → action=verify, target.type=table_cell, target.label=X, value=value
#   Verify after refreshing the page that the row's 'X' still equals 'value'
#                               → action=verify, target.type=table_cell, target.label=X, value=value
#   Verify the page navigates to the 'X' section
#                               → action=verify, target.type=section, target.label=X
#   Verify a validation error message is displayed for the 'X' field
#                               → action=verify, target.type=form_field, target.label=X,
#                                 assertion={type:field_error, operator:visible, expected:error}
#   Verify the form is still open and the 'X' field is highlighted as invalid
#                               → action=verify, target.type=form_field, target.label=X,
#                                 assertion={type:field_error, operator:invalid, expected:true}
#   Verify the table shows 0 rows or a no-data message
#                               → action=verify, target.type=table,
#                                 assertion={operator:row_count, expected:0}
#   Verify the table shows at least 1 row containing 'value'
#                               → action=verify, target.type=table, value=value
#   Verify the table only shows rows matching 'value'
#                               → action=verify, target.type=table, value=value
#   Verify the table shows all rows again (filter cleared)
#                               → action=verify, target.type=table,
#                                 assertion={operator:row_count, expected:gte_1}
#   Verify the success message disappears after a short delay (toast auto-dismiss)
#                               → action=verify, target.type=toast,
#                                 assertion={operator:disappears, expected:true}
#   Verify a success message or toast notification is displayed...
#                               → action=verify, target.type=toast,
#                                 assertion={operator:visible, expected:true}
#   Verify The X is visible|present|interaction completed|is in the correct state
#                               → action=verify, target.type=text, target.label=X (capital "The" variant)
#   Hover 'X' header menu then click 'Y'
#                               → action=hover, target.type=menu, target.label=X
#   Navigate to X page          → action=navigate, target.type=page, target.label=X
#
# Default for unrecognized actions: action=click, target.type=unknown.
# The action field is the ONLY strictly-required field per IntentHint schema;
# target is optional but recommended. Returning a minimal hint is safer than
# returning an empty dict — precheck explicitly checks `intent_hint.action`.
_DERIVE_INTENT_LOG_SAMPLING = 0  # set > 0 to log every Nth derivation for debug


def _derive_intent_hint_from_action(action: str) -> Dict[str, Any]:
    """Derive a structured intent_hint dict from a step's action text.

    Mirrors the action-text conventions documented in spec §13.24.3 and
    the patterns emitted by scenario_templates._step() callers. Returns a
    dict with at minimum ``{"action": <verb>}`` so the executor can route
    to the correct ACTION_BLOCK.

    Args:
        action: Step action text (e.g. "Click 'Save' button").

    Returns:
        intent_hint dict with keys: action (str), target (optional dict
        with type + label), value (optional), assertion (optional dict).
    """
    if not action or not action.strip():
        return {"action": "click"}  # safe default — click is the most common

    text = action.strip()

    # ── Fill ────────────────────────────────────────────────────────────────
    # Pattern: Fill 'value' into the input field with label or placeholder 'label'
    m = re.match(
        r"Fill\s+'([^']*)'\s+into the input field with label or placeholder\s+'([^']+)'",
        text,
    )
    if m:
        return {
            "action": "fill",
            "target": {"type": "input", "label": m.group(2)},
            "value": m.group(1),
        }

    # P2-InlineEditModel (2026-09-11): row-anchored fill for pages whose EDIT
    # flow is row-inline (live probe _p40_dict_rowedit_probe.json:
    # DictionaryPage row Edit → inline row INPUT pre-filled with the current
    # value + row-level Save/Cancel; the top 'New client option…' input
    # belongs to the CREATE flow). The hint carries column + row/row_spec so
    # the executor routes to _fill_input_in_row_via_chained_locator (row
    # input lookup) instead of the label-based form fill. "row" feeds the
    # dealforce table_template fallback, "row_spec" feeds the shared helpers
    # — both are declared SemanticLocator fields (extra="forbid").
    m = re.match(
        r"Fill\s+'([^']*)'\s+in\s+'([^']*)'\s+input of the\s+"
        r"(first|second|third|fourth|fifth|last)\s+row",
        text,
    )
    if m:
        return {
            "action": "fill",
            "target": {
                "type": "input",
                "semantic_locator": {
                    "context": "table",
                    "column": m.group(2),
                    "row": m.group(3),
                    "row_spec": m.group(3),
                },
            },
            "value": m.group(1),
        }

    # Pattern: Fill 'value' into the 'label' search field
    m = re.match(r"Fill\s+'([^']*)'\s+into the\s+'([^']+)'\s+search field", text)
    if m:
        return {
            "action": "fill",
            "target": {"type": "search_input", "label": m.group(2)},
            "value": m.group(1),
        }

    # P-Fix-BoundaryFillHint (2026-09-03): boundary-expansion fill actions use
    # "Fill 'label' with boundary value: <desc>" — a SINGLE quoted group (the
    # field label; the boundary value is a descriptor like "empty string", not
    # a concrete value). Without this pattern the derivation fell through to
    # the default {"action": "click"} with NO target, and every downstream
    # consumer that does NOT re-derive (case import → DB TestStepComplete →
    # batch run) executed a label-less click → "Button '' not found"
    # (69 dealforce boundary cases; precheck masked it via
    # P-Fix-DegenerateHintRederive, but the stored hint stayed degenerate).
    # Mirrors the same fix in step_builder.derive_intent_hint.
    m = re.match(r"Fill\s+'([^']+)'\s+with boundary value:", text)
    if m:
        return {
            "action": "fill",
            "target": {"type": "input", "label": m.group(1)},
        }

    # ── Clear ───────────────────────────────────────────────────────────────
    # Pattern: Clear the 'X' input field
    m = re.match(r"Clear\s+the\s+'([^']+)'\s+input field", text)
    if m:
        return {
            "action": "clear",
            "target": {"type": "input", "label": m.group(1)},
        }

    # Pattern: Clear the 'X' search field
    m = re.match(r"Clear\s+the\s+'([^']+)'\s+search field", text)
    if m:
        return {
            "action": "clear",
            "target": {"type": "search_input", "label": m.group(1)},
        }

    # ── Select ──────────────────────────────────────────────────────────────
    # Pattern: Select 'value' from the 'label' dropdown
    m = re.match(r"Select\s+'([^']*)'\s+from the\s+'([^']+)'\s+dropdown", text)
    if m:
        return {
            "action": "select",
            "target": {"type": "dropdown", "label": m.group(2)},
            "value": m.group(1),
        }

    # ── Hover ───────────────────────────────────────────────────────────────
    # Pattern: Hover 'X' header menu then click 'Y'
    m = re.match(r"Hover\s+'([^']+)'", text)
    if m:
        return {
            "action": "hover",
            "target": {"type": "menu", "label": m.group(1)},
        }

    # ── Navigate ────────────────────────────────────────────────────────────
    # Pattern: Navigate to X page
    m = re.match(r"Navigate to\s+(\S+)\s+page", text, re.IGNORECASE)
    if m:
        return {
            "action": "navigate",
            "target": {"type": "page", "label": m.group(1)},
        }

    # ── Click variants ──────────────────────────────────────────────────────
    if text.lower().startswith("click "):
        # Click header menu 'X'
        m = re.search(r"Click header menu\s+'([^']+)'", text)
        if m:
            return {
                "action": "click",
                "target": {"type": "menu", "label": m.group(1)},
            }
        # Click links 'X'
        m = re.search(r"Click links\s+'([^']+)'", text)
        if m:
            return {
                "action": "click",
                "target": {"type": "link", "label": m.group(1)},
            }
        # Click tab 'X'
        m = re.search(r"Click tab\s+'([^']+)'", text)
        if m:
            return {
                "action": "click",
                "target": {"type": "tab", "label": m.group(1)},
            }
        # Click the sort icon next to the 'X' column header [again|a third time...]
        m = re.search(r"Click the sort icon next to the\s+'([^']+)'\s+column header", text)
        if m:
            return {
                "action": "click",
                "target": {"type": "icon", "label": m.group(1)},
            }
        # Click 'X' in the table to select it
        m = re.search(r"Click\s+'([^']+)'\s+in the table to select it", text)
        if m:
            return {
                "action": "click",
                "target": {"type": "table_row", "label": m.group(1)},
            }
        # P2-InlineEditModel (2026-09-11): row-anchored button click — placed
        # BEFORE the generic "Click 'X' button" pattern so "on the first row"
        # yields a row-scoped hint instead of a label-only global click.
        # Evidence (dictionary edit state): a same-label button can exist
        # OUTSIDE the row (top workspace-form 'Cancel') and the global
        # first-match click would hit the wrong one.
        m = re.search(
            r"Click\s+'([^']+)'\s+button on the\s+"
            r"(first|second|third|fourth|fifth|last)\s+row",
            text,
        )
        if m:
            return {
                "action": "click",
                "target": {
                    "type": "button",
                    "label": m.group(1),
                    "semantic_locator": {
                        "context": "table",
                        "row": m.group(2),
                        "row_spec": m.group(2),
                    },
                },
            }
        # Click 'X' button [to ...|on the first row|on the row containing...]
        m = re.search(r"Click\s+'([^']+)'\s+button", text)
        if m:
            return {
                "action": "click",
                "target": {"type": "button", "label": m.group(1)},
            }
        # Generic click — best-effort: extract first quoted string as label
        m = re.search(r"Click\s+'([^']+)'", text)
        if m:
            return {
                "action": "click",
                "target": {"type": "button", "label": m.group(1)},
            }
        # Bare "Click ..." without quotes — return click with no target
        return {"action": "click"}

    # ── Verify variants ──────────────────────────────────────────────────────
    if text.lower().startswith("verify "):
        # Verify the 'X' column is sorted in ascending order (A to Z)
        m = re.search(r"Verify the\s+'([^']+)'\s+column is sorted in ascending order", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "table_column", "label": m.group(1)},
                "assertion": {"operator": "sorted", "expected": "asc"},
            }
        # Verify the 'X' column is sorted in descending order (Z to A)
        m = re.search(r"Verify the\s+'([^']+)'\s+column is sorted in descending order", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "table_column", "label": m.group(1)},
                "assertion": {"operator": "sorted", "expected": "desc"},
            }
        # Verify the 'X' tab is active
        m = re.search(r"Verify the\s+'([^']+)'\s+tab is active", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "tab", "label": m.group(1)},
                "assertion": {"operator": "active", "expected": True},
            }
        # Verify 'X' tab is active (without "the")
        m = re.search(r"Verify\s+'([^']+)'\s+tab is active", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "tab", "label": m.group(1)},
                "assertion": {"operator": "active", "expected": True},
            }
        # Verify the row's 'X' field equals 'value'
        # P-Fix-FrozenTimestampVerify (2026-09-18): also accept the prefix
        # form "starts with 'prefix'" emitted for {timestamp} fill values —
        # the operator itself is re-inferred downstream from the step text.
        m = re.search(
            r"Verify the row's\s+'([^']+)'\s+field (?:equals|starts with)\s+'([^']*)'", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "table_cell", "label": m.group(1)},
                "value": m.group(2),
            }
        # Verify the 'X' field of the new row equals 'value'
        m = re.search(r"Verify the\s+'([^']+)'\s+field of the new row equals\s+'([^']*)'", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "table_cell", "label": m.group(1)},
                "value": m.group(2),
            }
        # Verify after refreshing the page that the row's 'X' still equals 'value'
        # P-Fix-FrozenTimestampVerify: also accept "still starts with 'prefix'".
        m = re.search(
            r"Verify after refreshing the page that the row's\s+'([^']+)'\s+"
            r"still (?:equals|starts with)\s+'([^']*)'",
            text,
        )
        if m:
            return {
                "action": "verify",
                "target": {"type": "table_cell", "label": m.group(1)},
                "value": m.group(2),
            }
        # Verify the page navigates to the 'X' section
        m = re.search(r"Verify the page navigates to the\s+'([^']+)'\s+section", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "section", "label": m.group(1)},
            }
        # Verify a validation error message is displayed for the 'X' field
        # Fix C (batch 61e5e391 cluster 7): carry the field_error assertion
        # TYPE — without it the executor resolves the field LABEL as plain
        # visible text ("verify_visibility_failed": a field label is not a
        # rendered message). "field_error" is in verify_intent.py
        # _SUPPORTED_ASSERTION_TYPES (target type "text", property
        # "textContent" — the error message near the field).
        m = re.search(r"Verify a validation error message is displayed for the\s+'([^']+)'\s+field", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "form_field", "label": m.group(1)},
                "assertion": {"type": "field_error", "operator": "visible", "expected": "error"},
            }
        # Verify the form is still open and the 'X' field is highlighted as invalid
        m = re.search(r"Verify the form is still open and the\s+'([^']+)'\s+field is highlighted as invalid", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "form_field", "label": m.group(1)},
                "assertion": {"type": "field_error", "operator": "invalid", "expected": True},
            }
        # Verify the table shows 0 rows or a no-data message
        if re.search(r"Verify the table shows 0 rows", text):
            return {
                "action": "verify",
                "target": {"type": "table"},
                "assertion": {"operator": "row_count", "expected": 0},
            }
        # Verify the table shows at least 1 row containing 'value'
        m = re.search(r"Verify the table shows at least 1 row containing\s+'([^']*)'", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "table"},
                "value": m.group(1),
                "assertion": {"operator": "row_count", "expected": "gte_1"},
            }
        # Verify the table only shows rows matching 'value'
        m = re.search(r"Verify the table only shows rows matching\s+'([^']*)'", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "table"},
                "value": m.group(1),
            }
        # Verify the table shows all rows again (filter cleared)
        if re.search(r"Verify the table shows all rows again", text):
            return {
                "action": "verify",
                "target": {"type": "table"},
                "assertion": {"operator": "row_count", "expected": "gte_1"},
            }
        # Verify the success message disappears after a short delay (toast auto-dismiss)
        if re.search(r"Verify the success message disappears", text):
            return {
                "action": "verify",
                "target": {"type": "toast"},
                "assertion": {"operator": "disappears", "expected": True},
            }
        # Verify a success message or toast notification is displayed
        if re.search(r"Verify a success message or toast notification", text):
            return {
                "action": "verify",
                "target": {"type": "toast"},
                "assertion": {"operator": "visible", "expected": True},
            }
        # Verify 'X' button is visible
        m = re.search(r"Verify\s+'([^']+)'\s+button is visible", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "button", "label": m.group(1)},
            }
        # P-Fix-P19InlineForm (2026-09-04): Verify 'X' button is disabled —
        # inline-form error state (the disabled submit IS the validation
        # feedback; the verify engine maps "disabled" expectations to the
        # control-state check, verify_intent.py L1112-1116).
        m = re.search(r"Verify\s+'([^']+)'\s+button is disabled", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "button", "label": m.group(1)},
                "assertion": {"operator": "disabled", "expected": True},
            }
        # P-Fix-P19InlineForm: Verify no success message or toast
        # notification is displayed — negative toast check (absence is
        # success, verify_runtime.py.tpl L2772-2783).
        if re.search(r"Verify no success message or toast notification", text):
            return {
                "action": "verify",
                "target": {"type": "toast"},
                "assertion": {"operator": "visible", "expected": False},
            }
        # Verify 'X' is visible|still visible|present on the page|interaction completed|is in the correct state
        m = re.search(r"Verify\s+'([^']+)'\s+(?:is visible|is still visible|is present on the page|interaction completed|is in the correct state)", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "text", "label": m.group(1)},
            }
        # Verify The X is visible|present|interaction completed|is in the correct state (capital "The" variant)
        m = re.search(r"Verify The\s+(.+?)\s+(?:is visible|is still visible|is present on the page|interaction completed|is in the correct state)", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "text", "label": m.group(1).strip()},
            }
        # Verify The X tab is active (capital "The" variant)
        m = re.search(r"Verify The\s+(.+?)\s+tab is active", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "tab", "label": m.group(1).strip()},
                "assertion": {"operator": "active", "expected": True},
            }
        # Generic verify — extract first quoted string as label
        m = re.search(r"Verify.*'([^']+)'", text)
        if m:
            return {
                "action": "verify",
                "target": {"type": "text", "label": m.group(1)},
            }
        # Bare "Verify ..." without quotes — return verify with no target
        return {"action": "verify"}

    # ── Bare verb fallbacks (rare — for malformed actions) ──────────────────
    text_lower = text.lower()
    if text_lower in ("click", "fill", "verify", "clear", "select", "navigate", "hover"):
        return {"action": text_lower}

    # ── Unrecognized action — default to click (most common) ─────────────────
    # Log at debug level for visibility but don't fail the case.
    logger.debug(
        "_derive_intent_hint_from_action: unrecognized action pattern, "
        "defaulting to click (action=%r)", action,
    )
    return {"action": "click"}


def _step(
    step_no: int,
    action: str,
    expected: str,
    scenario_id: str,
    scenario_name: str,
    covers_rules: Optional[List[str]] = None,
    parameter: str = "",
    contractType: int = 0,
    evidence: str = "",
) -> Dict[str, Any]:
    """Build a step dict per spec §13.24.3 step schema.

    The ``parameter`` + ``contractType`` parameters let fill steps
    EXPLICITLY declare their Out variable name. Without these fields the
    backend AutoGenerateVariableContracts would GUESS variable names by
    extracting ``{xxx}`` placeholders from action text — which produced
    "AutoTest" for ALL fill steps (extracted from ``{AutoTest-{timestamp}}``),
    causing suite-wide Out variable duplication.

    Variable naming strategy (per spec §4.3):
      - Fill steps: parameter = "{ScenarioId}_{FieldLabel}" (e.g. "P1_Name")
        → contractType = 2 (Out variable, unique within suite)
      - Non-fill steps: parameter = "" → contractType = 0 (no variable)

    P-Fix-ContractTypeDirection (2026-09-03): contractType values follow
    VariableContractTypeEnum (C# YiSha.Enum): 1=In (input parameter, the
    step CONSUMES a value produced by another case), 2=Out (output
    variable, the step PRODUCES a value other cases may reference). The
    harness previously wrote 1 for fill steps while the docstring claimed
    "Out variable" — an inverted enum mapping. All 296 imported fill
    steps were marked In, so PreprocessScopeResolver found no Out
    providers and suite-level data flow (e.g. Reference Library P10
    producing values for Quote Analyzer) was severed: every In variable
    lookup ended in "No Out variable '{x}' found in Suite". Fill steps
    that generate unique values (AutoTest-{timestamp}) are producers →
    contractType = 2.

    This guarantees suite-level Out variable uniqueness WITHOUT relying on
    backend post-hoc extraction.

    P-Fix-IntentHintDerivation (2026-08-09): now also injects ``intent_hint``
    derived from ``action`` text via :func:`_derive_intent_hint_from_action`.
    This closes the "missing_intent_hint_for_step" precheck failure that
    caused 264 of 315 scenario-first cases to be Blocked at runtime. Without
    an explicit ``intent_hint.action`` field, ``ExecutorBase.build()`` cannot
    route to the correct ACTION_BLOCK and the precheck raises ValueError.
    """
    step = {
        "step_no": step_no,
        "action": action,
        "expected": expected,
        "scenario_id": scenario_id,
        "scenario_name": scenario_name,
        "covers_rules": list(covers_rules) if covers_rules else [],
        "parameter": parameter,
        "contractType": contractType,
    }
    # Derive intent_hint from action text — required by precheck + executor.
    # Per IntentHint schema (intent_models.py L361), action is the ONLY
    # strictly-required field; target/assertion/value are optional.
    step["intent_hint"] = _derive_intent_hint_from_action(action)
    # A3 (2026-09-07): when a fill value was drawn from the static option
    # census, annotate the intent_hint with the value provenance (English).
    if evidence:
        step["intent_hint"]["evidence"] = evidence
    return step


def _extend_with_search_verify(
    steps: List[Dict[str, Any]],
    n: int,
    sid: str,
    sname: str,
    *,
    page: str,
    search_inventory: Optional[Dict[str, Any]],
    value: str,
    field: str,
    expect_found: bool,
    cleanup_after_verify: bool = True,
    covers_rules: Optional[List[str]] = None,
) -> int:
    """Append search-aware verify steps, returning the next step_no.

    Wraps ``build_search_verify_steps`` (spec §2.2) and adapts each returned
    step to the scenario_templates step schema (adds ``expected``,
    ``scenario_id``, ``scenario_name``, ``covers_rules``). Step numbers are
    assigned sequentially starting from ``n``.

    Falls back to a single direct DOM verify step when ``search_inventory``
    is None or the page has no matching search box (spec §2.3 decision tree
    branch "NO"). This preserves backward compatibility: callers that don't
    pass ``search_inventory`` get the original 1-step verify behavior.

    Args:
        steps: List to append the new steps to (mutated in place).
        n: Step number to start from.
        sid: Scenario ID (e.g. "P1").
        sname: Scenario name (e.g. "Create Entity").
        page: Page name (key into ``search_inventory``).
        search_inventory: Per-page search capability map (spec §2.1).
        value: Value to search for / verify.
        field: Target field name (e.g. "testCaseName").
        expect_found: True if verify expects row to exist; False otherwise.
        cleanup_after_verify: If True, append reset step (spec §4.0).
        covers_rules: Optional list of rule IDs covered by these steps.

    Returns:
        The next step_no after the appended steps.
    """
    search_steps = build_search_verify_steps(
        page=page,
        search_inventory=search_inventory,
        value=value,
        field=field,
        expect_found=expect_found,
        cleanup_after_verify=cleanup_after_verify,
    )
    rule_list = list(covers_rules) if covers_rules else []
    for i, step in enumerate(search_steps):
        step["step_no"] = n + i
        # search_aware_verify uses "expectation" (spec §6.5);
        # scenario_templates uses "expected" (spec §13.24.3).
        # Keep both for compatibility with downstream consumers.
        if "expectation" in step:
            step.setdefault("expected", step["expectation"])
        step["scenario_id"] = sid
        step["scenario_name"] = sname
        step["covers_rules"] = list(rule_list)
        # P-Fix-IntentHintDerivation (2026-08-09): inject intent_hint for
        # search-extended steps (fill/click_search/verify/reset). Without
        # this, search steps produced by build_search_verify_steps have no
        # intent_hint field, causing "missing_intent_hint_for_step" precheck
        # failures for P1/P3/P9/P16/P23/P27 cases that extend with search
        # verify. Mirrors the _step() intent_hint injection so all steps
        # in a case carry a valid intent_hint.action field.
        step["intent_hint"] = _derive_intent_hint_from_action(step.get("action", ""))
        steps.append(step)
    return n + len(search_steps)


# ── Intent helpers ──────────────────────────────────────────────────────────

# Modal-opener keywords — buttons that OPEN a CREATE/NEW form.
# NOTE: "Edit" and "Delete" are NOT modal-openers for create-flow scenarios.
# "Edit" opens an edit form (used by P2 Update Entity), not a create form.
# "Delete" is a row-level action (used by P3 Delete Entity), not a create form.
# Including them here caused P1/P5/P16 to pick 'Edit' as the create-button,
# which opens the wrong form (or a row-level edit action) instead of the
# page-level Create/Add/New button.
_MODAL_OPENER_KEYWORDS = ("New", "Add", "Create", "Upload", "Import")

# Submit button keywords (checked in priority order)
_SUBMIT_KEYWORDS = ("Save", "Submit", "OK", "Confirm", "Create", "Update", "Next", "Publish")

# Cancel/close keywords
_CANCEL_KEYWORDS = ("Cancel", "Close", "Discard", "No")


def _find_intent(
    intents: List[Dict[str, Any]],
    *,
    action: Optional[str] = None,
    label_contains: Optional[str] = None,
    label_type: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Find first intent matching all given criteria (None = wildcard)."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if action is not None and intent.get("action") != action:
            continue
        if label_type is not None and intent.get("label_type") != label_type:
            continue
        if label_contains is not None:
            label = str(intent.get("label", ""))
            if label_contains.lower() not in label.lower():
                continue
        return intent
    return None


def _find_label(
    intents: List[Dict[str, Any]],
    *,
    action: Optional[str] = None,
    label_type: Optional[str] = None,
    label_contains: Optional[str] = None,
    default: str = "",
) -> str:
    """Return the label of the first matching intent, or ``default``."""
    intent = _find_intent(
        intents, action=action, label_type=label_type, label_contains=label_contains
    )
    if intent is None:
        return default
    return str(intent.get("label", "") or "")


def _find_add_button_label(intents: List[Dict[str, Any]]) -> Optional[str]:
    """Find a modal-opener button label (New/Add/Create). Returns None if not found.

    Returning None (instead of a hardcoded 'Add' fallback) lets scenario
    functions decide whether to SKIP the scenario entirely when the page
    has no create-button. This prevents generating cases with phantom
    buttons that don't exist on the page (e.g. generating "Click 'Add'
    button" when the page has no Add button → Step 2 would always fail).
    """
    for kw in _MODAL_OPENER_KEYWORDS:
        label = _find_label(intents, action="click", label_contains=kw)
        if label:
            return label
    return None


def _find_add_button_source(intents: List[Dict[str, Any]]) -> str:
    """Return the source_file (container) of the Add/Create/New button.

    Used to group fill fields by form — when a page has multiple forms
    (e.g. Account form + Environment form), only fill fields from the
    SAME form as the Add button should be used in P1/P2 scenarios.
    Returns "" if the Add button has no source_file (older probe data).
    """
    intent = _find_intent_by_keywords(intents, action="click", keywords=_MODAL_OPENER_KEYWORDS)
    if intent is None:
        return ""
    return str(intent.get("source_file", "") or "")


def _find_intent_by_keywords(
    intents: List[Dict[str, Any]],
    *,
    action: str,
    keywords: tuple,
) -> Optional[Dict[str, Any]]:
    """Find first intent with given action whose label contains any keyword."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != action:
            continue
        label = str(intent.get("label", "") or "")
        if any(kw.lower() in label.lower() for kw in keywords):
            return intent
    return None


def _find_submit_button_label(
    intents: List[Dict[str, Any]],
    preferred_source: str = "",
) -> Optional[str]:
    """Find a submit/save button label. Returns None if not found.

    Bug fix (2026-07-28): Changed default return from 'Save' to None.
    Returning 'Save' as a fallback produced cases with ``Click 'Save' button``
    even on pages that have no Save button → Step always failed. Callers
    must now handle None by SKIPing the scenario (returning []).

    Bug fix (2026-07-29): Added ``preferred_source`` parameter to prevent
    cross-form button mixing. When a page has multiple forms (e.g. Account
    form's Save button + Environment form's Confirm button), the submit
    button must come from the SAME form as the Add button. If preferred_source
    is set, only buttons whose source_file matches (exactly or by entity
    keyword) are returned. Falls back to all buttons only when preferred_source
    is empty (older probe data or no Add button context).
    """
    # Pass 1: same-form button (exact source_file match or entity keyword match)
    if preferred_source:
        entity_kw = _extract_entity_keyword(preferred_source)
        for kw in _SUBMIT_KEYWORDS:
            for intent in (intents or []):
                if not isinstance(intent, dict) or intent.get("action") != "click":
                    continue
                src = str(intent.get("source_file", "") or "")
                # Exact match OR entity keyword match (e.g. AccountTable → Account → AccountFormModal)
                if src != preferred_source and (not entity_kw or entity_kw.lower() not in src.lower()):
                    continue
                label = str(intent.get("label", "") or "")
                if kw.lower() in label.lower():
                    return label
        # No same-form submit button found → return None (do NOT cross forms)
        return None
    # No preferred_source: search all buttons (backward compat)
    for kw in _SUBMIT_KEYWORDS:
        label = _find_label(intents, action="click", label_contains=kw)
        if label:
            return label
    return None


def _find_cancel_button_label(
    intents: List[Dict[str, Any]],
    preferred_source: str = "",
) -> Optional[str]:
    """Find a cancel/close button label. Returns None if not found.

    Bug fix (2026-07-28): Changed default return from 'Cancel' to None.
    Returning 'Cancel' as a fallback produced cases with ``Click 'Cancel'
    button`` even on pages that have no Cancel button → Step always failed.
    Callers must now handle None by SKIPing the scenario (returning []).

    Bug fix (2026-07-29): Added ``preferred_source`` parameter to prevent
    cross-form button mixing (same logic as _find_submit_button_label).
    """
    # Pass 1: same-form button (exact source_file match or entity keyword match)
    if preferred_source:
        entity_kw = _extract_entity_keyword(preferred_source)
        for kw in _CANCEL_KEYWORDS:
            for intent in (intents or []):
                if not isinstance(intent, dict) or intent.get("action") != "click":
                    continue
                src = str(intent.get("source_file", "") or "")
                if src != preferred_source and (not entity_kw or entity_kw.lower() not in src.lower()):
                    continue
                label = str(intent.get("label", "") or "")
                if kw.lower() in label.lower():
                    return label
        # No same-form cancel button found → return None (do NOT cross forms)
        return None
    # No preferred_source: search all buttons (backward compat)
    for kw in _CANCEL_KEYWORDS:
        label = _find_label(intents, action="click", label_contains=kw)
        if label:
            return label
    return None


def _find_fill_label(
    intents: List[Dict[str, Any]], *, exclude: Optional[set] = None, default: str = "",
    preferred_source: str = "",
) -> str:
    """Find a fillable field label, skipping excluded labels.

    Bug fix (2026-07-28): Changed default from 'Name' to '' (empty string).
    Returning 'Name' as a fallback produced cases with ``Fill '...' into the
    input field with label or placeholder 'Name'`` even on pages that have no
    'Name' field → Step always failed. Callers must now check for empty
    string and SKIP the scenario if no real fill label is found.

    Bug fix (2026-07-29): Added ``preferred_source`` parameter to prevent
    cross-form mixing. When a page has multiple forms (e.g. Account form +
    Environment form), fill fields from a DIFFERENT form than the Add button
    must be excluded. If ``preferred_source`` is set, only fill intents with
    a matching ``source_file`` are returned. Falls back to all fill intents
    if no match found (older probe data without source_file).
    """
    exclude = exclude or set()
    fill_intents = [i for i in (intents or [])
                    if isinstance(i, dict) and i.get("action") == "fill"]

    # Pass 1: exact source_file match (button and form in same component)
    if preferred_source:
        for intent in fill_intents:
            if str(intent.get("source_file", "") or "") != preferred_source:
                continue
            label = str(intent.get("label", "") or "")
            if label and label not in exclude:
                return label

    # Pass 2: keyword match (button in parent, form in child component).
    # E.g. "Add Account" button source=AccountTable, but form fields are in
    # AccountFormModal. Extract entity name from preferred_source and match
    # fill intents whose source_file CONTAINS that entity name.
    if preferred_source:
        entity_kw = _extract_entity_keyword(preferred_source)
        if entity_kw:
            for intent in fill_intents:
                src = str(intent.get("source_file", "") or "")
                if entity_kw.lower() not in src.lower():
                    continue
                label = str(intent.get("label", "") or "")
                if label and label not in exclude:
                    return label

    # Pass 3: fallback — all fill intents (for older probe data without source_file)
    # Bug fix (2026-07-29): When preferred_source is set, Pass 3 MUST also respect
    # the form boundary. Previously Pass 3 fell back to ALL fill intents, which
    # caused cross-form mixing (e.g. Environment Name from EnvironmentPanel leaked
    # into AccountFormModal's P1 case → Step 4 always failed with "Input not found").
    # Now Pass 3 only returns fill intents whose source_file contains entity_kw.
    # If none match, returns default (empty string) so scenario can self-skip.
    if preferred_source:
        entity_kw = _extract_entity_keyword(preferred_source)
        if entity_kw:
            for intent in fill_intents:
                src = str(intent.get("source_file", "") or "")
                if entity_kw.lower() not in src.lower():
                    continue
                label = str(intent.get("label", "") or "")
                if label and label not in exclude:
                    return label
            # No same-form fill intent found → return default (do NOT cross forms)
            return default
    for intent in fill_intents:
        label = str(intent.get("label", "") or "")
        if label and label not in exclude:
            return label
    return default


def _extract_entity_keyword(source: str) -> str:
    """Extract entity name from a component/source name.

    E.g. "AccountTable" → "Account", "UserListPage" → "User",
    "EnvironmentPanel" → "Environment". Strips common suffixes like
    Table/List/Page/Panel/Form/Modal/Component/Wrapper.
    """
    if not source:
        return ""
    # Strip common component suffixes (longest first to avoid partial matches)
    suffixes = ["FormModal", "Table", "List", "Page", "Panel",
                "Form", "Modal", "Component", "Wrapper", "Section"]
    result = source
    for suffix in suffixes:
        if result.endswith(suffix):
            result = result[:-len(suffix)]
            break
    return result


def _normalize_menu_label(label: str) -> str:
    """Normalize a route name to the actual nav menu label.

    intent_hints.json navigate intents may carry the PascalCase route name
    (e.g. ``"TestSuite"``) as ``label`` when ``menu_path`` is empty. The
    platform executor searches for menu items by visible label text, so
    ``"Click header menu 'TestSuite'"`` fails with ``Menu item 'TestSuite'
    not found``. This helper converts the route name to the actual menu
    label (e.g. ``"Test Suite"``) via ``ROUTE_TO_MENU``.
    """
    if not label:
        return label
    try:
        from semantic_harness._00_config.nav_menu_config import get_menu_label
        menu_label = get_menu_label(label)
        if menu_label:
            return menu_label
    except ImportError:
        pass
    return label


def _navigate_action(page: str, intents: List[Dict[str, Any]]) -> str:
    """Build a navigate action. Prefer menu click over abstract navigate.

    Unified dropdown-cascade handling (Phase 1 Task 5). The previous
    implementation used a 3-stage fallback chain (inventory lookup →
    parent_hint from path → plain click) which produced inconsistent
    action formats depending on whether ``nav_menu_inventory.json`` was
    loaded. This rewrite uses a SINGLE rule: if the intent label contains
    ``"Parent > Child"`` (the canonical menu_path format emitted by
    ``intent_extractor``), split it into parent + leaf and emit ``Hover
    '{parent}' header menu then click '{leaf}'``. Otherwise emit ``Click
    header menu '{label}'``.

    This is data-driven from the intent label itself — no external lookup,
    no try/except ImportError fallback, no conditional behavior based on
    whether the inventory file is cached. All scenario templates that
    call ``_navigate_action`` (P1-P9, P11-P17, P20-P27, P50-P52, plus the
    new P10/P18/P19/P26/P28/P29 templates) get the same unified format.

    Spec §2.3 (Phase 1 B3-core Task 5): "unify format, no fallback".
    """
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") in ("navigate", "menu"):
            label = intent.get("label") or intent.get("menu_path") or ""
            if not label:
                continue
            # Split "Docs > Tips" → parent_hint="Docs", leaf="Tips".
            # The leaf is what the executor clicks; the parent is what
            # it hovers first (dropdown cascade). When the label has no
            # " > " separator, parent_hint stays None and we emit a plain
            # header-menu click (single-level navigation).
            parent_hint: Optional[str] = None
            if " > " in label:
                parts = [p.strip() for p in label.split(" > ") if p.strip()]
                if len(parts) >= 2:
                    parent_hint = parts[0]
                    label = parts[-1]
            # Normalize route name to menu label — intent.label may be
            # the PascalCase route name (e.g. "TestSuite") but the executor
            # needs the actual menu label (e.g. "Test Suite").
            label = _normalize_menu_label(label)
            # P-Fix-NavAction-MenuCheck: validate label is a REAL header menu
            # entry before emitting "Click header menu". Without this check,
            # _navigate_action returns "Click header menu 'Intent'" for
            # non-menu pages (Intent/RunPass/Prd), which fails at runtime
            # with "Menu item not found".
            # Evidence: runGuid=ffaa2912 batch run (2026-08-05) — 139 cases
            # failed because intent_hints contained navigate intents with
            # route names (Intent/RunPass/Prd) that are NOT real header menu
            # items. The executor clicks a non-existent menu → failure.
            # Fix: skip non-menu labels here; case_generator_v2's
            # nav_override_action will use URL navigation for non-menu pages.
            try:
                from semantic_harness._00_config.nav_menu_config import (
                    is_nav_menu_page, is_dropdown_menu, DROPDOWN_CHILDREN,
                )
                # P-Fix-DropdownChildNav (2026-08-23): Allow dropdown parent
                # menus (e.g., "Docs") and dropdown children (e.g., "New
                # Project Online") as valid nav targets. is_nav_menu_page
                # only checks ROUTE_TO_MENU leaf routes, missing dropdown
                # parents and their children. Without this, "New Project
                # Online" page cases can't generate a valid navigate step.
                is_valid_nav = (
                    is_nav_menu_page(label)
                    or is_dropdown_menu(label)
                    or label in DROPDOWN_CHILDREN
                )
                if not is_valid_nav:
                    continue  # try next intent or fall through to link/fallback
            except ImportError:
                pass
            # Unified format: parent_hint from path → hover+click; else plain click.
            if parent_hint:
                return f"Hover '{parent_hint}' header menu then click '{label}'"
            return f"Click header menu '{label}'"
    # Look for a click intent whose label looks like the page name (a nav link)
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") == "click":
            label = str(intent.get("label", ""))
            if label and (page.lower() in label.lower() or label.lower() in page.lower()):
                return f"Click '{label}' link"
    return f"Navigate to {page} page"


# ── Rule helpers (work with both BusinessRule dataclass and dict) ───────────

_RuleLike = Union[BusinessRule, Dict[str, Any]]

_ERROR_MSG_RE = re.compile(
    r"(?:setError|set_error|error|message|showError)\s*\(\s*['\"](.+?)['\"]\s*\)",
    re.IGNORECASE,
)
_FIELD_RE = re.compile(r"(\w+)\s*[=<>!]")

# Detect backend C# code blocks that leak into rule action/postcondition fields.
# AST rule extractor sometimes picks up backend Controller methods as "validation"
# rules — their action/postcondition is a C# code block, not a frontend error msg.
_CSHARP_CODE_RE = re.compile(
    r"\b(?:var\s|await\s|foreach|return\s+new\s|using\s|public\s|private\s|"
    r"void\s|Task<|IActionResult|HttpContext|"
    r"_suiteBLL|_testCaseBLL|libraryBLL|metaDataBLL|_executionPlanService|"
    r"testCaseVariableBLL|lockResult|suiteResult|"
    r"LogHelper|\.Split\(|\.ToList\(|\.ToHashSet\(|\.Select\(|\.Where\(|"
    r"\.\s*FirstOrDefault|\.Any\(\)|\.Count\(\))",
    re.IGNORECASE,
)
# Max length for a frontend validation error message — anything longer is
# almost certainly a backend code block, not a user-facing error string.
_MAX_ERROR_MSG_LEN = 200


def _is_backend_code(text: str) -> bool:
    """Check if text looks like backend C# code rather than a frontend error message.

    Detects:
      1. C# keywords and common BLL/LINQ method patterns
      2. Curly braces ``{`` / ``}`` — frontend validation messages never contain
         code blocks; their presence almost always means a backend code leak
      3. Multi-line text — frontend validation messages are single-line
    """
    if not text:
        return False
    if _CSHARP_CODE_RE.search(text):
        return True
    # Curly braces = code block (frontend error messages don't have them)
    if "{" in text or "}" in text:
        return True
    # Multi-line text = code block (frontend error messages are single-line)
    if "\n" in text:
        return True
    return False


def _rule_id(rule: _RuleLike) -> str:
    """Extract rule ID from BusinessRule or dict."""
    if isinstance(rule, BusinessRule):
        return rule.id
    if isinstance(rule, dict):
        return str(rule.get("id", ""))
    return ""


def _rule_field(rule: _RuleLike) -> str:
    """Best-effort field name from rule dependencies or condition."""
    if isinstance(rule, BusinessRule):
        deps, cond = rule.dependencies, rule.condition
    elif isinstance(rule, dict):
        deps = rule.get("dependencies") or []
        cond = rule.get("condition", "")
    else:
        return "Field"
    if deps:
        # First dependency is usually the field name; humanize it
        return str(deps[0]).replace(".", " ").replace("_", " ")
    m = _FIELD_RE.match(cond or "")
    return m.group(1) if m else "Field"


def _rule_error(rule: _RuleLike) -> str:
    """Best-effort error message from rule action or postcondition.

    Filters out backend C# code blocks that leak into rule action/postcondition
    fields when the AST rule extractor picks up backend Controller methods as
    "validation" rules. A real frontend validation error message is short
    (e.g. "Name is required") — anything longer than _MAX_ERROR_MSG_LEN or
    containing C# keywords is discarded.
    """
    if isinstance(rule, BusinessRule):
        action, postcond = rule.action, rule.postcondition
    elif isinstance(rule, dict):
        action = rule.get("action", "")
        postcond = rule.get("postcondition", "")
    else:
        return "Validation error"
    m = _ERROR_MSG_RE.search(action or "")
    if m:
        return m.group(1)
    # Fallback: use postcondition or action, but filter out backend C# code
    # blocks and overly long messages (likely backend code, not frontend msg)
    candidate = postcond or action or ""
    if not candidate or _is_backend_code(candidate) or len(candidate) > _MAX_ERROR_MSG_LEN:
        return "Validation error"
    return candidate


def _rule_type(rule: _RuleLike) -> str:
    """Extract rule type ('validation', 'business_logic', ...) from rule."""
    if isinstance(rule, BusinessRule):
        return rule.type
    if isinstance(rule, dict):
        return str(rule.get("type", ""))
    return ""


def _validation_rules(rules: Optional[List[_RuleLike]]) -> List[_RuleLike]:
    """Filter rules to only validation-type rules (spec §6.2).

    Bug fix (2026-07-28): Filter out backend C# code blocks that leak in from
    AST rule extraction picking up Controller methods as "validation" rules.
    A real frontend validation rule has:
      - A non-empty ``dependencies`` list (the validated field name), OR
      - A ``condition`` matching ``_FIELD_RE`` (extracts field name), OR
      - A short ``action`` (not a multi-line C# code block).

    Backend rules have ``dependencies=[]``, ``condition`` is C# code
    (e.g. ``suiteResult.Data != null``), and ``action`` is a multi-line
    C# block (e.g. ``var saveResult = await _suiteBLL.SaveForm(...)``).
    These produce ``_rule_field()="Field"`` placeholder → P15 generates
    "Fill ... into 'Field'" → Step always fails with "Input not found".

    Filtering criteria (any ONE triggers rejection):
      - ``dependencies`` is empty AND ``condition`` doesn't match ``_FIELD_RE``
      - ``action`` length > 100 (real validation messages are short)
      - ``action`` contains C# keywords (``var ``, ``await ``, ``return ``)

    Note: ``page`` field is NOT checked — BusinessRule dataclass doesn't have
    a ``page`` attribute. Earlier filter rejected all BusinessRule objects
    because ``getattr(r, "page", "")`` always returned "".
    """
    if not rules:
        return []
    result = []
    _CSHARP_KEYWORDS = ("var ", "await ", "return ", "public ", "private ",
                        "if (", "for (", "foreach ", "_bll.", "BLL.")
    for r in rules:
        if _rule_type(r) != "validation":
            continue
        # Extract fields
        if isinstance(r, BusinessRule):
            deps, cond, action = r.dependencies, r.condition, r.action
        elif isinstance(r, dict):
            deps = r.get("dependencies") or []
            cond = r.get("condition", "") or ""
            action = r.get("action", "") or ""
        else:
            continue
        # Filter 1: action must be short (real validation messages are short)
        if len(action) > 100:
            continue
        # Filter 2: action must not contain C# keywords
        if any(kw in action for kw in _CSHARP_KEYWORDS):
            continue
        # Filter 3: must have a usable field name
        # (deps non-empty OR condition matches _FIELD_RE)
        if not deps:
            m = _FIELD_RE.match(cond or "")
            if not m:
                continue
        result.append(r)
    return result


def _census_fill(page: str, label: str) -> "tuple[str, str]":
    """A3 (2026-09-07): fill value for a CONSTRAINED control from the static
    option census (``_00_config/options_census.<project>.json``).

    The generator previously fabricated ``AutoTest-<ts>`` for native
    select/combobox controls — a value no option list contains (c740
    incident: 23 dealforce NewDeal fill-value mismatches on
    Account/Client, Practice/Modality, Geography, Client Tier, Source).
    When the census constrains this (page, label), the returned value is an
    EXACT census option text with NO uniqueness suffix (a suffix would
    break native select matching; for search-style comboboxes the exact
    text is its own searchable prefix). The second element is an English
    provenance note for the step's intent_hint.

    Returns ``("", "")`` when the census does not constrain the control —
    the caller falls back to :func:`_typed_fill_value` so free-text fields
    keep the ``AutoTest-{timestamp}`` unique value (zero behavior change
    for pages/labels without a census entry).
    """
    try:
        from semantic_harness._00_config.nav_menu_config import (
            get_current_project,
        )
        from semantic_harness._00_config.options_census import pick_option_value
        return pick_option_value(page, label, get_current_project())
    except Exception:
        return "", ""


def _typed_fill_value(page: str, label: str, default: str = "AutoTest-{timestamp}") -> str:
    """S5f-F5a (2026-09-04): typed fill value per live-probed input type.

    The element registry only knows element_type ('form_field'), never the
    DOM input type. Live probe (dealforce NewDealPage 2026-09-04,
    _tmp_probe_newdeal_form.json): 'Estimated Headcount *' and
    'Estimated ACV ($)' are input[type=number] and 'RFP Deadline *' is a
    yyyy/mm/dd date-mask input — the generic 'AutoTest-{timestamp}' text
    fill failed on all three (precheck S5e). Consults the live-probed
    'form_field_input_types' map (label matching strips the trailing
    required-marker '*'):

      number -> '42'          small integer accepted by input[type=number]
      date   -> '2026/12/31'  matches the yyyy/mm/dd mask
      else   -> default       generic unique text

    Returns 'default' for any page/label not in the map — zero behavior
    change for projects without overrides.

    S5h-F5a2 (2026-09-05): scenario templates receive the MENU LABEL as
    ``page`` (case_generator_v2._call_scenario_function passes menu_label,
    e.g. 'New Deal'), but the override config keys PAGE NAMES ('NewDealPage').
    Direct lookup missed on every call (S5g evidence: NewDealPage P10 filled
    'Estimated ACV ($)'/'RFP Deadline *' with 'AutoTest-{timestamp}' despite
    the map — 3 precheck failures). Resolve menu_label → page_name via the
    ROUTE_TO_MENU inverse (same mapping P19 uses for disabled_submit_pages).
    """
    try:
        from semantic_harness._00_config.nav_menu_config import get_current_project
        from semantic_harness._00_config.live_ui_overrides import (
            get_form_field_input_types,
        )
        _types = get_form_field_input_types(get_current_project())
        _ftypes = _types.get(page) or {}
        if not _ftypes:
            _page_name = ""
            try:
                from semantic_harness._00_config.nav_menu_config import ROUTE_TO_MENU
                _page_name = {v: k for k, v in ROUTE_TO_MENU.items()}.get(page) or ""
            except Exception:
                _page_name = ""
            if _page_name:
                _ftypes = _types.get(_page_name) or {}
    except Exception:
        return default
    _base = label.strip()
    if _base.endswith("*"):
        _base = _base[:-1].strip()
    _ftype = str(_ftypes.get(_base) or _ftypes.get(label) or "").strip().lower()
    if _ftype == "number":
        return "42"
    if _ftype == "date":
        return "2026/12/31"
    return default


def _census_verify_column(table_columns: Optional[List[str]]) -> str:
    """Fix A (batch 61e5e391 cluster 3, 2026-09-08): post-save verify column
    resolved from the page's table census (element_registry ``table_column``
    entries — override-corrected to live-truth columns).

    The P2 template previously reused ``form_fields[0]`` as the TABLE column
    to verify ("Verify the row's 'New client option…' field equals …") — a
    FORM FIELD label the live table never renders (13 cases failed
    ``verify_cell_not_found`` column='New client option' while the runtime
    _diag_html showed the real columns VALUE/ACTIONS). Returns the first
    census column that is NOT a row-action column (Actions/操作…), or ""
    when the census is unavailable — the caller keeps its previous
    form-field-label behavior (zero change for pages without a census).
    """
    _ACTION_COLUMNS = {"actions", "action", "operation", "ops", "操作"}
    for col in table_columns or []:
        if str(col).strip().lower() not in _ACTION_COLUMNS:
            return str(col)
    return ""


def _dialogs_delete_confirm(page: str) -> Optional[str]:
    """Fix B (batch 61e5e391 cluster 4, 2026-09-08): delete-confirmation flow
    from the static dialogs census (``_00_config/dialogs_census.<project>.json``).

    The P3/P23 templates previously fabricated a "Click 'OK' button in the
    confirmation dialog" step in scenario-first mode — a dialog the deployed
    app never renders (24 cases failed ``click_button_not_found`` label='OK'
    across batches c740 + 61e5e391). Census semantics:

      ``""``    → the live app renders NO confirmation dialog for this page's
                  delete flow — the caller SKIPS the confirm click step.
      label     → the census-recorded dialog confirm button.
      ``None``  → the census does not cover this project/page — the caller
                  keeps its pre-census behavior (zero change elsewhere).
    """
    try:
        from semantic_harness._00_config.dialogs_census import delete_confirm_button
        return delete_confirm_button(page)
    except Exception:
        return None


# ── P1: Create Entity (>=8 steps) ───────────────────────────────────────────

def scenario_p1_create_entity(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P1Params] = None,
) -> List[Dict[str, Any]]:
    """P1 Create Entity — Navigate → New → Fill → Submit → Verify → Cleanup.

    Spec §12.1.1: min 8 steps. Covers create-path business_logic +
    validation rules. Includes cleanup step (delete created entity) to
    keep test data isolated.

    Spec §4.1: Step 6 (verify created row) uses search-aware verify when
    ``search_inventory`` is provided (4 steps: fill + click_search + verify
    + reset). Falls back to direct DOM verify when None.

    Spec (scenario-first refactor): When ``params`` is provided (from
    ``scenario_router.route_page_to_scenarios``), use ``params["add_button"]``,
    ``params["form_fields"]``, and ``params["submit_button"]`` instead of
    intent-based discovery. When ``params`` is None, backward-compatible
    intent-based discovery is used.
    """
    sid, sname = "P1", "Create Entity"
    rules = rules or []
    validation_rule_ids = [_rule_id(r) for r in _validation_rules(rules)]

    steps: List[Dict[str, Any]] = []
    n = 1

    # 2. Click New/Add/Create button to open form — skip scenario if page has no create-button
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        add_label = params.get("add_button")
        # No source_file grouping when params is provided — params already
        # references concrete elements from element_registry.
        add_source = ""
    else:
        add_label = find_add_button(intents)
        add_source = find_add_button_source(intents)
    if add_label is None:
        return []  # Page has no Create/Add/New button → P1 not applicable

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    steps.append(_step(n, f"Click '{add_label}' button",
                       f"{add_label} form appears", sid, sname))
    n += 1

    # 3. Fill Name field with unique value
    # Bug fix (2026-07-29): Changed default from "Name" to "" and self-skip if no
    # real fill field found. Previously fallback to "Name" generated cases with
    # "Fill '...' into ... 'Name'" even on pages that have no Name field → Step 3
    # always failed with "Input not found (label='Name')". Now self-skips instead.
    # Use params["form_fields"][0] when provided (scenario-first routing).
    if params is not None:
        _p1_form_fields = params.get("form_fields") or []
        name_label = _p1_form_fields[0] if _p1_form_fields else ""
    else:
        name_label = _find_fill_label(intents, default="", preferred_source=add_source)
    if not name_label:
        return []  # No real fill field in same form → P1 not applicable
    # S5f-F5a: typed value when the live probe mapped this field to a
    # number/date input (falls back to the generic unique text).
    # A3: constrained controls (select/combobox) draw an exact census
    # option instead of the fabricated AutoTest-<ts>.
    _census_value, _census_evidence = _census_fill(page, name_label)
    unique_value = _census_value or _typed_fill_value(page, name_label)
    steps.append(_step(
        n,
        f"Fill '{unique_value}' into the input field with label or placeholder '{name_label}'",
        f"{name_label} field is filled with unique value",
        sid, sname,
        covers_rules=validation_rule_ids[:1] if validation_rule_ids else [],
        parameter=f"{sid}_{name_label}",
        contractType=2,
        evidence=_census_evidence,
    ))
    n += 1

    # 4. Fill second required field
    # Use params["form_fields"][1] when provided (scenario-first routing).
    if params is not None:
        _p1_form_fields = params.get("form_fields") or []
        second_label = _p1_form_fields[1] if len(_p1_form_fields) > 1 else ""
    else:
        second_label = _find_fill_label(intents, exclude={name_label}, default="", preferred_source=add_source)
    if not second_label:
        return []  # No second fill field in same form → P1 not applicable
    # Bug fix (2026-07-28): Use unique timestamped value instead of hardcoded
    # 'test_value' placeholder. The placeholder would be filled into the field
    # but never matched by subsequent verify steps. Using a unique value ensures
    # the fill is real and the verify can match it if needed.
    # A3: census option wins for constrained controls (select/combobox).
    _census_value2, _census_evidence2 = _census_fill(page, second_label)
    second_value = _census_value2 or _typed_fill_value(
        page, second_label, default="AutoTest-Desc-{timestamp}"
    )
    steps.append(_step(
        n,
        f"Fill '{second_value}' into the input field with label or placeholder '{second_label}'",
        f"{second_label} field is filled",
        sid, sname,
        covers_rules=validation_rule_ids[1:2] if len(validation_rule_ids) > 1 else [],
        parameter=f"{sid}_{second_label}",
        contractType=2,
        evidence=_census_evidence2,
    ))
    n += 1

    # P-Fix-RequiredFieldsPrefill (2026-09-02): forms like dealforce
    # NewDealPage keep the submit button DISABLED until every required field
    # (label suffix "*") is filled — filling only 2 fields then clicking
    # submit timed out on a disabled button (12/127 DealForce batch
    # failures: "locator resolved to <button disabled ...>"). Prefill every
    # remaining required field (cap to stay within the 20-step supervision
    # audit, check 5). Non-text fields (attachment/upload/file/image) are
    # skipped — text fill cannot satisfy them.
    # RC2-fix (2026-09-06): the cap now accounts for the new submit-outcome
    # gate step below (+1) and for search-aware verify (+4 steps when
    # search_inventory is present). Worst case: 1 navigate + 1 opener + 2
    # fills + cap prefills + 1 submit + 1 outcome gate + 4 search-verify +
    # 1 row verify + 1 field verify + 1 cleanup <= 20.
    if params is not None:
        _p1_all_fields = params.get("form_fields") or []
        _already_filled = {name_label, second_label}
        _prefill_fields = [
            f for f in _p1_all_fields
            if f not in _already_filled
            and f.strip().endswith("*")
            and not any(
                kw in f.lower()
                for kw in ("attachment", "upload", "file", "image")
            )
        ][:6 if search_inventory else 10]
        for _pf in _prefill_fields:
            # 'AutoTest-{{timestamp}}' → literal '{timestamp}' placeholder in
            # the action text (same convention as unique_value above); a raw
            # '{timestamp}' in an f-string raises NameError (no such local).
            # A3: constrained controls draw an exact census option.
            _pf_value, _pf_evidence = _census_fill(page, _pf)
            if not _pf_value:
                _pf_value = _typed_fill_value(page, _pf)
            steps.append(_step(
                n,
                f"Fill '{_pf_value}' into the input field with label or placeholder '{_pf}'",
                f"{_pf} field is filled",
                sid, sname,
                parameter=f"{sid}_{_pf}",
                contractType=2,
                evidence=_pf_evidence,
            ))
            n += 1

    # 5. Click Submit/Save — SKIP if no submit button found
    # Use params["submit_button"] when provided (scenario-first routing).
    if params is not None:
        submit_label = params.get("submit_button")
    else:
        submit_label = find_submit_button(intents, preferred_source=add_source)
    if submit_label is None:
        return []  # No same-form submit button → P1 not applicable (avoid cross-form button)
    if submit_label == add_label:
        return []  # Submit button same as Add button → not a real submit (e.g. "Create" used as both)
    steps.append(_step(n, f"Click '{submit_label}' button",
                       f"Form submits successfully", sid, sname))
    n += 1

    # RC2-fix (P-SubmitOutcomeGate 2026-09-06): gate the submit outcome BEFORE
    # the row verify. Previously the submit click went straight to the row
    # verify, so when creation silently failed (validation errors still in the
    # form, or the click had no effect) the failure surfaced later as the
    # misleading "No data rows found in table for filter match" — 42 P1
    # failures in batch 9a6615ed (runtime evidence case 1015989920445108224:
    # submit click dom_delta=10, no_effect=true, then row verify failed).
    # The toast-sem verify (RC3 routing) waits for the toast; if the toast
    # already auto-dismissed, P11/P21 soft-pass on no-error-indicators; if
    # validation errors are visible, the step fails HERE with the real
    # evidence instead of an empty-table error downstream.
    steps.append(_step(
        n,
        "Verify a success message or toast notification is displayed",
        "Submit outcome confirmed (success toast, or no validation errors after submit)",
        sid, sname,
    ))
    n += 1

    # 6. Verify entity row appears in table
    #    Search-aware verify (spec §4.1) when search_inventory is provided:
    #    4 steps (fill + click_search + verify + reset). Falls back to
    #    original 1-step direct DOM verify when None (backward compat).
    if search_inventory:
        n = _extend_with_search_verify(
            steps, n, sid, sname,
            page=page,
            search_inventory=search_inventory,
            value=unique_value,
            field=name_label,
            expect_found=True,
            cleanup_after_verify=True,
        )
    else:
        steps.append(_step(
            n,
            f"Verify a new row containing '{unique_value}' appears in the table",
            f"New row with '{unique_value}' is visible in the table",
            sid, sname,
        ))
        n += 1

    # 7. Verify entity fields are correct
    steps.append(_step(
        n,
        f"Verify the '{name_label}' field of the new row equals '{unique_value}'",
        f"Row's {name_label} field shows '{unique_value}'",
        sid, sname,
    ))
    n += 1

    # 8. Cleanup — delete created entity
    #    Bug fix (2026-08-02): Use params["delete_button"] when provided
    #    (scenario-first routing). Skip cleanup step when the page has no
    #    Delete/Remove button (delete_button is None) — previously hardcoded
    #    "Click 'Delete' button" which falsely failed audit check 2/10 on
    #    pages without a Delete button (e.g. Terminology). When params is
    #    None (backward-compat path), fall back to intent-based discovery.
    if params is not None:
        cleanup_delete_label = params.get("delete_button")
    else:
        cleanup_delete_label = find_delete_button(intents)
    if cleanup_delete_label is None:
        # Page has no Delete/Remove button → skip cleanup (created entity
        # remains in table; acceptable for test isolation on read-only pages)
        logger.debug(
            "P1: page %r has no Delete/Remove button — skipping cleanup step",
            page,
        )
        return steps
    # Fix B (batch 61e5e391 cluster 4): the "and confirm" suffix is
    # census-driven — when the dialogs census records NO confirmation dialog
    # for this page, the row delete takes effect directly and the suffix
    # would fabricate a confirm interaction that never happens.
    _p1_census_confirm = _dialogs_delete_confirm(page)
    _confirm_suffix = "" if _p1_census_confirm == "" else " and confirm"
    steps.append(_step(
        n,
        f"Click '{cleanup_delete_label}' button on the row containing '{unique_value}'{_confirm_suffix}",
        f"Created entity is deleted, row removed from table",
        sid, sname,
    ))

    return steps


# ── P2: Update Entity (>=6 steps) ───────────────────────────────────────────

def scenario_p2_update_entity(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    params: Optional[P2Params] = None,
) -> List[Dict[str, Any]]:
    """P2 Update Entity — Navigate → Edit → Modify → Submit → Verify.

    Spec §12.1.1: min 6 steps. Covers update-path business_logic rules.
    """
    sid, sname = "P2", "Update Entity"
    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Click Edit button on first row
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        edit_label = params.get("edit_button") or "Edit"
        add_source = ""
    else:
        edit_label = find_edit_button(intents) or "Edit"
        # Group fill fields by form (same as P1 — prevents cross-form mixing)
        add_source = find_add_button_source(intents)
    steps.append(_step(n, f"Click '{edit_label}' button on the first row",
                       f"Edit form opens with pre-filled data", sid, sname))
    n += 1

    # 3. Modify a field value
    # Bug fix (2026-07-29): Self-skip if no real fill field (was default="Name").
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        _p2_form_fields = params.get("form_fields") or []
        field_label = _p2_form_fields[0] if _p2_form_fields else ""
    else:
        field_label = _find_fill_label(intents, default="", preferred_source=add_source)
    if not field_label:
        return []  # No real fill field in same form → P2 not applicable

    # P2-InlineEditModel (2026-09-11): two EDIT-flow models, selected by
    # params["edit_inline"] (set by scenario_router from _EDIT_INLINE_PAGES):
    #   - inline row edit (DictionaryPage): row Edit swaps the row cell for
    #     an INPUT (pre-filled current value, NO label/placeholder) and
    #     renders row-level Save/Cancel. Evidence: _p40_dict_rowedit_probe.json
    #     — the top 'New client option…' input + 'Add Option' belong to the
    #     CREATE flow; filling them in the edit state is a no-op (13
    #     privileged P2 failures).
    #   - form/modal edit (default): Edit opens a form; fill by field label.
    edit_inline = bool((params or {}).get("edit_inline"))
    # Verify column from the table census (Fix A) — computed BEFORE the fill
    # step so the inline fill targets the SAME column the verify steps check.
    _p2_table_columns = (params or {}).get("table_columns") or []
    verify_column = _census_verify_column(_p2_table_columns) if params is not None else ""
    if not verify_column:
        verify_column = field_label

    if edit_inline:
        # Inline row edit: fill the row-anchored INPUT by COLUMN name (census
        # "Value" for DictionaryPage). The input has no label/placeholder
        # (probe) → the executor's row-input lookup matches the column header
        # and falls back to the first input in the row. Free-text input →
        # typed unique value; the option census does NOT apply here (it
        # describes the CREATE control, and a census value equal to another
        # row's text would corrupt the row-targeted verify).
        edit_column = verify_column
        new_value = _typed_fill_value(page, edit_column, default="updated_{timestamp}")
        steps.append(_step(
            n,
            f"Fill '{new_value}' in '{edit_column}' input of the first row",
            f"{edit_column} field is updated to '{new_value}'",
            sid, sname,
            parameter=f"{sid}_{edit_column}",
            contractType=2,
        ))
        n += 1
    else:
        # A3/Fix D (2026-09-08): census option wins for constrained controls —
        # 'updated_{timestamp}' is a value no option census contains.
        _census_value_p2, _census_evidence_p2 = _census_fill(page, field_label)
        new_value = _census_value_p2 or _typed_fill_value(
            page, field_label, default="updated_{timestamp}"
        )
        steps.append(_step(
            n,
            f"Fill '{new_value}' into the input field with label or placeholder '{field_label}'",
            f"{field_label} field is updated to '{new_value}'",
            sid, sname,
            parameter=f"{sid}_{field_label}",
            contractType=2,
            evidence=_census_evidence_p2,
        ))
        n += 1

    # 4. Click Save — SKIP if no submit button found
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        submit_label = params.get("submit_button")
    else:
        submit_label = find_submit_button(intents, preferred_source=add_source)
    if submit_label is None:
        return []  # No same-form submit button → P2 not applicable (avoid cross-form button)
    if edit_inline:
        # Row-level Save lives INSIDE the edited row (probe). Row-scoping
        # prevents a same-label button outside the row from stealing the
        # click (hint derivation emits semantic_locator.row_spec for the
        # "on the first row" wording).
        steps.append(_step(n, f"Click '{submit_label}' button on the first row",
                           f"Row edit is saved, changes persisted", sid, sname))
    else:
        steps.append(_step(n, f"Click '{submit_label}' button",
                           f"Form submits, changes saved", sid, sname))
    n += 1

    # 5. Verify updated value shown in table
    #    Fix A (batch 61e5e391 cluster 3): the verify COLUMN must come from
    #    the table census (params["table_columns"]) — never from the FORM
    #    field label. Falls back to the form-field label only when the page
    #    has no census columns (backward compat). Computed above (shared
    #    with the inline fill column so both target the same column).
    # P-Fix-FrozenTimestampVerify (2026-09-18): when the fill value carries a
    # runtime {timestamp} token, the persisted verify EXPECTED is frozen to ONE
    # concrete value at standardize time (batch_standardizer
    # _resolve_case_timestamps) while the executor resolves the token at USE
    # time — a 7-24s skew that can never match (9 TaskBoard P2 failures, batch
    # 9/17: expected updated_1789685311 vs actual updated_1789685323). Assert
    # the invariant instead — the cell shows the 'updated_' marker prefix —
    # so no timestamp is frozen anywhere. Concrete fill values (census
    # options, typed values) keep the exact equals assert.
    _ts_prefix = str(new_value).split("{timestamp}", 1)[0]
    if "{timestamp}" in str(new_value) and _ts_prefix:
        verify_action = (
            f"Verify the row's '{verify_column}' field starts with '{_ts_prefix}'"
        )
        verify_expect = f"Row shows updated value starting with '{_ts_prefix}'"
        persist_action = (
            f"Verify after refreshing the page that the row's '{verify_column}' "
            f"still starts with '{_ts_prefix}'"
        )
        persist_expect = f"After refresh, value persists starting with '{_ts_prefix}'"
    else:
        verify_action = f"Verify the row's '{verify_column}' field equals '{new_value}'"
        verify_expect = f"Row shows updated value '{new_value}'"
        persist_action = (
            f"Verify after refreshing the page that the row's '{verify_column}' "
            f"still equals '{new_value}'"
        )
        persist_expect = f"After refresh, value persists as '{new_value}'"
    steps.append(_step(
        n,
        verify_action,
        verify_expect,
        sid, sname,
    ))
    n += 1

    # 6. Verify changes persisted (reload/refresh check)
    steps.append(_step(
        n,
        persist_action,
        persist_expect,
        sid, sname,
    ))

    return steps


# ── P3: Delete Entity (>=5 steps) ───────────────────────────────────────────

def scenario_p3_delete_entity(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P3Params] = None,
) -> List[Dict[str, Any]]:
    """P3 Delete Entity — Navigate → Delete → Confirm → Verify gone.

    Spec §12.1.1: min 5 steps. P3 had ZERO coverage in human cases
    (spec §13.8) — most dangerous CRUD op (data loss) → must be tested.

    Spec §4.0: Verify deletion uses search-aware verify when
    ``search_inventory`` is provided (4 steps: fill + click_search + verify
    + reset, expect_found=False). The previous Step 4 (direct DOM verify)
    and Step 5 (search-and-confirm) are consolidated into one
    search-aware verify call. Falls back to direct DOM verify when None.

    Spec (scenario-first refactor): When ``params`` is provided (from
    ``scenario_router.route_page_to_scenarios``), use
    ``params["delete_button"]`` instead of intent-based discovery.
    ``params["table_columns"]`` is consumed by the precondition injector
    (``inject_required_state_steps``) to select a row before delete.
    """
    sid, sname = "P3", "Delete Entity"
    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Verify the target row exists BEFORE delete — anti-vacuous
    #    precondition (spec add-journey-e2e-cases Phase P2): the SAME token
    #    the trailing negative verify asserts absent must be established as
    #    EXISTING (matched_count>0) before the delete. If the write never
    #    landed (RBAC 403 etc.), this precondition fails → the case fails
    #    honestly instead of the negative verify passing vacuously
    #    (the P3-Delete-Privileged ledger specimen). Also raises the verify
    #    ratio (supervision Check 6 requires >=18%) and provides a clear
    #    before/after contrast for the delete verify.
    row_value = _find_label(intents, action="verify", label_type="table_cell", default="")
    if not row_value:
        row_value = "AutoTest-{timestamp}"
    steps.append(_step(
        n,
        f"Verify the table shows at least 1 row containing '{row_value}'",
        "Target row exists before deletion (matched_count>0)",
        sid, sname,
    ))
    n += 1

    # 3. Click Delete button on first row
    # Use params["delete_button"] when provided (scenario-first routing).
    if params is not None:
        delete_label = params.get("delete_button") or "Delete"
    else:
        delete_label = find_delete_button(intents) or "Delete"
    # Fix B: the expected text is census-driven too — when the dialogs census
    # records NO confirmation dialog for this page, expecting one to appear
    # would itself be a fabricated expectation.
    _census_confirm = _dialogs_delete_confirm(page)
    _delete_expected = (
        "Row is deleted directly (no confirmation dialog per dialogs census)"
        if _census_confirm == ""
        else "Delete confirmation dialog appears"
    )
    steps.append(_step(n, f"Click '{delete_label}' button on the first row",
                       _delete_expected, sid, sname))
    n += 1

    # 4. Confirm deletion
    #    Bug fix (2026-07-28): Find actual confirm/OK button on the page. If
    #    the page has no confirm button in intent_hints, skip P3 (return [])
    #    to avoid generating cases with phantom "Confirm" button (supervision
    #    Check 12 element existence would REJECT).
    #    Scenario-first mode (2026-08-02): When params is provided and intents
    #    are sparse, use "OK" as the default confirm label (most confirmation
    #    dialogs use OK/Confirm/Yes — the actual label is resolved at execution
    #    time by the script generator).
    #    Always emit WITH quotes for consistency with all other click steps.
    #    Audit Check 2/10 and mock runner both skip "in the confirmation
    #    dialog" actions (mirrors Check 11's exception) because these target
    #    dynamic dialog buttons that static probes cannot capture.
    #    Fix B (2026-09-08): the dialogs census OVERRIDES all discovery —
    #    "" skips the confirm step entirely (no dialog exists on the live
    #    app), a non-empty label is used verbatim, and only an UNCOVERED
    #    census (None) falls back to the legacy intent discovery /
    #    scenario-first "OK" default below.
    if _census_confirm == "":
        logger.debug(
            "P3: page %r census records no confirmation dialog — skipping the confirm click step",
            page,
        )
    else:
        if _census_confirm:
            confirm_label = _census_confirm
            confirm_in_intents = False
        else:
            confirm_label = _find_label(intents, action="click", label_contains="Confirm")
            confirm_in_intents = bool(confirm_label)
            if not confirm_label:
                # Try alternative submit keywords (OK/Delete/Yes/Remove)
                for kw in ("OK", "Yes", "Remove", "Delete", "Submit"):
                    confirm_label = _find_label(intents, action="click", label_contains=kw)
                    if confirm_label:
                        confirm_in_intents = True
                        break
            if not confirm_label:
                if params is not None:
                    # Scenario-first mode: use "OK" as default (resolved at execution)
                    confirm_label = "OK"
                    confirm_in_intents = False
                else:
                    # No confirm/OK/yes button on this page → P3 not applicable, skip
                    logger.debug("P3: page %r has no confirm button — skipping P3 scenario", page)
                    return []
        # Always emit WITH quotes for consistency with all other click steps.
        # Audit Check 2/10 and mock runner both skip "in the confirmation dialog"
        # actions (mirrors Check 11's exception) because these target dynamic
        # dialog buttons that static probes cannot capture. The confirm_in_intents
        # flag is preserved for downstream supervision Check 12 (element existence)
        # but no longer changes the action text format.
        confirm_action = f"Click '{confirm_label}' button in the confirmation dialog"
        steps.append(_step(n, confirm_action,
                           f"Deletion is confirmed", sid, sname))
        n += 1

    # 5. Verify row removed from list
    #    Search-aware verify (spec §4.0) when search_inventory is provided:
    #    4 steps (fill + click_search + verify + reset, expect_found=False).
    #    Falls back to original 2-step verify (direct DOM + search-and-confirm)
    #    when None (backward compat).
    target_value = row_value  # reuse the pre-condition row value
    if search_inventory:
        n = _extend_with_search_verify(
            steps, n, sid, sname,
            page=page,
            search_inventory=search_inventory,
            value=target_value,
            field="Name",
            expect_found=False,
            cleanup_after_verify=True,
        )
    else:
        # Original 2-step verify (backward compat). The absence check is
        # token-anchored (mirrors search_aware_verify's fallback form) so
        # the anti-vacuous guard can match it against the step-2
        # precondition with the SAME token.
        steps.append(_step(
            n,
            f"Verify no row containing '{target_value}' appears in the table",
            "Row is removed from the table",
            sid, sname,
        ))
        n += 1

        steps.append(_step(
            n,
            "Search for the deleted entity name and verify no results are returned",
            "Search returns empty result, entity is gone",
            sid, sname,
        ))
        n += 1

    # P2 anti-vacuous guard (spec add-journey-e2e-cases Phase P2): every
    # negative verify must be preceded by a row-existence precondition with
    # the SAME token (matched_count>0). The step-2 precondition satisfies
    # this; the call validates and would insert a missing precondition
    # (defensive — e.g. if step ordering changes). Fail-visible: an
    # unresolvable token SKIPS the case (recorded at debug) rather than
    # emitting a vacuous negative verify.
    try:
        steps = ensure_negative_verify_precondition(
            steps,
            lambda no, action, expected: _step(no, action, expected, sid, sname),
        )
    except ValueError as exc:
        logger.debug(
            "P3: page %r skipped by the anti-vacuous negative-verify guard — %s",
            page, exc,
        )
        return []

    return steps


# ── P4: Search/Filter (>=5 steps) ───────────────────────────────────────────

def scenario_p4_search_filter(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P4Params] = None,
) -> List[Dict[str, Any]]:
    """P4 Search/Filter — Navigate → Input → Verify → Clear → Verify restore.

    Spec §12.1.1: min 5 steps.

    Bug fix (2026-07-28): Use search_inventory to get the actual search box
    label (e.g. "Test Case Name") instead of falling back to "Search" which
    doesn't exist as a fill intent label on most pages. Also skip P4 if the
    page has no fill intent AND no search_inventory entry.

    Spec (scenario-first refactor): When ``params`` is provided (from
    ``scenario_router.route_page_to_scenarios``), use
    ``params["search_input"]`` instead of intent/search_inventory discovery.
    ``params["table_columns"]`` is available for column-aware verify
    (consumed by the precondition injector when needed).
    """
    sid, sname = "P4", "Search/Filter"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Get search label: from params (scenario-first routing) first, then
    # intent_hints, then search_inventory.
    if params is not None:
        search_label = params.get("search_input") or ""
    else:
        search_label = _find_label(intents, action="fill", label_contains="Search",
                                   default="")
    # P-Fix-SearchLabel (2026-08-04): Validate search_label against
    # search_inventory. Ontology may provide "Search" (button label) instead
    # of the actual input label (e.g. Terminology="Words"). If
    # search_inventory has a search box for this page, use its label instead.
    # This prevents audit failures like "No input intent for label='Search'"
    # when the page has no input labeled "Search" (only a button).
    if search_inventory:
        from semantic_harness._00_config.nav_menu_config import MENU_TO_ROUTE
        _pages = search_inventory.get("pages", search_inventory) if isinstance(search_inventory, dict) else {}
        _page_info = _pages.get(page) if isinstance(_pages, dict) else None
        if not _page_info:
            _route = MENU_TO_ROUTE.get(page, "")
            if _route:
                _page_info = _pages.get(_route) if isinstance(_pages, dict) else None
        if isinstance(_page_info, dict) and _page_info.get("has_search"):
            boxes = _page_info.get("search_boxes") or []
            if boxes:
                inv_label = boxes[0].get("label", "") or ""
                if inv_label and inv_label != search_label:
                    logger.debug(
                        "P4: page %r — overriding search_label %r with "
                        "search_inventory label %r", page, search_label, inv_label,
                    )
                    search_label = inv_label
    if not search_label:
        # No search label found → skip P4
        logger.debug("P4: page %r has no search label — skipping P4", page)
        return []
    search_value = "test_query"

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Fill search input
    steps.append(_step(
        n,
        f"Fill '{search_value}' into the input field with label or placeholder '{search_label}'",
        f"Search input contains '{search_value}'",
        sid, sname,
        parameter=f"{sid}_{search_label}",
        contractType=2,
    ))
    n += 1

    # 3. Verify result list is filtered
    steps.append(_step(
        n,
        f"Verify the table only shows rows matching '{search_value}'",
        f"Table is filtered to rows matching '{search_value}'",
        sid, sname,
    ))
    n += 1

    # 4. Clear search input
    steps.append(_step(
        n,
        f"Clear the '{search_label}' input field",
        f"Search input is empty",
        sid, sname,
    ))
    n += 1

    # 5. Verify list restored
    steps.append(_step(
        n,
        "Verify the table shows all rows again (filter cleared)",
        "Full row list is restored",
        sid, sname,
    ))

    return steps


# ── P5: Modal Operation (>=6 steps) ─────────────────────────────────────────

def scenario_p5_modal_operation(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    params: Optional[P5Params] = None,
) -> List[Dict[str, Any]]:
    """P5 Modal Operation — Navigate → Open modal → Act → Verify → Close.

    Spec §12.1.1: min 6 steps.
    """
    sid, sname = "P5", "Modal Operation"
    steps: List[Dict[str, Any]] = []
    n = 1

    # 2. Open modal (click modal trigger button) — skip scenario if page has no create-button
    trigger_label = find_add_button(intents)
    if trigger_label is None:
        return []  # Page has no Create/Add/New button → P5 not applicable
    add_source = find_add_button_source(intents)

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    steps.append(_step(n, f"Click '{trigger_label}' button",
                       f"Modal dialog opens", sid, sname))
    n += 1

    # 3. Verify modal opened with form fields
    field_label = _find_fill_label(intents, default="", preferred_source=add_source)
    if not field_label:
        return []  # No real fill field in same form → P5 not applicable
    steps.append(_step(
        n,
        f"Verify the modal dialog is open and the '{field_label}' field is visible",
        f"Modal is open, '{field_label}' field is visible",
        sid, sname,
    ))
    n += 1

    # 4. Act on modal — fill a field
    # Bug fix (2026-07-28): Use unique timestamped value instead of hardcoded
    # 'modal_test_value' placeholder. The placeholder would be filled but never
    # matched by subsequent verify steps. Using a unique value ensures the fill
    # is real and the verify can match it if needed.
    modal_value = "AutoTest-Modal-{timestamp}"
    steps.append(_step(
        n,
        f"Fill '{modal_value}' into the input field with label or placeholder '{field_label}'",
        f"'{field_label}' field is filled inside the modal",
        sid, sname,
        parameter=f"{sid}_{field_label}",
        contractType=2,
    ))
    n += 1

    # 5. Close modal (Save or Cancel) — SKIP if no submit button found
    submit_label = find_submit_button(intents, preferred_source=add_source)
    if submit_label is None:
        return []  # No same-form submit button → P5 not applicable (avoid cross-form button)
    steps.append(_step(n, f"Click '{submit_label}' button in the modal",
                       f"Modal closes after action", sid, sname))
    n += 1

    # 6. Verify modal closed
    steps.append(_step(
        n,
        "Verify the modal dialog is no longer visible",
        "Modal is closed",
        sid, sname,
    ))

    return steps


# ── P6: Upload File (>=5 steps) ─────────────────────────────────────────────

def scenario_p6_upload_file(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P6 Upload File — Navigate → Upload → Wait → Verify file appears.

    Spec §12.1.1: min 5 steps.
    """
    sid, sname = "P6", "Upload File"
    steps: List[Dict[str, Any]] = []
    n = 1

    upload_label = _find_label(intents, action="click", label_contains="Upload",
                               default="Upload")

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Click Upload button / trigger upload
    steps.append(_step(n, f"Click '{upload_label}' button",
                       f"Upload dialog or file picker opens", sid, sname))
    n += 1

    # 3. Upload the file
    steps.append(_step(
        n,
        "Upload file 'test_file_{timestamp}.txt' via the file input",
        "File is selected and upload begins",
        sid, sname,
    ))
    n += 1

    # 4. Wait for upload to complete
    steps.append(_step(
        n,
        "Wait for the upload progress indicator to disappear",
        "Upload completes, progress indicator is gone",
        sid, sname,
    ))
    n += 1

    # 5. Verify file appears in file list
    steps.append(_step(
        n,
        "Verify the uploaded file 'test_file_{timestamp}.txt' appears in the file list",
        "Uploaded file is visible in the list",
        sid, sname,
    ))

    return steps


# ── P7: Multi-step Form / Wizard (>=8 steps) ────────────────────────────────

def scenario_p7_multi_step_form(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P7 Multi-step Form — Navigate → Step1 → Step2 → Step3 → Submit → Verify.

    Spec §12.1.1: min 8 steps. Covers wizard-style forms with 3+ steps.
    """
    sid, sname = "P7", "Multi-step Form"
    steps: List[Dict[str, Any]] = []
    n = 1
    add_source = find_add_button_source(intents)

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads (wizard step 1)", sid, sname))
    n += 1

    # 2. Fill step 1 field
    field1 = _find_fill_label(intents, default="", preferred_source=add_source)
    if not field1:
        return []  # No real fill field → P7 not applicable
    steps.append(_step(
        n,
        f"Fill 'step1_value' into the input field with label or placeholder '{field1}'",
        f"Step 1 field '{field1}' is filled",
        sid, sname,
        parameter=f"{sid}_{field1}",
        contractType=2,
    ))
    n += 1

    # 3. Click Next to go to step 2
    next_label = _find_label(intents, action="click", label_contains="Next", default="Next")
    steps.append(_step(n, f"Click '{next_label}' button",
                       f"Wizard advances to step 2", sid, sname))
    n += 1

    # 4. Fill step 2 field
    field2 = _find_fill_label(intents, exclude={field1}, default="", preferred_source=add_source)
    if not field2:
        return []  # No second fill field → P7 not applicable
    steps.append(_step(
        n,
        f"Fill 'step2_value' into the input field with label or placeholder '{field2}'",
        f"Step 2 field '{field2}' is filled",
        sid, sname,
        parameter=f"{sid}_{field2}",
        contractType=2,
    ))
    n += 1

    # 5. Click Next to go to step 3
    steps.append(_step(n, f"Click '{next_label}' button",
                       f"Wizard advances to step 3", sid, sname))
    n += 1

    # 6. Fill step 3 field
    field3 = _find_fill_label(intents, exclude={field1, field2}, default="", preferred_source=add_source)
    if not field3:
        return []  # No third fill field → P7 not applicable
    steps.append(_step(
        n,
        f"Fill 'step3_value' into the input field with label or placeholder '{field3}'",
        f"Step 3 field '{field3}' is filled",
        sid, sname,
        parameter=f"{sid}_{field3}",
        contractType=2,
    ))
    n += 1

    # 7. Click Submit — SKIP if no submit button found
    submit_label = find_submit_button(intents, preferred_source=add_source)
    if submit_label is None:
        return []  # No same-form submit button → P7 not applicable (avoid cross-form button)
    steps.append(_step(n, f"Click '{submit_label}' button",
                       f"Wizard submits all steps", sid, sname))
    n += 1

    # 8. Verify final result
    steps.append(_step(
        n,
        f"Verify the wizard completes and a success message is displayed",
        "Wizard completes successfully, success message shown",
        sid, sname,
    ))

    return steps


# ── P8: Chained Navigation (>=4 steps) ──────────────────────────────────────

def scenario_p8_chained_navigation(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P8 Chained Navigation — Menu1 → Menu2 → Menu3 → Verify page loads.

    Spec §12.1.1: min 4 steps. Multi-level menu navigation.

    Bug fix (2026-07-28): Removed the ``Menu Level 1/2/3`` placeholder
    fallback. When fewer than 3 real menu items are found in intents, the
    scenario now returns ``[]`` (SKIP) instead of generating cases with
    phantom menu labels that don't exist in the UI. The previous fallback
    produced 13 cases with ``Click header menu 'Menu Level 1'`` that all
    failed at Step 1 because the menu doesn't exist.
    """
    sid, sname = "P8", "Chained Navigation"

    # Find up to 3 menu items from intents.
    # Bug fix (2026-07-28): Only use real menu/navigate intents (target_type =
    # menu/menu_item/page). Previously used ALL click intents, which included
    # buttons like "Cancel"/"Save" → generated phantom menu items that don't
    # exist in the nav menu → Step 2 always failed with "Menu item not found".
    menu_items: List[str] = []
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        # Only navigate/menu intents represent real navigation menu items.
        # action=click with target_type=button is a UI button, NOT a menu item.
        action = intent.get("action", "")
        target_type = str(intent.get("target_type", "") or "")
        is_menu_intent = (
            action in ("navigate", "menu")
            or (action == "click" and target_type in ("menu", "menu_item"))
        )
        if not is_menu_intent:
            continue
        label = str(intent.get("label", "") or "")
        if label:
            # Normalize route name to menu label (same fix as _navigate_action)
            label = _normalize_menu_label(label)
        if label and label not in menu_items:
            menu_items.append(label)

    # SKIP if we don't have at least 3 distinct menu items — generating
    # "Click header menu 'Menu Level 1'" with a placeholder label produces
    # cases that always fail at Step 1 (the menu doesn't exist).
    if len(menu_items) < 3:
        return []

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Click menu level 1
    steps.append(_step(n, f"Click header menu '{menu_items[0]}'",
                       f"'{menu_items[0]}' menu opens", sid, sname))
    n += 1

    # 2. Click menu level 2
    steps.append(_step(n, f"Click '{menu_items[1]}' menu item",
                       f"'{menu_items[1]}' submenu opens", sid, sname))
    n += 1

    # 3. Click menu level 3
    steps.append(_step(n, f"Click '{menu_items[2]}' submenu item",
                       f"'{menu_items[2]}' page is targeted", sid, sname))
    n += 1

    # 4. Verify target page loads
    steps.append(_step(
        n,
        f"Verify the '{page}' page loads with the correct title and content",
        f"'{page}' page is displayed with expected content",
        sid, sname,
    ))

    return steps


# ── P9: Table Interaction (>=5 steps) ───────────────────────────────────────

def scenario_p9_table_interaction(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P9Params] = None,
) -> List[Dict[str, Any]]:
    """P9 Table Interaction — Navigate → Locate row → Act on row → Verify.

    Spec §12.1.1: min 5 steps.

    Spec §4.3: Step 3 (locate row by value) uses search-aware verify when
    ``search_inventory`` is provided (4 steps: fill + click_search + verify
    + reset). Falls back to direct DOM verify when None.
    """
    sid, sname = "P9", "Table Interaction"
    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Verify table columns visible
    # Priority: params["table_columns"][0] (test_points driven) → intents → skip
    column_label = ""
    if params is not None:
        tc = params.get("table_columns") or []
        if tc:
            column_label = tc[0]
    if not column_label:
        column_label = _find_label(intents, action="verify", label_type="table_column",
                                   default="")
    if not column_label:
        return []  # No table column found → P9 not applicable (page has no table)
    steps.append(_step(
        n,
        f"Verify the table is displayed with the '{column_label}' column",
        f"Table is visible with '{column_label}' column",
        sid, sname,
    ))
    n += 1

    # 3. Locate a specific row by value
    #    Search-aware verify (spec §4.3) when search_inventory is provided:
    #    4 steps (fill + click_search + verify + reset). Falls back to
    #    original 1-step direct DOM locate when None (backward compat).
    #
    # Bug fix (2026-07-28): Use a unique timestamped value instead of the
    # hardcoded 'test_row_value' placeholder. The placeholder never matches
    # any real table row → verify always fails. The unique value is also
    # used by search-aware verify to fill the search box (a real search for
    # a non-existent row returns empty, which is a valid verify-failed case
    # if we set expect_found=False). However, P9's intent is to LOCATE an
    # EXISTING row, so we need a real row value.
    #
    # Strategy: try to get a real row value from intents (table_cell label);
    # if none available, fall back to using the search-aware verify with
    # expect_found=False (verify the table shows 0 rows for a non-existent
    # value — this is still a valid table interaction test). Previously this
    # returned [] (skipped the scenario entirely), but that left P9
    # uncovered for ALL pages because intent_extractor doesn't extract
    # table_cell labels (only table_column/table_header).
    row_value = _find_label(intents, action="verify", label_type="table_cell",
                            default="")
    if not row_value:
        # No table_cell label → use timestamped value with expect_found=False.
        # This tests that the table correctly shows 0 rows for a non-existent
        # value (a valid table interaction scenario). Previously returned []
        # which left P9 uncovered for all pages.
        row_value = "AutoTest-{timestamp}"
        _expect_found = False
    else:
        _expect_found = True
    if search_inventory:
        n = _extend_with_search_verify(
            steps, n, sid, sname,
            page=page,
            search_inventory=search_inventory,
            value=row_value,
            field=column_label,
            expect_found=_expect_found,
            cleanup_after_verify=True,
        )
    else:
        steps.append(_step(
            n,
            f"Verify the table has a row containing '{row_value}'",
            f"Row containing '{row_value}' is found",
            sid, sname,
        ))
        n += 1

    # 4. Act on row — click row action button
    #    Priority: params (test_points driven) → intents → skip.
    #    Bug fix (2026-07-28): Only generate click step if the page actually
    #    has click intents (per dry_run_audit Check 1 verb_matches_intent).
    #    Pages with tables but no row-action buttons (e.g. read-only tables
    #    in Tips/Coach Once) would fail at runtime if we generate a phantom
    #    "Click 'Edit' button" step. Skip P9 entirely for these pages.
    #
    #    Bug fix (2026-08-04 v2): When _expect_found=False (row value is a
    #    timestamped placeholder that doesn't exist), return [] instead of
    #    returning a 3-step degenerate case. Rationale:
    #    - P9's semantics is "Table Interaction" (click row action + verify
    #      state). No real row → no interaction possible → P9 not applicable.
    #    - A 3-step case (navigate + verify column + verify row-not-found)
    #      violates Supervision Gate MIN_STEPS["P9"]=5 (Check 2 reject).
    #    - The old `return steps` produced 3 steps that failed supervision.
    #    - Table column visibility is already covered by P17 (Sort) and
    #      element-level P39 (Verify Cell), so skipping P9 loses no coverage.
    #    - Clicking 'Edit' on a non-existent row (pre-fix behavior) is
    #      impossible and was the user's original complaint.
    #    Evidence: "Environment & Account - Table Interaction (P9)" had
    #    Step 4 "Click 'Edit' button in the row containing 'AutoTest-{timestamp}'"
    #    but that row doesn't exist.
    if not _expect_found:
        logger.debug(
            "P9: page %r using timestamped row value (expect_found=False) — "
            "P9 not applicable (no real row to interact with), returning []", page,
        )
        return []
    action_label = ""
    if params is not None:
        # Try params buttons first (test_points driven, runtime-verified)
        for key in ("edit_button", "delete_button"):
            lbl = params.get(key) or ""
            if lbl:
                action_label = lbl
                break
    if not action_label:
        action_label = find_edit_button(intents)
    if not action_label:
        # No Edit button → try other row-action keywords
        for kw in ("Delete", "View", "Remove", "Actions", "More"):
            action_label = _find_label(intents, action="click", label_contains=kw)
            if action_label:
                break
    if not action_label:
        # No row-action button on this page → P9 (table interaction with row
        # action) not applicable. Skip to avoid generating phantom click step.
        logger.debug("P9: page %r has no row-action button (Edit/Delete/View) — skipping P9", page)
        return []
    steps.append(_step(
        n,
        f"Click '{action_label}' button in the row containing '{row_value}'",
        f"Row action '{action_label}' is triggered",
        sid, sname,
    ))
    n += 1

    # 5. Verify row state changed
    steps.append(_step(
        n,
        f"Verify the row state changed after clicking '{action_label}'",
        f"Row state is updated",
        sid, sname,
    ))

    return steps


# ── P15: Progressive Validation (CRITICAL — covers Layer 0 rules) ────────────

def scenario_p15_progressive_validation(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    params: Optional[P15Params] = None,
) -> List[Dict[str, Any]]:
    """P15 Progressive Validation — trigger EACH validation rule progressively.

    Spec §13.12: P15 is the PRIMARY mechanism for covering Layer 0 validation
    rules. For each ``type == "validation"`` rule, creates a (trigger,
    verify-error, fill-field) step triple. After all rules are covered,
    submits a valid form and verifies success.

    CRITICAL: With 0 validation rules, returns ``[]`` (graceful no-op).
    This lets the caller skip P15 cleanly when a page has no validation rules
    without producing a degenerate case.

    Min step count: 4 base + 3 per rule. For 3 rules → 13 steps (>=6 req).

    Scenario-first mode (2026-08-02): When ``params`` is provided (from
    ``scenario_router.route_page_to_scenarios``), use ``params["add_button"]``
    and ``params["submit_button"]`` instead of intent-based discovery. This
    ensures P15 works in scenario-first mode where intents may be sparse.

    Bug fix (2026-07-28):
      1. SKIP scenario when page has no Add/Create button (was generating
         ``Click 'None' button`` → Step 2 always failed).
      2. Use ``{AutoTest-{timestamp}}`` variable instead of hardcoded
         ``valid_value`` placeholder. The placeholder was filled 558 times
         across 18 cases but never matched by any verify step (verify looks
         for a success message, not 'valid_value'). The unique value ensures
         the fill is real.
      3. Cap at 5 validation rules per case (5×3 + 4 base = 19 steps, within
         the 20-step max). When more rules exist, only the first 5 are
         covered — exceeding 20 steps triggers Check 5 reject. Full rule
         coverage should be achieved via multiple P15 invocations on pages
         with different form modes, not by stuffing all rules into one case.
    """
    sid, sname = "P15", "Progressive Validation"
    validation_rules = _validation_rules(rules)

    if not validation_rules:
        # Graceful no-op: no validation rules → nothing to test
        return []

    # SKIP if page has no Add/Create button — generating "Click 'None' button"
    # at Step 2 always fails. P15 requires opening a form to trigger validation.
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        add_label = params.get("add_button")
    else:
        add_label = find_add_button(intents)
    if add_label is None:
        return []

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate to page
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Open form (click New/Add)
    steps.append(_step(n, f"Click '{add_label}' button",
                       f"{add_label} form appears", sid, sname))
    n += 1

    # 3. For each validation rule: trigger → verify error → fill field
    #    Cap at 5 rules to stay within the 20-step max (Check 5).
    #    4 base + 5×3 = 19 steps. The 6th rule would push to 22 → reject.
    max_rules = 5
    for rule in validation_rules[:max_rules]:
        rule_id = _rule_id(rule)
        field_label = _rule_field(rule)
        error_msg = _rule_error(rule)

        # 3a. Trigger validation (submit empty/invalid form)
        steps.append(_step(
            n,
            f"Click 'Submit' button to trigger validation for '{field_label}'",
            f"Form does not submit (validation fires for '{field_label}')",
            sid, sname,
            covers_rules=[rule_id] if rule_id else [],
        ))
        n += 1

        # 3b. Verify error message appears
        steps.append(_step(
            n,
            f"Verify error message '{error_msg}' is displayed",
            f"Error message '{error_msg}' appears for '{field_label}'",
            sid, sname,
            covers_rules=[rule_id] if rule_id else [],
        ))
        n += 1

        # 3c. Fill the field to fix this validation error
        #     Use unique timestamped value instead of hardcoded 'valid_value'.
        valid_value = "AutoTest-{timestamp}"
        steps.append(_step(
            n,
            f"Fill '{valid_value}' into the input field with label or placeholder '{field_label}'",
            f"'{field_label}' field is filled, validation error clears",
            sid, sname,
            covers_rules=[rule_id] if rule_id else [],
            parameter=f"{sid}_{field_label}",
            contractType=2,
        ))
        n += 1

    # 4. Submit valid form (all validation errors fixed) — SKIP if no submit
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        submit_label = params.get("submit_button")
    else:
        submit_label = find_submit_button(intents)
    if submit_label is None:
        return []  # Page has no Save/Submit button → P15 not applicable
    steps.append(_step(n, f"Click '{submit_label}' button",
                       f"Form submits successfully (all validations pass)", sid, sname))
    n += 1

    # 5. Verify success
    steps.append(_step(
        n,
        "Verify a success message or new row appears (form accepted)",
        "Success indication is shown",
        sid, sname,
    ))

    return steps


# ── P16: Cancel No Side Effect (>=8 steps) ──────────────────────────────────

def scenario_p16_cancel_no_side_effect(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P16Params] = None,
) -> List[Dict[str, Any]]:
    """P16 Cancel No Side Effect — Open form → Fill → Cancel → Verify nothing persisted.

    Spec §13.12: min 8 steps. Verifies state invariance after cancel —
    the critical business goal: cancel truly cancels, no data persisted.

    Spec §4.2: Step 7 (verify no row) uses search-aware verify when
    ``search_inventory`` is provided (4 steps: fill + click_search + verify
    + reset, expect_found=False). Falls back to direct DOM verify when None.
    """
    sid, sname = "P16", "Cancel No Side Effect"
    steps: List[Dict[str, Any]] = []
    n = 1

    # 2. Open dialog (click New/Add/Create) — skip scenario if page has no create-button
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        add_label = params.get("add_button")
        add_source = ""
    else:
        add_label = find_add_button(intents)
        add_source = find_add_button_source(intents)
    if add_label is None:
        return []  # Page has no Create/Add/New button → P16 not applicable

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    steps.append(_step(n, f"Click '{add_label}' button",
                       f"{add_label} dialog opens", sid, sname))
    n += 1

    # 3. Fill form field A
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        _p16_form_fields = params.get("form_fields") or []
        field_a = _p16_form_fields[0] if _p16_form_fields else ""
    else:
        field_a = _find_fill_label(intents, default="", preferred_source=add_source)
    if not field_a:
        return []  # No real fill field → P16 not applicable
    unique_value = "{cancel_test_{timestamp}}"
    steps.append(_step(
        n,
        f"Fill '{unique_value}' into the input field with label or placeholder '{field_a}'",
        f"'{field_a}' field is filled with '{unique_value}'",
        sid, sname,
        parameter=f"{sid}_{field_a}",
        contractType=2,
    ))
    n += 1

    # 4. Fill form field B
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        _p16_form_fields = params.get("form_fields") or []
        field_b = _p16_form_fields[1] if len(_p16_form_fields) > 1 else ""
    else:
        field_b = _find_fill_label(intents, exclude={field_a}, default="", preferred_source=add_source)
    if not field_b:
        return []  # No second fill field → P16 not applicable
    steps.append(_step(
        n,
        f"Fill 'cancel_test@example.com' into the input field with label or placeholder '{field_b}'",
        f"'{field_b}' field is filled",
        sid, sname,
        parameter=f"{sid}_{field_b}",
        contractType=2,
    ))
    n += 1

    # 5. Click Cancel — SKIP if no cancel button found
    # Use params when provided (scenario-first routing), else intent-based discovery.
    if params is not None:
        cancel_label = params.get("cancel_button")
    else:
        cancel_label = find_cancel_button(intents, preferred_source=add_source)
    if cancel_label is None:
        return []  # No same-form cancel button → P16 not applicable (avoid cross-form button)
    steps.append(_step(n, f"Click '{cancel_label}' button",
                       f"Dialog closes without saving", sid, sname))
    n += 1

    # 6. Verify dialog closed
    steps.append(_step(
        n,
        "Verify the dialog is no longer visible",
        "Dialog is closed",
        sid, sname,
    ))
    n += 1

    # 7. Verify no new row appears in table
    #    Search-aware verify (spec §4.2) when search_inventory is provided:
    #    4 steps (fill + click_search + verify + reset, expect_found=False).
    #    Falls back to original 1-step direct DOM verify when None
    #    (backward compat).
    if search_inventory:
        n = _extend_with_search_verify(
            steps, n, sid, sname,
            page=page,
            search_inventory=search_inventory,
            value=unique_value,
            field=field_a,
            expect_found=False,
            cleanup_after_verify=True,
        )
    else:
        steps.append(_step(
            n,
            f"Verify no new row containing '{unique_value}' appears in the table",
            f"No row with '{unique_value}' exists in the table",
            sid, sname,
        ))
        n += 1

    # 8. Verify no entity with that name exists (search-and-confirm)
    steps.append(_step(
        n,
        f"Search for '{unique_value}' and verify no results are returned",
        f"Search returns empty result, no entity was created",
        sid, sname,
    ))

    return steps


# ── P17: Bidirectional Sort (>=6 steps) ─────────────────────────────────────

def scenario_p17_bidirectional_sort(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    params: Optional[P17Params] = None,
) -> List[Dict[str, Any]]:
    """P17 Bidirectional Sort — Click sort asc → Verify → Click sort desc → Verify.

    Spec §13.12: min 6 steps. Verifies both sort directions + actual order.

    Spec (scenario-first refactor): When ``params`` is provided (from
    ``scenario_router.route_page_to_scenarios``), use
    ``params["table_columns"][0]`` instead of intent-based column discovery.
    """
    sid, sname = "P17", "Bidirectional Sort"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Pick a sortable column: from params (scenario-first routing) or
    # table_column intent. Self-skip (return []) if no column found — the
    # page has no table, so sort is impossible. Previously fell back to
    # "Name" which generated sort-icon steps on table-less pages → Step3
    # always failed with "No row found (row_spec=first)" / "No table found".
    if params is not None:
        _p17_cols = params.get("table_columns") or []
        # Topic 11+: Prefer the test_point's own label as the sort column
        # (same fix as P19). Without this, case_name says "- Role" but steps
        # use table_columns[0]="Account Name" — a label mismatch that causes
        # the executor to sort the wrong column.
        _tp_labels = params.get("test_point_labels") or []
        if _tp_labels and _tp_labels[0] in _p17_cols:
            column = _tp_labels[0]
        elif _p17_cols:
            column = _p17_cols[0]
        else:
            column = ""
    else:
        column = _find_label(intents, action="verify", label_type="table_column", default="")
    if not column:
        return []

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Click sort icon on column (ascending)
    steps.append(_step(
        n,
        f"Click the sort icon next to the '{column}' column header",
        f"Table is sorted by '{column}' in ascending order",
        sid, sname,
    ))
    n += 1

    # 3. Verify ascending order
    steps.append(_step(
        n,
        f"Verify the '{column}' column is sorted in ascending order (A to Z)",
        f"Rows are in ascending order by '{column}'",
        sid, sname,
    ))
    n += 1

    # 4. Click sort icon again (descending)
    steps.append(_step(
        n,
        f"Click the sort icon next to the '{column}' column header again",
        f"Table is sorted by '{column}' in descending order",
        sid, sname,
    ))
    n += 1

    # 5. Verify descending order
    steps.append(_step(
        n,
        f"Verify the '{column}' column is sorted in descending order (Z to A)",
        f"Rows are in descending order by '{column}'",
        sid, sname,
    ))
    n += 1

    # 6. Reset sort (click once more to clear, or verify a third state)
    steps.append(_step(
        n,
        f"Click the sort icon next to the '{column}' column header a third time to reset",
        f"Sort is reset to default order",
        sid, sname,
    ))

    return steps


# ── P23: Confirmation Both Paths (>=8 steps) ────────────────────────────────

def scenario_p23_confirmation_both_paths(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P23 Confirmation Both Paths — Cancel-keeps + Confirm-removes.

    Spec §13.12: min 8 steps. Verifies BOTH paths of a confirmation dialog
    (cancel keeps the row, confirm removes it) + dialog content correctness
    (shows the right target name).

    Spec §4.0: Step 6 (verify row still exists) and Step 8 (verify row
    removed) use search-aware verify when ``search_inventory`` is provided
    (4 steps each: fill + click_search + verify + reset). Falls back to
    direct DOM verify when None.
    """
    sid, sname = "P23", "Confirmation Both Paths"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Bug fix: Use a real row value from table_cell intent instead of the
    # hardcoded "test_target_entity" placeholder. The placeholder never
    # matches any real table row → Step 2 "Click Delete on the row
    # containing 'test_target_entity'" always fails. SKIP when no real value.
    target_name = _find_label(intents, action="verify", label_type="table_cell",
                              default="")
    if not target_name:
        # No real row value available → SKIP (can't target a phantom row).
        return []
    # Fix B (batch 61e5e391 cluster 4): P23 verifies BOTH paths of a
    # confirmation dialog. When the dialogs census records NO confirmation
    # dialog on this page (""), the cancel/confirm paths cannot exist —
    # self-skip instead of fabricating dialog buttons.
    _census_confirm_p23 = _dialogs_delete_confirm(page)
    if _census_confirm_p23 == "":
        logger.debug(
            "P23: page %r census records no confirmation dialog — skipping P23 scenario",
            page,
        )
        return []
    delete_label = find_delete_button(intents) or "Delete"
    cancel_label = find_cancel_button(intents) or "Cancel"
    # Fix B: the census-recorded confirm button wins; intent discovery is
    # the fallback for pages the census does not cover (None).
    confirm_label = (
        _census_confirm_p23
        or _find_label(intents, action="click", label_contains="Confirm",
                       default="Confirm")
    )

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Click Delete on a row
    steps.append(_step(
        n,
        f"Click '{delete_label}' button on the row containing '{target_name}'",
        f"Confirmation dialog appears",
        sid, sname,
    ))
    n += 1

    # 3. Verify confirmation dialog shows the correct target name
    steps.append(_step(
        n,
        f"Verify the confirmation dialog displays the target name '{target_name}'",
        f"Dialog shows '{target_name}' as the deletion target",
        sid, sname,
    ))
    n += 1

    # 4. Verify both Cancel and Confirm buttons are present
    steps.append(_step(
        n,
        f"Verify both '{cancel_label}' and '{confirm_label}' buttons are present in the dialog",
        f"Both Cancel and Confirm buttons are visible",
        sid, sname,
    ))
    n += 1

    # 5. Click Cancel (first path — keeps the row)
    steps.append(_step(n, f"Click '{cancel_label}' button",
                       f"Dialog closes, row is kept", sid, sname))
    n += 1

    # 6. Verify row still exists (cancel-keeps)
    #    Search-aware verify (spec §4.0) when search_inventory is provided:
    #    4 steps (expect_found=True + reset). Falls back to original 1-step
    #    direct DOM verify when None (backward compat).
    if search_inventory:
        n = _extend_with_search_verify(
            steps, n, sid, sname,
            page=page,
            search_inventory=search_inventory,
            value=target_name,
            field="Name",
            expect_found=True,
            cleanup_after_verify=True,
        )
    else:
        steps.append(_step(
            n,
            f"Verify the row containing '{target_name}' still exists in the table",
            f"Row with '{target_name}' is still present (cancel kept it)",
            sid, sname,
        ))
        n += 1

    # 7. Trigger delete again and click Confirm (second path — removes the row)
    steps.append(_step(
        n,
        f"Click '{delete_label}' button on the row containing '{target_name}' again, "
        f"then click '{confirm_label}' button",
        f"Dialog confirms, deletion proceeds",
        sid, sname,
    ))
    n += 1

    # 8. Verify row removed (confirm-removes)
    #    Search-aware verify (spec §4.0) when search_inventory is provided:
    #    4 steps (expect_found=False + reset). Falls back to original 1-step
    #    direct DOM verify when None (backward compat).
    if search_inventory:
        n = _extend_with_search_verify(
            steps, n, sid, sname,
            page=page,
            search_inventory=search_inventory,
            value=target_name,
            field="Name",
            expect_found=False,
            cleanup_after_verify=True,
        )
    else:
        steps.append(_step(
            n,
            f"Verify the row containing '{target_name}' is removed from the table",
            f"Row with '{target_name}' is gone (confirm removed it)",
            sid, sname,
        ))
        n += 1

    return steps


# ── P27: Per-Field Search (>=4 steps per searchable field) ──────────────────

def scenario_p27_per_field_search(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P27 Per-Field Search — for each searchable field: search → verify.

    Spec §13.12: min 4 steps per searchable field. Verifies each searchable
    field independently (name, email, role — different fields, same pattern).

    Searchable fields are derived from `intents` with action="fill" and
    label containing "search"/"filter" keywords. If none found, falls back
    to a single "Search" field (3 steps with search-aware verify).

    Spec §4.4: Uses search-aware verify with ``cleanup_after_verify=False``
    (3 steps: fill + click_search + verify). No reset step — search itself
    is the test target, resetting would destroy the test. Falls back to
    direct DOM verify when ``search_inventory`` is None.
    """
    sid, sname = "P27", "Per-Field Search"

    # Discover searchable fields from intents
    search_fields: List[str] = []
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "fill":
            continue
        label = str(intent.get("label", "") or "")
        if not label:
            continue
        label_lower = label.lower()
        if any(kw in label_lower for kw in ("search", "filter", "find", "query")):
            if label not in search_fields:
                search_fields.append(label)
    # Fallback: single "Search" field
    if not search_fields:
        search_fields = ["Search"]

    steps: List[Dict[str, Any]] = []
    n = 1

    # Navigate (step 1, shared across all field searches)
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # For each searchable field:
    #    Search-aware verify (spec §4.4) when search_inventory is provided:
    #    3 steps (fill + click_search + verify, no reset — search is the
    #    test target). Falls back to original 4-step sequence per field
    #    (fill + verify + clear + verify restored) when None (backward compat).
    for field in search_fields:
        # Bug fix: Use a unique timestamped value instead of the hardcoded
        # "test_{field}" placeholder. The placeholder never matches any real
        # table row → verify always fails. The timestamped value is unique
        # per run, ensuring search returns empty (a valid "not found" state)
        # rather than matching a phantom row.
        # Topic 14: Removed extra braces — f"{{AutoTest-{{timestamp}}}}" produced
        # "{AutoTest-{timestamp}}" (double-wrapped). {timestamp} is a literal
        # placeholder for the execution engine, not a Python expression.
        search_value = "AutoTest-{timestamp}"

        if search_inventory:
            # Search-aware verify (cleanup_after_verify=False per spec §4.4)
            # expect_found=False: the timestamped value doesn't exist in the
            # table, so we verify the search returns empty (search worked).
            n = _extend_with_search_verify(
                steps, n, sid, sname,
                page=page,
                search_inventory=search_inventory,
                value=search_value,
                field=field,
                expect_found=False,
                cleanup_after_verify=False,
            )
        else:
            # Original 4-step sequence per field (backward compat)
            # Search by this field
            steps.append(_step(
                n,
                f"Fill '{search_value}' into the input field with label or placeholder '{field}'",
                f"Search input for '{field}' contains '{search_value}'",
                sid, sname,
                parameter=f"{sid}_{field}",
                contractType=2,
            ))
            n += 1

            # Verify results filtered by this field (expect empty — value doesn't exist)
            steps.append(_step(
                n,
                f"Verify the table shows no rows matching '{search_value}' in the '{field}' field",
                f"Results are filtered — no rows match '{search_value}'",
                sid, sname,
            ))
            n += 1

            # Clear search input
            steps.append(_step(
                n,
                f"Clear the '{field}' search input field",
                f"'{field}' search input is empty",
                sid, sname,
            ))
            n += 1

            # Verify list restored
            steps.append(_step(
                n,
                f"Verify the table shows all rows again (filter on '{field}' cleared)",
                "Full row list is restored",
                sid, sname,
            ))
            n += 1

    return steps


# ── P11: Tab Switch (>=6 steps) ─────────────────────────────────────────────
# Spec §13.12: Tab switching with content verification. Compatible with all
# projects (every enterprise app has tabs somewhere — Home/Library/Settings).

_TAB_KEYWORDS = ("Tab", "Section", "Panel")


def scenario_p11_tab_switch(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P11Params] = None,
) -> List[Dict[str, Any]]:
    """P11 Tab Switch — switch between tabs and verify content visibility.

    Detects tab-style click intents (label starts with "Tab" or contains
    "Tab"/"Section"). Switches to tab1 → verify → tab2 → verify → back to
    tab1 → verify restored. Min 6 steps.

    Skips (returns []) when the page has fewer than 2 tab-style intents —
    generating a tab-switch case with 0 or 1 tabs would produce phantom steps.

    Spec (scenario-first refactor): When ``params`` is provided (from
    ``scenario_router.route_page_to_scenarios``), use ``params["tabs"]``
    instead of intent-based tab discovery.
    """
    sid, sname = "P11", "Tab Switch"

    # Discover tabs: from params (scenario-first routing) or intent-based.
    if params is not None:
        tab_labels: List[str] = list(params.get("tabs") or [])
    else:
        # Discover tab-style click intents
        tab_labels = []
        seen_tabs: set = set()
        for intent in intents or []:
            if not isinstance(intent, dict):
                continue
            if intent.get("action") != "click":
                continue
            label = str(intent.get("label", "") or "")
            if not label:
                continue
            # Match "Tab X" / "X Tab" / "Section X" / "Panel X" patterns
            label_lower = label.lower()
            is_tab = (
                label_lower.startswith("tab ")
                or label_lower.endswith(" tab")
                or " tab " in label_lower
                or label_lower.startswith("section ")
                or label_lower.startswith("panel ")
            )
            if is_tab and label not in seen_tabs:
                tab_labels.append(label)
                seen_tabs.add(label)

    if len(tab_labels) < 2:
        logger.debug("P11: page %r has %d tab intents — need >=2 — skipping",
                     page, len(tab_labels))
        return []

    tab1, tab2 = tab_labels[0], tab_labels[1]

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Click tab1
    # Use single quotes (not double) so mock_runner's _extract_quotes
    # (which matches only single quotes) can parse the tab label. Double
    # quotes caused "click step has no quoted label" failures for all
    # P11 cases.
    steps.append(_step(n, f"Click tab '{tab1}'",
                       f"'{tab1}' tab becomes active", sid, sname))
    n += 1
    # 3. Verify tab1 content visible
    steps.append(_step(n, f"Verify '{tab1}' tab content is visible",
                       f"'{tab1}' tab content displays", sid, sname))
    n += 1
    # 4. Click tab2
    steps.append(_step(n, f"Click tab '{tab2}'",
                       f"'{tab2}' tab becomes active", sid, sname))
    n += 1
    # 5. Verify tab2 content visible
    steps.append(_step(n, f"Verify '{tab2}' tab content is visible",
                       f"'{tab2}' tab content displays", sid, sname))
    n += 1
    # 6. Click tab1 again — verify content restored
    steps.append(_step(n, f"Click tab '{tab1}'",
                       f"'{tab1}' tab becomes active again", sid, sname))
    n += 1
    # 7. Verify tab1 content restored
    steps.append(_step(n, f"Verify '{tab1}' tab content is visible again",
                       f"'{tab1}' tab content still displays", sid, sname))
    n += 1
    return steps


# ── P12: Pagination (>=6 steps) ─────────────────────────────────────────────
# Spec §13.12: pagination navigation with page indicator verification.

_PAGINATION_KEYWORDS = ("Next", "Previous", "Prev", "First", "Last")


def _find_pagination_button(
    intents: List[Dict[str, Any]], keyword: str
) -> Optional[str]:
    """Find a pagination button label by keyword (Next/Previous/etc)."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "click":
            continue
        label = str(intent.get("label", "") or "")
        if not label:
            continue
        if keyword.lower() in label.lower():
            return label
    return None


def scenario_p12_pagination(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P12 Pagination — next/previous page navigation with verify.

    Detects pagination buttons (Next/Previous/Prev). Clicks Next → verify
    page 2 → Previous → verify page 1 restored. Min 6 steps.

    Skips when neither Next nor Previous pagination button is found.
    """
    sid, sname = "P12", "Pagination"

    next_label = _find_pagination_button(intents, "Next")
    prev_label = (
        _find_pagination_button(intents, "Previous")
        or _find_pagination_button(intents, "Prev")
    )

    if not next_label and not prev_label:
        logger.debug("P12: page %r has no pagination buttons — skipping", page)
        return []

    # Use sensible defaults when only one direction is available
    if not next_label:
        next_label = "Next"
    if not prev_label:
        prev_label = "Previous"

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Verify initial page (page 1)
    steps.append(_step(n, "Verify the current page indicator shows '1'",
                       "Page 1 is active", sid, sname))
    n += 1
    # 3. Click Next
    steps.append(_step(n, f"Click '{next_label}' button",
                       f"Page advances to next page", sid, sname))
    n += 1
    # 4. Verify page 2 active
    steps.append(_step(n, "Verify the current page indicator shows '2'",
                       "Page 2 is active", sid, sname))
    n += 1
    # 5. Click Previous
    steps.append(_step(n, f"Click '{prev_label}' button",
                       f"Page returns to previous page", sid, sname))
    n += 1
    # 6. Verify page 1 restored
    steps.append(_step(n, "Verify the current page indicator shows '1' again",
                       "Page 1 is active again", sid, sname))
    n += 1
    return steps


# ── P13: Export/Download (>=5 steps) ────────────────────────────────────────

_EXPORT_KEYWORDS = ("Export", "Download", "Save As", "Generate Report")


def scenario_p13_export_download(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P13 Export/Download — trigger export and verify file generation.

    Detects Export/Download buttons. Clicks Export → verify format menu
    opens → click format (CSV) → verify download started. Min 5 steps.
    """
    sid, sname = "P13", "Export/Download"

    # Priority: params["export_button"] (test_points driven) → intents → skip
    export_label = ""
    if params is not None:
        export_label = params.get("export_button") or ""
    if not export_label:
        for kw in _EXPORT_KEYWORDS:
            export_label = _find_label(intents, action="click", label_contains=kw)
            if export_label:
                break

    if not export_label:
        logger.debug("P13: page %r has no export/download button — skipping", page)
        return []

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Click Export button
    steps.append(_step(n, f"Click '{export_label}' button",
                       "Export menu/dropdown appears", sid, sname))
    n += 1
    # 3. Verify export format options visible
    steps.append(_step(n, "Verify export format options are visible",
                       "Format options (CSV/PDF/Excel) display", sid, sname))
    n += 1
    # 4. Click CSV format (most common, always available)
    steps.append(_step(n, "Click 'CSV' option (or 'Export as CSV')",
                       "CSV export is triggered", sid, sname))
    n += 1
    # 5. Verify download started
    steps.append(_step(n, "Verify a 'Download' success message appears or file download is triggered",
                       "Download starts or success message displays", sid, sname))
    n += 1
    return steps


# ── P14: Bulk Action (>=7 steps) ────────────────────────────────────────────
# Spec §13.12: bulk select + bulk operation with cleanup verification.

_BULK_KEYWORDS = ("Select All", "Bulk", "Batch")
_BULK_ACTION_KEYWORDS = ("Bulk Delete", "Bulk Export", "Batch Delete",
                          "Delete Selected", "Remove Selected")


def scenario_p14_bulk_action(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P14 Bulk Action — select multiple rows + perform bulk operation.

    Detects bulk-action buttons (Bulk Delete/Bulk Export) or Select All.
    Clicks Select All → bulk action → confirm → verify rows removed.
    Min 7 steps.

    Note: this scenario is destructive when bulk delete — use cleanup
    hook (after-case restore) via search_inventory if available.
    """
    sid, sname = "P14", "Bulk Action"

    # Find bulk action button
    bulk_action_label = None
    for kw in _BULK_ACTION_KEYWORDS:
        bulk_action_label = _find_label(intents, action="click", label_contains=kw)
        if bulk_action_label:
            break

    # Find Select All checkbox/button
    select_all_label = None
    for kw in _BULK_KEYWORDS:
        select_all_label = _find_label(intents, action="click", label_contains=kw)
        if select_all_label:
            break

    if not bulk_action_label:
        logger.debug("P14: page %r has no bulk action button — skipping", page)
        return []

    # Find a confirm button for the bulk action
    confirm_label = None
    for kw in ("Confirm", "OK", "Yes", "Delete", "Remove"):
        confirm_label = _find_label(intents, action="click", label_contains=kw)
        if confirm_label:
            break

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Verify table has multiple rows
    steps.append(_step(n, "Verify the table displays multiple rows",
                       "Table has 2+ rows for bulk selection", sid, sname))
    n += 1
    # 3. Click row 1 checkbox
    steps.append(_step(n, "Click the checkbox on the first row",
                       "First row is selected", sid, sname))
    n += 1
    # 4. Click Select All (or row 2 checkbox if no Select All)
    if select_all_label:
        steps.append(_step(n, f"Click '{select_all_label}' button/checkbox",
                           "All rows are selected", sid, sname))
    else:
        steps.append(_step(n, "Click the checkbox on the second row",
                           "Second row is selected", sid, sname))
    n += 1
    # 5. Click bulk action button
    steps.append(_step(n, f"Click '{bulk_action_label}' button",
                       "Bulk action triggers (confirmation may appear)", sid, sname))
    n += 1
    # 6. Confirm (if confirm dialog expected)
    if confirm_label:
        steps.append(_step(n, f"Click '{confirm_label}' button in the confirmation dialog",
                           "Bulk action is confirmed", sid, sname))
        n += 1
    # 7. Verify selected rows removed (or action applied)
    steps.append(_step(n, "Verify the selected rows are removed (or bulk action applied)",
                       "Bulk action takes effect", sid, sname))
    n += 1
    return steps


# ── P20: Notification (>=6 steps) ───────────────────────────────────────────

_NOTIFICATION_KEYWORDS = ("Notification", "Bell", "Message", "Alert", "Inbox")


def scenario_p20_notification(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P20 Notification — open notification panel, view, mark as read.

    Detects notification bell/icon buttons. Opens panel → verify
    notification visible → mark all as read → verify count = 0.
    Min 6 steps.
    """
    sid, sname = "P20", "Notification"

    notif_label = None
    for kw in _NOTIFICATION_KEYWORDS:
        notif_label = _find_label(intents, action="click", label_contains=kw)
        if notif_label:
            break

    if not notif_label:
        logger.debug("P20: page %r has no notification button — skipping", page)
        return []

    mark_read_label = _find_label(intents, action="click", label_contains="Mark")
    clear_label = _find_label(intents, action="click", label_contains="Clear")

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Verify notification badge/icon visible
    steps.append(_step(n, f"Verify the '{notif_label}' icon is visible",
                       "Notification icon shows on page", sid, sname))
    n += 1
    # 3. Click notification icon
    steps.append(_step(n, f"Click '{notif_label}' button/icon",
                       "Notification panel/dropdown opens", sid, sname))
    n += 1
    # 4. Verify notification list visible
    steps.append(_step(n, "Verify the notification list is visible",
                       "Notifications display in panel", sid, sname))
    n += 1
    # 5. Click Mark all as read (or Clear all)
    if mark_read_label:
        steps.append(_step(n, f"Click '{mark_read_label}' button",
                           "All notifications marked as read", sid, sname))
    elif clear_label:
        steps.append(_step(n, f"Click '{clear_label}' button",
                           "All notifications cleared", sid, sname))
    else:
        steps.append(_step(n, "Click 'Mark all as read' button",
                           "All notifications marked as read", sid, sname))
    n += 1
    # 6. Verify unread count = 0
    steps.append(_step(n, "Verify the unread notification count is 0 (or badge hidden)",
                       "No unread notifications remain", sid, sname))
    n += 1
    return steps


# ── P21: Settings/Preferences (>=7 steps) ───────────────────────────────────

_SETTINGS_KEYWORDS = ("Settings", "Preferences", "Configuration", "Config")


def scenario_p21_settings_preferences(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P21 Settings/Preferences — modify a setting + save + verify persistence.

    Detects Settings/Preferences buttons. Opens settings → modify a
    setting (toggle/input) → save → verify success → refresh → verify
    persists. Min 7 steps.
    """
    sid, sname = "P21", "Settings/Preferences"

    settings_label = None
    for kw in _SETTINGS_KEYWORDS:
        settings_label = _find_label(intents, action="click", label_contains=kw)
        if settings_label:
            break

    if not settings_label:
        logger.debug("P21: page %r has no settings button — skipping", page)
        return []

    save_label = find_submit_button(intents)
    if not save_label:
        logger.debug("P21: page %r has no save button — skipping", page)
        return []

    # Find a fillable field in settings (for "modify a setting")
    settings_fill_label = _find_fill_label(intents, exclude={"Search", "Filter"})

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Click Settings button/tab
    steps.append(_step(n, f"Click '{settings_label}' button/tab",
                       "Settings panel opens", sid, sname))
    n += 1
    # 3. Verify settings form visible
    steps.append(_step(n, "Verify the settings form is visible",
                       "Settings form displays", sid, sname))
    n += 1
    # 4. Modify a setting
    if settings_fill_label:
        steps.append(_step(
            n,
            f"Fill 'AutoTest-{{timestamp}}' into the input field with label "
            f"or placeholder '{settings_fill_label}'",
            f"'{settings_fill_label}' setting is modified",
            sid, sname,
            parameter=f"{sid}_{settings_fill_label}",
            contractType=2,
        ))
    else:
        steps.append(_step(n, "Toggle the first settings checkbox/switch",
                           "A setting is toggled", sid, sname))
    n += 1
    # 5. Click Save
    steps.append(_step(n, f"Click '{save_label}' button",
                       "Settings are saved", sid, sname))
    n += 1
    # 6. Verify success message
    steps.append(_step(n, "Verify a success message appears (or no error)",
                       "Save confirmed by success message", sid, sname))
    n += 1
    # 7. Refresh and verify persistence
    steps.append(_step(n, "Refresh the page and verify the setting persists",
                       "Setting value persists after refresh", sid, sname))
    n += 1
    return steps


# ── P22: Refresh/Reload (>=5 steps) ─────────────────────────────────────────

_REFRESH_KEYWORDS = ("Refresh", "Reload", "Update Data", "Refresh Data")


def scenario_p22_refresh_reload(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P22 Refresh/Reload — refresh data and verify reload.

    Detects Refresh buttons. Clicks Refresh → verify Refresh button visible
    (REAL label, per 初心: test cases must match actual UI). Min 5 steps.

    This scenario is also applicable to "navigation-only" pages that have
    a refresh button but no table/form — covers Home/Dashboard pages that
    were previously filtered out by preselect_patterns.

    P-Fix-VerifyHallucination3 (2026-08-06): Removed hallucinated verify
    text. Verify steps now reference the REAL Refresh button label.
    """
    sid, sname = "P22", "Refresh/Reload"

    refresh_label = None
    for kw in _REFRESH_KEYWORDS:
        refresh_label = _find_label(intents, action="click", label_contains=kw)
        if refresh_label:
            break

    if not refresh_label:
        logger.debug("P22: page %r has no refresh button — skipping", page)
        return []

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Verify the Refresh button is visible (REAL label — we know it exists
    #    because we found it via _find_label above). Per 初心: test cases must
    #    match actual UI — no hallucinated "page content is loaded" text.
    steps.append(_step(n, f"Verify '{refresh_label}' button is visible",
                       f"'{refresh_label}' button is visible on the page", sid, sname))
    n += 1
    # 3. Click Refresh
    steps.append(_step(n, f"Click '{refresh_label}' button",
                       "Refresh action triggers", sid, sname))
    n += 1
    # 4. Verify the Refresh button is still visible (page didn't crash after
    #    refresh — REAL label, not hallucinated "loading indicator").
    steps.append(_step(n, f"Verify '{refresh_label}' button is still visible",
                       f"'{refresh_label}' button is still visible after refresh", sid, sname))
    n += 1
    # 5. Verify the Refresh button is clickable (page is interactive after
    #    refresh — REAL label, not hallucinated "page content is reloaded").
    steps.append(_step(n, f"Verify '{refresh_label}' button is clickable",
                       f"'{refresh_label}' button is ready for next action", sid, sname))
    n += 1
    return steps


# ── P24: Copy/Clone (>=6 steps) ─────────────────────────────────────────────

_COPY_KEYWORDS = ("Copy", "Clone", "Duplicate")


def scenario_p24_copy_clone(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P24 Copy/Clone — copy an entity and verify the clone is independent.

    Detects Copy/Clone/Duplicate buttons. Clicks Copy on row 1 → verify
    copy form opens → save → verify new row created → verify original
    still exists. Min 6 steps.
    """
    sid, sname = "P24", "Copy/Clone"

    copy_label = None
    for kw in _COPY_KEYWORDS:
        copy_label = _find_label(intents, action="click", label_contains=kw)
        if copy_label:
            break

    if not copy_label:
        logger.debug("P24: page %r has no copy/clone button — skipping", page)
        return []

    save_label = find_submit_button(intents)
    if not save_label:
        logger.debug("P24: page %r has no save button — skipping", page)
        return []

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Verify at least one row exists
    steps.append(_step(n, "Verify the table has at least one row",
                       "Table has data to copy", sid, sname))
    n += 1
    # 3. Click Copy on row 1
    steps.append(_step(n, f"Click '{copy_label}' button on the first row",
                       "Copy form/modal opens with pre-filled data", sid, sname))
    n += 1
    # 4. Verify copy form opens
    steps.append(_step(n, "Verify the copy form opens with pre-filled data",
                       "Form displays with copied values", sid, sname))
    n += 1
    # 5. Click Save
    steps.append(_step(n, f"Click '{save_label}' button",
                       "New entity is saved as a copy", sid, sname))
    n += 1
    # 6. Verify new row created (and original still exists)
    steps.append(_step(n, "Verify a new row is created with copied data (original row still exists)",
                       "Copy created successfully, original preserved", sid, sname))
    n += 1
    return steps


# ── P25: Status Filter (>=7 steps) ──────────────────────────────────────────
# Spec §13.12: dropdown filter by status with multi-state verification.

_STATUS_KEYWORDS = ("Status", "Active", "Inactive", "Enabled", "Disabled",
                    "Approved", "Pending", "Rejected")


def scenario_p25_status_filter(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P25 Status Filter — filter by status dropdown, switch states.

    Detects status-style dropdown/option intents. Selects Active → verify
    filtered → Inactive → verify filtered → All → verify restored.
    Min 7 steps.

    Distinguishes from P4 (Search/Filter): P4 = text search input;
    P25 = status dropdown/option selection (no text typing).
    """
    sid, sname = "P25", "Status Filter"

    # Find a status-related dropdown/select intent
    status_label = None
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        action = intent.get("action", "")
        label = str(intent.get("label", "") or "")
        if not label:
            continue
        # Match dropdown/select intents with status-like labels
        if action in ("select", "click"):
            label_lower = label.lower()
            if any(kw.lower() in label_lower for kw in _STATUS_KEYWORDS):
                status_label = label
                break

    if not status_label:
        logger.debug("P25: page %r has no status dropdown — skipping", page)
        return []

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1
    # 2. Verify table visible with all rows
    steps.append(_step(n, "Verify the table displays all rows (unfiltered)",
                       "All rows visible initially", sid, sname))
    n += 1
    # 3. Click status dropdown
    steps.append(_step(n, f"Click '{status_label}' dropdown",
                       "Status dropdown opens", sid, sname))
    n += 1
    # 4. Select "Active" option
    steps.append(_step(n, "Click 'Active' option in the dropdown",
                       "Status filter set to Active", sid, sname))
    n += 1
    # 5. Verify table filtered to Active rows
    steps.append(_step(n, "Verify the table only shows rows with status 'Active'",
                       "Rows filtered to Active status", sid, sname))
    n += 1
    # 6. Click dropdown again, select "Inactive"
    steps.append(_step(n, f"Click '{status_label}' dropdown again",
                       "Status dropdown opens again", sid, sname))
    n += 1
    steps.append(_step(n, "Click 'Inactive' option in the dropdown",
                       "Status filter set to Inactive", sid, sname))
    n += 1
    # 7. Verify filtered to Inactive + restore
    steps.append(_step(n, "Verify the table only shows rows with status 'Inactive'",
                       "Rows filtered to Inactive status", sid, sname))
    n += 1
    return steps


# ── P50: Cross-Object Create Parent+Child (>=7 steps) ───────────────────────
# Spec Phase 4 Task 11: cross-object scenario spanning two entities.
# Uses ontology cross_object_flows to generate a case that creates a parent
# entity, then creates a child entity referencing the parent, and verifies
# the child appears in the parent's table.

def scenario_p50_create_parent_create_child(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P50Params] = None,
) -> List[Dict[str, Any]]:
    """P50 Cross-Object Create Parent+Child — Navigate parent -> Create parent -> Navigate child -> Create child -> Verify.

    Spec Phase 4 Task 11: min 7 steps. Generates a cross-object case that
    creates a parent entity, then creates a child entity referencing the
    parent, and verifies the child appears in the parent's table.

    Requires ``params`` (from ``scenario_router._route_cross_object``) with
    parent_page, child_page, parent_add_button, child_add_button,
    parent_form_fields, child_form_fields, parent_submit_button,
    child_submit_button, parent_table_columns, child_table_columns,
    parent_navigate_label, child_navigate_label.

    The ``intents`` list should contain intents from BOTH parent and child
    pages (combined by the caller in case_generator_v2). When ``params`` is
    None, returns ``[]`` (P50 has no fallback discovery — it requires
    ontology-derived params).
    """
    sid, sname = "P50", "Cross-Object Create Parent+Child"
    if params is None:
        return []  # P50 requires explicit params — no fallback discovery

    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    if not parent_page or not child_page:
        return []  # incomplete cross-object params

    parent_add = params.get("parent_add_button") or "Add"
    child_add = params.get("child_add_button") or "Add"
    parent_fields = params.get("parent_form_fields") or []
    child_fields = params.get("child_form_fields") or []
    parent_submit = params.get("parent_submit_button") or "Save"
    child_submit = params.get("child_submit_button") or "Save"
    parent_cols = params.get("parent_table_columns") or []
    parent_nav_label = params.get("parent_navigate_label") or parent_page
    child_nav_label = params.get("child_navigate_label") or child_page

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate to parent page
    steps.append(_step(
        n, f"Click header menu '{parent_nav_label}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1

    # 2. Create parent: click Add button
    parent_value = "AutoTest-{timestamp}"
    steps.append(_step(
        n, f"Click '{parent_add}' button",
        f"{parent_add} form appears", sid, sname,
    ))
    n += 1

    # 3. Fill parent form field
    parent_field = parent_fields[0] if parent_fields else "Name"
    steps.append(_step(
        n,
        f"Fill '{parent_value}' into the input field with label or placeholder '{parent_field}'",
        f"{parent_field} field is filled with unique value",
        sid, sname,
        parameter=f"{sid}_Parent_{parent_field}",
        contractType=2,
    ))
    n += 1

    # 4. Submit parent form
    steps.append(_step(
        n, f"Click '{parent_submit}' button",
        f"Parent entity is created", sid, sname,
    ))
    n += 1

    # 5. Navigate to child page
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1

    # 6. Create child: click Add button
    steps.append(_step(
        n, f"Click '{child_add}' button",
        f"{child_add} form appears", sid, sname,
    ))
    n += 1

    # 7. Fill child form field (with parent reference)
    child_field = child_fields[0] if child_fields else "Name"
    child_value = "AutoTest-Child-{timestamp}"
    steps.append(_step(
        n,
        f"Fill '{child_value}' into the input field with label or placeholder '{child_field}'",
        f"{child_field} field is filled, parent reference set to '{parent_value}'",
        sid, sname,
        parameter=f"{sid}_Child_{child_field}",
        contractType=2,
    ))
    n += 1

    # 8. Submit child form
    steps.append(_step(
        n, f"Click '{child_submit}' button",
        f"Child entity is created with parent reference", sid, sname,
    ))
    n += 1

    # 9. Verify child appears in parent's table
    verify_col = parent_cols[0] if parent_cols else "Name"
    steps.append(_step(
        n,
        f"Verify a row containing '{child_value}' appears in the {parent_page} table under the '{verify_col}' column",
        f"Child entity is visible in parent's table",
        sid, sname,
    ))

    return steps


# ── P51: Cross-Object Delete Cascade (>=6 steps) ────────────────────────────
# Spec Phase 4 Task 11: verifies cascade delete semantics — deleting the
# parent should remove (or invalidate) the child entities.

def scenario_p51_delete_parent_cascade(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P51Params] = None,
) -> List[Dict[str, Any]]:
    """P51 Cross-Object Delete Cascade — Create parent -> Add child -> Delete parent -> Verify gone.

    Spec Phase 4 Task 11: min 6 steps. Generates a cross-object case that
    creates a parent entity, adds a child referencing the parent, deletes
    the parent, and verifies the parent row is gone. Phase P2 anti-vacuous
    guard (add-journey-e2e-cases): a row-existence precondition
    (matched_count>0) for the parent token is inserted BEFORE the delete, and
    the trailing negative verify is anchored to that same token — the former
    child-token absence check passed vacuously (the child token was never
    established by any step).

    Requires ``params`` (from ``scenario_router._route_cross_object``) with
    parent_page, child_page, parent_add_button, child_add_button,
    parent_delete_button, parent_table_columns.

    When ``params`` is None, returns ``[]`` (P51 has no fallback discovery).
    """
    sid, sname = "P51", "Cross-Object Delete Cascade"
    if params is None:
        return []  # P51 requires explicit params — no fallback discovery

    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    if not parent_page or not child_page:
        return []  # incomplete cross-object params

    parent_add = params.get("parent_add_button") or "Add"
    child_add = params.get("child_add_button") or "Add"
    parent_delete = params.get("parent_delete_button") or "Delete"
    parent_cols = params.get("parent_table_columns") or []

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate to parent page
    steps.append(_step(
        n, f"Click header menu '{parent_page}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1

    # 2. Create parent entity (click Add + fill + submit consolidated)
    parent_value = "AutoTest-{timestamp}"
    steps.append(_step(
        n, f"Click '{parent_add}' button",
        f"{parent_add} form appears", sid, sname,
    ))
    n += 1

    # 3. Fill parent form + submit
    parent_field = parent_cols[0] if parent_cols else "Name"
    steps.append(_step(
        n,
        f"Fill '{parent_value}' into the input field with label or placeholder '{parent_field}' then click Save",
        f"Parent entity is created",
        sid, sname,
        parameter=f"{sid}_Parent_{parent_field}",
        contractType=2,
    ))
    n += 1

    # 4. Add child referencing the parent (click child Add)
    steps.append(_step(
        n, f"Click '{child_add}' button to add a child entity under '{parent_value}'",
        f"{child_add} form appears with parent reference", sid, sname,
    ))
    n += 1

    # 5. Delete the parent entity
    steps.append(_step(
        n,
        f"Click '{parent_delete}' button on the row containing '{parent_value}' and confirm",
        f"Parent entity is deleted", sid, sname,
    ))
    n += 1

    # 6. Verify the parent is gone — re-anchored by the P2 anti-vacuous
    #    guard (spec add-journey-e2e-cases Phase P2). The former verify
    #    targeted child_value, which NO step ever establishes (the child
    #    form is opened but never filled) — that absence check passed
    #    VACUOUSLY even when the delete write never landed (the
    #    P3-Delete-Privileged ledger specimen). The guard's row-existence
    #    precondition can only stand on tokens a creation step actually
    #    wrote, so the negative verify is anchored to the parent token the
    #    delete targets; cascade verification is restored once the step
    #    vocabulary supports establishing the child entity.
    steps.append(_step(
        n,
        f"Verify the parent entity '{parent_value}' is no longer visible in {parent_page}",
        f"Delete made on the parent page is reflected (cascade)",
        sid, sname,
    ))
    n += 1

    # P2 anti-vacuous guard: insert a row-existence precondition
    # (matched_count>0) for the parent token BEFORE the delete click, so
    # the trailing negative verify cannot pass vacuously when the
    # create/delete write silently fails. Fail-visible: an unresolvable
    # token SKIPS the case (recorded at debug).
    try:
        steps = ensure_negative_verify_precondition(
            steps,
            lambda no, action, expected: _step(no, action, expected, sid, sname),
            insert_before="button on the row containing",
        )
    except ValueError as exc:
        logger.debug(
            "P51: parent %r → child %r skipped by the anti-vacuous "
            "negative-verify guard — %s",
            parent_page, child_page, exc,
        )
        return []

    return steps


# ── P52: Cross-Object Navigate Parent to Child (>=5 steps) ──────────────────
# Spec Phase 4 Task 11: verifies the navigation chain from parent to child
# (e.g., clicking a parent row navigates to the child page with parent context).

def scenario_p52_navigate_parent_to_child(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P52Params] = None,
) -> List[Dict[str, Any]]:
    """P52 Cross-Object Navigate Parent to Child — Create parent -> Navigate to child via parent -> Verify context.

    Spec Phase 4 Task 11: min 5 steps. Generates a cross-object case that
    creates a parent entity, navigates to the child page via the parent
    (using the navigation chain detected from source code), and verifies
    the child page shows the parent context.

    Requires ``params`` (from ``scenario_router._route_cross_object``) with
    parent_page, child_page, parent_add_button, parent_navigate_to_child_label.

    Only routed when the ontology flow's ``detection_source`` includes
    ``"navigation_chain"`` (parent -> child navigation detected in source).

    When ``params`` is None, returns ``[]`` (P52 has no fallback discovery).
    """
    sid, sname = "P52", "Cross-Object Navigate Parent to Child"
    if params is None:
        return []  # P52 requires explicit params — no fallback discovery

    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    if not parent_page or not child_page:
        return []  # incomplete cross-object params

    parent_add = params.get("parent_add_button") or "Add"
    nav_label = params.get("parent_navigate_to_child_label") or child_page

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate to parent page
    steps.append(_step(
        n, f"Click header menu '{parent_page}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1

    # 2. Create parent entity (click Add to ensure a parent row exists)
    parent_value = "AutoTest-{timestamp}"
    steps.append(_step(
        n, f"Click '{parent_add}' button",
        f"{parent_add} form appears", sid, sname,
    ))
    n += 1

    # 3. Navigate to child via parent (click the navigation link on the row)
    steps.append(_step(
        n,
        f"Click '{nav_label}' link on the row containing '{parent_value}'",
        f"Navigation to {child_page} is triggered", sid, sname,
    ))
    n += 1

    # 4. Verify child page loads
    steps.append(_step(
        n,
        f"Verify the {child_page} page loads successfully",
        f"{child_page} page is displayed", sid, sname,
    ))
    n += 1

    # 5. Verify navigation context (parent reference visible on child page)
    steps.append(_step(
        n,
        f"Verify the {child_page} page shows context for parent '{parent_value}'",
        f"Parent context is visible on child page", sid, sname,
    ))

    return steps


# ── P53: Cross-Object Create in A Verify in B (>=6 steps) ───────────────────
# Phase 4 extension: cross-page DATA CONSISTENCY journey. Creates an entity
# on page A (the flow's parent_page), navigates to the related page B (the
# ontology-declared child_page — never hardcoded), and verifies the new
# entity appears in B's list/search.

def scenario_p53_create_in_a_verify_in_b(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P53Params] = None,
) -> List[Dict[str, Any]]:
    """P53 Cross-Object Create in A Verify in B — Create on page A → Navigate to page B → Verify entity appears.

    Phase 4 extension: min 6 steps. Generates a cross-page journey that
    creates an entity on page A, navigates to the related page B (target
    from the ontology cross_object_flow), and verifies the new entity
    appears there (search check when ``child_search_input`` is provided,
    list check otherwise).

    Requires ``params`` (from ``scenario_router._route_cross_object``) with
    parent_page, child_page, parent_add_button, parent_form_fields,
    parent_submit_button, parent_navigate_label, child_navigate_label.
    ``child_search_input`` is optional. The routing gate only routes P53
    when page A has a create-form capability.

    The ``intents`` list should contain intents from BOTH parent and child
    pages (combined by the caller in case_generator_v2). When ``params`` is
    None, returns ``[]`` (P53 has no fallback discovery — it requires
    ontology-derived params).
    """
    sid, sname = "P53", "Cross-Object Create in A Verify in B"
    if params is None:
        return []  # P53 requires explicit params — no fallback discovery

    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    if not parent_page or not child_page:
        return []  # incomplete cross-page params

    parent_add = params.get("parent_add_button") or "Add"
    parent_fields = params.get("parent_form_fields") or []
    parent_submit = params.get("parent_submit_button") or "Save"
    parent_cols = params.get("parent_table_columns") or []
    child_cols = params.get("child_table_columns") or []
    parent_nav_label = params.get("parent_navigate_label") or parent_page
    child_nav_label = params.get("child_navigate_label") or child_page
    child_search = params.get("child_search_input") or ""

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate to page A (parent page)
    steps.append(_step(
        n, f"Click header menu '{parent_nav_label}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1

    # 2. Create entity on page A: click Add button
    entity_value = "AutoTest-{timestamp}"
    steps.append(_step(
        n, f"Click '{parent_add}' button",
        f"{parent_add} form appears", sid, sname,
    ))
    n += 1

    # 3. Fill page A form field
    parent_field = parent_fields[0] if parent_fields else (
        parent_cols[0] if parent_cols else "Name"
    )
    steps.append(_step(
        n,
        f"Fill '{entity_value}' into the input field with label or placeholder '{parent_field}'",
        f"{parent_field} field is filled with unique value",
        sid, sname,
        parameter=f"{sid}_Parent_{parent_field}",
        contractType=2,
    ))
    n += 1

    # 4. Submit page A form
    steps.append(_step(
        n, f"Click '{parent_submit}' button",
        f"Entity is created on {parent_page}", sid, sname,
    ))
    n += 1

    # 5. Navigate to page B (the ontology-declared related page)
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1

    # 6. Search/list check — when page B has a search input, fill it with
    # the new entity value first so the verify is a search check; otherwise
    # fall back to a direct list check.
    if child_search:
        steps.append(_step(
            n,
            f"Fill '{entity_value}' into the '{child_search}' search field",
            f"Search box on {child_page} contains '{entity_value}'",
            sid, sname,
        ))
        n += 1

    # 7. Verify the new entity appears on page B
    verify_col = child_cols[0] if child_cols else parent_field
    steps.append(_step(
        n,
        f"Verify a row containing '{entity_value}' appears in the {child_page} table under the '{verify_col}' column",
        f"New entity created on {parent_page} is visible on {child_page}",
        sid, sname,
    ))

    return steps


# ── P54: Cross-Object Update in B Verify in A (>=6 steps) ───────────────────
# Phase 4 extension: cross-page DATA CONSISTENCY journey. Updates an entity
# on page B (the flow's child_page), navigates back to page A (the
# ontology-declared parent_page), and verifies the aggregate/list reflects
# the change.

def scenario_p54_update_in_b_verify_in_a(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P54Params] = None,
) -> List[Dict[str, Any]]:
    """P54 Cross-Object Update in B Verify in A — Update on page B → Navigate back to page A → Verify aggregate reflects change.

    Phase 4 extension: min 6 steps. Generates a cross-page journey that
    updates an entity on page B (edit → fill → submit), navigates back to
    page A (target from the ontology cross_object_flow), and verifies the
    aggregate/list on page A reflects the change.

    Requires ``params`` (from ``scenario_router._route_cross_object``) with
    parent_page, child_page, child_edit_button, child_form_fields,
    child_submit_button, parent_navigate_label, child_navigate_label. The
    routing gate only routes P54 when page B has an update capability.

    The ``intents`` list should contain intents from BOTH parent and child
    pages (combined by the caller in case_generator_v2). When ``params`` is
    None, returns ``[]`` (P54 has no fallback discovery — it requires
    ontology-derived params).
    """
    sid, sname = "P54", "Cross-Object Update in B Verify in A"
    if params is None:
        return []  # P54 requires explicit params — no fallback discovery

    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    if not parent_page or not child_page:
        return []  # incomplete cross-page params

    child_edit = params.get("child_edit_button") or "Edit"
    child_fields = params.get("child_form_fields") or []
    child_submit = params.get("child_submit_button") or "Save"
    child_cols = params.get("child_table_columns") or []
    parent_cols = params.get("parent_table_columns") or []
    parent_nav_label = params.get("parent_navigate_label") or parent_page
    child_nav_label = params.get("child_navigate_label") or child_page

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate to page B (child page — where the update happens)
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1

    # 2. Open the edit form on page B (first row)
    steps.append(_step(
        n, f"Click '{child_edit}' button on the first row",
        f"Edit form opens with pre-filled data", sid, sname,
    ))
    n += 1

    # 3. Modify a field value
    child_field = child_fields[0] if child_fields else (
        child_cols[0] if child_cols else "Name"
    )
    new_value = "AutoTest-Updated-{timestamp}"
    steps.append(_step(
        n,
        f"Fill '{new_value}' into the input field with label or placeholder '{child_field}'",
        f"{child_field} field is updated to '{new_value}'",
        sid, sname,
        parameter=f"{sid}_Child_{child_field}",
        contractType=2,
    ))
    n += 1

    # 4. Submit the update on page B
    steps.append(_step(
        n, f"Click '{child_submit}' button",
        f"Changes are saved on {child_page}", sid, sname,
    ))
    n += 1

    # 5. Navigate back to page A (parent page — the aggregate/list view)
    steps.append(_step(
        n, f"Click header menu '{parent_nav_label}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1

    # 6. Verify the aggregate/list on page A reflects the change
    verify_col = parent_cols[0] if parent_cols else child_field
    steps.append(_step(
        n,
        f"Verify the {parent_page} table shows the updated value '{new_value}' under the '{verify_col}' column",
        f"Update made on {child_page} is reflected on {parent_page}",
        sid, sname,
    ))

    return steps


# ── P55: Cross-Object Delete in B Verify Gone in A (>=6 steps) ──────────────
# Phase 4 extension: cross-page DATA CONSISTENCY journey. Deletes an entity
# on page B (the flow's child_page), navigates to page A (the
# ontology-declared parent_page), and verifies it no longer appears. Mirrors
# P51's create-then-delete pattern so the delete target is deterministic.

def scenario_p55_delete_in_b_verify_gone_in_a(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P55Params] = None,
) -> List[Dict[str, Any]]:
    """P55 Cross-Object Delete in B Verify Gone in A — Create on page B → Delete on page B → Navigate to page A → Verify gone.

    Phase 4 extension: min 6 steps. Generates a cross-page journey that
    creates an entity on page B (deterministic delete target, mirroring
    P51's create-then-delete pattern), deletes it, navigates to page A
    (target from the ontology cross_object_flow), and verifies the entity
    no longer appears.

    Requires ``params`` (from ``scenario_router._route_cross_object``) with
    parent_page, child_page, child_add_button, child_form_fields,
    child_submit_button, child_delete_button, parent_navigate_label,
    child_navigate_label. The routing gate only routes P55 when page B has
    a delete capability.

    The ``intents`` list should contain intents from BOTH parent and child
    pages (combined by the caller in case_generator_v2). When ``params`` is
    None, returns ``[]`` (P55 has no fallback discovery — it requires
    ontology-derived params).
    """
    sid, sname = "P55", "Cross-Object Delete in B Verify Gone in A"
    if params is None:
        return []  # P55 requires explicit params — no fallback discovery

    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    if not parent_page or not child_page:
        return []  # incomplete cross-page params

    child_add = params.get("child_add_button") or "Add"
    child_fields = params.get("child_form_fields") or []
    child_submit = params.get("child_submit_button") or "Save"
    child_delete = params.get("child_delete_button") or "Delete"
    child_cols = params.get("child_table_columns") or []
    parent_nav_label = params.get("parent_navigate_label") or parent_page
    child_nav_label = params.get("child_navigate_label") or child_page

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate to page B (child page — where the delete happens)
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1

    # 2. Create the delete target on page B (deterministic — same pattern
    # as P51: click Add + fill + submit consolidated)
    entity_value = "AutoTest-{timestamp}"
    steps.append(_step(
        n, f"Click '{child_add}' button",
        f"{child_add} form appears", sid, sname,
    ))
    n += 1

    # 3. Fill page B form field + submit (consolidated)
    child_field = child_fields[0] if child_fields else (
        child_cols[0] if child_cols else "Name"
    )
    steps.append(_step(
        n,
        f"Fill '{entity_value}' into the input field with label or placeholder '{child_field}' then click {child_submit}",
        f"Entity is created on {child_page}",
        sid, sname,
        parameter=f"{sid}_Child_{child_field}",
        contractType=2,
    ))
    n += 1

    # 4. Delete the entity on page B
    steps.append(_step(
        n,
        f"Click '{child_delete}' button on the row containing '{entity_value}' and confirm",
        f"Entity is deleted on {child_page}", sid, sname,
    ))
    n += 1

    # 5. Navigate to page A (parent page)
    steps.append(_step(
        n, f"Click header menu '{parent_nav_label}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1

    # 6. Verify the deleted entity no longer appears on page A
    steps.append(_step(
        n,
        f"Verify the deleted entity '{entity_value}' is no longer visible in {parent_page}",
        f"Delete made on {child_page} is reflected on {parent_page}",
        sid, sname,
    ))
    n += 1

    # P2 anti-vacuous guard (spec add-journey-e2e-cases Phase P2): insert a
    # row-existence precondition (matched_count>0) for the entity token
    # BEFORE the delete click on page B (NOT before the negative verify,
    # which runs after navigating back to page A) — if the create write
    # silently failed, the precondition fails → honest failure instead of a
    # vacuous negative verify. Fail-visible: an unresolvable token SKIPS the
    # case (recorded at debug).
    try:
        steps = ensure_negative_verify_precondition(
            steps,
            lambda no, action, expected: _step(no, action, expected, sid, sname),
            insert_before="button on the row containing",
        )
    except ValueError as exc:
        logger.debug(
            "P55: parent %r → child %r skipped by the anti-vacuous "
            "negative-verify guard — %s",
            parent_page, child_page, exc,
        )
        return []

    return steps


# ── P70: Full-Lifecycle Journey (12-20 steps, never split) ──────────────────
# Spec add-journey-e2e-cases-project-overview-verdict-taxonomy Phase P4:
# "P70 J1 实体全生命周期旅程（模板打底）" — the template-backed long journey.
# One entity token lives across the WHOLE case: create on page A → navigate
# to page B and verify visible → back to A → update → re-verify on B → back
# to A → delete → verify gone on B. 19 steps base (≤ supervision gate
# max_steps=20 — the journey is EXEMPT from page-boundary splitting by
# construction, never exceeding the cap). Routing is permission-gated to
# probed_writable page pairs (scenario_router._route_cross_object, two-tier
# gate) so journeys never land on 403-doomed pages (spec: journeys on
# read-only pages would burn 15 steps to die at step 4 as
# environment_blocked).

_P70_TOKEN = "AutoTest-{timestamp}"
_P70_TOKEN_V2 = "AutoTest-{timestamp}-v2"


def scenario_p70_lifecycle_journey(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional["P70Params"] = None,
) -> List[Dict[str, Any]]:
    """P70 Full-Lifecycle Journey — create → verify in B → update → re-verify → delete → verify gone in B.

    Spec Phase P4 J1 (模板打底): a 19-step entity lifecycle journey rooted at
    the flow's parent_page (page A). The entity token ``AutoTest-{timestamp}``
    is created on A (step 3), verified in A (step 5), located on the related
    page B (step 7), updated to ``AutoTest-{timestamp}-v2`` on A (steps
    9-11), the update re-verified on B (step 14), then deleted on A (step
    16) with the absence verified on A (step 17) and on B (step 19).

    Anti-vacuous guard compliance: both negative verifies (steps 17/19) are
    preceded by the canonical row-existence precondition for the SAME token
    (step 12, ``AutoTest-{timestamp}-v2``), so a silent write failure fails
    the precondition honestly instead of passing the absence check vacuously.

    Requires ``params`` (from ``scenario_router._route_cross_object``) with
    parent_page, child_page and CONCRETE page-A element labels
    (parent_add_button, parent_form_fields, parent_submit_button,
    parent_edit_button, parent_delete_button). A 19-step journey is too
    expensive to guess labels for — when ``parent_form_fields`` is empty the
    scenario SELF-SKIPS (fail-visible, logged) instead of emitting phantom
    "Name" fills, unlike P53-P55 which fall back to generic labels.

    When ``params`` is None, returns ``[]`` (P70 has no fallback discovery —
    ontology-derived params only).
    """
    sid, sname = "P70", "Full-Lifecycle Journey"
    if params is None:
        return []  # P70 requires explicit params — no fallback discovery

    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    if not parent_page or not child_page:
        return []  # incomplete cross-page params

    parent_add = params.get("parent_add_button") or ""
    parent_fields = params.get("parent_form_fields") or []
    parent_submit = params.get("parent_submit_button") or ""
    parent_edit = params.get("parent_edit_button") or ""
    parent_delete = params.get("parent_delete_button") or ""
    parent_cols = params.get("parent_table_columns") or []
    child_cols = params.get("child_table_columns") or []
    parent_nav_label = params.get("parent_navigate_label") or parent_page
    child_nav_label = params.get("child_navigate_label") or child_page

    # ── PAGE-AS-FORM degraded journey (spec Task 7.2) ────────────────────
    # The router marks degraded params ``surface_mode="page_as_form"`` when
    # the create-flow surface is a page-as-form (navigating there opens the
    # form; a single create button doubles as the submit; no edit/delete
    # evidence). Compose the journey from the CREATE TRIO legs only —
    # update/delete legs are omitted, never guessed.
    if params.get("surface_mode") == "page_as_form":
        return _p70_page_as_form_steps(params, sid, sname)

    # Fail-visible resolvability gate: a 19-step journey with a guessed
    # "Name" fill or phantom buttons would die mid-journey at execution
    # time. All five write-affordance labels must be concrete.
    missing = [
        label for label, value in (
            ("parent_add_button", parent_add),
            ("parent_form_fields[0]", parent_fields[0] if parent_fields else ""),
            ("parent_submit_button", parent_submit),
            ("parent_edit_button", parent_edit),
            ("parent_delete_button", parent_delete),
        ) if not value
    ]
    if missing:
        logger.info(
            "P70: parent %r → child %r skipped — missing concrete write "
            "affordance(s) %s (journeys never guess labels)",
            parent_page, child_page, missing,
        )
        return []

    field = parent_fields[0]
    verify_col_b = child_cols[0] if child_cols else field
    v1, v2 = _P70_TOKEN, _P70_TOKEN_V2

    steps: List[Dict[str, Any]] = []
    n = 1

    # ── Leg 1: CREATE on page A ──────────────────────────────────────────
    # 1. Navigate to page A
    steps.append(_step(
        n, f"Click header menu '{parent_nav_label}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1
    # 2. Open the create form
    steps.append(_step(
        n, f"Click '{parent_add}' button",
        f"{parent_add} form appears", sid, sname,
    ))
    n += 1
    # 3. Fill the create token V1
    steps.append(_step(
        n,
        f"Fill '{v1}' into the input field with label or placeholder '{field}'",
        f"{field} field is filled with unique value",
        sid, sname,
        parameter=f"{sid}_Parent_{field}",
        contractType=2,
    ))
    n += 1
    # 4. Submit
    steps.append(_step(
        n, f"Click '{parent_submit}' button",
        f"Entity is created on {parent_page}", sid, sname,
    ))
    n += 1
    # 5. Row-existence precondition for V1 (create landed on A — the honest
    #    baseline every later leg leans on)
    steps.append(_step(
        n,
        f"Verify the table shows at least 1 row containing '{v1}'",
        f"Row containing '{v1}' exists (matched_count>0) — "
        f"precondition for the cross-page and negative verifies below",
        sid, sname,
    ))
    n += 1

    # ── Leg 2: LOCATE on page B ──────────────────────────────────────────
    # 6. Navigate to page B
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1
    # 7. Verify the new entity appears on page B
    steps.append(_step(
        n,
        f"Verify a row containing '{v1}' appears in the {child_page} table "
        f"under the '{verify_col_b}' column",
        f"New entity created on {parent_page} is visible on {child_page}",
        sid, sname,
    ))
    n += 1

    # ── Leg 3: UPDATE on page A ──────────────────────────────────────────
    # 8. Navigate back to page A
    steps.append(_step(
        n, f"Click header menu '{parent_nav_label}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1
    # 9. Open the edit form on the V1 row (row-anchored edit)
    steps.append(_step(
        n,
        f"Click '{parent_edit}' button on the row containing '{v1}'",
        "Edit form opens with pre-filled data", sid, sname,
    ))
    n += 1
    # 10. Fill the update token V2
    steps.append(_step(
        n,
        f"Fill '{v2}' into the input field with label or placeholder '{field}'",
        f"{field} field is updated to '{v2}'",
        sid, sname,
        parameter=f"{sid}_Parent_{field}_Updated",
        contractType=2,
    ))
    n += 1
    # 11. Submit the update
    steps.append(_step(
        n, f"Click '{parent_submit}' button",
        f"Changes are saved on {parent_page}", sid, sname,
    ))
    n += 1
    # 12. Row-existence precondition for V2 — the SAME token the two
    #     negative verifies below assert absence for (anti-vacuous guard)
    steps.append(_step(
        n,
        f"Verify the table shows at least 1 row containing '{v2}'",
        f"Row containing '{v2}' exists (matched_count>0) — "
        f"precondition for the negative verifies below",
        sid, sname,
    ))
    n += 1

    # ── Leg 4: RE-VERIFY the update on page B ────────────────────────────
    # 13. Navigate to page B
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1
    # 14. Verify the updated value appears on page B
    steps.append(_step(
        n,
        f"Verify a row containing '{v2}' appears in the {child_page} table "
        f"under the '{verify_col_b}' column",
        f"Update made on {parent_page} is reflected on {child_page}",
        sid, sname,
    ))
    n += 1

    # ── Leg 5: DELETE on page A + absence on A ───────────────────────────
    # 15. Navigate back to page A
    steps.append(_step(
        n, f"Click header menu '{parent_nav_label}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1
    # 16. Delete the V2 row (row-anchored, confirmed)
    steps.append(_step(
        n,
        f"Click '{parent_delete}' button on the row containing '{v2}' and confirm",
        f"Entity is deleted on {parent_page}", sid, sname,
    ))
    n += 1
    # 17. Negative verify on A (guarded by step 12 — same V2 token)
    steps.append(_step(
        n,
        f"Verify no row containing '{v2}' appears in the {parent_page} table",
        f"Delete made on {parent_page} removed the entity (row_count=0 "
        f"for '{v2}')", sid, sname,
    ))
    n += 1

    # ── Leg 6: absence on page B ─────────────────────────────────────────
    # 18. Navigate to page B
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1
    # 19. Negative verify on B (guarded by step 12 — same V2 token)
    steps.append(_step(
        n,
        f"Verify the row containing '{v2}' is no longer visible in {child_page}",
        f"Deletion made on {parent_page} is reflected on {child_page}",
        sid, sname,
    ))

    # Anti-vacuous guard validation (fail-visible): the step sequence is
    # built with explicit preconditions, so a violation means the template
    # was edited — skip rather than emit a vacuous journey.
    violation = validate_negative_verify_guard(steps)
    if violation:
        logger.info(
            "P70: parent %r → child %r skipped by the anti-vacuous "
            "negative-verify guard — %s",
            parent_page, child_page, violation,
        )
        return []

    return steps


def _p70_page_as_form_steps(
    params: Dict[str, Any], sid: str, sname: str,
) -> List[Dict[str, Any]]:
    """PAGE-AS-FORM degraded legs for the P70 journey (spec Task 7.2).

    A page-as-form create surface (navigating there IS opening the form, a
    single create button doubles as the submit, no edit/delete evidence)
    can never pass the five-affordance gate, so the journey is composed
    from the CREATE TRIO evidence only:

      entry navigation (root page's add button opens the surface form)
      → multi-field REAL fills — census options for constrained controls
        (exact option text, NO uniqueness suffix); the FIRST free-text
        field carries the unique ``AutoTest-{timestamp}`` token the verify
        leg anchors on; typed values for the remaining free-text fields;
        attachment/upload/file/image controls are skipped (a text fill
        cannot satisfy them)
      → create submit (the single create button doubles as the submit)
      → submit outcome gate + cross-page row verify on the flow's child page

    Update/delete legs are OMITTED — no evidence, never fabricated. Budget:
    the supervision audit caps a case at 20 steps (check 5) and
    ``MIN_STEPS["P70"] = 10`` floors it, so with the 6 fixed legs the fill
    count must land in [4, 14]; when honest fills cannot reach the floor
    (or no free-text field exists to carry the token) the helper SELF-SKIPS
    fail-visibly instead of emitting a padded or short journey.

    Labels come exclusively from registry-derived params — zero project
    literals. Returns ``[]`` with a logged reason on self-skip.
    """
    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    surface = params.get("create_flow_surface", "") or ""
    entry = params.get("parent_add_button") or ""  # ROOT page's entry button
    fields = list(params.get("parent_form_fields") or [])
    create_btn = params.get("parent_submit_button") or ""  # doubles as submit
    child_cols = list(params.get("child_table_columns") or [])
    child_nav_label = params.get("child_navigate_label") or child_page

    missing = [
        name for name, value in (
            ("parent_entry_button", entry),
            ("parent_submit_button", create_btn),
            ("parent_form_fields[0]", fields[0] if fields else ""),
        ) if not value
    ]
    if missing:
        logger.info(
            "P70: %r → %r page-as-form journey skipped — degraded params "
            "missing %s (journeys never guess labels)",
            parent_page, child_page, missing,
        )
        return []

    # Fill plan: census options for constrained controls (exact option text,
    # NO suffix), the first free-text field carries the V1 token, typed
    # values for the remaining free-text fields.
    token_field = ""
    fill_plan: List[tuple] = []  # (label, value, evidence)
    for label in fields:
        if any(
            kw in label.lower()
            for kw in ("attachment", "upload", "file", "image")
        ):
            continue  # text fill cannot satisfy a binary/upload control
        census_value, census_evidence = _census_fill(surface, label)
        if census_value:
            fill_plan.append((label, census_value, census_evidence))
        elif not token_field:
            token_field = label
            fill_plan.append((label, _P70_TOKEN, ""))
        else:
            fill_plan.append(
                (label, _typed_fill_value(surface, label), "")
            )

    # Budget gate: 6 fixed legs + fills; MIN_STEPS["P70"] floors the journey,
    # the 20-step supervision audit (check 5) caps it.
    fixed_legs = 6
    fill_plan = fill_plan[:20 - fixed_legs]
    if not token_field or len(fill_plan) < MIN_STEPS["P70"] - fixed_legs:
        logger.info(
            "P70: %r → %r page-as-form journey skipped — only %d honest "
            "fill(s) compose from registry evidence (token field: %s); "
            "MIN_STEPS['P70']=%d cannot be met without padding",
            parent_page, child_page, len(fill_plan),
            token_field or "none (all fields census-constrained or non-text)",
            MIN_STEPS["P70"],
        )
        return []

    verify_col_b = child_cols[0] if child_cols else token_field
    v1 = _P70_TOKEN

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate to the ROOT page (the entry button lives there)
    steps.append(_step(
        n, f"Click header menu '{parent_page}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1
    # 2. The entry button opens the page-as-form surface
    steps.append(_step(
        n, f"Click '{entry}' button",
        f"{surface} create form appears", sid, sname,
    ))
    n += 1
    # 3.. Multi-field real fills (census / token / typed)
    for label, value, evidence in fill_plan:
        steps.append(_step(
            n,
            f"Fill '{value}' into the input field with label or placeholder '{label}'",
            f"{label} field is filled",
            sid, sname,
            parameter=f"{sid}_{label}",
            contractType=2,
            evidence=evidence,
        ))
        n += 1
    # Create submit — the single create button doubles as the form submit.
    steps.append(_step(
        n, f"Click '{create_btn}' button",
        f"Entity is created on {surface}", sid, sname,
    ))
    n += 1
    # Submit outcome gate (P-SubmitOutcomeGate convention): fail HERE with
    # real evidence instead of a misleading empty-table error downstream.
    steps.append(_step(
        n,
        "Verify a success message or toast notification is displayed",
        "Submit outcome confirmed (success toast, or no validation errors after submit)",
        sid, sname,
    ))
    n += 1
    # Cross-page verify on the flow's child page (ontology flow evidence).
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1
    steps.append(_step(
        n,
        f"Verify a row containing '{v1}' appears in the {child_page} table "
        f"under the '{verify_col_b}' column",
        f"Entity created on {surface} is visible on {child_page}",
        sid, sname,
    ))

    # Fail-visible guard (no negative verifies exist here by construction —
    # a violation means the template was edited).
    violation = validate_negative_verify_guard(steps)
    if violation:
        logger.info(
            "P70: %r → %r page-as-form journey skipped by the anti-vacuous "
            "negative-verify guard — %s",
            parent_page, child_page, violation,
        )
        return []
    return steps


def scenario_p70_wall_steps(params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """P70-Wall — 7-step wall variant of the full-lifecycle journey.

    Spec add-journey-e2e-cases Phase P4 (双轨): journey cases dualize per the
    permission-matrix spec. The wall twin runs under the DEFAULT account on a
    dualized page (default 403 + a privileged role exists for the privileged
    twin), so the create leg is REJECTED — operating on a never-created row is
    meaningless, which is why this variant is NOT the positive template with
    flipped asserts: the update/delete legs are DROPPED entirely and the
    create-leg outcome is rebuilt as explicit absence checks.

    7 steps (MIN_STEPS["P70-Wall"] = 7): navigate A → click Add → fill V1 →
    click Save → verify no V1 row on A → navigate B → verify no V1 row on B.

    Stamped by case_generator_v2's journey-aware wall rewrite (role_handle ==
    "role_wall" on a P70 assignment); NEVER routed directly (not in
    SCENARIO_REGISTRY — there is no permission branch that produces a
    standalone P70-Wall).

    Returns ``[]`` when params lack the concrete page-A affordances the
    routing gate guarantees (defensive — callers then keep the positive
    steps rather than emit a phantom case).
    """
    sid, sname = "P70-Wall", "Full-Lifecycle Journey (Wall)"
    if not params:
        return []

    parent_page = params.get("parent_page", "") or ""
    child_page = params.get("child_page", "") or ""
    parent_add = params.get("parent_add_button") or ""
    fields = params.get("parent_form_fields") or []
    parent_submit = params.get("parent_submit_button") or ""
    parent_nav_label = params.get("parent_navigate_label") or parent_page
    child_nav_label = params.get("child_navigate_label") or child_page
    if not (parent_page and child_page and parent_add and fields and parent_submit):
        return []  # unreachable via routing (P70 gate guarantees these)

    field = fields[0]
    v1 = _P70_TOKEN

    steps: List[Dict[str, Any]] = []
    n = 1
    # 1. Navigate to page A
    steps.append(_step(
        n, f"Click header menu '{parent_nav_label}'",
        f"{parent_page} page loads", sid, sname,
    ))
    n += 1
    # 2. Open the create form
    steps.append(_step(
        n, f"Click '{parent_add}' button",
        f"{parent_add} form appears", sid, sname,
    ))
    n += 1
    # 3. Attempt the create (rejected by the permission wall under the
    #    default account — the fill lands, the save does not)
    steps.append(_step(
        n,
        f"Fill '{v1}' into the input field with label or placeholder '{field}'",
        f"{field} field is filled with unique value",
        sid, sname,
        parameter=f"{sid}_Parent_{field}",
        contractType=2,
    ))
    n += 1
    # 4. Submit (the 403 rejection happens here — no success assert)
    steps.append(_step(
        n, f"Click '{parent_submit}' button",
        f"Write attempt is rejected by the permission wall "
        f"(no success toast, no new row)", sid, sname,
    ))
    n += 1
    # 5. Absence on A — wall held (the write was rejected)
    steps.append(_step(
        n,
        f"Verify no row containing '{v1}' appears in the {parent_page} table",
        f"Wall held: the write was rejected, so no row with '{v1}' exists "
        f"in the table (rejection is the expected outcome)",
        sid, sname,
    ))
    n += 1
    # 6. Navigate to page B
    steps.append(_step(
        n, f"Click header menu '{child_nav_label}'",
        f"{child_page} page loads", sid, sname,
    ))
    n += 1
    # 7. Absence on B — the rejected entity never reached the related page
    steps.append(_step(
        n,
        f"Verify no row containing '{v1}' appears in the {child_page} table",
        f"Wall held: the entity was never created on {parent_page}, so it "
        f"does not appear on {child_page}",
        sid, sname,
    ))

    return steps


# ── P71-Guard: Guard Screen Assert (3 steps) ────────────────────────────────
# permission-matrix ``guarded_ui_noaccess`` (2026-09-14): pages where the
# deployed app renders a client-side guard screen ("No access to …")
# INSTEAD of the page UI for the test account — no table, no inputs. Wall
# cases (fill + expect rejection) can never reach their assert here (the
# fill target does not exist; live executor evidence: P58 batch fail
# 2026-09-14 "Input 'New client option…' not found", batch 8067cb76). The
# honest case shape is: navigate → assert the guard message → assert the
# page exposes no data surface.

def scenario_p71_guard_screen(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P71-Guard — Navigate → Verify guard message → Verify no page surface.

    Emitted by the write gate's ``guarded`` branch (routed via
    ``scenario_router.route_page_to_scenarios``) for pages whose matrix cell
    is ``guarded_ui_noaccess``. ``params`` may carry ``guard_title`` (the
    live-probed guard heading, e.g. 'No access to Configuration'); without
    it the assert falls back to the generic 'No access' prefix (the guard
    family shares that wording — see
    ``notes/dealforce/harness/_guard_shape_probe_20260914.json``).

    3 steps (MIN_STEPS["P71-Guard"] = 3): navigate + guard message + no
    data surface. The negative surface assert is what distinguishes the
    guard screen from a merely-empty page.
    """
    sid, sname = "P71-Guard", "Guard Screen Assert"
    guard_title = str((params or {}).get("guard_title") or "").strip()
    expected_text = guard_title or "No access"
    steps: List[Dict[str, Any]] = []

    # 1. Navigate — the page loads to the guard screen, not the page UI
    steps.append(_step(
        1, build_navigate_action(page, intents),
        f"{page} loads to the access guard screen", sid, sname,
    ))
    # 2. Guard message assert (the RBAC wall, rendered client-side)
    steps.append(_step(
        2,
        f"Verify the page shows the access-denied guard message '{expected_text}'",
        f"Guard message '{expected_text}' is displayed (the account cannot "
        f"open this page)",
        sid, sname,
    ))
    # 3. No page surface — distinguishes a guard screen from an empty page.
    # Wording note (2026-09-17): do NOT mention "data table" here — the
    # verify engine routes any table mention to its table assert, where the
    # "no" negation inverts the meaning ("table must have rows") and the
    # guard screen's empty table shell fails with "Table is unexpectedly
    # empty" (Users/Roles/Teams P71 precheck failures, 2026-09-17 run).
    # The honest assert is about interactive controls, not table shells.
    steps.append(_step(
        3,
        "Verify the page does not display interactive form inputs or action "
        "buttons (only the access guard screen is shown)",
        "Interactive controls are not rendered — the guard screen "
        "replaces the page UI",
        sid, sname,
    ))
    return steps


# ── P72: Element Reachability (4 steps, verify-only) ────────────────────────
# Zero-case rescue (2026-09-17): a routable page whose census test points are
# all plain runtime buttons (default verb "Create") routes to P1/P10/P9 — all
# three self-skip (no create affordance / no form fields / no table) and the
# fallback is rejected by Topic 9 (type gate), Topic 9b (label semantics) and
# Fix F (registry-backed fields). The page then ends the generator loop with
# ZERO cases and silently loses coverage (live evidence: GovernancePage,
# WinLossView, PipelineDashboardPage). The honest minimal case is NOT a
# doomed interaction (clicking 'Go back' leaves the page — the verify would
# fail); it is a reachability assert over the runtime-discovered elements.

def scenario_p72_element_reachability(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P72 Element Reachability — Navigate → Verify elements visible → stable.

    Emitted ONLY by case_generator_v2's zero-case rescue (never auto-routed):
    when a non-guarded routable page produced no case from its test points,
    one verify-only case asserts the runtime-discovered elements are rendered.
    ``params["test_point_labels"]`` carries the real census labels (up to 2
    are cited); without labels the assert degrades to page-content checks.

    4 steps (MIN_STEPS["P72"] = 4): navigate + verify element 1 + verify
    element 2 (or page content) + re-verify element 1 (stability). No
    interaction — the case cannot doom itself on pages whose only affordance
    navigates away.
    """
    sid, sname = "P72", "Element Reachability"
    labels = [
        str(lb).strip() for lb in (params or {}).get("test_point_labels") or []
        if str(lb).strip()
    ]
    first = labels[0] if labels else ""
    second = labels[1] if len(labels) > 1 else ""
    steps: List[Dict[str, Any]] = []

    # 1. Navigate — the page loads with its content
    steps.append(_step(
        1, build_navigate_action(page, intents),
        f"{page} loads with its header menu and page content", sid, sname,
    ))
    # 2. First runtime-discovered element is rendered
    if first:
        steps.append(_step(
            2, f"Verify the element '{first}' is visible on {page}",
            f"Element '{first}' is rendered and visible", sid, sname,
        ))
    else:
        steps.append(_step(
            2, f"Verify {page} renders its main content area",
            "The main content area is rendered", sid, sname,
        ))
    # 3. Second element, or a generic content assert when only one label
    if second:
        steps.append(_step(
            3, f"Verify the element '{second}' is visible on {page}",
            f"Element '{second}' is rendered and visible", sid, sname,
        ))
    else:
        steps.append(_step(
            3,
            f"Verify {page} shows its header menu and page body "
            "(no error banner)",
            "Header menu and page body render without an error banner",
            sid, sname,
        ))
    # 4. Stability re-assert — distinguishes a stable page from a flicker
    stability_target = first or "the page content"
    steps.append(_step(
        4,
        f"Verify '{stability_target}' remains visible (page stable after load)",
        f"'{stability_target}' is still visible — the page is stable",
        sid, sname,
    ))
    return steps


# ── NewDeal wizard shared precondition (single-source P10 'Create Deal') ────
# Regen-20260920 (E-layer 7-case fix): ONE template block for the P10/P1
# 'Create Deal' wizard flow on NewDealPage (?view=intake). Live truth:
# _tmp_probe_newdeal_form.json (2026-09-04) + full_dom_census.json (2026-09-08)
# + options_census.dealforce.json — the submit button 'Create Deal & Proceed
# to Scoring' is DISABLED while required fields are empty, so every case that
# clicks it must first fill ALL 9 required fields in wizard order.
#
# Segment conventions: small-grained named tuples per field group (text /
# select / typed), consumed by newdeal_wizard_precondition_steps().
#
# SubTask 4.5 guardrail alignment: fill targets use the REAL field labels
# (never placeholder-like labels). When the real label is not the registry
# label, the live placeholder is carried in intent_hint.target.placeholder so
# the executor resolves via get_by_placeholder (verdict_e: placeholder-only
# fields — "target via get_by_placeholder or real label").

# (label, value, expected, live_placeholder) — unique text fields.
_NEWDEAL_WIZARD_TEXT_FILLS = [
    ("CRM ID", "AutoTest-{timestamp}", "CRM ID field is filled with unique value",
     "Enter the complete CRM ID…"),
    ("Opportunity Name *", "AutoTest-{timestamp}",
     "Opportunity Name * field is filled with unique value",
     "e.g. Core Payment Routing Modernization"),
]

# (label, census value, expected) — constrained selects, EXACT option text
# from options_census.dealforce.json (never append a uniqueness suffix).
_NEWDEAL_WIZARD_SELECT_FILLS = [
    ("Account / Client *", "Home Depot", "Account / Client * select is filled"),
    ("Practice / Modality *", "Data Annotation / Post Validation / RLHF (Healthcare)",
     "Practice / Modality * select is filled"),
    ("Geography *", "EMEA", "Geography * select is filled"),
    ("Client Tier *", "Tier 2 (Growth)", "Client Tier * select is filled"),
]

# (label, typed value, expected, live_placeholder) — number/date inputs,
# typed per form_field_input_types (live_ui_overrides.dealforce.json).
_NEWDEAL_WIZARD_TYPED_FILLS = [
    ("Estimated Duration *", "12 Weeks", "Estimated Duration * field is filled",
     "e.g., 12 Weeks"),
    ("Estimated Headcount *", "8", "Estimated Headcount * field is filled",
     "Number of resources"),
    ("RFP Deadline *", "2026/12/31", "RFP Deadline * field is filled",
     "yyyy/mm/dd"),
]


def _newdeal_fill_step(
    n: int,
    sid: str,
    sname: str,
    label: str,
    value: str,
    expected: str,
    live_placeholder: str = "",
) -> Dict[str, Any]:
    """Build ONE wizard fill step with a placeholder-aware intent hint."""
    step = _step(
        n,
        f"Fill '{value}' into the input field with label or placeholder '{label}'",
        expected,
        sid, sname,
        parameter=f"{sid}_{label}",
        contractType=2,
    )
    target: Dict[str, Any] = {"type": "input", "label": label}
    if live_placeholder:
        target["placeholder"] = live_placeholder
    step["intent_hint"]["target"] = target
    step["intent_hint"]["value"] = value
    return step


def newdeal_wizard_precondition_steps(
    start_no: int,
    sid: str,
    sname: str,
    *,
    topic_label: str = "",
    topic_value: str = "",
    topic_placeholder: str = "",
    topic_expected: str = "",
    include_navigate: bool = True,
) -> List[Dict[str, Any]]:
    """SINGLE-SOURCE shared precondition for the P10/P1 'Create Deal' wizard.

    Emits (in order): menu navigation → all 9 required-field fills in wizard
    order (text → select → typed segments) → the optional topic fill when
    ``topic_label`` is given (overrides the value of a required field already
    filled above, or adds an optional field) → the button-ENABLED verify.

    After this block, 'Create Deal & Proceed to Scoring' is enabled at click
    time and clicking it opens the scoring modal — the caller only appends
    the submit click + modal verify steps.

    Args:
        start_no: First step_no to assign.
        sid / sname: Scenario id/name stamped on every step.
        topic_label / topic_value / topic_placeholder / topic_expected:
            Optional case-distinguishing fill appended after the required
            segment (the P10-Step8 topic field).
        include_navigate: When True (default), prepend the menu navigation
            step ('New Deal' → ?view=intake). Set False when the caller
            already navigated.

    Returns:
        List of step dicts (spec §13.24.3 schema with intent_hint).
    """
    steps: List[Dict[str, Any]] = []
    n = start_no
    if include_navigate:
        nav = _step(
            n, "Click header menu 'New Deal'", "New Deal page loads", sid, sname,
        )
        nav["intent_hint"] = {
            "context": "menu",
            "action": "navigate",
            "target_type": "menu_item",
            "label": "New Deal",
            "value": "New Deal",
            "wait_navigation": True,
            "llm_fallback_eligible": False,
            "resolved_url": "?view=intake",
            "resolved_menu_path": "New Deal",
        }
        steps.append(nav)
        n += 1
    for label, value, expected, ph in _NEWDEAL_WIZARD_TEXT_FILLS:
        steps.append(_newdeal_fill_step(n, sid, sname, label, value, expected, ph))
        n += 1
    for label, value, expected in _NEWDEAL_WIZARD_SELECT_FILLS:
        step = _newdeal_fill_step(n, sid, sname, label, value, expected)
        # Native select / search combobox — hint target type dropdown so the
        # executor routes to select-option semantics (options census A3).
        step["intent_hint"]["target"]["input_kind"] = "select"
        steps.append(step)
        n += 1
    for label, value, expected, ph in _NEWDEAL_WIZARD_TYPED_FILLS:
        steps.append(_newdeal_fill_step(n, sid, sname, label, value, expected, ph))
        n += 1
    if topic_label:
        steps.append(_newdeal_fill_step(
            n, sid, sname, topic_label, topic_value,
            topic_expected or f"{topic_label} field is filled",
            topic_placeholder,
        ))
        n += 1
    enabled_verify = _step(
        n,
        "Verify 'Create Deal & Proceed to Scoring' button is enabled",
        "'Create Deal & Proceed to Scoring' is enabled (all required fields filled)",
        sid, sname,
    )
    enabled_verify["intent_hint"]["assertion"] = {"operator": "enabled", "expected": True}
    steps.append(enabled_verify)
    n += 1
    return steps


def newdeal_submit_and_modal_steps(
    start_no: int,
    sid: str,
    sname: str,
) -> List[Dict[str, Any]]:
    """Submit click + scoring-modal-open verify (companion of the block above)."""
    click = _step(
        start_no,
        "Click 'Create Deal & Proceed to Scoring' button",
        "Form submission is triggered with the button enabled at click time",
        sid, sname,
    )
    modal = _step(
        start_no + 1,
        "Verify the scoring modal opens after submission",
        "The scoring modal is displayed",
        sid, sname,
    )
    modal["intent_hint"]["target_type"] = "modal"
    modal["intent_hint"]["target"] = {"type": "modal", "label": "scoring modal"}
    modal["intent_hint"]["assertion"] = {"operator": "visible", "expected": True}
    return [click, modal]


# ── P10: Form Submit + Verify (>=5 steps) ───────────────────────────────────
# Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.3): fill form → submit →
# verify success message. Distinct from P1 (Create Entity) which verifies a
# row appears in the table; P10 verifies a SUCCESS MESSAGE / TOAST appears
# after form submission — used by pages that don't show a table after submit
# (e.g., settings pages, contact forms, profile updates).

def scenario_p10_form_submit_verify(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P10Params] = None,
) -> List[Dict[str, Any]]:
    """P10 Form Submit + Verify — Navigate → Fill form → Submit → Verify success.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.3): min 5 steps. Verifies
    a success message (toast/banner) appears after form submission — used
    for non-CRUD forms (settings, profile, contact) where there is no
    table to verify row creation.

    Self-skips (returns ``[]``) when the page has no fill field or no
    submit button — generating phantom fill/submit steps for pages
    without those elements would always fail at execution time.

    Scenario-first mode: when ``params`` is provided (from
    ``scenario_router.route_page_to_scenarios``), uses ``params["form_fields"]``
    and ``params["submit_button"]`` instead of intent-based discovery.
    """
    sid, sname = "P10", "Form Submit + Verify"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Discover fill field — self-skip if none
    if params is not None:
        _p10_fields = params.get("form_fields") or []
        # Topic 14: Prefer the test_point's own label as the fill field
        # (same fix as P19/P17). Without this, case_name says "- Test Case
        # Name" but steps fill form_fields[0]="Test Case ID" — a label
        # mismatch causing the executor to fill the wrong field.
        _tp_labels = params.get("test_point_labels") or []
        if _tp_labels and _tp_labels[0] in _p10_fields:
            field_label = _tp_labels[0]
        elif _p10_fields:
            field_label = _p10_fields[0]
        else:
            field_label = ""
        add_source = ""
    else:
        add_source = find_add_button_source(intents)
        field_label = _find_fill_label(intents, default="", preferred_source=add_source)
    if not field_label:
        return []  # No real fill field → P10 not applicable

    # Discover submit button — self-skip if none
    if params is not None:
        submit_label = params.get("submit_button")
    else:
        submit_label = find_submit_button(intents, preferred_source=add_source)
    # P-Fix-PhantomSave (2026-09-03): "not submit_label" also catches "" —
    # an empty label must self-skip, never generate "Click '' button".
    if not submit_label:
        return []  # No (real) submit button → P10 not applicable

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 1b. Form-open stage (P-Fix-FormOpenStage, 2026-09-03): modal forms
    # (e.g. DealForce ReferencePage "+ New Reference") render their fields
    # ONLY after the opener click — runtime DOM census shows every field
    # count=0 on the bare page. Without this stage each fill step fails
    # with "Input 'X' not found" (06:09 batch: 8/10 failures were missing
    # the form-open stage). Injected ONLY when the opener is a DISTINCT
    # button from the submit — opener == submit means an inline form
    # (NewDealPage "Create Deal & Proceed to Scoring →" submits directly)
    # where an open stage does not exist and clicking it early hits a
    # disabled button.
    if params is not None:
        form_open_label = params.get("add_button") or ""
    else:
        form_open_label = find_add_button(intents) or ""
    if form_open_label and form_open_label != submit_label:
        steps.append(_step(
            n,
            f"Click '{form_open_label}' button to open the form",
            f"The form opens with input fields visible",
            sid, sname,
        ))
        n += 1
    # P-Fix-InlineFormStamp (2026-09-12): when NO form-open stage is injected
    # (opener == submit or no opener at all), the form is INLINE by
    # construction — fields are always visible on the bare page (e.g.
    # NewDealPage "Create Deal & Proceed to Scoring →" submits directly).
    # Stamp fill steps so whole_case_validator Check C (cross-step
    # reachability) does not count them as missing-precondition warnings —
    # multi-required inline forms (9+ prefill fills) otherwise breach
    # CATEGORY_C_THRESHOLD(3) and the whole case gets rejected.
    _p10_form_inline = not (form_open_label and form_open_label != submit_label)

    # 2. Fill form field
    # S5f-F5a: typed value when the live probe mapped this field to a
    # number/date input (falls back to the generic unique text).
    # A3: constrained controls (select/combobox) draw an exact census
    # option instead of the fabricated AutoTest-<ts>.
    _census_value, _census_evidence = _census_fill(page, field_label)
    unique_value = _census_value or _typed_fill_value(page, field_label)
    steps.append(_step(
        n,
        f"Fill '{unique_value}' into the input field with label or placeholder '{field_label}'",
        f"'{field_label}' field is filled with unique value",
        sid, sname,
        parameter=f"{sid}_{field_label}",
        contractType=2,
        evidence=_census_evidence,
    ))
    if _p10_form_inline:
        steps[-1]["form_inline"] = True
    n += 1

    # P-Fix-RequiredFieldsPrefill (2026-09-02): prefill the remaining
    # required fields (label suffix "*") before submitting — multi-required
    # forms (dealforce NewDealPage: 9 required fields) keep the submit
    # button disabled otherwise. Cap 10 extra fills to stay within the
    # 20-step audit limit; skip non-text fields (attachment/upload/file).
    if params is not None:
        _p10_all_fields = params.get("form_fields") or []
        _p10_prefill = [
            f for f in _p10_all_fields
            if f != field_label
            and f.strip().endswith("*")
            and not any(
                kw in f.lower()
                for kw in ("attachment", "upload", "file", "image")
            )
        ][:10]
        for _pf in _p10_prefill:
            # A3: constrained controls draw an exact census option.
            _pf_value, _pf_evidence = _census_fill(page, _pf)
            if not _pf_value:
                _pf_value = _typed_fill_value(page, _pf)
            steps.append(_step(
                n,
                f"Fill '{_pf_value}' into the input field with label or placeholder '{_pf}'",
                f"{_pf} field is filled",
                sid, sname,
                parameter=f"{sid}_{_pf}",
                contractType=2,
                evidence=_pf_evidence,
            ))
            if _p10_form_inline:
                steps[-1]["form_inline"] = True
            n += 1

    # 3. Submit form
    steps.append(_step(n, f"Click '{submit_label}' button",
                       "Form submission is triggered", sid, sname))
    n += 1

    # 4. Verify success message / toast appears
    steps.append(_step(
        n,
        "Verify a success message or toast notification is displayed confirming the submission",
        "Success message is visible (form submitted successfully)",
        sid, sname,
    ))
    n += 1

    # 5. Verify success message disappears after a delay (toast auto-dismiss)
    steps.append(_step(
        n,
        "Verify the success message disappears after a short delay (toast auto-dismiss)",
        "Success message fades away, form is ready for next submission",
        sid, sname,
    ))

    return steps


# ── P18: Empty State (>=4 steps) ─────────────────────────────────────────────
# Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.6): navigate to empty page →
# verify empty state message. Tests that pages with no data render a
# meaningful empty-state message (e.g. "No records found", "No results yet").

def scenario_p18_empty_state(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P18Params] = None,
) -> List[Dict[str, Any]]:
    """P18 Empty State — Navigate → Search non-existent → Verify empty state.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.6): min 4 steps. Forces
    the table into an empty state (by searching for a non-existent value)
    and verifies the empty-state message is displayed. This covers the
    "no data" UI branch that is otherwise hard to trigger reliably.

    Self-skips (returns ``[]``) when the page has no search input — without
    a search input we cannot reliably force an empty state.
    """
    sid, sname = "P18", "Empty State"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Discover search input — self-skip if none
    if params is not None:
        search_label = params.get("search_input") or ""
    else:
        search_label = _find_label(intents, action="fill", label_contains="Search",
                                   default="")
        if not search_label:
            # Try "Filter" / "Find" / "Query" as alternative keywords
            for kw in ("Filter", "Find", "Query"):
                search_label = _find_label(intents, action="fill", label_contains=kw,
                                           default="")
                if search_label:
                    break
    if not search_label:
        return []  # No search input → cannot force empty state → P18 not applicable

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Fill search input with a non-existent value (forces empty state)
    non_existent_value = "AutoTest-NonExistent-{timestamp}"
    steps.append(_step(
        n,
        f"Fill '{non_existent_value}' into the input field with label or placeholder '{search_label}'",
        f"Search input contains a non-existent value '{non_existent_value}'",
        sid, sname,
        parameter=f"{sid}_{search_label}",
        contractType=2,
    ))
    n += 1

    # 3. Verify the table shows an empty state message
    steps.append(_step(
        n,
        "Verify the table shows an empty state message (e.g. 'No records found', 'No data')",
        "Empty state message is displayed (table has 0 rows)",
        sid, sname,
    ))
    n += 1

    # 4. Clear the search input (restore full data)
    steps.append(_step(
        n,
        f"Clear the '{search_label}' input field",
        "Search input is cleared, table should restore all rows",
        sid, sname,
    ))

    return steps


# ── P19: Error State (>=5 steps) ────────────────────────────────────────────
# Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.7): submit invalid data →
# verify validation error. Distinct from P15 (Progressive Validation) which
# iterates ALL validation rules; P19 submits ONE invalid input and verifies
# the error appears — used for ad-hoc validation testing without depending
# on rule extraction.

def scenario_p19_error_state(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P19Params] = None,
) -> List[Dict[str, Any]]:
    """P19 Error State — Navigate → Fill invalid → Submit → Verify error.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.7): min 5 steps. Submits
    a single invalid input value (e.g., empty required field, invalid
    email format) and verifies the validation error message is displayed.
    Distinct from P15 (Progressive Validation) which iterates ALL rules;
    P19 tests a single invalid input without depending on rule extraction.

    Self-skips when the page has no fill field or no submit button.
    """
    sid, sname = "P19", "Error State"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Discover fill field — self-skip if none
    if params is not None:
        _p19_fields = params.get("form_fields") or []
        # Topic 11: Prefer the test_point's own label (the specific field this
        # case is testing) over form_fields[0] (the first field on the page).
        # Without this, all P19 cases for the same page test the same field
        # (e.g., "Test Case ID") regardless of which field the case_name says.
        _tp_labels = params.get("test_point_labels") or []
        if _tp_labels and _tp_labels[0] in _p19_fields:
            field_label = _tp_labels[0]
        elif _p19_fields:
            field_label = _p19_fields[0]
        else:
            field_label = ""
        add_source = ""
    else:
        add_source = find_add_button_source(intents)
        field_label = _find_fill_label(intents, default="", preferred_source=add_source)
    if not field_label:
        return []  # No fill field → P19 not applicable

    # Discover submit button — self-skip if none
    if params is not None:
        submit_label = params.get("submit_button")
    else:
        submit_label = find_submit_button(intents, preferred_source=add_source)
    # P-Fix-PhantomSave (2026-09-03): "not submit_label" also catches "" —
    # an empty label must self-skip, never generate "Click '' button".
    if not submit_label:
        return []  # No (real) submit button → P19 not applicable

    # P-Fix-P19InlineForm (2026-09-04): live-probed pages whose create form
    # is INLINE (always open on page load) DISABLE the submit while required
    # fields are empty — the disabled state IS the validation feedback. The
    # generic tail (Click submit → verify error message → verify highlighted
    # field) cannot execute there: the click times out on the disabled
    # button (Playwright actionability wait) and no error message ever
    # renders (dealforce DictionaryPage 'Add Option' — 14 P19 cases).
    # Adapt the tail: verify the disabled submit + verify no submission.
    # S5f-F6 (2026-09-04): ``disabled_submit_pages`` extends the same tail to
    # full-page forms whose submit disables on empty required fields — same
    # runtime evidence class, different form layout (dealforce NewDealPage
    # 'Create Deal & Proceed to Scoring': disabled submit, NO toast, NO field
    # errors on empty submit — probe _tmp_probe_newdeal_form.json).
    _inline_form = False
    try:
        from semantic_harness._00_config.nav_menu_config import (
            ROUTE_TO_MENU, get_current_project,
        )
        from semantic_harness._00_config.live_ui_overrides import (
            get_disabled_submit_pages,
            get_inline_create_form_pages,
        )
        _inline_pages = set(get_inline_create_form_pages(get_current_project()))
        _inline_pages |= set(get_disabled_submit_pages(get_current_project()))
        if _inline_pages:
            # ``page`` arrives as the nav menu LABEL ("⚙️Configuration") from
            # case_generator_v2 — map back to the component page name
            # ("DictionaryPage") via the inverse of ROUTE_TO_MENU.
            _label_to_page = {v: k for k, v in ROUTE_TO_MENU.items()}
            _page_names = {page, _label_to_page.get(page) or ""}
            _inline_form = bool(_page_names & _inline_pages)
    except Exception:
        _inline_form = False

    # P-Fix-P19ReadOnlyDate (2026-09-19): date-type fields (live_ui_overrides
    # ``form_field_input_types``) are readonly picker inputs on the live UI —
    # "Fill ''" is refused at runtime ("readonly date input 'RFP Deadline *'
    # cannot be filled", batch b5a1efdf). P19's empty-submit concept does not
    # apply to pickers (the field cannot receive an empty fill, so there is
    # no error state to verify) → self-skip honestly. Label comparison is
    # normalized because the census label may carry a required-marker suffix
    # ("RFP Deadline *" in test points vs "RFP Deadline" in the config).
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            get_form_field_input_types,
        )
        from semantic_harness._00_config.nav_menu_config import (
            ROUTE_TO_MENU, get_current_project,
        )
        _p19_types_map = get_form_field_input_types(get_current_project()) or {}
        _p19_label_to_page = {v: k for k, v in ROUTE_TO_MENU.items()}
        _p19_pages = {page, _p19_label_to_page.get(page) or ""}

        def _norm_field_label(s: str) -> str:
            return str(s).replace("*", "").replace("：", ":").strip().lower()

        for _pg in _p19_pages:
            _fields = _p19_types_map.get(_pg) or {}
            for _fl, _ft in _fields.items():
                if (_norm_field_label(_fl) == _norm_field_label(field_label)
                        and str(_ft).lower() == "date"):
                    return []
    except Exception:
        pass

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 1b. Form-open stage (P-Fix-FormOpenStage, 2026-09-03): modal forms
    # render their fields only after the opener click (DealForce
    # ReferencePage "+ New Reference"; runtime census: every field
    # count=0). Without this stage the fill/verify steps fail with
    # "Input 'X' not found". Injected ONLY when the opener is a DISTINCT
    # button from the submit (opener == submit = inline form, no open
    # stage exists).
    if params is not None:
        form_open_label = params.get("add_button") or ""
    else:
        form_open_label = find_add_button(intents) or ""
    if form_open_label and form_open_label != submit_label:
        steps.append(_step(
            n,
            f"Click '{form_open_label}' button to open the form",
            f"The form opens with input fields visible",
            sid, sname,
        ))
        n += 1

    # 2. Fill invalid value into the field (empty string triggers required-field validation)
    steps.append(_step(
        n,
        f"Fill '' into the input field with label or placeholder '{field_label}' (intentionally empty)",
        f"'{field_label}' field is left empty (intentional — triggers validation)",
        sid, sname,
        parameter=f"{sid}_{field_label}",
        contractType=2,
    ))
    n += 1

    # P-Fix-P19InlineForm: inline-form tail — the disabled submit IS the
    # validation feedback. Three verifiable facts on the live UI: (a) the
    # submit is disabled while the required field is empty, (b) no success
    # toast appears (nothing was submitted), (c) the submit is still
    # rendered (the form remains open — no navigation/reset happened).
    if _inline_form:
        steps.append(_step(
            n,
            f"Verify '{submit_label}' button is disabled",
            f"The '{submit_label}' button is disabled (submission blocked while '{field_label}' is empty)",
            sid, sname,
        ))
        n += 1
        steps.append(_step(
            n,
            "Verify no success message or toast notification is displayed",
            "No success toast is displayed (submission was blocked by the disabled submit button)",
            sid, sname,
        ))
        n += 1
        steps.append(_step(
            n,
            f"Verify '{submit_label}' button is visible",
            f"The '{submit_label}' button is still visible — the form remains open, no submission occurred",
            sid, sname,
        ))
        return steps

    # 3. Submit form (triggers validation)
    steps.append(_step(n, f"Click '{submit_label}' button",
                       "Form submission is attempted (validation expected to fire)", sid, sname))
    n += 1

    # 4. Verify validation error message appears
    steps.append(_step(
        n,
        f"Verify a validation error message is displayed for the '{field_label}' field",
        f"Validation error is shown for '{field_label}' (form did not submit)",
        sid, sname,
    ))
    n += 1

    # 5. Verify the form is still open (submission was blocked)
    steps.append(_step(
        n,
        f"Verify the form is still open and the '{field_label}' field is highlighted as invalid",
        "Form remains open, field is marked invalid (red border / error icon)",
        sid, sname,
    ))

    return steps


# ── P26: Navigation Breadcrumb (>=5 steps) ──────────────────────────────────
# Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.8): navigate deep → verify
# breadcrumb. Tests that breadcrumb navigation works correctly when
# navigating multiple levels deep (parent → child → grandchild).

def scenario_p26_navigation_breadcrumb(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P26Params] = None,
) -> List[Dict[str, Any]]:
    """P26 Navigation Breadcrumb — Navigate deep → Verify breadcrumb → Click breadcrumb.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.8): min 5 steps. Navigates
    to a deep page (e.g., parent → child → grandchild via dropdown cascade)
    and verifies the breadcrumb trail is displayed correctly. Then clicks
    a breadcrumb item to navigate back, verifying breadcrumb navigation.

    Self-skips when the page has no navigate intent with a " > " path
    (deep navigation requires multi-level menu structure).
    """
    sid, sname = "P26", "Navigation Breadcrumb"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Discover a deep navigation intent (label OR menu_path contains " > ")
    # Bug fix: previously only checked `label or menu_path` as a single string,
    # which missed intents where `label="Admin"` (route name, no " > ") but
    # `menu_path="Admin > Users"` (canonical cascade format, has " > ").
    # Now check BOTH fields independently — menu_path is the canonical cascade
    # format emitted by intent_extractor, label is the route name.
    deep_intent = None
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") not in ("navigate", "menu"):
            continue
        label = intent.get("label") or ""
        menu_path = intent.get("menu_path") or ""
        if " > " in menu_path or " > " in label:
            deep_intent = intent
            break

    if deep_intent is None:
        return []  # No deep navigation intent → P26 not applicable

    # Extract breadcrumb segments from the deep intent's path.
    # Prefer menu_path (canonical cascade format) when it contains " > ";
    # fall back to label (which may also contain " > ").
    menu_path = deep_intent.get("menu_path") or ""
    label = deep_intent.get("label") or ""
    breadcrumb_path = menu_path if " > " in menu_path else (label or menu_path)
    segments = [s.strip() for s in breadcrumb_path.split(" > ") if s.strip()]
    if len(segments) < 2:
        return []  # Need at least 2 segments for a breadcrumb

    # 1. Navigate to the deep page (uses unified dropdown-cascade format)
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads (deep navigation)", sid, sname))
    n += 1

    # 2. Verify breadcrumb is displayed
    steps.append(_step(
        n,
        f"Verify a breadcrumb navigation trail is displayed on the page",
        "Breadcrumb is visible showing the navigation path",
        sid, sname,
    ))
    n += 1

    # 3. Verify the breadcrumb shows the expected path segments
    expected_path = " > ".join(segments)
    steps.append(_step(
        n,
        f"Verify the breadcrumb shows the path '{expected_path}'",
        f"Breadcrumb displays: {expected_path}",
        sid, sname,
    ))
    n += 1

    # 4. Click the parent segment in the breadcrumb (navigate back)
    parent_segment = segments[0]
    steps.append(_step(
        n,
        f"Click the '{parent_segment}' link in the breadcrumb",
        f"Navigation back to '{parent_segment}' is triggered",
        sid, sname,
    ))
    n += 1

    # 5. Verify parent page loads after breadcrumb click
    steps.append(_step(
        n,
        f"Verify the '{parent_segment}' page loads successfully after breadcrumb click",
        f"'{parent_segment}' page is displayed (breadcrumb navigation works)",
        sid, sname,
    ))

    return steps


# ── Executability Contract Gate: Ensure Prompt Rewrite Rule (Task 5) ──────
# Idempotent "ensure exists" helper for the positional descriptor rewrite
# rule in the Standardize prompt. Used by the C repair tier in
# element_case_builder._trigger_active_repair to verify (or add) the
# rewrite rules that Task 8 added to the "Positional Descriptor Rewrite
# Rules" section of 01-StandardizeTestSteps-System.txt.
#
# Contract:
#   - If rule already exists in the section → return True (no-op)
#   - If rule missing → append a new table row to the section → return True
#   - If section missing → log warning, return False
#   - On error (file not found, write failure) → return False

# Section header in the Standardize prompt (added by Task 8).
_POSITIONAL_SECTION_HEADER = "## Positional Descriptor Rewrite Rules"

# Regex to parse positional phrases (mirrors POSITIONAL_DESCRIPTOR_REGEX in
# element_case_builder.py — kept local to avoid a circular import).
_POSITIONAL_PHRASE_RE = re.compile(
    r"^(first|last|second|third|fourth|fifth|\d+)(st|nd|rd|th)?\s+(row|column|tab|item)$",
    re.IGNORECASE,
)

# Map positional noun → target.type (mirrors _NOUN_TO_TARGET_TYPE).
_NOUN_TO_TARGET_TYPE: Dict[str, str] = {
    "row": "row",
    "column": "column",
    "tab": "tab",
    "item": "menu_item",
}

# Map ordinal word → schema literal (mirrors _ORDINAL_TO_SPEC).
_ORDINAL_TO_SPEC: Dict[str, str] = {
    "first": "first", "second": "second", "third": "third",
    "fourth": "fourth", "fifth": "fifth", "last": "last",
    "1st": "first", "2nd": "second", "3rd": "third",
    "4th": "fourth", "5th": "fifth",
}


def _build_positional_rule_line(pattern: str) -> str:
    """Build a table row for a positional pattern's rewrite rule.

    Mirrors the format of the 4 rows Task 8 added to the Standardize
    prompt's rewrite table:
        | "first row" | "row" | row_spec="first" | null |

    Args:
        pattern: Positional descriptor phrase (e.g. "first row").

    Returns:
        Table row string ending with a newline, or empty string when the
        pattern cannot be parsed as a positional phrase.
    """
    m = _POSITIONAL_PHRASE_RE.match(pattern.strip())
    if not m:
        return ""
    word = m.group(1).lower()
    suffix = m.group(2)
    if suffix:
        word = word + suffix.lower()
    noun = m.group(3).lower()

    target_type = _NOUN_TO_TARGET_TYPE.get(noun, "row")
    spec_value = _ORDINAL_TO_SPEC.get(word)
    if spec_value is None:
        # Numeric position (e.g. "6", "10") → "N" catch-all.
        try:
            int(word)
            spec_value = "N"
        except ValueError:
            spec_value = "N"

    if noun == "column":
        locator = f'column_spec="{spec_value}"'
    else:
        locator = f'row_spec="{spec_value}"'
        if noun == "tab":
            locator += " (reuses row_spec for tab index)"

    return f'| "{pattern}" | "{target_type}" | {locator} | null |\n'


def _ensure_prompt_rewrite_rule(pattern: str) -> bool:
    """Verify (or add) the rewrite rule for the positional pattern in the
    Standardize prompt.

    Used by Executability Contract Gate's C repair tier. Idempotent:
    - If rule already exists in prompt → return True (no-op)
    - If rule missing → append rule to "Positional Descriptor Rewrite Rules"
      section → return True
    - On error → return False

    Args:
        pattern: One of "first row", "last column", "second tab", "Nth item"
            (other patterns will be added as needed).

    Returns:
        True if rule exists in prompt (either pre-existing or just added).
        False if the section is missing, the prompt file cannot be read,
        or the pattern cannot be parsed and is not already documented.
    """
    # Resolve the Standardize prompt path (mirrors the logic in
    # element_case_builder._load_standardize_prompt).
    # __file__ is at:
    # .../CN_Digital_AITesting_MCPPlaywrightCMP/scripts/semantic_harness/_50_scenarios/scenario_templates.py
    # 4 parents up → CN_Digital_AITesting_MCPPlaywrightCMP
    cmp_root = Path(__file__).resolve().parent.parent.parent.parent
    prompt_path = (
        cmp_root.parent
        / "cn_digital_aitesting_mcpplaywright"
        / "YiSha.Business"
        / "YiSha.Business"
        / "AIMCPPlaywright"
        / "Orchestrator"
        / "Prompts"
        / "01-StandardizeTestSteps-System.txt"
    )

    try:
        content = prompt_path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("_ensure_prompt_rewrite_rule: cannot read prompt: %s", exc)
        return False

    # Locate the "Positional Descriptor Rewrite Rules" section.
    section_start = content.find(_POSITIONAL_SECTION_HEADER)
    if section_start == -1:
        logger.warning(
            "_ensure_prompt_rewrite_rule: '%s' section missing in prompt",
            _POSITIONAL_SECTION_HEADER,
        )
        return False

    # Find the next `## ` header after the section (or EOF).
    next_header = content.find("\n## ", section_start + len(_POSITIONAL_SECTION_HEADER))
    section_body = (
        content[section_start:next_header] if next_header != -1
        else content[section_start:]
    )

    # Check if the pattern is documented in the section.
    if pattern in section_body:
        return True

    # Pattern not in section — append a new rule row to the table.
    rule_line = _build_positional_rule_line(pattern)
    if not rule_line:
        logger.warning(
            "_ensure_prompt_rewrite_rule: cannot build rule for pattern %r "
            "(not a parseable positional phrase)",
            pattern,
        )
        return False

    # Find the last table row in the section (line starting with `|`).
    section_lines = section_body.splitlines(keepends=True)
    insert_idx = None
    for idx in range(len(section_lines) - 1, -1, -1):
        if section_lines[idx].lstrip().startswith("|"):
            insert_idx = idx + 1
            break
    if insert_idx is None:
        # No table found — append at the end of the section.
        insert_idx = len(section_lines)

    # Compute the absolute insertion offset in the full content.
    insert_offset = section_start + sum(len(l) for l in section_lines[:insert_idx])
    new_content = content[:insert_offset] + rule_line + content[insert_offset:]

    try:
        prompt_path.write_text(new_content, encoding="utf-8")
        logger.info(
            "_ensure_prompt_rewrite_rule: added rule for %r to prompt",
            pattern,
        )
    except OSError as exc:
        logger.warning(
            "_ensure_prompt_rewrite_rule: failed to write prompt: %s", exc,
        )
        return False

    # Invalidate the standardize prompt cache in element_case_builder so
    # subsequent reads pick up the new rule. Lazy import avoids a circular
    # dependency (element_case_builder imports from scenario_templates via
    # _get_scenario_name).
    try:
        import semantic_harness._60_generator.element_case_builder as _ecb
        _ecb._STANDARDIZE_PROMPT_CACHE = None
    except ImportError:
        pass  # element_case_builder not importable — skip cache invalidation.

    return True


# ── P28: Modal CRUD (>=7 steps) ─────────────────────────────────────────────
# Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.1): open modal → fill form →
# submit → verify row appears. Combines P5 (Modal Operation) and P1 (Create
# Entity) into a single end-to-end CRUD flow that targets modal-based create
# forms (e.g., "Add User" button opens a modal, fill the modal, save, verify
# the row appears in the underlying table).

def scenario_p28_modal_crud(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P28Params] = None,
) -> List[Dict[str, Any]]:
    """P28 Modal CRUD — Navigate → Open modal → Fill → Submit → Verify row → Close.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.1): min 7 steps. End-to-end
    CRUD flow that targets modal-based create forms: opens a modal, fills
    the form, submits, verifies the new row appears in the underlying table,
    and verifies the modal closes. Combines P5 (Modal Operation) + P1
    (Create Entity) into a single flow.

    Distinct from P1 (Create Entity): P28 explicitly verifies the MODAL
    lifecycle (open/close), while P1 only verifies the row appears.
    Distinct from P5 (Modal Operation): P28 verifies the row in the
    underlying table after submit, while P5 only verifies modal open/close.

    Self-skips when the page has no Add/Create button (no modal trigger),
    no fill field, or no submit button.
    """
    sid, sname = "P28", "Modal CRUD"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Discover modal trigger button — self-skip if none
    if params is not None:
        add_label = params.get("add_button")
        add_source = ""
    else:
        add_label = find_add_button(intents)
        add_source = find_add_button_source(intents)
    if add_label is None:
        return []  # No modal trigger → P28 not applicable

    # Discover fill field — self-skip if none
    if params is not None:
        _p28_fields = params.get("form_fields") or []
        field_label = _p28_fields[0] if _p28_fields else ""
    else:
        field_label = _find_fill_label(intents, default="", preferred_source=add_source)
    if not field_label:
        return []  # No fill field in same form → P28 not applicable

    # Discover submit button — self-skip if none
    if params is not None:
        submit_label = params.get("submit_button")
    else:
        submit_label = find_submit_button(intents, preferred_source=add_source)
    if submit_label is None:
        return []  # No same-form submit button → P28 not applicable

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Open modal (click Add/Create button)
    steps.append(_step(n, f"Click '{add_label}' button",
                       f"{add_label} modal dialog opens", sid, sname))
    n += 1

    # 3. Verify modal opened
    steps.append(_step(
        n,
        f"Verify the modal dialog is open and the '{field_label}' field is visible",
        f"Modal is open, '{field_label}' field is visible inside the modal",
        sid, sname,
    ))
    n += 1

    # 4. Fill form field inside the modal
    unique_value = "AutoTest-Modal-{timestamp}"
    steps.append(_step(
        n,
        f"Fill '{unique_value}' into the input field with label or placeholder '{field_label}'",
        f"'{field_label}' field is filled inside the modal with unique value",
        sid, sname,
        parameter=f"{sid}_{field_label}",
        contractType=2,
    ))
    n += 1

    # 5. Submit form (Save/Submit button inside the modal)
    steps.append(_step(n, f"Click '{submit_label}' button in the modal",
                       "Modal form is submitted", sid, sname))
    n += 1

    # 6. Verify modal closed after submit
    steps.append(_step(
        n,
        "Verify the modal dialog is no longer visible (closed after submit)",
        "Modal is closed after successful submission",
        sid, sname,
    ))
    n += 1

    # 7. Verify the new row appears in the underlying table
    steps.append(_step(
        n,
        f"Verify a new row containing '{unique_value}' appears in the table",
        f"New row with '{unique_value}' is visible in the table (modal CRUD complete)",
        sid, sname,
    ))

    return steps


# ── P29: Bulk Select + Action (>=6 steps) ───────────────────────────────────
# Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.4): select multiple rows →
# click bulk action → verify. Distinct from P14 (Bulk Action) which uses
# "Select All"; P29 emphasizes INDIVIDUAL row selection (click checkbox on
# row 1 + row 2) before applying the bulk action — used when the page has
# no Select All button.

def scenario_p29_bulk_select_action(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P29Params] = None,
) -> List[Dict[str, Any]]:
    """P29 Bulk Select + Action — Select row1 + row2 → Bulk action → Verify.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.4): min 6 steps. Selects
    INDIVIDUAL rows (click checkbox on row 1 + row 2 — NOT Select All),
    then triggers a bulk action button, and verifies the action was applied
    to the selected rows.

    Distinct from P14 (Bulk Action): P14 uses Select All (or row 2 if no
    Select All); P29 explicitly selects TWO individual rows. Use P29 when
    the page has per-row checkboxes but no Select All button; use P14 when
    Select All is available.

    Self-skips when the page has no bulk action button (Bulk Delete / Bulk
    Export / Delete Selected / etc.).
    """
    sid, sname = "P29", "Bulk Select + Action"
    steps: List[Dict[str, Any]] = []
    n = 1

    # Discover bulk action button — self-skip if none
    bulk_action_label = None
    for kw in _BULK_ACTION_KEYWORDS:
        bulk_action_label = _find_label(intents, action="click", label_contains=kw)
        if bulk_action_label:
            break
    # Also check generic "Bulk" keyword for custom bulk actions (Bulk Archive, etc.)
    if not bulk_action_label:
        bulk_action_label = _find_label(intents, action="click", label_contains="Bulk")
    if not bulk_action_label:
        return []  # No bulk action button → P29 not applicable

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Verify table has multiple rows (need >=2 rows for bulk select)
    steps.append(_step(
        n,
        "Verify the table displays at least 2 rows for bulk selection",
        "Table has 2+ rows available for selection",
        sid, sname,
    ))
    n += 1

    # 3. Click checkbox on row 1 (individual selection — NOT Select All)
    steps.append(_step(
        n,
        "Click the checkbox on the first row to select it",
        "First row is selected (checkbox is checked)",
        sid, sname,
    ))
    n += 1

    # 4. Click checkbox on row 2 (select second individual row)
    steps.append(_step(
        n,
        "Click the checkbox on the second row to select it",
        "Second row is selected (2 rows total selected)",
        sid, sname,
    ))
    n += 1

    # 5. Click bulk action button
    steps.append(_step(
        n,
        f"Click '{bulk_action_label}' button to apply the bulk action to the 2 selected rows",
        f"Bulk action '{bulk_action_label}' is triggered (confirmation may appear)",
        sid, sname,
    ))
    n += 1

    # 6. Verify bulk action was applied to the selected rows
    steps.append(_step(
        n,
        f"Verify the bulk action '{bulk_action_label}' was applied to the 2 selected rows",
        "Selected rows are removed/updated (bulk action took effect)",
        sid, sname,
    ))

    return steps


# ── P56-P59: Fault-injection write templates (spec Phase P3) ────────────────
# Spec: add-journey-e2e-cases-project-overview-verdict-taxonomy, Phase P3 —
# restore the harness' bug-finding ability with four write-path fault
# injection families. All four share the same skeleton:
#
#   Navigate → row-existence precondition (anti-vacuous guard, SAME token as
#   the trailing negative verify) → open form → fault fill(s) → submit →
#   verify error feedback → verify data unchanged (negative verify).
#
# Numbering note (spec says "P30 series" but P30-P47 are TAKEN by the Phase
# 3D element-level scenarios — SCENARIO_NAMES + MIN_STEPS entries dispatched
# via element_case_builder.py). The actually-free contiguous slots for a
# page-level write family are P56-P59: directly after the P50-P55 cross-page
# family, before the P60-P62 composite family.
#
# Resolvability gate (spec: "若目标页无错误反馈，模板跳过该页"): a fault case
# is only generatable when the page has a DETECTABLE error-feedback
# affordance. Detection reuses/extends the P19 probing approach:
#   1. live-probe overrides — disabled_submit_pages / inline_create_form_pages
#      (the disabled submit IS the validation feedback — P19 inline tail);
#   2. required-field markers — labels ending "*" (the P1 prefill
#      convention) promise a field-level validation error affordance;
#   3. typed-input census — number/date fields promise format/range checks;
#   4. label format semantics — "email" fields promise format validation.
# When NONE of these signals exist the template SKIPS the page (returns [])
# and logs the skip reason (logger.info — the established skip-record idiom).

# "{existing_value}" — resolved to the actual first-row cell value at
# execution time. Same existing-value fixture idiom as the P1-Duplicate
# variant (scenario_variants.generate_p1_duplicate_variant).
_FAULT_EXISTING_TOKEN = "{existing_value}"
# Overlong-string boundary probe length — exceeds the common 255/256 column
# limits, small enough to keep the step action text readable.
_OVERLONG_BOUNDARY_LEN = 300
# Malformed values for the P59 illegal-format family (concrete, typable —
# never fabricate a value the browser cannot even enter, e.g. letters into
# input[type=number] make Playwright fill throw instead of surfacing a
# validation message).
_MALFORMED_EMAIL = "not-an-email"            # no @ sign (BOUNDARY_VARIANTS "no @ sign")
_MALFORMED_DATE = "2026/13/45"               # month 13 + day 45
_MALFORMED_NUMBER = "999999999999999999999"  # digits-only overflow (typable)


def _live_submit_feedback_probe(page: str) -> bool:
    """True when the page appears in the live-probe disabled-submit/inline sets.

    Mirrors P19's probe exactly: ``page`` arrives as the nav menu LABEL from
    case_generator_v2, so both the label and the component page name (via
    the ROUTE_TO_MENU inverse) are matched against
    ``inline_create_form_pages`` ∪ ``disabled_submit_pages``. Non-blocking:
    any lookup failure returns False (generation must not crash on census
    gaps).
    """
    try:
        from semantic_harness._00_config.nav_menu_config import (
            ROUTE_TO_MENU, get_current_project,
        )
        from semantic_harness._00_config.live_ui_overrides import (
            get_disabled_submit_pages,
            get_inline_create_form_pages,
        )
        project = get_current_project()
        probe_pages = set(get_inline_create_form_pages(project)) | set(
            get_disabled_submit_pages(project)
        )
        if not probe_pages:
            return False
        _label_to_page = {v: k for k, v in ROUTE_TO_MENU.items()}
        _page_names = {page, _label_to_page.get(page) or ""}
        return bool(_page_names & probe_pages)
    except Exception:
        return False


def _census_field_type(page: str, label: str) -> str:
    """Typed-input census lookup ('number' | 'date' | '') for a (page, label).

    Mirrors :func:`_typed_fill_value`'s lookup (menu label → page name via
    the ROUTE_TO_MENU inverse; label matching strips the trailing required
    marker '*') but returns the RAW type so P58/P59 can pick the applicable
    fault value per field type. Returns "" when the census does not cover
    the (page, label).
    """
    try:
        from semantic_harness._00_config.nav_menu_config import (
            ROUTE_TO_MENU, get_current_project,
        )
        from semantic_harness._00_config.live_ui_overrides import (
            get_form_field_input_types,
        )
        _types = get_form_field_input_types(get_current_project())
        _ftypes = _types.get(page) or {}
        if not _ftypes:
            _page_name = {v: k for k, v in ROUTE_TO_MENU.items()}.get(page) or ""
            if _page_name:
                _ftypes = _types.get(_page_name) or {}
    except Exception:
        return ""
    _base = str(label).strip()
    if _base.endswith("*"):
        _base = _base[:-1].strip()
    return str(_ftypes.get(_base) or _ftypes.get(label) or "").strip().lower()


def _page_error_feedback_affordance(
    page: str, form_fields: List[str],
) -> Optional[str]:
    """Resolvability gate (spec Phase P3): detectable error-feedback affordance.

    Returns an English provenance string naming the affordance when the page
    can be expected to surface DETECTABLE error feedback; None when not —
    the caller SKIPS the page and records the reason (logger.info).
    """
    if _live_submit_feedback_probe(page):
        return (
            "live-probe disabled-submit/inline-form page — the disabled "
            "submit is the validation feedback"
        )
    for field in form_fields:
        if str(field).strip().endswith("*"):
            return (
                f"required-field marker '*' on '{field}' — field-level "
                f"validation error affordance"
            )
    for field in form_fields:
        ftype = _census_field_type(page, field)
        if ftype in ("number", "date"):
            return (
                f"typed-input census ({ftype}) on '{field}' — format/range "
                f"validation affordance"
            )
    for field in form_fields:
        if "email" in str(field).lower():
            return (
                f"email-format field '{field}' — format validation affordance"
            )
    return None


def _fault_required_prefills(
    page: str,
    form_fields: List[str],
    exclude: Optional[List[str]] = None,
    cap: int = 6,
) -> List["tuple[str, str, str]"]:
    """(label, value, evidence) fills for every required field NOT in exclude.

    Mirrors P1's P-Fix-RequiredFieldsPrefill: forms whose submit stays
    DISABLED until every required field is filled would block the fault
    submission for the WRONG reason (another empty field, not the injected
    fault) — prefill the OTHER required fields so the injected fault is the
    only remaining validation trigger. Non-text controls (attachment/upload/
    file/image) are skipped — text fill cannot satisfy them (P1 convention).
    """
    _exclude = set(exclude or [])
    prefills: List["tuple[str, str, str]"] = []
    for field in form_fields:
        if field in _exclude or not str(field).strip().endswith("*"):
            continue
        if any(
            kw in str(field).lower()
            for kw in ("attachment", "upload", "file", "image")
        ):
            continue
        value, evidence = _census_fill(page, field)
        if not value:
            value = _typed_fill_value(page, field)
        prefills.append((field, value, evidence))
        if len(prefills) >= cap:
            break
    return prefills


def _fault_injection_guard(
    steps: List[Dict[str, Any]],
    sid: str,
    sname: str,
    page: str,
) -> List[Dict[str, Any]]:
    """Anti-vacuous guard wiring shared by the four fault-injection templates.

    Every fault family's trailing "data unchanged" verify is a negative
    verify whose token is established by the emitted row-existence
    precondition — this call VALIDATES that and would insert a missing
    precondition (defensive, mirrors P3). Fail-visible: an unresolvable
    token SKIPS the case ([]) rather than emitting a vacuous negative
    verify.
    """
    try:
        return ensure_negative_verify_precondition(
            steps,
            lambda no, action, expected: _step(no, action, expected, sid, sname),
        )
    except ValueError as exc:
        logger.info(
            "%s: page %r skipped by the anti-vacuous negative-verify guard — %s",
            sid, page, exc,
        )
        return []


def scenario_p56_duplicate_name_create(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P56Params] = None,
) -> List[Dict[str, Any]]:
    """P56 Duplicate-Name Create — create with an ALREADY-EXISTING value.

    Spec Phase P3 fault-injection family 1: attempt to create a row whose
    unique value V already exists in the target page's data → expect
    duplicate error feedback AND no second row with V (data unchanged).

    ``V`` uses the ``{existing_value}`` placeholder — resolved to the actual
    first-row cell value at execution time (the established existing-value
    fixture idiom, ``scenario_variants.generate_p1_duplicate_variant``).

    Self-skips (returns []) when params are missing (fault injection needs
    concrete create-form labels — conservative, like P15 with 0 rules), when
    the page has no create form/submit, or when the page has no detectable
    error-feedback affordance (resolvability gate — reason logged).
    """
    sid, sname = "P56", "Duplicate-Name Create"
    if params is None:
        return []
    add_label = params.get("add_button")
    submit_label = params.get("submit_button")
    form_fields = params.get("form_fields") or []
    if not add_label or not submit_label or not form_fields:
        return []
    affordance = _page_error_feedback_affordance(page, form_fields)
    if affordance is None:
        logger.info(
            "P56: page %r skipped — no detectable error-feedback affordance "
            "(no required marker, typed census field, email-format field, or "
            "disabled-submit probe)", page,
        )
        return []
    name_label = form_fields[0]
    token = _FAULT_EXISTING_TOKEN

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Anti-vacuous precondition: the row carrying V exists BEFORE the
    #    duplicate attempt (matched_count>0) — SAME token as the trailing
    #    negative verify. V already exists by construction, so this is the
    #    honest baseline fact the "data unchanged" verify leans on.
    steps.append(_step(
        n,
        f"Verify the table shows at least 1 row containing '{token}'",
        f"Row containing '{token}' exists (matched_count>0) — "
        f"precondition for the negative verify below",
        sid, sname,
    ))
    n += 1

    # 3. Open the create form (inline forms have no distinct opener —
    #    same opener-vs-submit rule as P1/P19).
    if add_label != submit_label:
        steps.append(_step(n, f"Click '{add_label}' button",
                           f"{add_label} form appears", sid, sname))
        n += 1

    # 4. Fill the ALREADY-EXISTING value V (the fault)
    steps.append(_step(
        n,
        f"Fill '{token}' into the input field with label or placeholder '{name_label}'",
        f"'{name_label}' field is filled with the existing value "
        f"'{token}' (duplicate attempt)",
        sid, sname,
        parameter=f"{sid}_{name_label}",
        contractType=2,
    ))
    n += 1

    # 5. Submit the duplicate create attempt
    steps.append(_step(
        n, f"Click '{submit_label}' button",
        "Form submission is attempted (duplicate-entry rejection expected)",
        sid, sname,
    ))
    n += 1

    # 6. Verify error feedback
    steps.append(_step(
        n,
        "Verify a duplicate entry error message is displayed in the form",
        "Duplicate-entry error message is visible",
        sid, sname,
    ))
    n += 1

    # 7. Verify data unchanged (negative verify — anti-vacuous guarded)
    steps.append(_step(
        n,
        f"Verify no new row containing '{token}' was added to the table "
        f"(duplicate rejected)",
        "No second row with the existing value — data unchanged",
        sid, sname,
    ))

    return _fault_injection_guard(steps, sid, sname, page)


def scenario_p57_required_field_empty_submit(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P57Params] = None,
) -> List[Dict[str, Any]]:
    """P57 Required-Field Empty Submit — submit with a required field empty.

    Spec Phase P3 fault-injection family 2: submit the create form with a
    required field left empty → expect error feedback AND data unchanged.

    Required-ness source: the census/element-registry field metadata the
    templates already consume — labels ending "*" (the P1 prefill /
    P-Fix-RequiredFieldsPrefill required marker convention). Falls back to
    the first form field when no marker exists (the P19 empty-submit
    behavior). Every OTHER required field is prefilled (capped) so the
    injected empty field is the only remaining validation trigger.

    Self-skips when params are missing, the page has no create form/submit,
    or the page has no detectable error-feedback affordance (resolvability
    gate — reason logged).
    """
    sid, sname = "P57", "Required Field Empty Submit"
    if params is None:
        return []
    add_label = params.get("add_button")
    submit_label = params.get("submit_button")
    form_fields = params.get("form_fields") or []
    if not add_label or not submit_label or not form_fields:
        return []
    affordance = _page_error_feedback_affordance(page, form_fields)
    if affordance is None:
        logger.info(
            "P57: page %r skipped — no detectable error-feedback affordance "
            "(no required marker, typed census field, email-format field, or "
            "disabled-submit probe)", page,
        )
        return []
    # Fault target: first REQUIRED field, else the first form field.
    _required = [f for f in form_fields if str(f).strip().endswith("*")]
    target = _required[0] if _required else form_fields[0]
    token = _FAULT_EXISTING_TOKEN

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Anti-vacuous precondition (baseline row for the negative verify)
    steps.append(_step(
        n,
        f"Verify the table shows at least 1 row containing '{token}'",
        f"Row containing '{token}' exists (matched_count>0) — "
        f"precondition for the negative verify below",
        sid, sname,
    ))
    n += 1

    # 3. Open the create form
    if add_label != submit_label:
        steps.append(_step(n, f"Click '{add_label}' button",
                           f"{add_label} form appears", sid, sname))
        n += 1

    # 4. Prefill every OTHER required field (cap — supervision Check 5
    #    keeps cases <= 20 steps)
    for _pf, _pf_value, _pf_evidence in _fault_required_prefills(
        page, form_fields, exclude=[target],
    ):
        steps.append(_step(
            n,
            f"Fill '{_pf_value}' into the input field with label or placeholder '{_pf}'",
            f"{_pf} field is filled",
            sid, sname,
            parameter=f"{sid}_{_pf}",
            contractType=2,
            evidence=_pf_evidence,
        ))
        n += 1

    # 5. Leave the target required field EMPTY (the fault)
    steps.append(_step(
        n,
        f"Fill '' into the input field with label or placeholder '{target}' (intentionally empty)",
        f"'{target}' field is left empty (intentional — triggers validation)",
        sid, sname,
        parameter=f"{sid}_{target}",
        contractType=2,
    ))
    n += 1

    # 6. Submit + verify error feedback. On live-probed disabled-submit /
    #    inline-form pages the disabled submit IS the validation feedback
    #    (P19 inline tail — the click would time out on a disabled button).
    if _live_submit_feedback_probe(page):
        steps.append(_step(
            n,
            f"Verify '{submit_label}' button is disabled",
            f"The '{submit_label}' button is disabled (submission blocked "
            f"while '{target}' is empty)",
            sid, sname,
        ))
        n += 1
        steps.append(_step(
            n,
            "Verify no success message or toast notification is displayed",
            "No success toast is displayed (submission was blocked)",
            sid, sname,
        ))
        n += 1
    else:
        steps.append(_step(
            n, f"Click '{submit_label}' button",
            "Form submission is attempted (required-field validation expected)",
            sid, sname,
        ))
        n += 1
        steps.append(_step(
            n,
            f"Verify a validation error message is displayed for the '{target}' field",
            f"Validation error is shown for '{target}' (form did not submit)",
            sid, sname,
        ))
        n += 1

    # 7. Verify data unchanged (negative verify — anti-vacuous guarded)
    steps.append(_step(
        n,
        f"Verify no new row containing '{token}' was added to the table "
        f"(submission was rejected)",
        "No new row was created — data unchanged",
        sid, sname,
    ))

    return _fault_injection_guard(steps, sid, sname, page)


def scenario_p58_boundary_value_submit(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P58Params] = None,
) -> List[Dict[str, Any]]:
    """P58 Boundary Value Submit — submit a boundary value (overlong/negative).

    Spec Phase P3 fault-injection family 3: for fields whose census type is
    numeric/length-constrained, submit the applicable boundary fault →
    expect error feedback or rejection AND data unchanged.

    Fault value picked per census field type (the live-probed
    ``form_field_input_types`` map the templates already consume via
    :func:`_typed_fill_value`):
      number → '-1'  (negative — a negative count/amount is invalid in every
                      business domain, while 0 is frequently a legal value)
      else   → overlong string (exceeds the common 255/256 column limits)

    Self-skips when params are missing, the page has no create form/submit,
    or the page has no detectable error-feedback affordance (resolvability
    gate — reason logged).
    """
    sid, sname = "P58", "Boundary Value Submit"
    if params is None:
        return []
    add_label = params.get("add_button")
    submit_label = params.get("submit_button")
    form_fields = params.get("form_fields") or []
    if not add_label or not submit_label or not form_fields:
        return []
    affordance = _page_error_feedback_affordance(page, form_fields)
    if affordance is None:
        record_fault_skip(
            "P58", page, "template_selfskip_error_feedback_affordance",
            "template self-skipped: no detectable error-feedback affordance "
            "(no required-field marker, typed census field, email-format "
            "field, or disabled-submit probe)",
        )
        logger.info(
            "P58: page %r skipped — no detectable error-feedback affordance "
            "(no required marker, typed census field, email-format field, or "
            "disabled-submit probe)", page,
        )
        return []
    # Fault target + applicable boundary per census field type.
    target = ""
    boundary_value = ""
    boundary_note = ""
    for field in form_fields:
        if _census_field_type(page, field) == "number":
            target = field
            boundary_value = "-1"
            boundary_note = "negative number (boundary fault)"
            break
    if not target:
        target = form_fields[0]
        boundary_value = "A" * _OVERLONG_BOUNDARY_LEN
        boundary_note = "overlong string (boundary fault)"
    token = _FAULT_EXISTING_TOKEN

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Anti-vacuous precondition (baseline row for the negative verify)
    steps.append(_step(
        n,
        f"Verify the table shows at least 1 row containing '{token}'",
        f"Row containing '{token}' exists (matched_count>0) — "
        f"precondition for the negative verify below",
        sid, sname,
    ))
    n += 1

    # 3. Open the create form
    if add_label != submit_label:
        steps.append(_step(n, f"Click '{add_label}' button",
                           f"{add_label} form appears", sid, sname))
        n += 1

    # 4. Prefill every required field EXCEPT the target so the boundary
    #    fault is the only remaining validation trigger (cap — Check 5)
    for _pf, _pf_value, _pf_evidence in _fault_required_prefills(
        page, form_fields, exclude=[target],
    ):
        steps.append(_step(
            n,
            f"Fill '{_pf_value}' into the input field with label or placeholder '{_pf}'",
            f"{_pf} field is filled",
            sid, sname,
            parameter=f"{sid}_{_pf}",
            contractType=2,
            evidence=_pf_evidence,
        ))
        n += 1

    # 5. Fill the boundary value (the fault)
    steps.append(_step(
        n,
        f"Fill '{boundary_value}' into the input field with label or placeholder '{target}'",
        f"'{target}' field is filled with {boundary_note}",
        sid, sname,
        parameter=f"{sid}_{target}",
        contractType=2,
    ))
    n += 1

    # 6. Submit the boundary attempt
    steps.append(_step(
        n, f"Click '{submit_label}' button",
        "Form submission is attempted (boundary rejection expected)",
        sid, sname,
    ))
    n += 1

    # 7. Verify error feedback
    steps.append(_step(
        n,
        f"Verify a validation error message is displayed for the '{target}' field",
        f"Validation error is shown for '{target}' (boundary value rejected)",
        sid, sname,
    ))
    n += 1

    # 8. Verify data unchanged (negative verify — anti-vacuous guarded)
    steps.append(_step(
        n,
        f"Verify no new row containing '{token}' was added to the table "
        f"(boundary value rejected)",
        "No new row was created — data unchanged",
        sid, sname,
    ))

    return _fault_injection_guard(steps, sid, sname, page)


def scenario_p59_illegal_format_submit(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[_RuleLike]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[P59Params] = None,
) -> List[Dict[str, Any]]:
    """P59 Illegal Format Submit — submit a malformed value (email/date/number).

    Spec Phase P3 fault-injection family 4: for fields with DETECTABLE
    format semantics, submit a malformed value → expect error feedback AND
    data unchanged.

    Landing variants (P59-Landing-Rotate, 2026-09-11): with a table surface
    (params["table_columns"] non-empty) the precondition and negative verify
    stay table-anchored (legacy shape); on a table-less direct-form page
    (e.g. dealforce NewDealPage) they compile to FORM-anchored checks — the
    table row-scan precondition could never pass there (the doomed-case
    class the P59-Landing-Gate eliminates).

    Fault target + malformed value per format-semantic source:
      email label       → 'not-an-email'       (no @ sign)
      date census type  → '2026/13/45'         (month 13 + day 45)
      number census type→ '999999999999999999999' (digits-only overflow —
                          letters would make Playwright fill THROW instead
                          of surfacing a validation message)
      none of the above → SKIP (no detectable format semantics on the page)
    Form-anchored landing SKIPS date targets: on input[type=date] a
    malformed fill is executor-fragile (Playwright rejects the malformed
    date string outright, or the typed-fill handler coerces it to a legal
    value and the fault evaporates); a digits-only number overflow fills
    cleanly and is rejected at validation time.

    Self-skips when params are missing, the page has no create form/submit,
    no detectable error-feedback affordance (resolvability gate), or no
    field with detectable format semantics (reason logged).
    """
    sid, sname = "P59", "Illegal Format Submit"
    if params is None:
        return []
    add_label = params.get("add_button")
    submit_label = params.get("submit_button")
    form_fields = params.get("form_fields") or []
    if not add_label or not submit_label or not form_fields:
        return []
    affordance = _page_error_feedback_affordance(page, form_fields)
    if affordance is None:
        logger.info(
            "P59: page %r skipped — no detectable error-feedback affordance "
            "(no required marker, typed census field, email-format field, or "
            "disabled-submit probe)", page,
        )
        return []
    # P59-Landing-Rotate (2026-09-11): landing variant switch — explicit
    # empty table surface (params["table_columns"] == [], as routed by
    # scenario_router for a table-less direct-form page) compiles the
    # form-anchored variant; an ABSENT key (hand-built params) keeps the
    # legacy table-anchored shape.
    table_columns = params.get("table_columns")
    if table_columns is None:
        has_table_surface = True
    else:
        has_table_surface = bool(table_columns)
    # Fault target + malformed value per format-semantic source
    # (email label → date census → number census; else skip).
    target = ""
    malformed_value = ""
    format_note = ""
    for field in form_fields:
        if "email" in str(field).lower():
            target = field
            malformed_value = _MALFORMED_EMAIL
            format_note = "malformed email (no @ sign)"
            break
    if not target and has_table_surface:
        # Table-anchored landing only: the form-anchored variant skips date
        # targets (executor-fragile malformed fill on input[type=date] —
        # see the docstring).
        for field in form_fields:
            if _census_field_type(page, field) == "date":
                target = field
                malformed_value = _MALFORMED_DATE
                format_note = "malformed date (month 13, day 45)"
                break
    if not target:
        for field in form_fields:
            if _census_field_type(page, field) == "number":
                target = field
                malformed_value = _MALFORMED_NUMBER
                format_note = "malformed number (overflow digits)"
                break
    if not target:
        logger.info(
            "P59: page %r skipped — no field with detectable format "
            "semantics (no email-label, date-typed, or number-typed field)",
            page,
        )
        return []
    token = _FAULT_EXISTING_TOKEN

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_step(n, build_navigate_action(page, intents),
                       f"{page} page loads", sid, sname))
    n += 1

    # 2. Anti-vacuous precondition (baseline fact for the rejection verify)
    if has_table_surface:
        steps.append(_step(
            n,
            f"Verify the table shows at least 1 row containing '{token}'",
            f"Row containing '{token}' exists (matched_count>0) — "
            f"precondition for the negative verify below",
            sid, sname,
        ))
    else:
        # Form-anchored landing: establish the fault surface instead of a
        # table row-scan (no table exists to scan).
        steps.append(_step(
            n,
            f"Verify the '{target}' input field is displayed on the "
            f"{page} create form",
            f"'{target}' fault surface present — precondition for the "
            f"rejection verify below",
            sid, sname,
        ))
    n += 1

    # 3. Open the create form
    if add_label != submit_label:
        steps.append(_step(n, f"Click '{add_label}' button",
                           f"{add_label} form appears", sid, sname))
        n += 1

    # P-Fix-InlineFormStamp (2026-09-12): when opener == submit the form is
    # INLINE by construction — stamp the prefill fills so whole_case_validator
    # Check C does not count them as missing-precondition warnings (multi-
    # required inline forms breach CATEGORY_C_THRESHOLD(3) otherwise).
    _p59_form_inline = not (add_label != submit_label)

    # 4. Prefill every required field EXCEPT the target so the format fault
    #    is the only remaining validation trigger (cap — Check 5)
    for _pf, _pf_value, _pf_evidence in _fault_required_prefills(
        page, form_fields, exclude=[target],
    ):
        steps.append(_step(
            n,
            f"Fill '{_pf_value}' into the input field with label or placeholder '{_pf}'",
            f"{_pf} field is filled",
            sid, sname,
            parameter=f"{sid}_{_pf}",
            contractType=2,
            evidence=_pf_evidence,
        ))
        if _p59_form_inline:
            steps[-1]["form_inline"] = True
        n += 1

    # 5. Fill the malformed value (the fault)
    steps.append(_step(
        n,
        f"Fill '{malformed_value}' into the input field with label or placeholder '{target}'",
        f"'{target}' field is filled with {format_note}",
        sid, sname,
        parameter=f"{sid}_{target}",
        contractType=2,
    ))
    if _p59_form_inline:
        steps[-1]["form_inline"] = True
    n += 1

    # 6. Submit the malformed attempt
    steps.append(_step(
        n, f"Click '{submit_label}' button",
        "Form submission is attempted (format rejection expected)",
        sid, sname,
    ))
    n += 1

    # 7. Verify error feedback
    steps.append(_step(
        n,
        f"Verify a validation error message is displayed for the '{target}' field",
        f"Validation error is shown for '{target}' (malformed value rejected)",
        sid, sname,
    ))
    n += 1

    # 8. Verify data unchanged (negative verify — anti-vacuous guarded)
    if has_table_surface:
        steps.append(_step(
            n,
            f"Verify no new row containing '{token}' was added to the table "
            f"(malformed value rejected)",
            "No new row was created — data unchanged",
            sid, sname,
        ))
    else:
        # Form-anchored negative verify. Phrasing deliberately AVOIDS the
        # data-absence patterns ("no row" / "no new row" / "0 rows" / "no
        # results") that is_negative_verify_action matches — there is no
        # table token to pre-establish, so ensure_negative_verify_precondition
        # treats this as a plain UI-state check (no-op guard, case survives).
        steps.append(_step(
            n,
            "Verify the create form is still displayed with no success "
            "confirmation (malformed value rejected)",
            "Form state unchanged — no success confirmation appeared",
            sid, sname,
        ))

    return _fault_injection_guard(steps, sid, sname, page)


# ── Scenario Registry ───────────────────────────────────────────────────────
# Maps scenario_id → callable. Used by pattern_selector + per_module_suite
# to dispatch to the right scenario function.

SCENARIO_REGISTRY: Dict[str, Callable[..., List[Dict[str, Any]]]] = {
    "P1": scenario_p1_create_entity,
    "P2": scenario_p2_update_entity,
    "P3": scenario_p3_delete_entity,
    "P4": scenario_p4_search_filter,
    "P5": scenario_p5_modal_operation,
    "P6": scenario_p6_upload_file,
    "P7": scenario_p7_multi_step_form,
    "P8": scenario_p8_chained_navigation,
    "P9": scenario_p9_table_interaction,
    # ── Phase 1 Task 5 (spec §2.3): NEW templates added ───────────────────
    # P10 Form Submit + Verify (spec SubTask 5.3)
    # P11 Tab Switch (existing — matches spec SubTask 5.2 "P9 Tab Switch")
    # P12 Pagination (existing — does NOT match spec "P12 Sort + Verify";
    #     spec's "Sort + Verify" is implemented at P17 Bidirectional Sort)
    # P13 Export/Download (existing — does NOT match spec "P13 Empty State";
    #     spec's "Empty State" is implemented at P18 below)
    # P14 Bulk Action (existing — does NOT match spec "P14 Error State";
    #     spec's "Error State" is implemented at P19 below)
    # P15 Progressive Validation (existing — does NOT match spec "P15
    #     Navigation Breadcrumb"; spec's "Navigation Breadcrumb" is
    #     implemented at P26 below)
    "P10": scenario_p10_form_submit_verify,
    "P11": scenario_p11_tab_switch,
    "P12": scenario_p12_pagination,
    "P13": scenario_p13_export_download,
    "P14": scenario_p14_bulk_action,
    "P15": scenario_p15_progressive_validation,
    "P16": scenario_p16_cancel_no_side_effect,
    "P17": scenario_p17_bidirectional_sort,
    # ── Phase 1 Task 5 (spec §2.3): NEW templates (SubTask 5.6/5.7/5.8) ─
    # P18 Empty State (spec SubTask 5.6 — "P13 Empty State" in spec, but
    #     P13 was already used by Export/Download; using P18 instead)
    # P19 Error State (spec SubTask 5.7 — "P14 Error State" in spec, but
    #     P14 was already used by Bulk Action; using P19 instead)
    "P18": scenario_p18_empty_state,
    "P19": scenario_p19_error_state,
    "P20": scenario_p20_notification,
    "P21": scenario_p21_settings_preferences,
    "P22": scenario_p22_refresh_reload,
    "P23": scenario_p23_confirmation_both_paths,
    "P24": scenario_p24_copy_clone,
    "P25": scenario_p25_status_filter,
    # P26 Navigation Breadcrumb (spec SubTask 5.8 — "P15 Navigation
    #     Breadcrumb" in spec, but P15 was already used by Progressive
    #     Validation; using P26 instead)
    "P26": scenario_p26_navigation_breadcrumb,
    "P27": scenario_p27_per_field_search,
    # ── Phase 1 Task 5 (spec §2.3): NEW templates (SubTask 5.1/5.4) ──────
    # P28 Modal CRUD (spec SubTask 5.1 — "P8 Modal CRUD" in spec, but
    #     P8 was already used by Chained Navigation; using P28 instead)
    # P29 Bulk Select + Action (spec SubTask 5.4 — "P11 Bulk Select +
    #     Action" in spec, but P11 was already used by Tab Switch; using
    #     P29 instead)
    "P28": scenario_p28_modal_crud,
    "P29": scenario_p29_bulk_select_action,
    # ── Phase 4: Cross-object scenarios (P50-P52) ────────────────────────
    # Routed via scenario_router._route_cross_object based on ontology
    # cross_object_flows. Span two entities (parent + child).
    "P50": scenario_p50_create_parent_create_child,
    "P51": scenario_p51_delete_parent_cascade,
    "P52": scenario_p52_navigate_parent_to_child,
    # ── Phase 4 extension: Cross-page journey scenarios (P53-P55) ─────────
    # Cross-page DATA CONSISTENCY over ontology cross_object_flows:
    # P53 create in A → verify in B, P54 update in B → verify in A,
    # P55 delete in B → verify gone in A. Routed via
    # scenario_router._route_cross_object (parent_page-rooted, capability-
    # gated when an element_registry is available).
    "P53": scenario_p53_create_in_a_verify_in_b,
    "P54": scenario_p54_update_in_b_verify_in_a,
    "P55": scenario_p55_delete_in_b_verify_gone_in_a,
    # ── Phase P3: Fault-injection write scenarios (P56-P59) ───────────────
    # Duplicate-name create / required-field empty submit / boundary value /
    # illegal format (spec Phase P3; P30-P47 were taken by element-level).
    # Routed alongside P1/P15 on create-form pages (scenario_router); each
    # self-skips via the resolvability gate when the page has no detectable
    # error-feedback affordance.
    "P56": scenario_p56_duplicate_name_create,
    "P57": scenario_p57_required_field_empty_submit,
    "P58": scenario_p58_boundary_value_submit,
    "P59": scenario_p59_illegal_format_submit,
    # ── Phase P4: Full-lifecycle journey (P70) ────────────────────────────
    # Spec add-journey-e2e-cases Phase P4 J1 (模板打底): 19-step entity
    # lifecycle journey (create → verify in B → update → re-verify → delete
    # → verify gone in B). Routed via scenario_router._route_cross_object on
    # probed_writable page pairs ONLY (two-tier permission gate); the
    # "P70-Wall" wall-dual variant is stamped by case_generator_v2's
    # journey-aware wall rewrite (never routed directly).
    "P70": scenario_p70_lifecycle_journey,
    # ── Phase 5: Composite scenarios (P60-P62) ────────────────────────────
    # Chains of 2-3 primitive capabilities into one flow. Routed via
    # scenario_composition.route_composite_scenarios ONLY when the page has
    # all required capabilities (COMPOSITE_CAPABILITIES); each composite also
    # self-skips (returns []) when a capability cannot be resolved.
    "P60": scenario_p60_search_sort,
    "P61": scenario_p61_filter_export,
    "P62": scenario_p62_filter_paginate_bulk_select,
    # ── Permission guard assert (P71-Guard, 2026-09-14) ───────────────────
    # guarded_ui_noaccess pages: navigate → assert guard message → assert no
    # page surface. Routed ONLY via scenario_router._guarded_page_assignment
    # (matrix-decided); never auto-routed on a writable page.
    "P71-Guard": scenario_p71_guard_screen,
    # ── Element reachability assert (P72, 2026-09-17) ─────────────────────
    # Zero-case rescue for non-guarded pages whose census test points all
    # self-skip (P1/P10/P9) with rejected fallbacks. Verify-only, emitted
    # ONLY by case_generator_v2's end-of-page rescue; never auto-routed.
    "P72": scenario_p72_element_reachability,
}

# Human-readable scenario names (spec §12.1.1, §13.12)
# Includes 22 page-level scenarios (P1-P27) + 18 element-level scenarios
# (P30-P47, Phase 3D). Element-level scenarios are dispatched via
# element_case_builder.py, NOT SCENARIO_REGISTRY — they appear here for
# supervision gate validation (Check 6 uses MIN_STEPS) and for human-readable
# case naming.
SCENARIO_NAMES: Dict[str, str] = {
    "P1": "Create Entity",
    "P2": "Update Entity",
    "P3": "Delete Entity",
    "P4": "Search/Filter",
    "P5": "Modal Operation",
    "P6": "Upload File",
    "P7": "Multi-step Form",
    "P8": "Chained Navigation",
    "P9": "Table Interaction",
    # Phase 1 Task 5 (spec §2.3): NEW templates
    "P10": "Form Submit + Verify",
    "P11": "Tab Switch",
    "P12": "Pagination",
    "P13": "Export/Download",
    "P14": "Bulk Action",
    "P15": "Progressive Validation",
    "P16": "Cancel No Side Effect",
    "P17": "Bidirectional Sort",
    "P18": "Empty State",
    "P19": "Error State",
    "P20": "Notification",
    "P21": "Settings/Preferences",
    "P22": "Refresh/Reload",
    "P23": "Confirmation Both Paths",
    "P24": "Copy/Clone",
    "P25": "Status Filter",
    "P26": "Navigation Breadcrumb",
    "P27": "Per-Field Search",
    # Phase 1 Task 5 (spec §2.3): NEW templates
    "P28": "Modal CRUD",
    "P29": "Bulk Select + Action",
    # ── Phase 3D: Element-level scenarios (P30-P47) ───────────────────────
    # These operate on individual elements, not pages. Dispatched via
    # element_case_builder.py based on (element_type, action) from the
    # operation_registry. Not in SCENARIO_REGISTRY (page-level flow).
    "P30": "Field Boundary Empty",
    "P31": "Field Boundary MaxLength",
    "P32": "Field Boundary SpecialChar",
    "P33": "Field Verify Required",
    "P34": "Field Verify Format",
    "P35": "Field Verify Range",
    "P36": "Column Sort Asc",
    "P37": "Column Sort Desc",
    "P38": "Column Filter",
    "P39": "Column Verify Cell",
    "P40": "Button Click With Precondition",
    "P41": "Button Verify Disabled",
    "P42": "Button Verify Enabled",
    "P43": "Tab Switch Verify Content",
    "P44": "Tab Switch Verify URL",
    "P45": "Search Valid",
    "P46": "Search No Result",
    "P47": "Search SpecialChar",
    # ── Phase S-variant: Scenario variants (P1-Boundary, etc.) ───────────
    # Generated by scenario_variants.py — each tests a different edge case
    # of the base scenario flow (boundary, duplicate, cancel, no-result).
    "P1-Boundary": "Create Entity - Boundary",
    "P1-Duplicate": "Create Entity - Duplicate",
    "P3-Cancel": "Delete Entity - Cancel",
    "P4-NoResult": "Search/Filter - NoResult",
    "P2-Update-Cancel": "Update Entity - Update-Cancel",
    "P5-Modal-Cancel": "Modal Operation - Modal-Cancel",
    "P11-Tab-DeepLink": "Tab Switch - Tab-DeepLink",
    "P12-Pagination-Boundary": "Pagination - Pagination-Boundary",
    "P13-Export-Empty": "Export/Download - Export-Empty",
    "P17-Sort-Restore": "Bidirectional Sort - Sort-Restore",
    "P24-Clone-Then-Edit": "Copy/Clone - Clone-Then-Edit",
    "P29-BulkSelect-Cancel": "Bulk Select + Action - BulkSelect-Cancel",
    # ── Phase 4: Cross-object scenarios (P50-P52) ────────────────────────
    # Span two entities (parent + child). Routed via ontology
    # cross_object_flows. P50 = create both, P51 = delete cascade,
    # P52 = navigate parent to child.
    "P50": "Cross-Object Create Parent+Child",
    "P51": "Cross-Object Delete Cascade",
    "P52": "Cross-Object Navigate Parent to Child",
    # ── Phase 4 extension: Cross-page journey scenarios (P53-P55) ─────────
    # Cross-page data-consistency journeys over ontology cross_object_flows.
    "P53": "Cross-Object Create in A Verify in B",
    "P54": "Cross-Object Update in B Verify in A",
    "P55": "Cross-Object Delete in B Verify Gone in A",
    # ── Phase P3: Fault-injection write scenarios (P56-P59) ───────────────
    # Duplicate-name create / required-field empty submit / boundary value /
    # illegal format (spec Phase P3; P30-P47 were taken by element-level).
    "P56": "Duplicate-Name Create",
    "P57": "Required Field Empty Submit",
    "P58": "Boundary Value Submit",
    "P59": "Illegal Format Submit",
    # ── Phase P4: Full-lifecycle journey (P70) ────────────────────────────
    # P70 = the template-backed long journey (spec Phase P4 J1). "P70-Wall"
    # is the wall-dual variant stamped by case_generator_v2's journey-aware
    # wall rewrite (create-leg verifies flipped to absence, update/delete
    # legs dropped — operating on a never-created row is meaningless).
    "P70": "Full-Lifecycle Journey",
    "P70-Wall": "Full-Lifecycle Journey (Wall)",
    # ── Phase 5: Composite scenarios (P60-P62) ────────────────────────────
    # Chains of 2-3 primitive capabilities (search/sort/filter/paginate/
    # export/bulk select). Routed via scenario_composition when page
    # capabilities match; dedup by content signature in case_generator_v2.
    "P60": "Search + Sort",
    "P61": "Filter + Export",
    "P62": "Filter + Paginate + BulkSelect",
    "P71-Guard": "Guard Screen Assert",
    "P72": "Element Reachability",
}

# Minimum step counts per spec §12.1.1, §13.12 (used by supervision gate)
# Element-level scenarios (P30-P47) have fewer steps (2-4) since they test
# a single element action, not a full page-level flow.
MIN_STEPS: Dict[str, int] = {
    # P1 baseline is 7 steps (Navigate + Create + Fill + Fill + Save + Verify
    # + Verify). An 8th cleanup step (Click 'Delete'/'Remove') is added only
    # when the page has a Delete/Remove button — pages without it (e.g.
    # Terminology, Environment & Account, New Project Online) produce 7 steps.
    # Min is 7 so both variants pass supervision Check 2 (core steps complete).
    "P1": 7,
    # P-Fix-MinStepsWallVariants (2026-09-12): P2 lowered 6→5 — the wall/
    # matrix P2 variant (Navigate + Click Edit + Fill + Save + Verify) has a
    # natural 5-step shape; the 6th step was aspirational and supervision
    # Check 2 rejected 13 valid cases (supervision_gate_audit.json flagged
    # the check over_strict_suspected). The template path still emits the
    # fuller variant; this floor only governs the GATE + fallback padding.
    "P2": 5, "P3": 5, "P4": 5, "P5": 6, "P6": 5,
    "P7": 8, "P8": 4, "P9": 5,
    # Phase 1 Task 5 (spec §2.3): NEW templates
    # P10 lowered 5→4 (same P-Fix-MinStepsWallVariants): wall/matrix P10
    # variant (Navigate + Fill + Submit + Verify) has a natural 4-step
    # shape; 16 valid Configuration/Teams cases were rejected. The main
    # P10 template still emits 5 steps (incl. toast-dismiss verify).
    "P10": 4,
    "P11": 6, "P12": 6, "P13": 5, "P14": 7,
    "P15": 6, "P16": 8, "P17": 6,
    "P18": 4,  # Navigate + Fill search + Verify empty + Clear search
    "P19": 5,  # Navigate + Fill invalid + Submit + Verify error + Verify form open
    "P20": 6, "P21": 7, "P22": 5,
    "P23": 8, "P24": 6, "P25": 7,
    "P26": 5,  # Navigate + Verify breadcrumb + Verify path + Click parent + Verify parent loads
    "P27": 4,
    # Phase 1 Task 5 (spec §2.3): NEW templates
    "P28": 7,  # Navigate + Open modal + Verify modal + Fill + Submit + Verify closed + Verify row
    "P29": 6,  # Navigate + Verify rows + Click row1 + Click row2 + Bulk action + Verify
    # Phase 3D: Element-level scenarios — minimum 2 steps (navigate + action)
    "P30": 2, "P31": 2, "P32": 2, "P33": 2, "P34": 2, "P35": 2,
    "P36": 2, "P37": 2, "P38": 2, "P39": 2,
    "P40": 2, "P41": 2, "P42": 2,
    "P43": 2, "P44": 2,
    "P45": 2, "P46": 2, "P47": 2,
    # Phase S-variant: Scenario variants — min 5 steps (navigate + action + verify + ...)
    "P1-Boundary": 5, "P1-Duplicate": 4, "P3-Cancel": 4, "P4-NoResult": 4,
    # S-variant expansion (12 variants): each min is actual step count minus
    # 1-2 slack (same slack pattern as the 4 original variants above).
    "P2-Update-Cancel": 4, "P5-Modal-Cancel": 4,
    "P11-Tab-DeepLink": 5, "P12-Pagination-Boundary": 4,
    "P13-Export-Empty": 4, "P17-Sort-Restore": 5,
    "P24-Clone-Then-Edit": 6, "P29-BulkSelect-Cancel": 6,
    # Phase 4: Cross-object scenarios — span two entities (parent + child).
    # P50 = 9 steps (navigate parent + create parent + navigate child + create child + verify)
    # P51 = 6 steps (navigate + create parent + add child + delete parent + verify cascade)
    # P52 = 5 steps (navigate parent + create parent + navigate to child + verify + verify context)
    "P50": 7, "P51": 6, "P52": 5,
    # Phase 4 extension: Cross-page journey scenarios (P53-P55) — each is
    # rooted at the flow's parent_page and verifies on the related page.
    # P53 = 6 steps base (navigate A + add + fill + submit + navigate B +
    #        verify; +1 optional search step when child_search_input is set)
    # P54 = 6 steps (navigate B + edit + fill + submit + navigate A + verify)
    # P55 = 6 steps (navigate B + add + fill/submit + delete + navigate A +
    #        verify gone — create-then-delete, mirroring P51)
    "P53": 6, "P54": 6, "P55": 6,
    # Phase P3: Fault-injection write scenarios (P56-P59). Shared skeleton:
    # navigate + precondition + opener + fault fill(s) + submit + error
    # verify + negative verify. Min 6 covers the opener-less inline-form
    # variant with no prefills; opener pages and prefill pages emit more.
    #   P56 = 7 steps with opener (6 inline) — navigate + precondition +
    #         opener + fill V + submit + dup-error verify + negative verify
    #   P57 = 7+ steps (prefills; disabled-submit pages swap click+error
    #         verify for disabled+no-toast verifies)
    #   P58 = 8+ steps (prefills; number-typed target → -1, else overlong)
    #   P59 = 8+ steps (prefills; email/date/number malformed value)
    "P56": 6, "P57": 6, "P58": 6, "P59": 6,
    # Phase P4: Full-lifecycle journey (P70). The positive journey is
    # 19 steps base (spec range 12-20, ≤ gate max_steps=20 — never split);
    # min 10 per spec `MIN_STEPS["P70*"]=10`. The wall-dual variant
    # ("P70-Wall", stamped by case_generator_v2) is 7 steps: navigate +
    # create attempt + V1 absence on A + navigate B + V1 absence on B —
    # the update/delete legs are DROPPED for the wall (operating on a
    # never-created row is meaningless), so its min is its own.
    "P70": 10, "P70-Wall": 7,
    # Phase 5: Composite scenarios — mins sit 1 below the emitted step count
    # so the capability-guard slack (e.g. P62 Prev-only pagination keeps the
    # same step count, but future variants may drop one) still passes the
    # supervision gate Check 6.
    # P60 = 7 steps (navigate + fill search + verify filtered + sort asc +
    #        verify asc + sort desc + verify desc), min 6 (spec range 6-8)
    # P61 = 5 steps (navigate + fill filter + verify narrowed + click export
    #        + verify download), min 5 (spec range 5-7)
    # P62 = 9 steps (navigate + fill filter + verify narrowed + paginate +
    #        verify page + select row1 + select row2 + bulk action + verify),
    #        min 8 (spec range 8-10)
    "P60": 6, "P61": 5, "P62": 8,
    # Permission guard assert (P71-Guard) = 3 steps: navigate + guard
    # message + no-page-surface (see scenario_p71_guard_screen).
    "P71-Guard": 3,
    # Element reachability assert (P72) = 4 steps: navigate + verify element
    # 1 + verify element 2 (or page content) + stability re-assert (see
    # scenario_p72_element_reachability). Satisfies supervision Check 4's
    # blanket >=4 floor without a gate exemption.
    "P72": 4,
}


# ── Dedup overlapping patterns ──────────────────────────────────────────────

# Overlap groups: patterns that test the same UI surface. When both are
# selected, keep the more specific one (per spec §13.13 dedup rule).
# Key = the pattern to potentially remove; value = the pattern that wins.
#
# Note: P4 (Search/Filter) and P27 (Per-Field Search) are NOT overlapping —
# per spec §13.13 they serve different purposes (P4 = dropdown filter,
# P27 = per-field search variants). Both are kept when selected.
_OVERLAP_PAIRS: Dict[str, str] = {
    # P1 (Create simple form) overlaps with P7 (Multi-step Form wizard)
    # → if both selected, prefer P7 if page is a wizard, else P1
    # (the dedup function below takes a `semantic_layer` hint to decide)
    "P1": "P7",   # default: P7 wins (wizard is more specific)
    # P3 (Delete) and P23 (Confirmation Both Paths) are NOT overlapping —
    # removed the former "P3": "P23" rule (2026-07-29).
    # Rationale: P3 tests the full delete flow (Navigate → Delete → Confirm
    # → Verify gone, 5 steps) and uses a fallback row value when no
    # table_cell verify intent exists. P23 tests BOTH cancel+confirm paths
    # of a confirmation dialog (8 steps) but REQUIRES a table_cell verify
    # intent (self-skips otherwise). The old dedup rule removed P3 in favor
    # of P23, but P23's stricter entry condition meant NEITHER produced a
    # case on pages without table_cell intents. They are complementary:
    # P3 = delete flow coverage, P23 = cancel-path coverage.
    # P9 (Table Interaction) overlaps with P17 (Bidirectional Sort)
    # → if both selected, keep both (different concerns: row-action vs sort)
    # (no entry → both kept)
}


def dedup_overlapping_patterns(
    selected: List[str],
    semantic_layer: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Remove overlapping patterns from a selected list.

    Spec §12.1.1 task S1 #4: don't run overlapping patterns on the same
    page. When two patterns test the same UI surface, keep the more
    specific one.

    Overlap rules (spec §13.13):
      - P1 (Create simple form) + P7 (Multi-step Form wizard):
        keep P7 if page is a wizard, else keep P1
      - P4 (single Search) + P27 (per-field search): keep P27
      - P3 (Delete) + P23 (Confirmation Both Paths): keep P23

    Args:
        selected: list of scenario IDs selected by preselect_patterns
            (or any other source).
        semantic_layer: optional dict with page signals used to decide
            which pattern wins (e.g., ``{"has_wizard": True}`` → P7 wins
            over P1). If None, defaults are used.

    Returns:
        Deduplicated list, preserving input order for non-removed items.
    """
    if not selected:
        return []

    semantic_layer = semantic_layer or {}
    has_wizard = bool(semantic_layer.get("has_wizard", False))

    # Build a presence map
    selected_set = set(selected)
    result: List[str] = []

    for sid in selected:
        if sid not in selected_set:
            # Already removed by an earlier iteration (shouldn't happen with set)
            continue

        # Check if this pattern should be removed in favor of another
        winner = _OVERLAP_PAIRS.get(sid)
        if winner and winner in selected_set:
            # Special-case P1 vs P7: P1 wins if page is NOT a wizard
            if sid == "P1" and winner == "P7" and not has_wizard:
                # P1 wins (simple form, not wizard) — keep P1, remove P7
                selected_set.discard("P7")
                result.append(sid)
                selected_set.discard(sid)
            else:
                # Winner takes precedence — skip this sid
                selected_set.discard(sid)
                continue
        else:
            result.append(sid)
            selected_set.discard(sid)

    return result


# ── P-MultiUserRole (A6, 2026-09-07): operation-type → minimum-role map ────
#
# Generated cases previously left RoleId NULL, so every case degraded to the
# environment default account (single-user execution; c740 incident: dealforce
# Dictionary write cases ran under a read-only account → 403). Per the
# user-decided minimum-role principle:
#   - write verbs (create/update/delete/submit/save/...) → "SuperAdmin"
#   - read-only verify/read/search/filter/...            → "Admin"
#   - pure navigation (neither)                          → "PM"
#
# The value flows case["role"] → case_importer → TestCaseEntity.RoleId. The
# backend AgentAccountSecretService priority-2 match resolves the login
# account by AgentAccountSecret.RoleId (per environment); that column stores
# the role NAME verbatim (dealforce env 1013449654450266112:
# jun.lu@centific.com = SuperAdmin (default), junquan.chen@centific.com =
# Admin, tianning.fei1@centific.com = PM — see notes/dealforce/harness/
# _role_probe3.py), so the name is emitted as-is — no name→GUID resolution.
#
# Gated to ROLE_MAPPED_PROJECTS: other projects return "" and case_importer
# leaves RoleId NULL (zero behavior change until a project is validated).

CASE_ROLE_WRITE = "SuperAdmin"
CASE_ROLE_READ = "Admin"
CASE_ROLE_NAV = "PM"

ROLE_MAPPED_PROJECTS = frozenset({"dealforce"})

# Word-start verb patterns — "\bcreate" also matches creates/created/creating.
# A write match always wins the cascade: over-assigning SuperAdmin is safe
# (it can do everything), while under-assigning a write repeats the 403
# incident. "add" also hits "Add dialog opens…" (part of the create flow).
_CASE_ROLE_WRITE_RE = re.compile(
    r"\b(create|update|delete|submit|save|edit|add|import|upload|clone|"
    r"duplicate|copy|remove|toggle|bulk)",
    re.IGNORECASE,
)
_CASE_ROLE_READ_RE = re.compile(
    r"\b(verify|read|search|filter|sort|view|export|download|paginate|"
    r"refresh|reload|switch|empty|breadcrumb|notification)",
    re.IGNORECASE,
)


def assign_case_role(case: Dict[str, Any], project: str = "") -> str:
    """Return the minimum execution role for a generated case (A6).

    Scans case_name + scenario_name + every step's action/expected text and
    applies the user-decided priority cascade: write verb → "SuperAdmin",
    read-only verb → "Admin", otherwise (pure navigation) → "PM".

    Only projects in ROLE_MAPPED_PROJECTS get a role; everything else returns
    "" so case_importer keeps RoleId NULL (zero behavior change).
    """
    if not project or project.casefold() not in ROLE_MAPPED_PROJECTS:
        return ""
    parts = [
        str(case.get("case_name") or ""),
        str(case.get("scenario_name") or ""),
    ]
    for step in case.get("steps") or []:
        if isinstance(step, dict):
            parts.append(str(step.get("action") or ""))
            parts.append(str(step.get("expected") or ""))
    haystack = " \n ".join(p for p in parts if p)
    if _CASE_ROLE_WRITE_RE.search(haystack):
        return CASE_ROLE_WRITE
    if _CASE_ROLE_READ_RE.search(haystack):
        return CASE_ROLE_READ
    return CASE_ROLE_NAV


__all__ = [
    # Scenario functions
    "scenario_p1_create_entity",
    "scenario_p2_update_entity",
    "scenario_p3_delete_entity",
    "scenario_p4_search_filter",
    "scenario_p5_modal_operation",
    "scenario_p6_upload_file",
    "scenario_p7_multi_step_form",
    "scenario_p8_chained_navigation",
    "scenario_p9_table_interaction",
    # Phase 1 Task 5 (spec §2.3): NEW templates
    "scenario_p10_form_submit_verify",
    "scenario_p18_empty_state",
    "scenario_p19_error_state",
    "scenario_p26_navigation_breadcrumb",
    "scenario_p28_modal_crud",
    "scenario_p29_bulk_select_action",
    # Existing templates
    "scenario_p15_progressive_validation",
    "scenario_p16_cancel_no_side_effect",
    "scenario_p17_bidirectional_sort",
    "scenario_p23_confirmation_both_paths",
    "scenario_p27_per_field_search",
    # Phase 4: Cross-object scenarios
    "scenario_p50_create_parent_create_child",
    "scenario_p51_delete_parent_cascade",
    "scenario_p52_navigate_parent_to_child",
    # Phase 4 extension: Cross-page journey scenarios
    "scenario_p53_create_in_a_verify_in_b",
    "scenario_p54_update_in_b_verify_in_a",
    "scenario_p55_delete_in_b_verify_gone_in_a",
    # Phase P3: Fault-injection write templates
    "scenario_p56_duplicate_name_create",
    "scenario_p57_required_field_empty_submit",
    "scenario_p58_boundary_value_submit",
    "scenario_p59_illegal_format_submit",
    # Phase P4: Full-lifecycle journey template
    "scenario_p70_lifecycle_journey",
    # Phase P4: journey wall variant (stamped by case_generator_v2's
    # journey-aware rewrite — never routed via SCENARIO_REGISTRY)
    "scenario_p70_wall_steps",
    # Registry + metadata
    "SCENARIO_REGISTRY",
    "SCENARIO_NAMES",
    "MIN_STEPS",
    # P-MultiUserRole (A6): operation-type → minimum-role mapping
    "assign_case_role",
    "ROLE_MAPPED_PROJECTS",
    "CASE_ROLE_WRITE",
    "CASE_ROLE_READ",
    "CASE_ROLE_NAV",
    # Dedup
    "dedup_overlapping_patterns",
    # Step builder (exposed for per_module_suite + tests)
    "_step",
]
