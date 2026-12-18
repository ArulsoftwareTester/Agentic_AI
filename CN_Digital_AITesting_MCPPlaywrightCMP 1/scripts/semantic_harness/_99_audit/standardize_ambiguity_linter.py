"""Standardize prompt ambiguity linter (Check 12).

Predicts which action texts the runtime Standardize prompt (01-StandardizeTestSteps-
System.txt) will parse into ambiguous or wrong intent_hint fields — WITHOUT calling
the LLM. Pure regex rules, millisecond-fast (same speed as Check 11).

## Why this exists

The runtime Standardize prompt has multiple internal rules that can match the same
action text. When two rules conflict, the LLM picks one — sometimes the wrong one.
Harness-side intent_validator.py (Task 5) only validates SYNTAX (verb in enum,
target_type in enum, quoted label exists). It CANNOT detect SEMANTIC ambiguity
caused by prompt rule conflicts.

Example (runGuid=ca31cc97 Step 1, 2026-08-10):
  Action: "Select 'Testing Coworker' in project navigator"
  Prompt rule 207 (form): "Select 'X' option in 'Y'" → label=Y, value=X
  Prompt rule 199 (menu): navigate → target_type=menu_item, wait_navigation=true
  LLM picked rule 207 (form) → label="project navigator", value="Testing Coworker"
  CORRECT should be rule 199 (menu) → label="Testing Coworker", action="navigate"

This linter encodes the known conflict patterns as regex rules. When a step's
action text matches a conflict pattern, it emits a WARNING with the predicted
wrong intent_hint and the suggested correction.

## Scope

Currently detected conflict patterns (extend as new conflicts are discovered):

  AMBIG-1: "Select 'X' in [Y-region]" — form rule vs menu rule
    - Y ∈ {navigator, sidebar, menu, tabbar, header, footer, breadcrumb, navbar}
    - Wrong: label=Y, value=X, action=select, target_type=checkbox
    - Right: label=X, action=navigate, target_type=menu_item, wait_navigation=true

  AMBIG-2: "Click 'X' in [Y] <container_type>" — Plan-B rule vs plain click
    - Only triggers when BOTH [Y] (brackets) AND container_type keyword present
    - Wrong: label=Y (container heading treated as button label)
    - Right: label=X, container_anchor={heading:Y, container_type:<ct>}

  AMBIG-3: Double-quoted action — "Select 'X' from 'Y' dropdown"
    - Two quotes can confuse LLM about which is label vs value
    - Predicted: label=Y, value=X (form rule)
    - Right: label=Y (dropdown label), value=X (selected option)

  AMBIG-4: "Toggle 'X' in [Y]" — switch vs checkbox
    - Without container_type, LLM may pick checkbox (form) instead of switch
    - Predicted: target_type=checkbox, label=X
    - Right: needs container_anchor to disambiguate

## Integration

Called from case_semantic_auditor.audit_case() as Check 12. Returns a 3-tuple
(passed, msg, is_warning) — always WARNING (non-blocking) because the LLM may
still pick the correct rule by chance. The warning surfaces the risk so case
authors can reword ambiguous actions before runtime.

Usage:
    from semantic_harness._99_audit.standardize_ambiguity_linter import (
        check_standardize_ambiguity,
    )
    passed, msg, is_warning = check_standardize_ambiguity(action_text)
"""
from __future__ import annotations

import re
import logging
from typing import Tuple

logger = logging.getLogger(__name__)


# ── UI region keywords (not form field titles) ──────────────────────────────
# When "Select 'X' in <region>" matches, the region is a UI navigation area,
# NOT a form fieldset/section. The form rule (label=Y, value=X) is WRONG.
_UI_REGION_KEYWORDS = frozenset({
    "navigator", "sidebar", "menu", "tabbar", "tab bar", "tab-bar",
    "header", "footer", "breadcrumb", "breadcrumbs", "navbar", "nav bar",
    "nav-bar", "navigation", "top bar", "topbar", "side bar", "side-bar",
    "project navigator", "project switcher", "workspace selector",
    "left panel", "left panel", "right panel",
})

# Container type keywords for Plan-B rule (AMBIG-2)
_CONTAINER_TYPE_KEYWORDS = frozenset({
    "card", "section", "fieldset", "row", "column", "container",
    "stepper", "tab", "panel", "dialog", "modal", "drawer",
})

# ── Compiled regex patterns ──────────────────────────────────────────────────

# Matches "Select 'X' in Y" or "Select \"X\" in Y"
# Group 1 = X (quoted value), Group 2 = Y (region/field)
_SELECT_IN_PATTERN = re.compile(
    r"""^Select\s+['"]([^'"]{1,200})['"]\s+in\s+([A-Za-z][A-Za-z\s\-]*)$""",
    re.IGNORECASE,
)

# Matches "Click 'X' in [Y] <container_type>"
# Group 1 = X (button label), Group 2 = Y (container heading), Group 3 = ct
_CLICK_PLAN_B_PATTERN = re.compile(
    r"""^Click\s+['"]([^'"]{1,200})['"]\s+in\s+\[([^\]]{1,200})\]\s+(\w+)$""",
    re.IGNORECASE,
)

# Matches "Select 'X' from 'Y' dropdown" or "Select 'X' in 'Y' dropdown"
_DOUBLE_QUOTE_DROPDOWN = re.compile(
    r"""^Select\s+['"]([^'"]{1,200})['"]\s+(?:from|in)\s+['"]([^'"]{1,200})['"]\s+dropdown$""",
    re.IGNORECASE,
)

# Matches "Toggle 'X' in [Y]" (no container_type keyword)
_TOGGLE_IN_BRACKET = re.compile(
    r"""^Toggle\s+['"]([^'"]{1,200})['"]\s+in\s+\[([^\]]{1,200})\]$""",
    re.IGNORECASE,
)


def check_standardize_ambiguity(action_text: str) -> Tuple[bool, str, bool]:
    """Check 12: Predict Standardize prompt rule conflicts for this action.

    Pure regex, no LLM. Returns a 3-tuple (passed, msg, is_warning):
      - passed=True, is_warning=False: no conflict predicted
      - passed=True, is_warning=True:  conflict predicted (WARNING, non-blocking)
      - passed=False, is_warning=False: hard validation failure (rare)

    The warning message includes:
      - Conflict ID (AMBIG-N)
      - Predicted wrong intent_hint fields
      - Suggested correct intent_hint
      - Prompt rule reference (line numbers in 01-StandardizeTestSteps-System.txt)
    """
    text = action_text.strip()
    if not text:
        return True, "", False

    # AMBIG-1: "Select 'X' in <Y-region>" — form rule vs menu rule
    m = _SELECT_IN_PATTERN.match(text)
    if m:
        quoted_value = m.group(1)
        region_text = m.group(2).strip().rstrip(".")
        region_lower = region_text.lower()
        # Check if region matches a UI navigation area
        for region_kw in _UI_REGION_KEYWORDS:
            if region_lower == region_kw or region_lower.endswith(" " + region_kw):
                # CONFLICT: form rule will produce wrong intent_hint
                return (
                    True,
                    f"[AMBIG-1] Action '{text}' matches BOTH form rule "
                    f"(L207: label=Y, value=X) and menu rule (L199: navigate). "
                    f"Region '{region_text}' is a UI navigation area, not a form field. "
                    f"Predicted WRONG: label='{region_text}', value='{quoted_value}', "
                    f"action=select, target_type=checkbox. "
                    f"CORRECT: label='{quoted_value}', action=navigate, "
                    f"target_type=menu_item, context=menu, wait_navigation=true. "
                    f"Suggested rewrite: \"Click '{quoted_value}' menu item\" or "
                    f"\"Navigate to {quoted_value}\".",
                    True,
                )
        # Y is not a UI region — form rule may apply correctly. Still flag if
        # quoted value looks like a project/entity name (heuristic: capitalized
        # words without dropdown/checkbox keywords in the action).
        if (
            "dropdown" not in region_lower
            and "checkbox" not in region_lower
            and "radio" not in region_lower
            and "option" not in region_lower
            and quoted_value[:1].isupper()
        ):
            # Heuristic: looks like entity selection, not option selection
            return (
                True,
                f"[AMBIG-1b] Action '{text}' may confuse form rule (L207). "
                f"'{quoted_value}' looks like an entity name, not a form option. "
                f"If this is a project/entity selector (not a checkbox), "
                f"suggested rewrite: \"Click '{quoted_value}' menu item\" or "
                f"\"Select '{quoted_value}' from {region_text} dropdown\" "
                f"(if it's actually a dropdown).",
                True,
            )

    # AMBIG-2: "Click 'X' in [Y] <container_type>" — Plan-B rule
    m = _CLICK_PLAN_B_PATTERN.match(text)
    if m:
        button_label = m.group(1)
        container_heading = m.group(2)
        ct_keyword = m.group(3).lower()
        if ct_keyword in _CONTAINER_TYPE_KEYWORDS:
            # Plan-B rule applies — this is actually correct, not a conflict.
            # Plan-B rule (L225) is unambiguous when [Y] + <ct> both present.
            pass
        else:
            # [Y] present but unknown container_type — LLM may treat [Y] as label
            return (
                True,
                f"[AMBIG-2] Action '{text}' has bracketed container '[{container_heading}]' "
                f"but '{ct_keyword}' is not a recognized container_type. "
                f"Predicted WRONG: label='{container_heading}'. "
                f"CORRECT: label='{button_label}', "
                f"container_anchor={{heading:'{container_heading}', container_type:'<ct>'}}. "
                f"Recognized types: {sorted(_CONTAINER_TYPE_KEYWORDS)}.",
                True,
            )

    # AMBIG-3: "Select 'X' from 'Y' dropdown" — double quote ambiguity
    m = _DOUBLE_QUOTE_DROPDOWN.match(text)
    if m:
        value = m.group(1)
        dropdown_label = m.group(2)
        # This pattern is actually unambiguous (dropdown keyword disambiguates)
        # but flag it so case authors know the LLM may swap label/value
        return (
            True,
            f"[AMBIG-3] Action '{text}' has two quoted strings. "
            f"Form rule (L207) predicts: value='{value}', label='{dropdown_label}'. "
            f"Verify this matches intent: dropdown '{dropdown_label}' should be "
            f"a form field, '{value}' should be the selected option.",
            True,
        )

    # AMBIG-4: "Toggle 'X' in [Y]" without container_type
    m = _TOGGLE_IN_BRACKET.match(text)
    if m:
        toggle_label = m.group(1)
        container = m.group(2)
        return (
            True,
            f"[AMBIG-4] Action '{text}' has Toggle + '[{container}]' but no "
            f"container_type keyword. LLM may pick checkbox (form) instead of switch. "
            f"Suggested rewrite: \"Toggle switch in [{container}] card\" or "
            f"\"Toggle checkbox in [{container}] fieldset\".",
            True,
        )

    # No conflict pattern matched
    return True, "", False


# ── Unit tests (run standalone) ──────────────────────────────────────────────

def _self_test() -> None:
    """Quick self-test. Run: python -m semantic_harness._99_audit.standardize_ambiguity_linter"""
    cases = [
        # (action_text, expected_ambig_id_or_None)
        ("Select 'Testing Coworker' in project navigator", "AMBIG-1"),
        ("Select 'OneForma' in sidebar", "AMBIG-1"),
        ("Select 'In Progress' from 'Status' dropdown", "AMBIG-3"),
        ("Click 'Save' button", None),
        ("Click 'Add Service' button in [Services] card", None),  # Plan-B correct
        ("Click 'Edit' icon in [Order #123] row", None),  # Plan-B correct
        ("Toggle 'Auto-refresh' in [Settings]", "AMBIG-4"),
        ("Select 'Yes' for 'Is Certification Required?'", None),  # form rule correct
        ("Fill 'test' into the search input field", None),
        ("Verify 'Test Case Library' is visible", None),
    ]
    failures = 0
    for action, expected in cases:
        passed, msg, is_warning = check_standardize_ambiguity(action)
        ambig_id = None
        if is_warning and msg:
            # Extract AMBIG-N from message
            import re as _re
            m = _re.search(r"\[AMBIG-(\d+[a-z]?)\]", msg)
            if m:
                ambig_id = "AMBIG-" + m.group(1)
        status = "OK" if ambig_id == expected else "FAIL"
        if status == "FAIL":
            failures += 1
        print(f"  [{status}] {action!r}")
        print(f"        expected={expected}, got={ambig_id}")
        if is_warning and msg:
            print(f"        msg: {msg[:120]}...")
    print(f"\n{len(cases) - failures}/{len(cases)} passed")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    _self_test()
