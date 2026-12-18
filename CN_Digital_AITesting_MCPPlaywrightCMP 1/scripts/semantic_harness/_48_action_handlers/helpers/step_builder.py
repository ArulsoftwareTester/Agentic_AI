"""Step dict builder — universal step format for all Action Handlers.

Produces the standard step dict consumed by both scenario_templates.py
and case_matrix_generators.py. The core schema is:

    {
        "step_no": int,
        "action": str,        # Natural-language action text
        "expectation": str,   # What the user should observe
        "intent_hint": dict,  # Structured intent for the executor
    }

Scenario-specific fields (scenario_id, covers_rules, parameter,
contractType) are added by the consumer, not by the handler. This keeps
handlers generic and reusable across scenario types.

The intent_hint is derived from the action text via a lightweight
regex-based derivation (mirrors _derive_intent_hint_from_action in
scenario_templates.py). When a caller provides an explicit intent_hint,
it overrides the derived one.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional


def build_step(
    step_no: int,
    action: str,
    expectation: str,
    intent_hint: Optional[Dict[str, Any]] = None,
    **extra: Any,
) -> Dict[str, Any]:
    """Build a single step dict in the standard format.

    Args:
        step_no: 1-based step number.
        action: Natural-language action text (e.g. "Click 'Save' button").
        expectation: What the user should observe after the action.
        intent_hint: Structured intent for the executor. If None, derived
            from the action text via :func:`derive_intent_hint`.
        **extra: Additional fields to include in the step dict (e.g.
            ``boundary_class``, ``variant_idx``, ``scenario_id``).

    Returns:
        Step dict with keys: step_no, action, expectation, intent_hint,
        plus any extra fields.
    """
    step: Dict[str, Any] = {
        "step_no": step_no,
        "action": action,
        "expectation": expectation,
        "intent_hint": intent_hint if intent_hint is not None else derive_intent_hint(action),
    }
    if extra:
        step.update(extra)
    return step


# ── Intent hint derivation ─────────────────────────────────────────────────
# Lightweight version of _derive_intent_hint_from_action. Handles the
# most common action patterns. For complex patterns, callers should pass
# an explicit intent_hint.

_FILL_RE = re.compile(r"Fill\s+'([^']*)'.*'([^']+)'")
# P-Fix-BoundaryFillHint (2026-09-03): boundary-expansion fill actions use
# "Fill 'label' with boundary value: <desc>" — a SINGLE quoted group (the
# field label). _FILL_RE above requires a second quoted string (the value)
# and missed this format, so derivation fell through to the default
# {"action": "click"} with NO target — the executor then failed with
# "Button '' not found" at the fill step (69 dealforce boundary cases).
_FILL_LABEL_ONLY_RE = re.compile(r"^Fill\s+'([^']+)'")
_CLICK_BUTTON_RE = re.compile(r"Click\s+'([^']+)'")
_VERIFY_RE = re.compile(r"^Verify\s+")
_NAVIGATE_RE = re.compile(r"Click header menu|Navigate to")


def derive_intent_hint(action: str) -> Dict[str, Any]:
    """Derive a structured intent_hint dict from action text.

    This is a lightweight derivation covering the most common patterns.
    For complex or unusual action text, callers should pass an explicit
    intent_hint to :func:`build_step`.
    """
    if not action or not action.strip():
        return {"action": "click"}

    text = action.strip()

    # P2-InlineEditModel (2026-09-11): row-anchored fill — mirror of
    # scenario_templates._derive_intent_hint_from_action. MUST run BEFORE
    # _FILL_RE (which matches any two quoted groups and would emit a
    # label-based form-fill hint for a row-edit input that has NO label —
    # the inline row INPUT is pre-filled with the current value and carries
    # no label/placeholder, probe _p40_dict_rowedit_probe.json).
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

    # P2-InlineEditModel: row-anchored button click — "on the first row"
    # must scope the click to the row; the edit state can contain a
    # same-label button OUTSIDE the row (dictionary top workspace-form
    # 'Cancel') and a global first-match click would hit the wrong one.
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

    # Fill: "Fill 'value' ... 'label'"
    m = _FILL_RE.search(text)
    if m:
        return {
            "action": "fill",
            "target": {"type": "input", "label": m.group(2)},
            "value": m.group(1),
        }

    # P-Fix-BoundaryFillHint: "Fill 'label' with boundary value: <desc>" —
    # single quoted group = the field LABEL (no explicit value; the boundary
    # value desc follows unquoted). Keeps the hint action=fill so the fill
    # template runs instead of a bogus click with empty target.
    m = _FILL_LABEL_ONLY_RE.match(text)
    if m:
        return {
            "action": "fill",
            "target": {"type": "input", "label": m.group(1)},
        }

    # Verify: "Verify ..."
    if _VERIFY_RE.match(text):
        return {
            "action": "verify",
            "assertion": {"type": "text", "value": text},
        }

    # Navigate: "Click header menu 'X'" or "Navigate to X"
    if _NAVIGATE_RE.search(text):
        return {"action": "navigate"}

    # Click: "Click 'X' button" / "Click 'X' button to open form"
    m = _CLICK_BUTTON_RE.search(text)
    if m:
        return {
            "action": "click",
            "target": {"type": "button", "label": m.group(1)},
        }

    # Default: click (most common action)
    return {"action": "click"}


# ── P2 anti-vacuous negative-verify guard ───────────────────────────────────
# Spec: add-journey-e2e-cases-project-overview-verdict-taxonomy, Phase P2.
#
# Problem (ledger specimen P3-Delete-Privileged): a Delete-style case ends
# with a negative verification ("no row contains {{token}}"). When the write
# silently fails (RBAC 403, matched_count=0), that negative assertion passes
# VACUOUSLY — a false pass. Fix at GENERATION time: every negative verify
# must be preceded by a positive precondition step establishing the same
# {{token}} exists (row visible, matched_count>0). If the write never landed,
# the precondition fails → the case fails honestly instead of passing
# vacuously.
#
# Precondition-evidence inventory (2026-09-11, spec checklist item):
# The executor step vocabulary is natural-language only — build_step() emits
# {step_no, action, expectation, intent_hint} and the action handlers
# (_48_action_handlers/handlers) route click/fill/verify/navigate/etc.
# There is NO data-layer (API list-endpoint) step type. e2e_tsc_variable_flow.py
# does issue API calls, but those are HARNESS-persistence checks (TestCase /
# TestStepComplete / TestCaseVariable CRUD via /TestCase/*, driven by plain
# requests) — an integration script, not an executor step vocabulary, and NOT
# reusable as a generation-time step type for data-layer preconditions.
# CONCLUSION: the guard uses the UI-existence precondition — "row containing
# {{token}} is visible" (matched_count>0) — as the mandatory minimum, which is
# the spec-compliant fallback.
#
# Scope: delete-style flows where a token is CREATED and then DELETED
# (P3/P51/P55 in scenario_templates.py). Cancel-style negative verifies
# (P16/P5-Modal-Cancel — the token is intentionally never persisted) are OUT
# of scope: a row-existence precondition would assert a false fact there.

_ROW_EXISTS_ACTION = "Verify the table shows at least 1 row containing '{token}'"
_ROW_EXISTS_EXPECTED = (
    "Row containing '{token}' exists (matched_count>0) — "
    "precondition for the negative verify below"
)

# Quoted token inside an action's text: the first '...' group.
_QUOTED_TOKEN_RE = re.compile(r"'([^']+)'")
# Positive precondition: row-existence verify (matched_count>0).
_ROW_EXISTS_RE = re.compile(
    r"^verify\s+(?:the\s+)?table\s+shows\s+at\s+least\s+1\s+row\s+containing"
    r"\s+'([^']*)'",
    re.IGNORECASE,
)
# Search-chain fill: "Fill '{value}' into the '{label}' search field" — used
# to resolve the token of a search-aware negative verify whose action text
# carries no quoted token ("Verify the table shows 0 rows or a no-data
# message" — the token lives in the preceding fill step of the chain).
_SEARCH_FILL_RE = re.compile(
    r"^fill\s+'([^']*)'\s+into\s+the\s+'.*search\s+field",
    re.IGNORECASE,
)


def is_row_existence_precondition(action: str) -> bool:
    """True when ``action`` is a positive row-existence verify (matched_count>0).

    Recognizes the canonical generation-time form "Verify the table shows at
    least 1 row containing '{token}'" (used by the search-aware positive
    verify and by P3's pre-delete precondition).
    """
    return bool(_ROW_EXISTS_RE.match(str(action or "").strip()))


def row_existence_token(action: str) -> str:
    """Extract the {{token}} a row-existence precondition asserts; "" if none."""
    m = _ROW_EXISTS_RE.match(str(action or "").strip())
    return m.group(1) if m else ""


def is_negative_verify_action(action: str) -> bool:
    """True when ``action`` is a data-absence (negative) verification.

    Matches the delete-family absence forms: "Verify no row containing 'X'
    ...", "Verify no new row containing 'X' ...", "Verify the table shows 0
    rows ...", "Verify ... no longer appears/visible ..." anchored to a
    row/entity/table. Dialog/modal visibility checks ("Verify the dialog is
    no longer visible") are UI-state checks, NOT data-absence assertions,
    and are excluded.
    """
    low = str(action or "").strip().lower()
    if not low.startswith("verify"):
        return False
    if "dialog" in low or "modal" in low:
        return False
    if (
        "no row" in low
        or "no new row" in low
        or "0 rows" in low
        or "no results" in low
    ):
        return True
    # "no longer appears/visible" — data absence when anchored to a
    # row/entity/table context (bare dialog checks are excluded above).
    return "no longer" in low


def extract_negative_verify_token(action: str) -> str:
    """Extract the {{token}} a negative verify asserts absence for.

    Returns the first quoted string in the action (e.g. 'AutoTest-{timestamp}'
    from "Verify no row containing 'AutoTest-{timestamp}' appears in the
    table"), or "" when the action carries no quoted token (search-aware
    negations and legacy unanchored forms).
    """
    m = _QUOTED_TOKEN_RE.search(str(action or ""))
    return m.group(1) if m else ""


def _search_chain_token(steps: List[Dict[str, Any]], neg_idx: int) -> str:
    """Resolve a negative verify's token from a preceding search-fill step.

    Search-aware negations ("Verify the table shows 0 rows or a no-data
    message") carry no quoted token; the token lives in the "Fill '{value}'
    into the '...' search field" step of the same chain. Walks backwards from
    ``neg_idx`` and returns the first search-fill value, or "".
    """
    for i in range(neg_idx - 1, -1, -1):
        m = _SEARCH_FILL_RE.match(str(steps[i].get("action", "")).strip())
        if m:
            return m.group(1)
    return ""


def validate_negative_verify_guard(steps: List[Dict[str, Any]]) -> Optional[str]:
    """Validate the anti-vacuous guard over a generated step sequence.

    Returns None when every negative-verify step is preceded (earlier in the
    sequence) by a row-existence precondition asserting the SAME token exists
    (matched_count>0). Returns a human-readable error string describing the
    first violation otherwise.
    """
    for i, step in enumerate(steps):
        action = str(step.get("action", ""))
        if not is_negative_verify_action(action):
            continue
        token = extract_negative_verify_token(action)
        if not token:
            token = _search_chain_token(steps, i)
        if not token:
            return (
                f"step {step.get('step_no')}: negative verify {action!r} "
                f"carries no resolvable token — cannot check its precondition"
            )
        guarded = any(
            is_row_existence_precondition(str(prev.get("action", "")))
            and row_existence_token(str(prev.get("action", ""))) == token
            for prev in steps[:i]
        )
        if not guarded:
            return (
                f"step {step.get('step_no')}: negative verify for token "
                f"{token!r} ({action!r}) has no preceding row-existence "
                f"precondition (matched_count>0) — vacuous-pass guard violated"
            )
    return None


def ensure_negative_verify_precondition(
    steps: List[Dict[str, Any]],
    make_step: Callable[[int, str, str], Dict[str, Any]],
    token: Optional[str] = None,
    insert_before: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Enforce the anti-vacuous guard: precondition before every negative verify.

    Finds the first negative-verify step and, when no earlier row-existence
    precondition asserts the same {{token}} (matched_count>0), inserts one via
    ``make_step(step_no, action, expected)``. Steps are renumbered contiguously
    from 1 after insertion (the generated sequences are contiguous 1..N).

    Args:
        steps: Generated step list (mutated in place when inserting).
        make_step: Step factory in the caller's dialect (e.g. wrapping
            scenario_templates._step) — (step_no, action, expected) → step dict.
        token: Explicit {{token}} override. When None, resolved from the
            negative verify's quoted token, falling back to the preceding
            search-fill chain value.
        insert_before: Substring matched against step actions to place the
            precondition BEFORE a specific step (e.g. the delete click, so the
            precondition runs on the same page as the token row). Defaults to
            immediately before the negative verify.

    Returns:
        The (possibly mutated) ``steps`` list.

    Raises:
        ValueError: when the negative verify's token cannot be resolved — the
            caller must SKIP generating the case (fail-visible) rather than
            emit a vacuous negative verify.
    """
    neg_idx = next(
        (
            i
            for i, s in enumerate(steps)
            if is_negative_verify_action(str(s.get("action", "")))
        ),
        -1,
    )
    if neg_idx < 0:
        return steps  # no negative verify — nothing to guard

    tok = token or extract_negative_verify_token(str(steps[neg_idx].get("action", "")))
    if not tok:
        tok = _search_chain_token(steps, neg_idx)
    if not tok:
        raise ValueError(
            "anti-vacuous guard: negative verify step "
            f"{steps[neg_idx].get('step_no')} "
            f"({steps[neg_idx].get('action')!r}) carries no resolvable token — "
            f"a row-existence precondition cannot be built; skip this case "
            f"instead of emitting a vacuous negative verify"
        )

    already_guarded = any(
        is_row_existence_precondition(str(prev.get("action", "")))
        and row_existence_token(str(prev.get("action", ""))) == tok
        for prev in steps[:neg_idx]
    )
    if already_guarded:
        return steps

    if insert_before:
        idx = next(
            (
                i
                for i, s in enumerate(steps[:neg_idx])
                if insert_before in str(s.get("action", ""))
            ),
            neg_idx,
        )
    else:
        idx = neg_idx
    steps.insert(
        idx,
        make_step(
            idx + 1,
            _ROW_EXISTS_ACTION.format(token=tok),
            _ROW_EXISTS_EXPECTED.format(token=tok),
        ),
    )
    for new_no, step in enumerate(steps, 1):
        step["step_no"] = new_no
    return steps
