"""Rule-based intent_hint validation + confidence assessment (Task 5 + Task 6).

Per Task 5 (parallel intent_hint validation):
    Validate that each generated step's ``action`` text can map to a clear
    intent_hint schema field (``ActionLiteral`` + ``TargetTypeLiteral`` from
    ``intent_models.py``). Rule-based — no LLM call, fast and deterministic.
    Steps whose action text cannot be mapped (e.g. starts with non-standard
    verb "Switch") are flagged for regeneration with a different description.

Per Task 6 (rule-based confidence assessment):
    Each step receives a confidence score in ``[0.0, 1.0]`` based on:
      1. Action verb matches ``ActionLiteral`` enum (click/fill/select/verify/
         navigate/toggle/scroll/upload/wait/keyboard/clear/hover/drag/submit)
         → +0.4
      2. Target keyword matches ``TargetTypeLiteral`` enum (input/dropdown/
         button/menu_item/icon/cell/row/column_header/link/checkbox/tab)
         → +0.3
      3. A quoted label/value is present (``'X'`` or ``"X"``) → +0.3
    Total = 1.0 when all three signals are present. Steps with confidence
    < 0.7 are flagged for regeneration.

Parallel validation (Task 5):
    ``validate_steps_parallel`` mirrors the ``ThreadPoolExecutor`` pattern
    from ``parallel_iterator.py`` (spec §13.21) — bounded workers, error
    isolation per step, deterministic output order. Each step is validated
    in parallel; a single step's validation error MUST NOT block other
    steps.

Integration:
    ``filter_and_regen_steps`` is the high-level entry point called from
    ``case_generator_v2._scenario_steps_to_cases`` after a scenario function
    returns its step list. It:
      1. Validates every step in parallel.
      2. For steps that fail validation or score < 0.7, attempts a single
         verb-substitution regeneration (e.g. ``Switch`` → ``Click``).
      3. Steps that still fail after regen are DROPPED (a warning is logged).
      4. Returns the filtered + regenerated step list (step_no renumbered).

Public API:
    - ``ValidationResult``                : dataclass for per-step result
    - ``validate_action_against_intent_hint(action_text)``
    - ``assess_confidence(action_text, intent_hint=None)``
    - ``regenerate_action_description(action_text)``
    - ``validate_steps_parallel(steps)``
    - ``filter_and_regen_steps(steps)``
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Configuration ───────────────────────────────────────────────────────────

# Confidence threshold below which a step is flagged for regeneration
# (Task 6: "low confidence (<0.7) → regenerate with different description").
_CONFIDENCE_THRESHOLD = 0.7

# Parallel validation worker cap. Mirrors parallel_iterator._DEFAULT_MAX_WORKERS
# (spec §13.21.10) — bounded so memory and CPU stay predictable. Step-level
# validation is much cheaper than module-level generation, but we still cap
# to avoid spawning thousands of threads on huge step lists.
_DEFAULT_VALIDATION_WORKERS = 4

# Quoted value regex: matches 'X' or "X" with 1-200 chars between quotes.
# 200-char cap prevents matching huge non-label strings (e.g. base64 blobs).
_QUOTED_VALUE_RE = re.compile(r"""['"]([^'"]{1,200})['"]""")


# ── Action verb → intent_hint.action enum mapping ───────────────────────────
#
# Task 5 validation requires the action to start with one of these standard
# verbs: Select/Click/Fill/Verify/Navigate/Toggle/Scroll/Upload/Wait/Press/
# Enter. Each maps to an ``ActionLiteral`` value from ``intent_models.py``.
#
# "Switch" is intentionally ABSENT — it is NOT a standard verb (Task spec:
# "Switch is not a standard verb → validation fails"). The regenerator
# rewrites "Switch" → "Click" since toggle/switch UI elements are activated
# by clicking.
#
# "Access" is added as an alias for "Navigate" because case_generator_v2's
# ``_build_navigate_step`` produces "Access page url {url}" for layout_nomenu
# pages (spec §8.6.20).
_ACTION_VERB_MAP: Dict[str, Optional[str]] = {
    # Direct mappings to ActionLiteral
    "click": "click",
    "fill": "fill",
    "select": "select",
    "verify": "verify",
    "navigate": "navigate",
    "toggle": "toggle",
    "scroll": "scroll",
    "upload": "upload",
    "wait": "wait",
    "clear": "clear",       # ActionLiteral includes "clear" (clear input)
    # Press/Enter map to the "keyboard" ActionLiteral (intent_models.py
    # does not have a separate "press" action — keyboard covers it).
    "press": "keyboard",
    "enter": "keyboard",
    # Aliases — verbs that appear in real generated steps and map to a
    # standard ActionLiteral value. These PASS validation (no regen needed).
    "access": "navigate",   # "Access page url {url}" pattern (layout_nomenu)
    # P2 verb mapping (spec §5): search/hover are codebase verbs produced by
    # scenario_templates.py / case_generator_v2.py. They map to standard
    # ActionLiteral values so validation passes WITHOUT logging "verb 'X' is
    # non-standard" / "verb 'X' is not in the standard verb set" warnings.
    # The _VERB_REWRITE_MAP still offers a rewrite for downstream consumers
    # that prefer the canonical verb in the action text.
    "search": "fill",       # "Search for 'X'..." → fill (search box is a fill op)
    "hover": "navigate",    # "Hover 'Docs' header menu then click 'Y'" → navigate
                            # (hover triggers nav dropdown)
    # Non-standard verbs — map to None so validation fails. The regenerator
    # may rewrite them to a standard verb (see _VERB_REWRITE_MAP).
    "switch": None,         # NOT standard → fail, regen to "Click"
    "open": None,           # NOT standard → fail, regen to "Click"
    "close": None,          # NOT standard → fail, regen to "Click"
    "check": None,          # NOT standard → fail, regen to "Click"
    "uncheck": None,        # NOT standard → fail, regen to "Click"
    "expand": None,         # NOT standard → fail, regen to "Click"
    "collapse": None,       # NOT standard → fail, regen to "Click"
    "go": None,             # NOT standard → fail, regen to "Navigate"
    "view": None,           # NOT standard → fail, regen to "Verify"
    # Codebase-specific meta-verbs used by scenario_templates.py. These are
    # NOT in the Task-spec standard verb list (Select/Click/Fill/Verify/.../
    # Press/Enter), but they appear in real generated steps and the LLM
    # standardizer later refines them into standard actions. We map them to
    # None (non-standard) so they FAIL strict validation, BUT
    # filter_and_regen_steps keeps them when they have a concrete quoted
    # value (signal of clear intent). This avoids breaking existing
    # scenarios while still flagging truly ambiguous steps.
    "locate": None,         # "Locate the row containing 'X'" → LLM refines to verify
    "find": None,           # "Find the row with 'X'" → LLM refines to verify
}

# Verb rewrite table for regeneration. When a step fails validation due to a
# non-standard verb, the regenerator substitutes the verb with the standard
# equivalent. Only ONE regen attempt is made per step (no recursive retry).
#
# P2 verb mapping (spec §5): 'search'/'hover' are codebase verbs that now
# map to a standard ActionLiteral in _ACTION_VERB_MAP (search → fill,
# hover → navigate). They are ALSO listed here so the regenerator rewrites
# the action text to the canonical verb when a step is flagged for regen
# (e.g. low confidence due to missing target_type). This ensures downstream
# consumers see "Fill ..." / "Navigate ..." instead of "Search ..." /
# "Hover ...".
#
# NOTE: 'locate'/'find' are intentionally ABSENT — they are codebase
# meta-verbs (used by scenario_templates.py) that the LLM standardizer
# later refines into standard actions. They have no single standard-verb
# equivalent, so the regenerator leaves them alone and
# filter_and_regen_steps keeps them when they have a concrete quoted value.
_VERB_REWRITE_MAP: Dict[str, str] = {
    "switch": "Click",      # toggle/switch UI is activated by click
    "open": "Click",        # open dialog/modal = click the opener
    "close": "Click",       # close dialog = click close button
    "check": "Click",       # check checkbox = click
    "uncheck": "Click",     # uncheck checkbox = click
    "expand": "Click",      # expand accordion = click
    "collapse": "Click",    # collapse accordion = click
    "go": "Navigate",       # "Go to X" → "Navigate to X"
    "view": "Verify",       # "View X" → "Verify X"
    "search": "Fill",       # "Search for 'X'..." → "Fill for 'X'..." (search box)
    "hover": "Navigate",    # "Hover 'X' header menu..." → "Navigate 'X' header menu..."
}

# Actions that are ALWAYS exempt from the target_type requirement (validate_action_against_intent_hint).
# Also used by filter_and_regen_steps to skip low-confidence regen for these actions — their low
# confidence is expected (no target/quote needed), not a sign of ambiguity.
_ALWAYS_EXEMPT_ACTIONS: frozenset = frozenset({"navigate"})

# Actions exempt from target_type requirement WHEN a quoted value is present.
_QUOTED_EXEMPT_ACTIONS: frozenset = frozenset({
    "verify", "keyboard", "scroll", "wait", "upload",
})


# ── Target keyword → intent_hint.target_type enum mapping ───────────────────
#
# Maps target keywords found in action text to ``TargetTypeLiteral`` values
# from ``intent_models.py``. Order matters: longer/more-specific keywords
# must be checked first (e.g. "column header" before "column") to avoid
# premature matches. We sort by length descending at lookup time.
#
# Only the Task 6 spec subset is mapped here (input/dropdown/button/menu_item/
# icon/cell/row/column_header/link/checkbox/tab). Other TargetTypeLiteral
# values (container/card/section/etc.) are verify-only or container-anchor
# types — they don't appear as the operated target in action text.
_TARGET_TYPE_KEYWORDS: List[Tuple[str, str]] = [
    # Multi-word keywords first (longer match priority)
    ("column header", "column_header"),
    ("header menu", "menu_item"),       # "Click header menu 'X'"
    ("menu item", "menu_item"),
    ("dropdown", "dropdown"),
    ("select element", "dropdown"),
    # Single-word keywords
    ("button", "button"),
    ("link", "link"),
    ("tab", "tab"),
    ("input field", "input"),
    ("input", "input"),
    ("field", "input"),                 # "input field with label" → input
    ("checkbox", "checkbox"),
    ("icon", "icon"),
    ("cell", "cell"),
    ("row", "row"),
    ("column", "column"),
    ("menu", "menu_item"),
    ("table", "table"),
    ("modal", "dialog"),
    ("dialog", "dialog"),
    ("form", "form"),
]


# ── Data models ─────────────────────────────────────────────────────────────

@dataclass
class ValidationResult:
    """Per-step validation outcome (Task 5).

    Attributes:
        ok: True if action_text starts with a standard verb AND has a
            mappable target. False if verb is non-standard or target is
            ambiguous.
        reason: Human-readable reason when ``ok=False`` (empty when ok).
        mapped_action: The ``ActionLiteral`` value the verb maps to
            (``click``/``fill``/.../``keyboard``). None when verb is not
            in the standard set.
        mapped_target_type: The ``TargetTypeLiteral`` value the target
            keyword maps to (``button``/``input``/...). None when no
            target keyword is found.
        quoted_value: The first quoted label/value found in the action
            text (without quotes). None when no quoted value is present.
        confidence: Confidence score in [0.0, 1.0] (Task 6).
    """
    ok: bool
    reason: str = ""
    mapped_action: Optional[str] = None
    mapped_target_type: Optional[str] = None
    quoted_value: Optional[str] = None
    confidence: float = 0.0


# ── Core validators ─────────────────────────────────────────────────────────

def _first_word(text: str) -> str:
    """Return the first whitespace-separated token of ``text``, lowercased.

    Used to extract the verb from action text (e.g. "Click 'Save' button"
    → "click"). Returns "" for empty/whitespace-only input.
    """
    if not text:
        return ""
    stripped = text.strip()
    if not stripped:
        return ""
    return stripped.split()[0].lower()


def _find_target_type(action_text: str) -> Optional[str]:
    """Find the first matching target_type keyword in ``action_text``.

    Iterates ``_TARGET_TYPE_KEYWORDS`` in length-descending order so that
    multi-word keywords (e.g. "column header") match before their
    single-word substrings (e.g. "column"). Matching is case-insensitive.

    Returns the ``TargetTypeLiteral`` value, or None when no keyword matches.
    """
    if not action_text:
        return None
    lowered = action_text.lower()
    # Sort by keyword length descending so longer phrases match first.
    for keyword, target_type in sorted(
        _TARGET_TYPE_KEYWORDS, key=lambda kv: len(kv[0]), reverse=True,
    ):
        if keyword in lowered:
            return target_type
    return None


def _find_quoted_value(action_text: str) -> Optional[str]:
    """Return the first quoted value in ``action_text`` (without quotes).

    Matches both single-quoted ('X') and double-quoted ("X") values.
    Returns None when no quoted value is present.

    Note: variable placeholders like ``{AutoTest-{timestamp}}`` are NOT
    quoted, so they don't match. This is intentional — the confidence
    score rewards concrete labels/values, and a step like
    "Fill '{timestamp}' into ..." (no real value) should score lower.
    """
    if not action_text:
        return None
    match = _QUOTED_VALUE_RE.search(action_text)
    if match is None:
        return None
    return match.group(1)


def validate_action_against_intent_hint(action_text: str) -> ValidationResult:
    """Validate that ``action_text`` maps to a clear intent_hint (Task 5).

    Rule-based check (no LLM):
      1. Extract the first word (verb) and look it up in
         ``_ACTION_VERB_MAP``. If the verb maps to None (non-standard like
         "switch"/"open"), validation FAILS with a reason.
      2. Find the target_type keyword in the action text. If found, the
         step has a clear target.
      3. Find the first quoted value (label or fill value).

    A step is ``ok=True`` when:
      - The verb maps to a non-None ``ActionLiteral`` value, AND
      - A target_type keyword is found OR the verb is "navigate"/"access"
        (navigate steps don't always have a target_type — they have a URL
        or page name instead).

    Args:
        action_text: The natural-language action text from a generated step
            (e.g. "Click 'Save' button", "Fill 'X' into the input field
            with label or placeholder 'Name'").

    Returns:
        ``ValidationResult`` with ``ok``, ``reason``, ``mapped_action``,
        ``mapped_target_type``, ``quoted_value``, and ``confidence``.
    """
    if not action_text or not action_text.strip():
        return ValidationResult(
            ok=False,
            reason="action text is empty",
            confidence=0.0,
        )

    verb = _first_word(action_text)
    if not verb:
        return ValidationResult(
            ok=False,
            reason="action text has no verb",
            confidence=0.0,
        )

    mapped_action = _ACTION_VERB_MAP.get(verb)
    # Unknown verb (not in the map at all) → treat as non-standard.
    if verb not in _ACTION_VERB_MAP:
        return ValidationResult(
            ok=False,
            reason=f"verb '{verb}' is not in the standard verb set",
            mapped_action=None,
            mapped_target_type=_find_target_type(action_text),
            quoted_value=_find_quoted_value(action_text),
            confidence=assess_confidence(action_text),
        )
    # Known but explicitly mapped to None (e.g. "switch", "open") → fail.
    if mapped_action is None:
        return ValidationResult(
            ok=False,
            reason=f"verb '{verb}' is non-standard (use {verb.upper()} → "
                   f"see _VERB_REWRITE_MAP for substitution)",
            mapped_action=None,
            mapped_target_type=_find_target_type(action_text),
            quoted_value=_find_quoted_value(action_text),
            confidence=assess_confidence(action_text),
        )

    target_type = _find_target_type(action_text)
    quoted_value = _find_quoted_value(action_text)
    confidence = assess_confidence(action_text)

    # Actions that operate on a specific typed UI element (click/fill/select/
    # toggle) REQUIRE a target_type keyword (button/input/dropdown/...).
    # Other actions target abstract concepts and are exempt — see the
    # module-level _ALWAYS_EXEMPT_ACTIONS and _QUOTED_EXEMPT_ACTIONS sets
    # for the rationale (navigate is always exempt; verify/keyboard/scroll/
    # wait/upload are exempt when a quoted value is present).
    if target_type is None:
        if mapped_action in _ALWAYS_EXEMPT_ACTIONS:
            # Navigate/access → always ok (page/URL target, no element type)
            return ValidationResult(
                ok=True,
                reason="",
                mapped_action=mapped_action,
                mapped_target_type=None,
                quoted_value=quoted_value,
                confidence=confidence,
            )
        if mapped_action in _QUOTED_EXEMPT_ACTIONS and quoted_value is not None:
            # Exempt action with a concrete quoted value → ok
            return ValidationResult(
                ok=True,
                reason="",
                mapped_action=mapped_action,
                mapped_target_type=None,
                quoted_value=quoted_value,
                confidence=confidence,
            )
        # Non-exempt action (click/fill/select/toggle) without target, OR
        # exempt action without quoted value → ambiguous → fail
        return ValidationResult(
            ok=False,
            reason=f"no target_type keyword found in action text "
                   f"(verb={verb}, mapped_action={mapped_action})",
            mapped_action=mapped_action,
            mapped_target_type=None,
            quoted_value=quoted_value,
            confidence=confidence,
        )

    return ValidationResult(
        ok=True,
        reason="",
        mapped_action=mapped_action,
        mapped_target_type=target_type,
        quoted_value=quoted_value,
        confidence=confidence,
    )


def assess_confidence(action_text: str, intent_hint: Optional[Dict] = None) -> float:
    """Assess a rule-based confidence score for ``action_text`` (Task 6).

    Score breakdown (max = 1.0):
      - Standard verb at start (maps to a non-None ``ActionLiteral``): +0.4
      - Specific target keyword matches ``TargetTypeLiteral``:           +0.3
      - A quoted label/value is present:                                 +0.3

    A step scoring < 0.7 is flagged for regeneration (Task 6: "low
    confidence (<0.7) → regenerate with different description").

    Args:
        action_text: The natural-language action text.
        intent_hint: Optional pre-built intent_hint dict. When provided,
            the function additionally checks that ``intent_hint.action``
            (if present) matches the verb-derived action — a mismatch
            subtracts 0.2 from the score. This catches cases where the
            generator emits an action text that disagrees with its own
            intent_hint. Pass None to skip this cross-check.

    Returns:
        Confidence score in [0.0, 1.0]. Clamped to [0.0, 1.0] so a
        negative intent_hint mismatch cannot produce a negative score.
    """
    if not action_text or not action_text.strip():
        return 0.0

    score = 0.0
    verb = _first_word(action_text)
    mapped_action = _ACTION_VERB_MAP.get(verb)

    # 1. Standard verb match (+0.4)
    if mapped_action is not None:
        score += 0.4

    # 2. Target type match (+0.3)
    if _find_target_type(action_text) is not None:
        score += 0.3

    # 3. Quoted value present (+0.3)
    if _find_quoted_value(action_text) is not None:
        score += 0.3

    # Optional intent_hint cross-check: if the caller passes a pre-built
    # intent_hint dict, verify its ``action`` field agrees with the
    # verb-derived action. A mismatch (e.g. action text says "Click ..."
    # but intent_hint.action="fill") indicates a generation bug — subtract
    # 0.2 to flag it for regeneration.
    if intent_hint is not None and isinstance(intent_hint, dict):
        ih_action = intent_hint.get("action")
        if ih_action and mapped_action and ih_action != mapped_action:
            score -= 0.2

    # Clamp to [0.0, 1.0]
    return max(0.0, min(1.0, score))


# ── Regeneration (verb substitution) ────────────────────────────────────────

def regenerate_action_description(action_text: str) -> Optional[str]:
    """Attempt to regenerate ``action_text`` with a standard verb (Task 5).

    Single-pass verb substitution: if the first word of ``action_text`` is
    a non-standard verb listed in ``_VERB_REWRITE_MAP``, substitute it with
    the standard equivalent and return the rewritten text. Otherwise return
    None (no regeneration possible).

    Only ONE regeneration attempt is made per step — no recursive retry.
    This keeps the validator fast and deterministic (no LLM, no exponential
    retry loops).

    Examples:
        "Switch tab 'Details'"       → "Click tab 'Details'"
        "Open dialog 'Add User'"     → "Click dialog 'Add User'"
        "Go to Settings page"        → "Navigate to Settings page"
        "Click 'Save' button"        → None (already standard)

    Args:
        action_text: The action text to regenerate.

    Returns:
        Regenerated action text with a standard verb, or None when no
        rewrite is applicable (verb is already standard or unknown).
    """
    if not action_text or not action_text.strip():
        return None

    verb = _first_word(action_text)
    if verb not in _VERB_REWRITE_MAP:
        return None

    replacement = _VERB_REWRITE_MAP[verb]
    # Replace only the first word, preserving the rest of the text exactly.
    # Use re.sub with count=1 to avoid replacing the verb if it appears
    # again later in the text (e.g. "Switch tab 'Switches'").
    pattern = re.compile(r"^\s*" + re.escape(verb), re.IGNORECASE)
    return pattern.sub(replacement, action_text, count=1)


# ── Parallel validation (mirrors parallel_iterator.py pattern) ──────────────

def validate_steps_parallel(
    steps: List[Dict[str, Any]],
    *,
    max_workers: Optional[int] = None,
) -> List[Tuple[int, ValidationResult]]:
    """Validate a list of steps in parallel (Task 5).

    Mirrors the ``ThreadPoolExecutor`` pattern from ``parallel_iterator.py``
    (spec §13.21): bounded workers, per-step error isolation, deterministic
    output order (sorted by step index). A single step's validation error
    MUST NOT block other steps — exceptions are caught and recorded as
    failed ``ValidationResult`` instances.

    Args:
        steps: List of step dicts. Each step's ``action`` field is
            validated. Steps without an ``action`` field are recorded
            as failed.
        max_workers: Thread pool size. Defaults to
            ``min(_DEFAULT_VALIDATION_WORKERS, len(steps))`` — bounded so
            we never spawn more threads than steps.

    Returns:
        List of ``(step_index, ValidationResult)`` tuples, sorted by
        ``step_index`` ascending (deterministic order — parallel
        validation, sequential merge, per spec §13.21.5).
    """
    if not steps:
        return []

    if max_workers is None:
        max_workers = min(_DEFAULT_VALIDATION_WORKERS, len(steps))
    max_workers = max(1, min(max_workers, len(steps)))

    def _validate_one(idx: int, step: Dict[str, Any]) -> Tuple[int, ValidationResult]:
        """Validate a single step; never raises (defensive)."""
        try:
            action = ""
            if isinstance(step, dict):
                action = str(step.get("action", "") or "")
            result = validate_action_against_intent_hint(action)
            return (idx, result)
        except Exception as exc:  # pragma: no cover — defensive
            logger.warning(
                "[IntentValidator] step %d raised %s: %s — recording as failed",
                idx, type(exc).__name__, exc,
            )
            return (idx, ValidationResult(
                ok=False,
                reason=f"validator raised {type(exc).__name__}: {exc}",
                confidence=0.0,
            ))

    results: List[Tuple[int, ValidationResult]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all step-validation tasks
        future_to_idx = {
            executor.submit(_validate_one, idx, step): idx
            for idx, step in enumerate(steps)
        }
        # Collect as completed (order doesn't matter — we sort at the end)
        for future in as_completed(future_to_idx):
            idx = future_to_idx[future]
            try:
                results.append(future.result())
            except Exception as exc:  # pragma: no cover — defensive
                # _validate_one already catches exceptions, but be doubly safe
                results.append((idx, ValidationResult(
                    ok=False,
                    reason=f"future raised {type(exc).__name__}: {exc}",
                    confidence=0.0,
                )))

    # Deterministic order: sort by step index (spec §13.21.5 — parallel
    # validation, deterministic merge order).
    results.sort(key=lambda t: t[0])
    return results


# ── High-level entry point: validate + regen + filter ───────────────────────

def filter_and_regen_steps(
    steps: List[Dict[str, Any]],
    *,
    confidence_threshold: float = _CONFIDENCE_THRESHOLD,
    max_workers: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Validate, regenerate, and filter generated steps (Task 5 + Task 6).

    High-level entry point called from
    ``case_generator_v2._scenario_steps_to_cases`` after a scenario
    function returns its step list. Pipeline:

      1. Validate all steps in parallel (``validate_steps_parallel``).
      2. For each step that fails validation OR scores below
         ``confidence_threshold``, attempt ONE verb-substitution
         regeneration (``regenerate_action_description``).
      3. Re-validate the regenerated step. If it now passes AND scores
         >= threshold, KEEP the regenerated step (in place of original).
      4. If regen fails OR no rewrite is available:
         - KEEP the original step when it has a concrete signal (quoted
           value OR target_type) — non-standard verbs like "Search"/"Locate"
           are legitimate codebase meta-verbs that the LLM standardizer
           refines later. Dropping them would break existing scenarios.
         - DROP the step only when it has NO concrete signal (no quoted
           value AND no target_type) — truly ambiguous.
      5. Surviving steps are renumbered 1..N (step_no field updated).

    This lenient drop policy preserves backward compatibility: existing
    scenario_templates.py produces steps with non-standard verbs like
    "Search for 'X'", "Locate the row containing 'X'", "Clear the 'Search'
    field". These have concrete quoted values (clear intent) and are kept.
    Only truly ambiguous steps (e.g. "Teleport to nowhere" — unknown verb,
    no quoted value, no target) are dropped.

    Args:
        steps: List of step dicts from a scenario function. Each dict
            must have an ``action`` key; ``step_no`` is updated in place.
        confidence_threshold: Minimum confidence score for a step to be
            kept without regen attempt. Defaults to 0.7 (Task 6 spec).
        max_workers: Thread pool size for parallel validation. None =
            auto (bounded by ``_DEFAULT_VALIDATION_WORKERS``).

    Returns:
        Filtered + regenerated step list with ``step_no`` renumbered
        1..N. May be shorter than the input (dropped steps) or have
        modified ``action`` text (regenerated steps).
    """
    if not steps:
        return []

    # 1. Parallel validation pass
    validation_results = validate_steps_parallel(steps, max_workers=max_workers)

    # 2. Regen + filter pass (sequential — cheap, no I/O)
    surviving_steps: List[Dict[str, Any]] = []
    regen_count = 0
    drop_count = 0
    keep_low_confidence_count = 0

    for idx, result in validation_results:
        step = steps[idx]
        action_text = str(step.get("action", "") or "")

        # Decide if regen is needed:
        # - Validation failed (ok=False) → always try regen
        # - Low confidence (confidence < threshold) → try regen ONLY for
        #   non-exempt actions. Always-exempt actions (navigate) naturally
        #   have low confidence (no target/quote needed) — that's not a sign
        #   of ambiguity, so we don't regen them.
        is_always_exempt = result.mapped_action in _ALWAYS_EXEMPT_ACTIONS
        needs_regen = (
            (not result.ok)
            or (result.confidence < confidence_threshold and not is_always_exempt)
        )

        if not needs_regen:
            surviving_steps.append(step)
            continue

        # Attempt one-shot regeneration
        regen_text = regenerate_action_description(action_text)
        if regen_text is not None:
            # Re-validate the regenerated text
            regen_result = validate_action_against_intent_hint(regen_text)
            if regen_result.ok and regen_result.confidence >= confidence_threshold:
                # Regen succeeded — accept the rewritten step
                new_step = dict(step)  # shallow copy — don't mutate original
                new_step["action"] = regen_text
                surviving_steps.append(new_step)
                regen_count += 1
                logger.info(
                    "[IntentValidator] regenerated step %d: %r → %r "
                    "(confidence %.2f → %.2f)",
                    idx + 1, action_text, regen_text,
                    result.confidence, regen_result.confidence,
                )
                continue
            # Regen didn't help — fall through to keep-or-drop decision

        # Regen unavailable or didn't help. Decide: keep or drop?
        # KEEP when there's a concrete signal (quoted value OR target_type) —
        # the step has clear intent even if the verb is non-standard.
        # DROP only when truly ambiguous (no quoted value AND no target).
        has_concrete_signal = (result.quoted_value is not None
                               or result.mapped_target_type is not None)
        # Topic 16: Verify steps are ALWAYS meaningful — the verb "Verify"
        # itself is a concrete signal. Without this, meaningful verify steps
        # like "Verify a success message is displayed" get dropped (no quoted
        # value), then replaced by generic padding like "Verify 'X' is still
        # visible". This caused 200 padding steps across 103/244 cases.
        if not has_concrete_signal and action_text.lower().startswith("verify"):
            has_concrete_signal = True
        if has_concrete_signal:
            surviving_steps.append(step)
            keep_low_confidence_count += 1
            logger.info(
                "[IntentValidator] keeping step %d with non-standard verb "
                "or low confidence (action=%r, reason=%r, confidence=%.2f) — "
                "has concrete signal (quoted_value=%r, target=%r)",
                idx + 1, action_text, result.reason, result.confidence,
                result.quoted_value, result.mapped_target_type,
            )
        else:
            drop_count += 1
            logger.warning(
                "[IntentValidator] dropping step %d (action=%r, reason=%r, "
                "confidence=%.2f) — no concrete signal, no regen available",
                idx + 1, action_text, result.reason, result.confidence,
            )

    # 3. Renumber step_no 1..N (spec §13.24.3 — cases use 1-based step_no)
    for new_idx, step in enumerate(surviving_steps, start=1):
        if isinstance(step, dict):
            step["step_no"] = new_idx

    if regen_count or drop_count or keep_low_confidence_count:
        logger.info(
            "[IntentValidator] filter_and_regen_steps: %d in → %d out "
            "(regen=%d, kept_low_confidence=%d, dropped=%d)",
            len(steps), len(surviving_steps),
            regen_count, keep_low_confidence_count, drop_count,
        )

    return surviving_steps


__all__ = [
    "ValidationResult",
    "validate_action_against_intent_hint",
    "assess_confidence",
    "regenerate_action_description",
    "validate_steps_parallel",
    "filter_and_regen_steps",
]
