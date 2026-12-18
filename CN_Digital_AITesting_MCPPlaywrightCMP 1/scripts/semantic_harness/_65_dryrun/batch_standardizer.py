"""BatchStandardizer — Task 3 SubTask 3.3 + 3.4 + 3.5.

Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 3).

Why this module exists:
    The harness standardize stage used to call the LLM once per step. For
    3000 cases × 5 steps = 15000 calls, this saturates the Azure OpenAI
    quota (30 RPM) within seconds. BatchStandardizer batches 20 steps per
    LLM call, reducing 15000 calls to 750 calls (20x reduction). Combined
    with StandardizeCache (dedup by action text) and RateLimiter (sliding
    window), the pipeline stays within quota.

Architecture:
    Three layers collaborate:

    1. ``BatchStandardizer`` (this module) — batches steps, builds the
       LLM prompt (JSON array in / JSON array out), dispatches IntentHints
       by index, falls back to single-step on batch failure.
    2. ``StandardizeCache`` (standardize_cache.py) — dedup by action text;
       same action → reuse cached IntentHint, skip LLM entirely.
    3. ``RateLimiter`` (llm_rate_limiter.py) — sliding-window gate;
       +1 quota per LLM call (batch OR single), never exceeds
       LLM_RPM_QUOTA per 60s window.

    Per spec SubTask 3.3: "LLM_RPM_QUOTA 计数只 +1/批（而不是 +20/批）".
    The RateLimiter counts LLM CALLS, not steps. A batch of 20 steps = 1
    LLM call = +1 quota. This is the key insight that makes batch mode
    20x more quota-efficient than per-step mode.

Single-case mode (SubTask 3.5):
    When ``--case-id <id>`` is supplied (single case rerun), the
    BatchStandardizer skips batching and calls the LLM per-step. This
    gives maximum quality (the LLM sees full context per step) at the
    cost of more quota usage. Log:
    ``[Standardize] single case_id=xxx, skip batch``.

Batch prompt design (SubTask 3.4):
    The prompt wraps the standardize system prompt with a JSON array of
    steps. The LLM returns a JSON array of IntentHints, one per input
    step. Each output object MUST echo the input step's ``case_id`` and
    ``step_no`` (P1-B): matching prefers the echoed key, with the
    positional index as a fallback for responses without echo fields.
    When the LLM returns a different count, malformed JSON, or a weakly
    keyed response (key-match ratio < 80%), the unmatched steps fall back
    to per-step re-standardization.

Integration with _run_standardize_substage:
    The pipeline dispatcher calls ``batch_standardize_cases(project,
    case_ids, backend_api_url, conn_str)``. This top-level function:
      1. Loads each case's existing IntentHints from DB via API.
      2. Reconstructs action text from IntentHintEntry fields.
      3. Calls ``BatchStandardizer.standardize_steps(steps)``.
      4. Persists the new IntentHints back to DB via API.
      5. Returns ``{"standardized_count": N}``.

Failure handling (spec "BatchStandardizer 失败时降级到单 step 调用"):
    - LLM not configured → skip standardize, return existing IntentHints.
    - Batch LLM call fails → fall back to per-step calls for that batch.
    - Per-step call fails → return empty IntentHint for that step.
    - RateLimiter timeout → skip the call, return empty IntentHint.
    The pipeline NEVER crashes due to standardize failure (per spec §4
    Principle 6: AI failure never breaks pipeline).
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._00_config.project_config import resolve_platform_value
from semantic_harness._00_common.llm_rate_limiter import (
    RateLimitExceeded,
    RateLimiter,
    get_rate_limiter,
)
from semantic_harness._55_semantic_layer.intent_resolver import (
    resolve_intent_hint,
)
from semantic_harness._65_dryrun.standardize_cache import (
    StandardizeCache,
    get_standardize_cache,
)

# Module-level import of `requests` so unit tests can patch
# `semantic_harness._65_dryrun.batch_standardizer.requests`. When the
# package is not installed, REQUESTS_AVAILABLE=False and the DB API
# helpers return empty results gracefully.
try:
    import requests  # type: ignore  # noqa: F401
    REQUESTS_AVAILABLE = True
except ImportError:  # pragma: no cover — requests is a hard dep in prod
    requests = None  # type: ignore
    REQUESTS_AVAILABLE = False

logger = logging.getLogger(__name__)


# ── Defaults (env-configurable for tests) ──────────────────────────────────

DEFAULT_BATCH_SIZE = int(os.environ.get("BATCH_STANDARDIZER_BATCH_SIZE", "20"))

# P-Fix-StandardizerVersionGate (2026-09-11): bumped whenever a guard upgrade
# changes hint semantics. Stamped into EVERY persisted entry's Target as
# "standardizer_version"; the C# IntentHintLoader.CurrentStandardizerVersion
# compares against it — hints stamped with an OLDER version are treated as
# STALE by the runtime dirty-flag (OrchestratorEngine) and auto-refreshed via
# Task 15.2 harness delegation, so a guard upgrade no longer relies on an
# operator running hint_refresh_sweep.py by hand (the exe-3 checklist gate).
# Version history:
#   1 — (initial stamp; pre-mechanism hints have NO version → lenient)
#   2 — toast degraded form + carry-over validation + stale polarity repair
STANDARDIZER_VERSION = 2

# P1-B (close-quality-loop spec): when the key-match ratio (response items
# matched by echoed (case_id, step_no) / batch size) falls below this
# threshold OR the response length != input length, the steps that received
# no hint are force-retried as single-step LLM calls.
BATCH_KEY_MATCH_RATIO_THRESHOLD = 0.8

# ── target_type whitelist (mirrors standardize prompt §7.1 enum) ───────────
# When the LLM returns a target_type NOT in this set (e.g. "workflow_step",
# "unknown", or empty string), _validate_and_fill_hint derives the correct
# type from the action text. This prevents the UI from showing "—" for
# Target Type on standardized steps.
_TARGET_TYPE_WHITELIST: set = {
    # Interactive
    "button", "link", "tab", "icon", "input", "dropdown", "checkbox",
    "switch", "radio", "checkbox_group", "field",
    # Container
    "cell", "row", "column", "container", "card", "section", "fieldset",
    # Display
    "text", "label", "heading", "body", "page", "dialog",
    # Table
    "table", "table_column",
    # Form
    "form_field", "search_input",
    # Special
    "menu_item", "modal_trigger", "pagination", "stepper", "element",
    # icon-only button (extended Plan-B)
    "icon_button", "slider",
}


def _validate_and_fill_hint(
    hint: Dict[str, Any],
    action_text: str,
) -> Dict[str, Any]:
    """Post-process an LLM-produced IntentHint: validate and fill target_type/label.

    The LLM standardize stage sometimes produces invalid target_type values
    (e.g. ``"workflow_step"``, ``"unknown"``, or empty string) and generic
    labels (e.g. ``"fill_credentials"``, ``"click_submit"``) instead of the
    real element label from the action text. This happens most often with
    Workflow Template cases where the LLM confuses the workflow step name
    with the actual UI element.

    This function:
      1. Checks if ``target_type`` is in the whitelist. If not, derives it
         from the action text using regex patterns.
      2. Checks if ``label`` is empty or looks like a snake_case workflow
         step name (e.g. ``fill_credentials``). If so, extracts the real
         label from quoted text in the action (e.g. ``Click 'Submit' button``
         → label="Submit").

    The hint is mutated in place and returned. This is a deterministic
    fallback — no additional LLM call is needed.

    Args:
        hint: The IntentHint dict returned by the LLM.
        action_text: The original step action text (e.g. "Click 'Submit' button").

    Returns:
        The (possibly mutated) hint dict.
    """
    if not isinstance(hint, dict):
        return hint
    if not action_text:
        # P-Fix-EmptyTextDegradedValidate (2026-09-11): with no NL text there
        # is nothing to derive from, but the hint-internal degraded-form
        # canonicalization must still run — task9d rerun evidence: an
        # empty-valued text verify whose toast semantics live entirely in the
        # hint's own label ("success message") was persisted forever because
        # its TestCaseDetail action text is empty, so the old
        # ``if action_text`` guard skipped every fix. The degraded toast path
        # reads only hint fields and is a no-op for healthy hints.
        _canonicalize_toast_hint(hint, "")
        return hint

    action_lower = action_text.lower().strip()
    target_type = (hint.get("target_type") or "").strip().lower()

    # P-Fix-NestedTargetPromotion (2026-09-10): the LLM sometimes emits a
    # NESTED shape — {"action": "verify", "target": {"type": "text",
    # "label": "X"}, "project": "..."} — instead of the flat prompt schema
    # (context/action/target_type/label/...). The nested "target" dict then
    # becomes invisible to every flat-field reader (_validate_and_fill_hint,
    # _reconstruct_action_text) and, worse, merge-protection (_PROTECTED_HINT_KEYS
    # contains "target"/"project") keeps re-carrying it on every re-standardize
    # run — the corruption becomes self-perpetuating. Promote the nested
    # fields to the top level BEFORE the flat-field validation below so the
    # persisted hint is always flat-complete.
    nested = hint.get("target")
    if isinstance(nested, dict):
        for src_key, dst_key in (
            ("type", "target_type"),
            ("label", "label"),
            ("text", "label"),
            ("value", "value"),
            ("column", "column"),
        ):
            current = hint.get(dst_key)
            is_empty = (
                not current.strip() if isinstance(current, str) else current is None
            )
            if not is_empty:
                continue
            nested_val = nested.get(src_key)
            if isinstance(nested_val, str) and nested_val.strip():
                hint[dst_key] = nested_val.strip()
            elif nested_val is not None and not isinstance(nested_val, str):
                hint[dst_key] = nested_val

    target_type = (hint.get("target_type") or "").strip().lower()

    # ── 0. Verify-text action consistency (P-Fix-VerifyTextActionFlip) ──
    # The LLM occasionally labels an assertion step as an interaction action:
    # Upload files-1 step6 `验证'File Content Type'字段下显示文本'Source Content'`
    # persisted with {"action":"click","target_type":"input"} → the runtime
    # clicked a bare input instead of verifying text; step11
    # `验证页面提示'Upload successfully!'` degraded the same way (batch
    # 2026-09-24). When the ORIGINAL text starts with a verify verb but the
    # hint carries an interaction action, flip to "verify" and re-derive
    # target_type (element keywords still win: 验证…下拉框 → dropdown; plain
    # assertions → text). Also fill value from the quoted fragments so the
    # runtime text-verify has its expected text (verify + empty value is
    # inexecutable: "Text verify requires non-empty expected text").
    _hint_action = str(hint.get("action") or "").strip().lower()
    _interaction_actions = {
        "click", "fill", "select", "navigate", "hover", "upload",
        "clear", "press", "set", "input", "toggle", "keyboard",
    }
    if _hint_action in _interaction_actions and _is_verify_text_start(action_lower):
        logger.info(
            "[BatchStandardizer] action '%s' inconsistent with verify-text — "
            "flipped to 'verify': %s",
            _hint_action, action_text[:80],
        )
        hint["action"] = "verify"
        _flip_derived_type = _derive_target_type_from_action(action_lower)
        if _flip_derived_type:
            hint["target_type"] = _flip_derived_type
            target_type = _flip_derived_type  # keep the local in sync for section 1
        if not str(hint.get("value") or "").strip():
            _quoted = _extract_quoted_candidates(action_text)
            if _quoted:
                hint["value"] = _quoted[-1]

    # ── 1. Validate / fill target_type ──────────────────────────────────
    if target_type not in _TARGET_TYPE_WHITELIST:
        derived_type = _derive_target_type_from_action(action_lower)
        if derived_type:
            logger.info(
                "[BatchStandardizer] target_type '%s' not in whitelist — "
                "derived '%s' from action: %s",
                target_type or "(empty)", derived_type,
                action_text[:80],
            )
            hint["target_type"] = derived_type
        # else: leave as-is; downstream Router will handle

    # ── 2. Validate / fill label ────────────────────────────────────────
    label = (hint.get("label") or "").strip()
    # Detect snake_case workflow step names like "fill_credentials",
    # "click_submit", "verify_redirect" — these are NOT real UI labels.
    is_workflow_label = (
        bool(label)
        and "_" in label
        and label.replace("_", "").isalpha()
        and label.islower()
    )
    # P-Fix-PossessiveLabelTruncation (2026-09-10): a single-character label
    # is a possessive-apostrophe truncation fragment ("row's 'Value'" → "s"),
    # never a real UI label — re-derive from the action text.
    is_truncated_label = len(label) == 1
    if not label or is_workflow_label or is_truncated_label:
        derived_label = _derive_label_from_action(action_text)
        if derived_label:
            logger.info(
                "[BatchStandardizer] label '%s' %s — derived '%s' from "
                "action: %s",
                label or "(empty)",
                ("(workflow name)" if is_workflow_label
                 else "(truncated fragment)" if is_truncated_label
                 else "(empty)"),
                derived_label,
                action_text[:80],
            )
            hint["label"] = derived_label

    # ── 3. Header-menu label guard ──────────────────────────────────────
    # P-Fix-MenuLabelFlattening (2026-09-10): "Click header menu
    # '⚙️Configuration'" must keep the quoted menu name — the LLM sometimes
    # flattens the label to the generic "menu" and the runtime fails with
    # "Tab/menu 'menu' not found" (task9b P10 privileged evidence).
    # task9d (2026-09-11): the generic set is ANY menu-kind phrase
    # ("header menu" persisted and broke 15 cases — see _GENERIC_MENU_LABELS).
    # When the text carries no quoted menu name, fall back to the hint's own
    # value (incremental mode reloads hints whose value holds the real name).
    menu_match = _HEADER_MENU_LABEL_PAT.search(action_text)
    current_label = (hint.get("label") or "").strip()
    if menu_match and current_label.lower() in _GENERIC_MENU_LABELS:
        hint["label"] = menu_match.group(1).strip()
        logger.info(
            "[BatchStandardizer] generic menu label %r — restored '%s' from "
            "action: %s",
            current_label, hint["label"], action_text[:80],
        )
    elif (not menu_match and current_label.lower() in _GENERIC_MENU_LABELS):
        _menu_value = str(hint.get("value") or "").strip()
        if _menu_value and _menu_value.lower() not in _GENERIC_MENU_LABELS:
            hint["label"] = _menu_value
            logger.info(
                "[BatchStandardizer] generic menu label %r — restored '%s' "
                "from hint value (no quoted name in action: %s)",
                current_label, hint["label"], action_text[:80],
            )

    # ── 4. Verify polarity enforcement (negative-semantics end-to-end) ──
    # P-Fix-WallNegativeSemantics (2026-09-10): see _enforce_verify_polarity.
    _enforce_verify_polarity(hint, action_text)

    # ── 5. Row-survival wall form canonicalization ──────────────────────
    # P-Fix-RowSurvivalHintForm (2026-09-10): see _canonicalize_row_survival_hint.
    _canonicalize_row_survival_hint(hint, action_text)

    # ── 6. Error-message verify canonicalization (task9d) ───────────────
    _canonicalize_field_error_hint(hint, action_text)

    # ── 7. Success-toast verify canonicalization (task9d) ───────────────
    _canonicalize_toast_hint(hint, action_text)

    # ── 8. Guard-screen absence verify canonicalization (P71) ───────────
    _canonicalize_guard_absence_hint(hint, action_text)

    return hint


# P-Fix-QuotedKeywordExclusion (2026-09-24): quoted fragments are element
# NAMES / expected values, not action verbs. Shared by _derive_target_type_
# from_action and _derive_expected_action_verbs so keyword matching only sees
# the phrasing OUTSIDE the quotes.
_QUOTED_SPAN_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])['\"][^'\"]*['\"](?![A-Za-z0-9])"
    r"|\u2018[^\u2018\u2019]*\u2019"
    r"|\u201c[^\u201c\u201d]*\u201d"
)


def _strip_quoted_spans(text: str) -> str:
    """Strip quoted segments (ASCII + CJK smart quotes) from action text.

    Evidence: `验证'File Content Type'字段下显示文本'Source Content'` — the word
    "type" inside the element name triggered the fill/input verb rule and made
    the incremental hint gate reject the LLM's correct `verify` hint
    (hint_refresh_sweep 2026-09-24: 9 entries DROPPED across Upload files
    -1/2/3 steps 5/6/11). Element-type words phrased OUTSIDE the quotes
    (…按钮 / …button) still drive the derivation.
    """
    return _QUOTED_SPAN_PATTERN.sub(" ", text or "").strip()


def _derive_target_type_from_action(action_lower: str) -> str:
    """Derive target_type from action text using keyword patterns.

    Returns empty string when no pattern matches (caller leaves hint as-is).
    """
    _unquoted = _strip_quoted_spans(action_lower)
    # Order matters — more specific patterns first.
    if "header menu" in _unquoted or "nav menu" in _unquoted:
        return "menu_item"
    if "dropdown" in _unquoted or "combo box" in _unquoted or "combobox" in _unquoted:
        return "dropdown"
    if "checkbox" in _unquoted:
        return "checkbox"
    if "radio" in _unquoted:
        return "radio"
    if "switch" in _unquoted and "toggle" in _unquoted:
        return "switch"
    if "tab" in _unquoted and ("click" in _unquoted or "switch" in _unquoted):
        return "tab"
    if "icon" in _unquoted and "button" in _unquoted:
        return "icon"
    if "icon" in _unquoted:
        return "icon"
    # "Click 'X' button" / "Click the 'Submit' button"
    if "button" in _unquoted and ("click" in _unquoted or "submit" in _unquoted):
        return "button"
    if "link" in _unquoted:
        return "link"
    if any(kw in _unquoted for kw in ("fill", "input", "enter", "type")):
        return "input"
    if "select" in _unquoted:
        return "dropdown"
    if any(kw in _unquoted for kw in ("verify", "check", "validate", "confirm")):
        # Page-level verify → text; element-level verify → depends on context
        return "text"
    if "navigate" in _unquoted:
        return "menu_item"
    # P-Fix-CJKTargetType (2026-09-24): the fallback derivation also runs on
    # ORIGINAL Chinese step texts — the LLM sometimes degrades a hint to
    # {"action":"click"} with no target_type/label (Upload files-1 step5
    # `点击'Upload Files'按钮` evidence), so the Chinese keywords below are the
    # only recovery path. Ordered most-specific first: 下拉…按钮 contains both
    # element words → dropdown must win over button.
    if "下拉" in _unquoted:
        return "dropdown"
    if "复选" in _unquoted:
        return "checkbox"
    if "单选" in _unquoted:
        return "radio"
    if "开关" in _unquoted:
        return "switch"
    if "标签页" in _unquoted or "页签" in _unquoted:
        return "tab"
    if "图标" in _unquoted:
        return "icon"
    if "按钮" in _unquoted:
        return "button"
    if "链接" in _unquoted:
        return "link"
    if "输入框" in _unquoted or "输入" in _unquoted:
        return "input"
    if "菜单" in _unquoted:
        return "menu_item"
    if _unquoted.startswith(("验证", "检查", "核对", "确认")):
        # Chinese text assertion with no element keyword → text presence check
        return "text"
    return ""


def _extract_quoted_candidates(action_text: str) -> List[str]:
    """All non-empty quoted fragments in document order.

    P-Fix-CJKSmartQuotes (2026-09-24): the original Chinese step texts use
    CJK smart quotes — `点击'Upload Files'按钮` (U+2018/2019) — which the
    ASCII-only pattern silently missed, so degraded hints
    ({"action":"click"}, no label) stayed label-less (Upload files-1/2/3
    evidence, batch 2026-09-24). Adds U+2018/2019 and U+201C/201D pairs;
    smart quotes have distinct open/close chars, so no possessive hazard.
    """
    candidates: List[str] = []
    # ASCII quotes: possessive-safe pairing (see _derive_label_from_action).
    pattern = r"(?<![A-Za-z0-9])['\"]([^'\"]*)['\"](?![A-Za-z0-9])"
    combined = re.compile(
        pattern + r"|\u2018([^\u2018\u2019]*)\u2019|\u201c([^\u201c\u201d]*)\u201d"
    )
    for match in combined.finditer(action_text):
        # Alternation: exactly one group participates — take the first non-None.
        for group in match.groups():
            if group is not None:
                candidates.append(group)
                break
    return [c for c in (cand.strip() for cand in candidates) if c]


def _is_verify_text_start(action_lower: str) -> bool:
    """True when the step text STARTS with an assertion verb.

    P-Fix-VerifyTextActionFlip (2026-09-24): deliberately excludes "check" —
    English "Check the 'X' checkbox" is a form-control selection, not a
    verify (mirrors the C# StepActionSemantics.IsFormControlSelection guard).
    CJK verbs use startswith (no \\b — CJK chars are word chars, so
    `验证页面提示` would fail a \\b after 验证).
    """
    if action_lower.startswith(("验证", "检查", "核对", "确认")):
        return True
    return re.match(r"^\s*(verify|validate|confirm|assert)\b", action_lower) is not None


def _derive_label_from_action(action_text: str) -> str:
    """Extract the quoted label from action text.

    Patterns:
      - "Click 'Submit' button" → "Submit"
      - "Click header menu 'Capability Insights'" → "Capability Insights"
      - "Fill 'Name' with 'test'" → "Name"
      - "Select 'Active' from dropdown" → "Active"
      - "Click the 'Submit' button" → "Submit"

    Returns empty string when no quoted text is found.

    P-Fix-EmptyQuotePairLabel (2026-08-31): the previous regex
    ``['\\\"]([^'\\\"]{1,100})['\\\"]`` skipped the empty pair ``''`` and
    matched the span BETWEEN the closing quote of ``''`` and the opening
    quote of the real label — e.g. ``Fill '' into the input field with
    label or placeholder 'Account Name'`` produced the fragment
    ``" into the input field with label or placeholder "`` as the label
    (30 cases in DB, batch 39dadc40). Fix: pair quotes left-to-right
    with a zero-or-more capture, then return the first NON-EMPTY match.

    P-Fix-PossessiveLabelTruncation (2026-09-10): possessive apostrophes
    before a quoted label broke the pairing — ``Verify the row's 'Value'
    field`` matched from the apostrophe in ``row's`` to the opening quote
    of ``'Value'`` producing label ``"s"`` (persisted as ``verify 's'
    cell``, task9b evidence). Fix: an opening quote must NOT be preceded
    by a word character (contractions/possessives like ``row's`` /
    ``don't`` never open a quoted label) and a closing quote must be
    followed by a non-word character or end of text.
    """
    # Pair quotes correctly: '' yields an empty match (consumed), so the
    # next match is the real quoted label. The lookbehind rejects openers
    # preceded by a word char (possessive apostrophe) and the lookahead
    # rejects closers glued to a following word char.
    # P-Fix-CJKSmartQuotes (2026-09-24): extraction moved to
    # _extract_quoted_candidates, which also covers CJK smart quotes.
    for candidate in _extract_quoted_candidates(action_text):
        if candidate.strip():
            return candidate.strip()
    return ""


# ── Verify polarity enforcement (P-Fix-WallNegativeSemantics, 2026-09-10) ────
# Task 9b evidence: wall-guard verify steps lost their negative semantics
# during harness_standardize — "Verify no row containing 'X' appears" was
# persisted with hint expected=false BUT a contradictory assertion block
# {"operator":"visible","expected":true}; the runtime universal_verify_engine
# then ran a POSITIVE visibility check and failed exactly when the wall held
# (verdict sign inverted). These patterns + _enforce_verify_polarity make the
# polarity deterministic from the step text on EVERY standardize/merge path.
_NEGATIVE_VERIFY_PAT = re.compile(
    r"\bno row containing\b"
    r"|\bno rows?\b"
    r"|\bnot (?:be )?visible\b"
    r"|\bdoes ?not (?:exist|appear)\b"
    r"|\bdo(?:es)? not appear\b"
    r"|\bmust not\b"
    r"|\bshould not\b"
    r"|\babsence of\b"
    # P71-Roles (2026-09-19): "Verify the page does not display interactive
    # form inputs or action buttons …" and "shows no X and no Y …" are
    # absence verifies — without these alternates the LLM's positive
    # {operator: visible, expected: true} block survived polarity
    # enforcement and the runtime ran a positive visibility check.
    r"|\bdoes ?not display\b"
    r"|\bshows? no\b",
    re.IGNORECASE,
)
# fix2 P3 delete-wall form: the row SURVIVING is the wall-held signal.
_POSITIVE_ROW_SURVIVES_PAT = re.compile(
    r"\bat least \d+ rows? containing\b", re.IGNORECASE,
)
_ROW_COUNT_MIN_PAT = re.compile(
    r"\bat least (\d+) rows? containing\b", re.IGNORECASE,
)
_VERIFY_VERB_PAT = re.compile(
    r"\b(verify|check|validate|confirm)\b", re.IGNORECASE,
)
# Header-menu step whose quoted menu name was flattened to a generic label
# ("Click header menu '⚙️Configuration'" → label="menu" → "Tab/menu 'menu'
# not found" at runtime).
_HEADER_MENU_LABEL_PAT = re.compile(
    r"header menu ['\"]([^'\"]+)['\"]", re.IGNORECASE,
)
# task9d (2026-09-11): the LLM flattens the quoted menu name to ANY generic
# menu phrase, not just "menu" — task9d rerun evidence: label="header menu"
# persisted by the incremental standardize pass → runtime failed with
# "Tab/menu 'header menu' not found" (15 fail_other cases). The old guard
# only matched ("", "menu") so "header menu" slipped through. A label is
# generic when it names the menu KIND instead of the menu itself.
_GENERIC_MENU_LABELS = frozenset({
    "", "menu", "header menu", "nav menu", "menu bar", "menubar",
    "top menu", "main menu", "navigation menu", "navbar",
})
# task9d (2026-09-11): "Verify a validation error message is displayed for
# the '<field>' field" — the LLM hint layer degraded this to a literal text
# search {"target_type": "text", "value": "validation error message"}
# (Teams P19 evidence: "Text not found: validation error message"). The
# verify engine's P-Fix-FieldErrorVisible path expects the canonical shape
# {target_type: form_field, label: <field>, assertion: {operator: visible,
# expected: "error"}} — normalize into it deterministically.
_FIELD_ERROR_PAT = re.compile(
    r"(?:validation\s+)?error\s+messages?\s+(?:is|was)\s+(?:displayed|shown|present)"
    r"|\berror\s+is\s+displayed\b",
    re.IGNORECASE,
)
# P24-D guard: absence checks ("no error message is displayed") must NOT
# route into the error-PRESENCE assertion — a false pass would mask real
# validation failures.
_NO_ERROR_PAT = re.compile(r"\bno\s+(?:validation\s+)?error\b", re.IGNORECASE)
# task9d (2026-09-11): "Verify a success message or toast notification is
# displayed confirming the submission" degraded the same way — the whole
# expectation sentence became the search text and the text-contains path
# failed ("Text not found: a success message or toast …", P10 privileged
# evidence). The engine's toast machinery (P6 CSS fallback + P11 soft-pass)
# expects target_type "toast"/"notification" — normalize into it.
# Scoped to EXPECTATION sentences: bare "toast" inside a quoted label
# ("Verify 'Error toast' text") must NOT trigger the rewrite, so the word
# must be followed by a verb (is/appears/disappears).
_TOAST_PHRASE_PAT = re.compile(
    r"\b(?:success|confirmation)\s+message\b"
    r"|\b(?:toast|notification)\s+(?:notification\s+)?"
    r"(?:is|appears|disappears)\b",
    re.IGNORECASE,
)
_TOAST_DISAPPEAR_PAT = re.compile(r"\bdisappear", re.IGNORECASE)
# A label that merely restates the expectation sentence is not a UI label —
# the toast machinery locates toasts structurally (CSS) and infers success
# (P11), so the sentence-form label must be dropped. Only display-verb
# phrases count as sentence restatement; a short UI-ish label like
# "Error toast" survives.
_TOAST_SENTENCE_LABEL_PAT = re.compile(
    r"displayed|shown|confirming|success message", re.IGNORECASE,
)
# Negative toast checks ("Verify no success message is displayed") must NOT
# be rewritten into a positive visible assertion — the wall/no-error
# semantics belong to the polarity machinery, not the success-toast path.
_NEGATIVE_TOAST_PAT = re.compile(
    r"\bno\s+(?:\w+\s+){0,2}?(?:success|confirmation|toast|notification)\b",
    re.IGNORECASE,
)
# P71-Guard (2026-09-17): page-level absence verify — "the page shows no X
# and no Y …". The engine's text-negation path (expected=false → absence is
# success) needs a searchable phrase; see _canonicalize_guard_absence_hint.
_GUARD_ABSENCE_PAT = re.compile(
    r"\bshows?\s+no\s+(?P<first>.+?)\s+and\s+no\s+(?P<second>.+?)\s*(?:\(|$)"
    # P71-Roles (2026-09-19) alternate wording: "the page does not display
    # interactive form inputs or action buttons (only the access guard
    # screen is shown)" — same absence semantics, "or" instead of
    # "and no".
    r"|\bdoes\s+not\s+display\s+(?P<first2>.+?)\s+or\s+(?P<second2>.+?)"
    r"\s*(?:\(|$)",
    re.IGNORECASE,
)


def _enforce_verify_polarity(hint: Dict[str, Any], action_text: str) -> None:
    """Force hint assertion polarity to match the step text (in place).

    The step's natural-language text is the authoritative polarity source —
    the wall rewrite (fix2) encodes held-wall semantics as
    "Verify no row containing '<marker>' appears" (absence = pass) and
    "Verify the table shows at least 1 row containing '<marker>'" (row
    survives = pass). The LLM hint layer sometimes inverts or drops this
    polarity (expected=true on a negative text, or a positive assertion
    block riding along with expected=false), which flips the wall verdict.
    """
    text = action_text or ""
    if not _VERIFY_VERB_PAT.search(text):
        return
    assertion = hint.get("assertion")
    if not isinstance(assertion, dict):
        assertion = None
    if _NEGATIVE_VERIFY_PAT.search(text):
        hint["expected"] = False
        if assertion is not None and assertion.get("expected") is not False:
            # Kill the contradictory positive block (task9b P10 evidence).
            assertion["expected"] = False
    elif _POSITIVE_ROW_SURVIVES_PAT.search(text):
        hint["expected"] = True
        if assertion is not None:
            assertion["expected"] = True


def _canonicalize_row_survival_hint(
    hint: Dict[str, Any], action_text: str,
) -> None:
    """Force the row-survival wall verify into its canonical hint shape.

    Canonical form (scenario_templates authoritative wall-delete verify):
    ``{action: verify, target_type: table, value: <marker>,
       assertion: {operator: row_count, expected: "gte_1"}}``.

    The LLM hint layer sometimes degrades the step to
    ``target_type: "text"`` with the marker in ``label`` and NO assertion —
    the runtime then runs a strict token search instead of the row_count
    engine and the wall verify fails even when the row survived (task9c
    hint-dump evidence: P3 delete-wall S5 persisted as
    ``target: {type: text}``). This rule is deterministic from the step
    text: "verify ... at least N row(s) containing '<marker>'" always
    means table + row_count gte_N.
    """
    text = action_text or ""
    if not _VERIFY_VERB_PAT.search(text):
        return
    match = _POSITIVE_ROW_SURVIVES_PAT.search(text)
    if not match:
        return
    marker = _derive_label_from_action(text)
    if not marker:
        return
    hint["target_type"] = "table"
    hint["value"] = marker
    # The marker is the searched token, not a UI element label — drop it
    # from the label slot when the LLM parked it there (canonical form
    # carries no label for this step).
    if (hint.get("label") or "").strip() == marker:
        hint["label"] = ""
    min_rows = _ROW_COUNT_MIN_PAT.search(match.group(0))
    hint["assertion"] = {
        "operator": "row_count",
        "expected": f"gte_{min_rows.group(1)}" if min_rows else "gte_1",
    }


def _canonicalize_field_error_hint(
    hint: Dict[str, Any], action_text: str,
) -> None:
    """Force error-message verify steps into the engine's canonical shape.

    Canonical form (verify_runtime P-Fix-FieldErrorVisible consumer):
    ``{action: verify, target_type: form_field, label: <field>,
       assertion: {operator: visible, expected: "error"}}``.

    Degraded form (task9d Teams P19 evidence): the LLM parked the field in
    label, the generic phrase in value, and emitted NO assertion — the
    runtime then text-searched "validation error message" literally and
    failed. Deterministic from the step text; skipped for absence checks
    ("no error message …") so P24-D no-error soft-pass semantics survive.
    """
    text = action_text or ""
    if not _VERIFY_VERB_PAT.search(text):
        return
    if _NO_ERROR_PAT.search(text):
        return
    if not _FIELD_ERROR_PAT.search(text):
        return
    field = _derive_label_from_action(text)
    if not field:
        return
    hint["action"] = "verify"
    hint["target_type"] = "form_field"
    hint["label"] = field
    # The generic phrase parked in the value slot is the degraded search
    # text, not an expected value — drop it (real expected texts survive).
    value = str(hint.get("value") or "").strip()
    if value.lower().rstrip("s") in ("validation error message", "error message"):
        hint["value"] = ""
    hint["assertion"] = {"operator": "visible", "expected": "error"}


def _canonicalize_toast_hint(hint: Dict[str, Any], action_text: str) -> None:
    """Force success-message/toast verify steps into the toast machinery.

    Canonical forms (verify_runtime toast consumers):
      presence:    ``{target_type: toast, assertion: {operator: visible, expected: true}}``
      auto-dismiss:``{target_type: toast, assertion: {operator: disappears, expected: true}}``

    (``expected`` must stay present in every operator-carrying assertion —
    the import-boundary contract rule ``intent_hints_required_fields``
    fails the pipeline on {operator: X} without ``expected``; falsy
    ``expected: false`` is legitimate for negative-toast checks.)

    Degraded form (task9d P10 privileged evidence): the whole expectation
    sentence became the label of a target_type=text hint — the text-contains
    path searched it literally and failed. The engine's toast path locates
    toasts structurally (P6 CSS fallback) and infers success from form
    closed + no errors (P11 soft-pass), so the sentence-form label is
    dropped rather than searched.
    """
    text = action_text or ""
    label_text = str(hint.get("label") or "")
    # Degraded form (task9d P10 rerun evidence, 2026-09-11): the expectation
    # sentence lives in the hint's LABEL ("success message") while the
    # incremental action text is sparse. An empty-valued text verify cannot
    # execute at all ("Text verify requires non-empty expected text"), so the
    # label is promoted to the semantics source for the toast machinery.
    degraded_text_verify = (
        str(hint.get("target_type") or "") == "text"
        and not str(hint.get("value") or "").strip()
        and bool(_TOAST_PHRASE_PAT.search(label_text))
    )
    if not degraded_text_verify and not _VERIFY_VERB_PAT.search(text):
        return
    if not degraded_text_verify and not _TOAST_PHRASE_PAT.search(text):
        return
    assertion = hint.get("assertion")
    assertion = assertion if isinstance(assertion, dict) else {}
    if (_NEGATIVE_TOAST_PAT.search(text)
            or _NEGATIVE_TOAST_PAT.search(label_text)
            or assertion.get("expected") is False):
        return
    # P-Fix-StalePolarityRepair (2026-09-11): a top-level expected=false is
    # authoritative only when the hint's own assertion block AGREES with it
    # (the polarity machinery kills contradictory positive blocks → false).
    # A contradicting block means the flag is a stale artifact — task9d P10
    # evidence: "Verify the success message disappears …" carried
    # expected=false while its assertion said {operator: disappears,
    # expected: true}; the false flag then tripped the old negative guard on
    # every sweep, keeping the unexecutable empty-valued text verify alive.
    if hint.get("expected") is False:
        raw_assertion = hint.get("assertion")
        if not (isinstance(raw_assertion, dict)
                and raw_assertion.get("expected") is not False):
            return
        hint["expected"] = True
        logger.info(
            "[BatchStandardizer] stale expected=false repaired (hint's own "
            "assertion block disagrees): %s",
            str(hint.get("label") or "")[:60],
        )
    hint["action"] = "verify"
    hint["target_type"] = "toast"
    label = str(hint.get("label") or "").strip()
    if label and _TOAST_SENTENCE_LABEL_PAT.search(label):
        hint["label"] = ""
    # Preserve a pre-computed auto-dismiss polarity (task9d P10: the carried
    # hint already carries assertion.operator="disappears" while its sparse
    # action text no longer mentions "disappears" — flipping it to visible
    # would invert the check).
    if (_TOAST_DISAPPEAR_PAT.search(text)
            or _TOAST_DISAPPEAR_PAT.search(label_text)
            or str(assertion.get("operator") or "").lower() == "disappears"):
        # The toast should be GONE (auto-dismiss) — the disappears operator
        # drives the engine's hidden path (P12 skips the CSS fallback there,
        # so no always-visible live region can false-fail the check).
        # P-Fix-ToastAssertionExpected (2026-09-13): keep ``expected`` — the
        # import-boundary contract rule intent_hints_required_fields fails
        # the pipeline on {operator} without {expected} (dealforce rerun:
        # 1 error-severity violation blocked import_postprocess).
        hint["assertion"] = {"operator": "disappears", "expected": True}
    else:
        hint["assertion"] = {"operator": "visible", "expected": True}


def _canonicalize_guard_absence_hint(
    hint: Dict[str, Any], action_text: str,
) -> None:
    """Fill degraded page-level absence verifies with a searchable phrase.

    Canonical form (proven by the DictionaryPage P71-Guard case):
    ``{action: verify, target_type: <as emitted>, label: "<X> and <Y>",
    expected: False}`` — verify_intent normalizes it to a text/contains
    assertion and the runtime's text-negation path (expected=false →
    absence is success) passes when the phrase is NOT rendered.

    Degraded form (P71-Guard Users/Teams/Roles evidence, 2026-09-17): the
    LLM hint emitted ``{target_type: form_field, label: "", expected:
    False}`` for "Verify the page shows no interactive form inputs and no
    action buttons …". verify_intent then synthesized
    ``{type: visible, expected: True}`` (negative polarity lost, no search
    text) and the runtime failed with "Element '' should be visible".
    Deterministic from the step text: "shows no X and no Y" / "does not
    display X or Y" always means absence-of-phrase negation.

    Second degraded form (P71-Roles evidence, 2026-09-19): the hint kept a
    NON-empty label 'access guard screen' derived from the trailing
    parenthetical with POSITIVE polarity — the runtime ran a positive
    visibility check on a nonexistent element. A non-empty label is
    therefore not trusted: whenever it drifts from the canonical "<X> and
    <Y>" phrase derived from the step text, the label is re-derived,
    polarity forced to False, and a contradictory assertion block is
    dropped so the engine re-infers the text assertion.
    """
    text = action_text or ""
    if not _VERIFY_VERB_PAT.search(text):
        return
    match = _GUARD_ABSENCE_PAT.search(text)
    if not match:
        return
    if match.group("first") is not None:
        label = (
            f"{match.group('first').strip()} and {match.group('second').strip()}"
        )
    else:
        label = (
            f"{match.group('first2').strip()} and {match.group('second2').strip()}"
        )
    label = label.strip().rstrip(".,;")
    if not label:
        return
    if (
        (hint.get("label") or "").strip() == label
        and hint.get("expected") is False
    ):
        # Already canonical (DictionaryPage healthy-hint regression guard).
        return
    # P71-Roles (2026-09-19): a NON-empty label is not necessarily healthy —
    # the LLM derived 'access guard screen' from the trailing parenthetical
    # "(only the access guard screen is shown)" and ran a POSITIVE visible
    # check on it ("Element 'access guard screen' should be visible but is
    # not visible"). The step text is the authoritative absence source:
    # re-derive the canonical "<X> and <Y>" phrase and force negative
    # polarity whenever the persisted label drifts from it.
    was_label = hint.get("label")
    hint["label"] = label
    hint["expected"] = False
    # Drop any assertion block riding along (e.g. {operator: visible,
    # expected: true}): with polarity restored via flat expected=False, a
    # visible block would re-route the runtime into the visible branch and
    # reintroduce the "Element '<label>' should be visible" failure.
    hint.pop("assertion", None)
    logger.info(
        "[BatchStandardizer] guard absence verify — label %r → canonical "
        "'%s' (expected=False) from action: %s",
        was_label, label, text[:80],
    )


def _is_platform_project(project: Optional[str]) -> bool:
    """True when ``project`` is the Testing Coworker platform (or unset).

    P-Fix-PlatformStepLeak (2026-09-01): the "project navigator" is a Testing
    Coworker platform UI concept. For external SUT projects (e.g. dealforce)
    Step 1 is a plain header-menu click in the SUT's own UI — normalizing it
    into the platform project_selector DNA hijacks execution and navigates
    the browser to the platform app ("dealforce case opens testing coworker").
    """
    name = (project or "").strip().lower()
    return name in ("", "testing_coworker", "testing coworker")


def _normalize_project_nav_step1(
    entry: Dict[str, Any], project: Optional[str] = None,
) -> bool:
    """Recognize and normalize the project-navigator Step 1 entry (in place).

    Returns True when the entry was recognized as the project selector step.

    P-Fix-NavStepHijackExternal (2026-09-01): ``project`` gate — when a
    non-platform project name is passed, NEVER rewrite Step 1 (the SUT has
    no project navigator; its Step 1 is an ordinary header-menu click).
    Also the value-based fallback now requires action=select: a menu click
    standardized as (action=navigate, target_type=menu_item, value=<menu
    label>) is NOT a project switch — the old fallback hijacked those
    entries into dna_id=project_selector (evidence: dealforce batch
    2026-09-01 18:53, 8/13 cases polluted at Step 1).

    P-Fix-ProjectNavDropdownHallucination (2026-08-31): the LLM standardize
    stage interprets "Select 'Testing Coworker' in project navigator" in two
    ways:

    1. menu navigation — action=navigate, target_type=menu_item,
       label="project navigator", value=<project name>  (executes fine)
    2. dropdown select — action=select, target_type=dropdown,
       label=<project name>, value="", context/container_anchor=
       "Project navigator"  (HALLUCINATION — the real UI is a header menu,
       no <select> exists; execution dies at Step 1 with
       "Select not found (label='Testing Coworker')")

    The previous injection guard here only matched variant 1, so variant 2
    never received dna_id=project_selector and was guaranteed to fail.
    Evidence: batch 39dadc40 — 101/753 cases carry the variant-2 hint and
    every one of them failed at Step 1.

    Fix: match variant 2 via context/container_anchor (both carry
    "Project navigator"), then REWRITE the entry to the canonical menu
    navigation form (action=navigate, target_type=menu_item,
    label="project navigator", value=<project name>) and inject
    dna_id/dna_params/fallback_ead_alias.
    """
    # P-Fix-NavStepHijackExternal: external SUT projects have no project
    # navigator — never rewrite their Step 1.
    if not _is_platform_project(project):
        return False

    if entry.get("StepNo") != 1:
        return False
    target = entry.get("Target")
    if not isinstance(target, dict):
        return False
    # Skip if dna_id already present (e.g., from a prior restore).
    if target.get("dna_id"):
        return False

    action = (target.get("action") or "").lower()
    label = (target.get("label") or "").lower()
    target_type = (target.get("target_type") or "").lower()
    context = (target.get("context") or "").lower()
    container_anchor = (target.get("container_anchor") or "").lower()

    # P-Fix-ProjectNavOverMatch (2026-08-27): the StepNo==1 guard is the
    # primary defense — it ensures only Step 1 is processed, so a header
    # menu click can never be rewritten. Additional layers:
    #   1. action in ("navigate", "select") — only project selector verbs
    #   2. "project navigator" in label/context/container_anchor — the
    #      navigator is named in one of the three text fields (covers both
    #      LLM interpretation variants)
    #   3. OR (action=select + target_type=menu_item + value) — fallback for
    #      empty label. P-Fix-NavStepHijackExternal (2026-09-01): requires
    #      action=select — the project-switch verb. A plain header-menu
    #      click standardizes as action=navigate + value=<menu label> and
    #      must NEVER match (observed hijack: dealforce Step 1 "Click
    #      header menu 'Historical Data'" rewritten to project_selector).
    nav_anchor = (
        "project navigator" in label
        or "project navigator" in context
        or "project navigator" in container_anchor
    )
    is_project_nav = (
        action in ("navigate", "select")
        and (
            nav_anchor
            or (action == "select" and target_type == "menu_item" and target.get("value"))
        )
    )
    if not is_project_nav:
        return False

    # Project name: variant 1 keeps it in Target.value; variant 2 (dropdown
    # hallucination) keeps it in Target.label with value="".
    project_name = target.get("value") or ""
    if not project_name and target_type in ("dropdown", "select"):
        project_name = target.get("label") or ""
    # Safety: never use the navigator phrase itself as a project name.
    if "navigator" in (project_name or "").lower():
        project_name = ""

    # Normalize to the canonical menu-navigation form (no-op for variant 1).
    target["action"] = "navigate"
    target["target_type"] = "menu_item"
    target["context"] = "menu"
    target["label"] = "project navigator"
    target["wait_navigation"] = True
    if project_name:
        target["value"] = project_name
        # P-Fix-DnaParamsMissing (2026-08-21): dna_id, dna_params and
        # fallback_ead_alias must be injected together — MCP's
        # project_selector DNA registry substitutes {project_name} from
        # dna_params; without it Playwright receives the literal
        # "{project_name}" and times out.
        target["dna_params"] = {"project_name": project_name}
    target["dna_id"] = "project_selector"
    target["fallback_ead_alias"] = "project_navigator"
    entry["Action"] = "navigate"
    entry["Source"] = "harness_dna_restored"
    logger.info(
        "[HarnessStandardizer] normalized project-nav Step 1 "
        "(action=%s→navigate, target_type=%s→menu_item, "
        "project_name=%r, dna_id=project_selector)",
        action, target_type, project_name,
    )
    return True


# ── Standardize prompt loader (Task 12.3) ──────────────────────────────────
#
# The standardize system prompt lives in
# ``01-StandardizeTestSteps-System.txt``. Previously BatchStandardizer
# used a minimal inline prompt; Task 12.3 loads the canonical file so
# the harness standardize stage uses the SAME rules as the backend
# Orchestrator (single source of truth).
#
# The prompt file contains a ``{{#context#}}`` placeholder for knowledge
# base injection. Task 12.9 will populate it; until then we replace it
# with an empty string and log a warning.

# Module-level cache so we read the prompt file at most once per process.
# Stores the RAW prompt text with {{#context#}} placeholder intact —
# knowledge injection happens per-call in _load_standardize_prompt().
# Keyed by normalized prompt platform ("web" / "mobile") — spec
# adapt-appium-to-harness Task 4: app cases load the Mobile variant prompt
# while web cases keep the canonical file (byte-identical behavior).
_STANDARDIZE_PROMPT_CACHE: Dict[str, str] = {}

# Prompt file name per platform key. The Web entry is the canonical
# 01-StandardizeTestSteps-System.txt (untouched); the Mobile entry is the
# Appium-locator variant loaded for app cases (is_app_case()).
_PROMPT_FILENAMES: Dict[str, str] = {
    "web": "01-StandardizeTestSteps-System.txt",
    "mobile": "01-StandardizeTestSteps-Mobile-System.txt",
}


def _normalize_prompt_platform(platform: str) -> str:
    """Normalize a platform value to the prompt-variant key "web" | "mobile".

    "app" / "android" / "mobile" / "ios" (case-insensitive) select the Mobile
    variant — mirrors :func:`semantic_harness._90_pipeline.case_importer.
    is_app_case` via resolve_platform_value (unified platform alias contract).
    Anything else — including empty/None — falls back to "web" so an unknown
    value can never flip Web standardization away from the canonical prompt.
    """
    return "mobile" if resolve_platform_value(platform) in ("app", "ios") else "web"

# Task 12.9: Per-project knowledge cache. Keyed by project name (slug).
# Loaded once per batch via _load_project_knowledge() and reused across
# all steps in the batch. Empty string means "no knowledge for this
# project" (cached negative result to avoid re-querying the API).
_knowledge_cache: Dict[str, str] = {}

# Inline fallback used only when the prompt file cannot be located in any
# known directory. Mirrors the pre-Task 12.3 inline prompt so behavior is
# preserved when the file is missing (e.g., running tests in a stripped
# checkout).
_INLINE_STANDARDIZE_PROMPT_FALLBACK = (
    "You are a test-case standardization expert. Standardize the "
    "following test step(s) into IntentHint JSON object(s).\n\n"
    "OUTPUT: IntentHint field(s) (context, action, target_type, label, "
    "value, column, row, text, menu_path, container_anchor, "
    "wait_navigation, expected, llm_fallback_eligible=false).\n\n"
    "CRITICAL RULES:\n"
    "1. The IntentHint must fully describe the step's semantic intent.\n"
    "2. Set llm_fallback_eligible=false (harness post-processing "
    "handles this flag).\n"
    "3. Output ONLY JSON — no markdown, no explanation."
)


def _standardize_prompt_candidates(platform_key: str) -> List[Path]:
    """Build the candidate search paths for the given prompt platform key.

    Web candidates mirror the historical 4-level search order EXACTLY
    (regression guarantee: Web standardization keeps byte-identical prompt
    loading). Mobile candidates mirror the same order with the Mobile
    variant filename, plus the CMP-repo-relative ``config/prompts`` directory
    (``parents[3]`` from this file) so the in-repo variant file is found
    regardless of the checkout location.

    Args:
        platform_key: Normalized platform key ("web" or "mobile") — see
            :func:`_normalize_prompt_platform`.

    Returns:
        Ordered candidate paths (first existing file wins).
    """
    filename = _PROMPT_FILENAMES[platform_key]
    # Repo root = parents[4] from this file:
    #   parents[0]=_65_dryrun, [1]=semantic_harness, [2]=scripts,
    #   [3]=CN_Digital_AITesting_MCPPlaywrightCMP, [4]=codenew
    _this_file = Path(__file__).resolve()
    repo_root = _this_file.parents[4]
    cmp_root = _this_file.parents[3]

    # Search order (first match wins) — mirrors the Web candidate order:
    #   1. config/prompts/ relative to repo root (preferred future layout)
    #   2. Backend Orchestrator/Prompts/ (current production location)
    #   3. CMP project config/prompts/
    #   4. Backend project config/prompts/
    candidates: List[Path] = [
        repo_root / "config" / "prompts" / filename,
        Path(
            r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywright"
            r"\YiSha.Business\YiSha.Business\AIMCPPlaywright\Orchestrator"
            r"\Prompts"
        ) / filename,
        Path(
            r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP"
            r"\config\prompts"
        ) / filename,
        Path(
            r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright"
            r"\config\prompts"
        ) / filename,
    ]
    if platform_key == "mobile":
        # Task 4 (adapt-appium-to-harness): the Mobile variant ships inside
        # THIS repo (config/prompts/) — insert the checkout-relative path so
        # it is found on machines where the repo is not at the d:\EDGE
        # production location. Position 2 keeps the historical order intact.
        candidates.insert(1, cmp_root / "config" / "prompts" / filename)
    return candidates


def _load_raw_standardize_prompt(platform: str = "web") -> str:
    """Load the raw standardize prompt file content (placeholder intact).

    Searches a list of common locations for the platform's prompt file:
    ``01-StandardizeTestSteps-System.txt`` for web (default) or
    ``01-StandardizeTestSteps-Mobile-System.txt`` for mobile (app cases —
    spec adapt-appium-to-harness Task 4). When found, returns the file
    content WITHOUT replacing the ``{{#context#}}`` placeholder —
    _load_standardize_prompt() handles knowledge injection per project.

    Web behavior (missing file → ``_INLINE_STANDARDIZE_PROMPT_FALLBACK`` with
    a warning) is preserved byte-for-byte. Mobile behavior is LOUD: a missing
    or unreadable Mobile variant raises RuntimeError instead of silently
    falling back to the Web prompt, because app cases standardized with the
    Web prompt would produce CSS/DOM semantics the Appium executor cannot
    consume (design doc Decision 3).

    The result is cached per platform at module level so subsequent calls do
    not re-read the file.

    Args:
        platform: Platform selector — "web" (default), or "app"/"mobile" for
            the Mobile variant. Unknown values fall back to "web".

    Returns:
        The raw standardize system prompt text (with {{#context#}}
        placeholder intact, or the inline fallback for web when the file is
        not found).

    Raises:
        RuntimeError: When ``platform`` selects the Mobile variant and no
            candidate file can be loaded (loud failure, never a silent Web
            fallback).
    """
    platform_key = _normalize_prompt_platform(platform)
    cached = _STANDARDIZE_PROMPT_CACHE.get(platform_key)
    if cached is not None:
        return cached

    candidate_paths = _standardize_prompt_candidates(platform_key)

    prompt_path: Optional[Path] = None
    for candidate in candidate_paths:
        try:
            if candidate.is_file():
                prompt_path = candidate
                break
        except (OSError, ValueError):
            # Path may be invalid on some platforms — skip silently.
            continue

    if prompt_path is None:
        if platform_key == "mobile":
            raise RuntimeError(
                "Mobile standardize prompt file "
                f"({_PROMPT_FILENAMES['mobile']}) not found in any known "
                "location — app cases MUST NOT silently fall back to the Web "
                "prompt (Appium locator semantics would be lost). Searched: "
                + ", ".join(str(p) for p in candidate_paths)
            )
        logger.warning(
            "[HarnessStandardize] standardize prompt file not found in "
            "any known location — falling back to inline prompt. "
            "Searched: %s",
            ", ".join(str(p) for p in candidate_paths),
        )
        _STANDARDIZE_PROMPT_CACHE[platform_key] = _INLINE_STANDARDIZE_PROMPT_FALLBACK
        return _STANDARDIZE_PROMPT_CACHE[platform_key]

    try:
        content = prompt_path.read_text(encoding="utf-8")
    except OSError as exc:
        if platform_key == "mobile":
            raise RuntimeError(
                f"Mobile standardize prompt file {prompt_path} exists but "
                f"could not be read: {exc} — app cases MUST NOT silently "
                "fall back to the Web prompt"
            ) from exc
        logger.warning(
            "[HarnessStandardize] failed to read prompt file %s: %s — "
            "falling back to inline prompt",
            prompt_path, exc,
        )
        _STANDARDIZE_PROMPT_CACHE[platform_key] = _INLINE_STANDARDIZE_PROMPT_FALLBACK
        return _STANDARDIZE_PROMPT_CACHE[platform_key]

    # NOTE: do NOT replace {{#context#}} here — _load_standardize_prompt
    # injects project knowledge into the placeholder. The raw prompt
    # (with placeholder) is cached so knowledge injection can vary
    # per project without re-reading the file.
    logger.info(
        "[HarnessStandardize] loaded standardize prompt from %s "
        "(%d chars, platform=%s)",
        prompt_path, len(content), platform_key,
    )
    _STANDARDIZE_PROMPT_CACHE[platform_key] = content
    return _STANDARDIZE_PROMPT_CACHE[platform_key]


def _load_project_knowledge(project: str, api_base: str) -> str:
    """Load project knowledge base text from the backend API (Task 12.9).

    Calls GET /TermKnowledge/GetKnowledgeByProjectName?projectName=...
    to fetch the knowledge base for the given project. This aligns the
    harness standardize quality with the runtime standardize quality
    (which uses KnowledgeProviderFactory internally).

    Results are cached per project name in _knowledge_cache so we only
    hit the API once per batch (the cache is module-level and persists
    across batches in the same process).

    Args:
        project: Project name/slug (e.g., "oneforma", "testing_coworker").
        api_base: Backend API base URL (e.g., "http://localhost:5001").

    Returns:
        The knowledge base text, or empty string when:
          - project is empty
          - api_base is empty
          - requests is not installed
          - API call fails or returns Tag=0
          - project has no knowledge base records
    """
    if not project:
        return ""
    if project in _knowledge_cache:
        return _knowledge_cache[project]

    if not api_base:
        logger.info(
            "[HarnessStandardize] no api_base — cannot load knowledge "
            "for project=%s",
            project,
        )
        _knowledge_cache[project] = ""
        return ""

    if not REQUESTS_AVAILABLE:
        logger.info(
            "[HarnessStandardize] requests not installed — cannot load "
            "knowledge for project=%s",
            project,
        )
        _knowledge_cache[project] = ""
        return ""

    url = f"{api_base.rstrip('/')}/TermKnowledge/GetKnowledgeByProjectName"
    auth_headers = _get_backend_auth_headers(api_base)
    try:
        resp = requests.get(
            url, params={"projectName": project}, headers=auth_headers, timeout=30,
        )
    except requests.RequestException as exc:
        logger.warning(
            "[HarnessStandardize] knowledge API request failed for "
            "project=%s: %s",
            project, exc,
        )
        _knowledge_cache[project] = ""
        return ""

    if resp.status_code != 200:
        logger.warning(
            "[HarnessStandardize] knowledge API HTTP %d for project=%s: %s",
            resp.status_code, project, resp.text[:200],
        )
        _knowledge_cache[project] = ""
        return ""

    try:
        payload = resp.json()
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "[HarnessStandardize] knowledge API JSON parse error for "
            "project=%s: %s",
            project, exc,
        )
        _knowledge_cache[project] = ""
        return ""

    if isinstance(payload, dict) and payload.get("Tag") == 1:
        # Data must be a string (the knowledge text). If the API returns
        # a non-string (e.g., a list from a mismatched endpoint), treat
        # it as no knowledge — the standardize prompt's {{#context#}}
        # placeholder requires a string replacement.
        data = payload.get("Data")
        knowledge = data if isinstance(data, str) else ""
    else:
        msg = payload.get("Message", "") if isinstance(payload, dict) else ""
        logger.info(
            "[HarnessStandardize] knowledge API returned Tag=0 for "
            "project=%s: %s",
            project, msg,
        )
        knowledge = ""

    _knowledge_cache[project] = knowledge
    if knowledge:
        logger.info(
            "[HarnessStandardize] loaded knowledge base for project=%s "
            "(%d chars)",
            project, len(knowledge),
        )
    else:
        logger.info(
            "[HarnessStandardize] no knowledge base for project=%s — "
            "standardize will run without project knowledge",
            project,
        )
    return knowledge


def _load_standardize_prompt(
    project: str = "", api_base: str = "", platform: str = "web",
) -> str:
    """Load the standardize system prompt with project knowledge injected.

    Task 12.3: loads the canonical standardize system prompt from
    ``01-StandardizeTestSteps-System.txt`` (single source of truth,
    same file the backend Orchestrator uses).

    Task 12.9: injects project knowledge base into the {{#context#}}
    placeholder. The knowledge is loaded via _load_project_knowledge()
    which calls GET /TermKnowledge/GetKnowledgeByProjectName. This
    aligns harness standardize quality with runtime standardize quality.

    Task 4 (adapt-appium-to-harness): ``platform`` selects the prompt
    variant — "app"/"mobile" loads the Mobile variant
    (01-StandardizeTestSteps-Mobile-System.txt) with Appium locator
    semantics; anything else keeps the canonical Web prompt.

    When no knowledge is available (project not in DB, no knowledge
    records, API unreachable), the placeholder is replaced with an
    empty string — the LLM can still standardize, just without project
    context. This is logged at info level (not warning) since most
    projects don't have a knowledge base yet.

    Args:
        project: Project name/slug for knowledge injection. When empty,
            no knowledge is injected (backward-compatible with pre-12.9
            callers).
        api_base: Backend API base URL for the knowledge API. When empty,
            no knowledge is injected.
        platform: Prompt platform — "web" (default) or "app"/"mobile"
            for the Mobile variant.

    Returns:
        The standardize system prompt text with {{#context#}} replaced
        by the project knowledge (or empty string).
    """
    raw_prompt = _load_raw_standardize_prompt(platform)

    if "{{#context#}}" not in raw_prompt:
        # Inline fallback prompt has no placeholder — return as-is.
        return raw_prompt

    knowledge = _load_project_knowledge(project, api_base) if project else ""

    if knowledge:
        return raw_prompt.replace("{{#context#}}", knowledge)

    # Most projects don't have knowledge yet — info, not warning.
    logger.info(
        "[HarnessStandardize] {{#context#}} found in prompt but no "
        "knowledge available for project=%s — injecting empty string",
        project or "(none)",
    )
    return raw_prompt.replace("{{#context#}}", "")


# ── Types ──────────────────────────────────────────────────────────────────

# A step reference: identifies one step to standardize.
#   case_id:  TestCaseEntity.Id
#   step_no:  1-based step number
#   action:   Full action text (e.g., "Click 'Save' button")
StepRef = Dict[str, Any]


class BatchResult:
    """Result of a BatchStandardizer.standardize_steps() call.

    Attributes:
        intent_hints: Dict mapping (case_id, step_no) → IntentHint dict.
        total_steps:  Total number of input steps.
        cached_count: Number of steps served from cache (no LLM call).
        llm_call_count: Number of LLM calls made (batches + single steps).
        failed_count: Number of steps that failed standardization.
    """

    def __init__(
        self,
        *,
        intent_hints: Optional[Dict[Tuple[int, int], Dict[str, Any]]] = None,
        total_steps: int = 0,
        cached_count: int = 0,
        llm_call_count: int = 0,
        failed_count: int = 0,
    ) -> None:
        self.intent_hints: Dict[Tuple[int, int], Dict[str, Any]] = intent_hints or {}
        self.total_steps = total_steps
        self.cached_count = cached_count
        self.llm_call_count = llm_call_count
        self.failed_count = failed_count

    def as_dict(self) -> Dict[str, Any]:
        """Serialize for logging / API response."""
        return {
            "total_steps": self.total_steps,
            "cached_count": self.cached_count,
            "llm_call_count": self.llm_call_count,
            "failed_count": self.failed_count,
            "intent_hint_count": len(self.intent_hints),
        }


# ── BatchStandardizer ──────────────────────────────────────────────────────


class _PlatformScopedCache:
    """Cache adapter that namespaces StandardizeCache lookups by platform.

    Task 4 (adapt-appium-to-harness): StandardizeCache dedups by action
    text only. Mobile standardization must never serve a web-cached hint
    (its semantic would be CSS/DOM, not Appium locator) and vice versa,
    so mobile reads/writes go through a ``[mobile] `` key prefix while
    everything else (prompt-hash invalidation, introspection attributes)
    is delegated to the wrapped cache untouched.
    """

    def __init__(self, inner: StandardizeCache, platform: str) -> None:
        self._inner = inner
        self._prefix = f"[{platform}] "

    def get(self, action: str):
        return self._inner.get(f"{self._prefix}{action}")

    def put(self, action: str, hint: Dict[str, Any]) -> None:
        self._inner.put(f"{self._prefix}{action}", hint)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class BatchStandardizer:
    """Batch LLM standardizer with cache + rate limiting.

    Args:
        llm_client: AzureOpenAIClient (or compatible callable). When None,
            a new client is created. When the client is not configured
            (``is_configured() == False``), standardize is a no-op.
        rate_limiter: RateLimiter for LLM call gating. When None, the
            process-wide singleton is used.
        cache: StandardizeCache for action-text dedup. When None, the
            process-wide singleton is used.
        batch_size: Max steps per LLM call (default 20).
        standardize_prompt_path: Optional path to the standardize prompt
            file. When set, the cache watches it for hash changes.
            When None, the cache uses whatever prompt_hash is currently
            set (or no invalidation if unset).
        project: Project name/slug for knowledge injection (Task 12.9).
            When non-empty, the standardize prompt's {{#context#}}
            placeholder is replaced with the project's knowledge base
            text (loaded via GET /TermKnowledge/GetKnowledgeByProjectName).
            When empty, no knowledge is injected (backward-compatible).
        api_base: Backend API base URL for the knowledge API. Used only
            when ``project`` is non-empty.
        platform: Prompt platform — "web" (default) or "app"/"mobile"
            (Task 4, adapt-appium-to-harness). Mobile loads the Mobile
            variant prompt and namespaces the cache so web-cached hints
            (DOM/CSS semantics) can never be served for app steps.
    """

    def __init__(
        self,
        *,
        llm_client: Optional[AzureOpenAIClient] = None,
        rate_limiter: Optional[RateLimiter] = None,
        cache: Optional[StandardizeCache] = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        standardize_prompt_path: Optional[Union[str, Path]] = None,
        project: str = "",
        api_base: str = "",
        platform: str = "web",
    ) -> None:
        if batch_size <= 0:
            raise ValueError(f"batch_size must be > 0, got {batch_size}")
        self.llm_client = llm_client or AzureOpenAIClient()
        self.rate_limiter = rate_limiter or get_rate_limiter()
        self.batch_size = batch_size
        self._project = project or ""
        self._api_base = api_base or ""
        self._platform = _normalize_prompt_platform(platform)

        # Diagnostic: log LLM configuration status so we can detect when
        # C# subprocess fails to forward AZURE_OPENAI_* env vars.
        logger.info(
            "[BatchStandardizer] init — LLM configured=%s, endpoint=%s, "
            "deployment=%s, api_key_set=%s",
            self.llm_client.is_configured(),
            (self.llm_client.endpoint[:50] + "...") if self.llm_client.endpoint else "(empty)",
            self.llm_client.deployment,
            bool(self.llm_client.api_key),
        )

        if cache is not None:
            self.cache = cache
        else:
            self.cache = get_standardize_cache()
            # If a prompt path is provided and the cache has no prompt_hash
            # yet, wire it up so invalidation works.
            if standardize_prompt_path and self.cache.prompt_hash is None:
                prompt_path = Path(standardize_prompt_path)
                if prompt_path.exists():
                    self.cache._prompt_file_path = prompt_path
                    self.cache._maybe_invalidate()

        if self._platform != "web":
            # Task 4 (adapt-appium-to-harness): the process-wide cache is
            # keyed by action text only. Without namespacing, a web-cached
            # hint (CSS/DOM semantics) would be served for an app step with
            # the same action text. Namespace mobile lookups so each
            # platform only ever sees hints standardized by its own prompt.
            self.cache = _PlatformScopedCache(self.cache, self._platform)

    # ── Public API ─────────────────────────────────────────────────────────

    def standardize_steps(
        self,
        steps: List[StepRef],
        *,
        single_case: bool = False,
    ) -> BatchResult:
        """Standardize a list of steps via batched LLM calls.

        Args:
            steps: List of step dicts, each with keys:
                - ``case_id`` (int): TestCaseEntity.Id
                - ``step_no`` (int): 1-based step number
                - ``action`` (str): Full action text
            single_case: When True, use per-step LLM calls. Per spec
                SubTask 3.5 ("单 case 重跑时走单 step LLM 调用") and the
                unify-harness-update-flow spec (Task 9), this is now
                implemented by routing through the SAME batched code path
                with ``batch_size=1`` (one step per batch = one LLM call per
                step). There is ONE code path for LLM calls; the single-step
                prompt builders (_build_single_prompt / _standardize_single)
                are retained only for the batch-failure fallback
                (_standardize_batch_as_singles).

        Returns:
            BatchResult with intent_hints keyed by (case_id, step_no).
        """
        result = BatchResult(total_steps=len(steps))

        if not steps:
            return result

        # Phase 1: Check cache for each step. Cached steps are served
        # immediately without entering a batch.
        uncached: List[StepRef] = []
        for step in steps:
            action = step.get("action", "")
            cached_hint = self.cache.get(action)
            if cached_hint is not None:
                key = (step["case_id"], step["step_no"])
                result.intent_hints[key] = cached_hint
                result.cached_count += 1
            else:
                uncached.append(step)

        if not uncached:
            logger.info(
                "[BatchStandardizer] all %d steps served from cache "
                "(0 LLM calls)",
                len(steps),
            )
            return result

        # Phase 2: Standardize uncached steps. ONE code path (Task 9):
        # single-case mode is batched mode with batch_size=1, preserving the
        # per-step LLM call semantics (one step per batch → one LLM call per
        # step). The batch-failure fallback still uses _standardize_single.
        if single_case:
            logger.info(
                "[Standardize] single case_id=%s, using batched path with "
                "batch_size=1 (%d uncached steps → %d LLM calls)",
                steps[0].get("case_id", "?"),
                len(uncached),
                len(uncached),
            )
            self._standardize_uncached_batched(
                uncached, result, batch_size=1,
            )
        else:
            self._standardize_uncached_batched(uncached, result)

        return result

    # ── Batch mode ─────────────────────────────────────────────────────────

    def _standardize_uncached_batched(
        self,
        uncached: List[StepRef],
        result: BatchResult,
        *,
        batch_size: Optional[int] = None,
    ) -> None:
        """Standardize uncached steps in batches of ``batch_size``.

        Args:
            uncached: Steps not served from cache.
            result: BatchResult to populate.
            batch_size: Optional override for the batch size. When None,
                ``self.batch_size`` is used. Task 9 (unify-harness-update-flow)
                passes ``batch_size=1`` for single-case mode so the same code
                path handles both batched and per-step LLM calls.
        """
        bs = batch_size if batch_size is not None else self.batch_size
        total_batches = (len(uncached) + bs - 1) // bs
        logger.info(
            "[BatchStandardizer] %d uncached steps → %d batch(es) of ≤%d",
            len(uncached), total_batches, bs,
        )

        for batch_idx in range(total_batches):
            start = batch_idx * bs
            end = start + bs
            batch = uncached[start:end]
            batch_num = batch_idx + 1

            batch_hints: Dict[int, Dict[str, Any]] = {}
            batch_stats: Dict[str, int] = {}
            batch_call_made = False
            # Step indices already retried via a whole-batch singles
            # fallback — excluded from the P1-B partial retry below.
            retried_as_singles: set = set()
            try:
                batch_hints, batch_stats = self._standardize_batch(batch, batch_num)
                # Only count a successful batch as +1 LLM call. The
                # _standardize_batch path calls the LLM at most once.
                if self.llm_client.is_configured():
                    result.llm_call_count += 1
                    batch_call_made = True
            except Exception as exc:  # noqa: BLE001 — fallback to single
                logger.warning(
                    "[BatchStandardizer] batch=%d FAILED (%s) — falling "
                    "back to per-step standardization for %d steps",
                    batch_num, exc, len(batch),
                )
                batch_hints, single_calls = self._standardize_batch_as_singles(
                    batch, batch_num,
                )
                result.llm_call_count += single_calls
                retried_as_singles = set(range(len(batch)))

            # Per spec "BatchStandardizer 失败时降级到单 step 调用": when
            # the batch LLM call was made (quota consumed) but returned
            # zero usable IntentHints (unparseable JSON / empty response),
            # fall back to per-step re-standardization. This ensures a
            # single bad batch response doesn't lose all steps in that
            # batch. We do NOT fall back when LLM is not configured
            # (singles would also fail) — those steps are simply marked
            # as failed.
            if batch_call_made and not batch_hints:
                logger.warning(
                    "[BatchStandardizer] batch=%d — LLM call succeeded but "
                    "returned no usable IntentHints — falling back to "
                    "per-step standardization for %d steps",
                    batch_num, len(batch),
                )
                batch_hints, single_calls = self._standardize_batch_as_singles(
                    batch, batch_num,
                )
                result.llm_call_count += single_calls
                retried_as_singles = set(range(len(batch)))

            # P1-B (close-quality-loop spec): when the response is
            # incomplete (length mismatch) or weakly keyed (key-match
            # ratio below BATCH_KEY_MATCH_RATIO_THRESHOLD), the steps that
            # received NO hint are force-retried as single-step LLM calls
            # so a single dropped / mis-keyed / misordered item can never
            # silently fail or misalign a step.
            if batch_call_made:
                key_matched = int(batch_stats.get("key_matched", 0))
                key_ratio = (key_matched / len(batch)) if batch else 1.0
                if (
                    len(batch_hints) != len(batch)
                    or key_ratio < BATCH_KEY_MATCH_RATIO_THRESHOLD
                ):
                    missing = [
                        (i, step)
                        for i, step in enumerate(batch)
                        if i not in batch_hints and i not in retried_as_singles
                    ]
                    if missing:
                        logger.warning(
                            "[BatchStandardizer] batch=%d — incomplete or "
                            "weakly keyed response (key_matched=%d/%d, "
                            "positional=%d, echo_missing=%d) — retrying %d "
                            "unmatched step(s) as singles",
                            batch_num, key_matched, len(batch),
                            int(batch_stats.get("positional_matched", 0)),
                            int(batch_stats.get("key_echo_missing", 0)),
                            len(missing),
                        )
                        single_hints, single_calls = (
                            self._standardize_batch_as_singles(
                                [step for _i, step in missing], batch_num,
                            )
                        )
                        result.llm_call_count += single_calls
                        # single_hints is keyed by 0-based index within the
                        # missing-steps list — remap to batch indices.
                        for j, (batch_idx_of_step, _step) in enumerate(missing):
                            if j in single_hints:
                                batch_hints[batch_idx_of_step] = single_hints[j]

            # Distribute IntentHints by index + update cache.
            for i, step in enumerate(batch):
                key = (step["case_id"], step["step_no"])
                hint = batch_hints.get(i)
                if hint is not None:
                    # Post-process: validate target_type/label and fill from
                    # action text when the LLM produced invalid/empty values
                    # (e.g. target_type="workflow_step" or label="click_submit"
                    # for workflow template cases). This prevents the UI from
                    # showing "—" for Target Type and Label.
                    hint = _validate_and_fill_hint(
                        hint, step.get("action", ""),
                    )
                    result.intent_hints[key] = hint
                    self.cache.put(step.get("action", ""), hint)
                else:
                    result.failed_count += 1
                    logger.warning(
                        "[BatchStandardizer] batch=%d step_index=%d "
                        "(case_id=%s step_no=%s) — no IntentHint returned",
                        batch_num, i,
                        step.get("case_id", "?"),
                        step.get("step_no", "?"),
                    )

    def _standardize_batch(
        self,
        batch: List[StepRef],
        batch_num: int,
    ) -> Tuple[Dict[int, Dict[str, Any]], Dict[str, int]]:
        """Standardize one batch via a single LLM call.

        Returns:
            Tuple of (dict mapping step_index (0-based within the batch) →
            IntentHint dict, parse stats dict — see ``_parse_batch_response``).

        Raises:
            Exception: On LLM failure (caller falls back to per-step).
        """
        if not self.llm_client.is_configured():
            logger.warning(
                "[BatchStandardizer] batch=%d — LLM not configured, "
                "skipping (returning empty IntentHints)",
                batch_num,
            )
            return {}, {
                "key_matched": 0, "positional_matched": 0,
                "key_echo_missing": 0,
            }

        prompt = self._build_batch_prompt(batch)
        response = self._call_llm_with_rate_limit(prompt, batch_num, len(batch))
        if not response:
            logger.warning(
                "[BatchStandardizer] batch=%d — empty LLM response",
                batch_num,
            )
            return {}, {
                "key_matched": 0, "positional_matched": 0,
                "key_echo_missing": 0,
            }

        return self._parse_batch_response(response, batch, batch_num)

    def _call_llm_with_rate_limit(
        self,
        prompt: str,
        batch_num: int,
        batch_size: int,
    ) -> str:
        """Acquire a rate-limit slot and call the LLM.

        Per spec: "LLM_RPM_QUOTA 计数只 +1/批". The RateLimiter counts
        LLM CALLS, so one batch = one acquire = +1 quota.
        """
        try:
            self.rate_limiter.acquire_sync()
        except RateLimitExceeded as exc:
            logger.warning(
                "[BatchStandardizer] batch=%d size=%d — rate limited "
                "(skipping): %s",
                batch_num, batch_size, exc,
            )
            return ""

        quota_used = self.rate_limiter.current_window_size()
        logger.info(
            "[BatchStandardizer] batch=%d size=%d quota_used=%d/%d",
            batch_num, batch_size, quota_used, self.rate_limiter.quota,
        )

        try:
            response = self.llm_client(prompt, context=f"batch_standardize_{batch_num}")
            return response or ""
        except Exception as exc:  # noqa: BLE001 — never crash pipeline
            logger.warning(
                "[BatchStandardizer] batch=%d — LLM call failed: %s",
                batch_num, exc,
            )
            return ""

    # ── Single-step mode ───────────────────────────────────────────────────

    def _standardize_single(
        self,
        step: StepRef,
        step_num: int,
    ) -> Optional[Dict[str, Any]]:
        """Standardize a single step via a dedicated LLM call."""
        if not self.llm_client.is_configured():
            logger.warning(
                "[Standardize] step=%d — LLM not configured, skipping",
                step_num,
            )
            return None

        prompt = self._build_single_prompt(step)
        response = self._call_llm_with_rate_limit_single(prompt, step_num)
        if not response:
            return None

        hint = self._parse_single_response(response, step, step_num)
        return hint

    def _call_llm_with_rate_limit_single(
        self,
        prompt: str,
        step_num: int,
    ) -> str:
        """Acquire a rate-limit slot and call the LLM for a single step."""
        try:
            self.rate_limiter.acquire_sync()
        except RateLimitExceeded as exc:
            logger.warning(
                "[Standardize] step=%d — rate limited (skipping): %s",
                step_num, exc,
            )
            return ""

        quota_used = self.rate_limiter.current_window_size()
        logger.info(
            "[Standardize] step=%d quota_used=%d/%d (single-case mode)",
            step_num, quota_used, self.rate_limiter.quota,
        )

        try:
            response = self.llm_client(prompt, context=f"standardize_single_{step_num}")
            return response or ""
        except Exception as exc:  # noqa: BLE001 — never crash pipeline
            logger.warning(
                "[Standardize] step=%d — LLM call failed: %s",
                step_num, exc,
            )
            return ""

    # ── Batch fallback (per-step retry within a failed batch) ─────────────

    def _standardize_batch_as_singles(
        self,
        batch: List[StepRef],
        batch_num: int,
    ) -> Tuple[Dict[int, Dict[str, Any]], int]:
        """Fallback: standardize each step in a failed batch individually.

        Returns:
            Tuple of (hints dict, number of LLM calls made).
        """
        hints: Dict[int, Dict[str, Any]] = {}
        calls_made = 0
        for i, step in enumerate(batch):
            hint = self._standardize_single(step, i + 1)
            if hint is not None:
                # Same post-processing as the batch path: validate and fill
                # target_type/label from the action text.
                hint = _validate_and_fill_hint(
                    hint, step.get("action", ""),
                )
                hints[i] = hint
            if self.llm_client.is_configured():
                calls_made += 1
        return hints, calls_made

    # ── Prompt building ────────────────────────────────────────────────────

    def _build_batch_prompt(self, batch: List[StepRef]) -> str:
        """Build the LLM prompt for a batch of steps.

        The prompt wraps the standardize system instructions (loaded from
        ``01-StandardizeTestSteps-System.txt`` by Task 12.3) with a JSON
        array of step descriptors. The LLM is instructed to return a JSON
        array of IntentHints, one per input step, in the same order.

        Per spec SubTask 3.4: "支持批量输入（JSON 数组）+ 一次返回多个
        IntentHint（JSON 数组）".
        """
        steps_payload = json.dumps(
            [
                {
                    "index": i,
                    "case_id": step.get("case_id"),
                    "step_no": step.get("step_no"),
                    "action": step.get("action", ""),
                }
                for i, step in enumerate(batch)
            ],
            ensure_ascii=False,
        )

        # Task 12.3: load the canonical standardize system prompt instead
        # of using an inline copy. The file's section 11 already defines
        # the batch input/output format; we append a compact reminder of
        # the index-correspondence rule and the actual input steps.
        # Task 12.9: inject project knowledge into {{#context#}}.
        # Task 4 (adapt-appium-to-harness): self._platform selects the
        # Mobile variant prompt for app cases.
        system_prompt = _load_standardize_prompt(
            self._project, self._api_base, self._platform,
        )
        return (
            f"{system_prompt}\n\n"
            "=== BATCH STANDARDIZATION MODE ===\n\n"
            "INPUT: A JSON array of steps. Each step has an `index`, "
            "`case_id`, `step_no`, and `action` text.\n\n"
            "OUTPUT: A JSON array of IntentHint objects, ONE PER INPUT "
            "STEP, IN THE SAME ORDER. Each IntentHint must follow the "
            "standardize schema described above.\n\n"
            "CRITICAL RULES:\n"
            "1. The output array length MUST equal the input array "
            "length.\n"
            "2. output[i] is the IntentHint for input[i] (match by "
            "index).\n"
            "3. Each output object MUST echo the `case_id` and `step_no` "
            "of its input step (copy them verbatim into the output "
            "object).\n"
            "4. Set llm_fallback_eligible=false for all steps (harness "
            "post-processing will set it to true where needed).\n"
            "5. Output ONLY the JSON array — no markdown, no "
            "explanation.\n\n"
            f"INPUT STEPS:\n{steps_payload}\n\n"
            "OUTPUT (JSON array of IntentHints):"
        )

    def _build_single_prompt(self, step: StepRef) -> str:
        """Build the LLM prompt for a single step (single-case mode).

        Task 12.3: loads the canonical standardize system prompt from
        ``01-StandardizeTestSteps-System.txt`` and appends the single-step
        input/output wrapper.
        """
        action = step.get("action", "")
        system_prompt = _load_standardize_prompt(
            self._project, self._api_base, self._platform,
        )
        return (
            f"{system_prompt}\n\n"
            "=== SINGLE STEP STANDARDIZATION ===\n\n"
            "OUTPUT: A single JSON object with the IntentHint fields "
            "described above.\n\n"
            "CRITICAL RULES:\n"
            "1. The IntentHint must fully describe the step's semantic "
            "intent.\n"
            "2. Set llm_fallback_eligible=false (harness post-processing "
            "handles this flag).\n"
            "3. Output ONLY the JSON object — no markdown, no "
            "explanation.\n\n"
            f"STEP ACTION:\n{action}\n\n"
            "OUTPUT (JSON IntentHint):"
        )

    # ── Response parsing ───────────────────────────────────────────────────

    def _parse_batch_response(
        self,
        response: str,
        batch: List[StepRef],
        batch_num: int,
    ) -> Tuple[Dict[int, Dict[str, Any]], Dict[str, int]]:
        """Parse the LLM's batch response into (step_index → IntentHint, stats).

        P1-B (close-quality-loop spec): matching prefers the ``case_id`` /
        ``step_no`` fields echoed by the LLM. Items carrying an int-coercible
        ``(case_id, step_no)`` echo are matched by key against the batch's
        steps; items WITHOUT echo fields fall back to positional matching
        against the remaining unmatched positions (backward compatible with
        pre-P1-B responses). Items echoing a key that matches no input step
        (or a key already claimed) are dropped.

        Returns:
            Tuple of (hints, stats):
              hints: Dict mapping step_index (0-based within the batch) →
                IntentHint dict.
              stats: {"key_matched": N, "positional_matched": M,
              "key_echo_missing": K}.

        Handles common LLM output issues:
          - Markdown code fences (```json ... ```)
          - Wrapped in {"steps": [...]} or {"intent_hints": [...]}
          - Length mismatch (log warning; caller retries missing steps)
          - Non-dict elements (skipped)
        """
        zero_stats: Dict[str, int] = {
            "key_matched": 0, "positional_matched": 0, "key_echo_missing": 0,
        }
        cleaned = self._strip_markdown_fences(response)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.warning(
                "[BatchStandardizer] batch=%d — failed to parse LLM "
                "response as JSON: %s (first 200 chars: %s)",
                batch_num, exc, cleaned[:200],
            )
            return {}, dict(zero_stats)

        # Unwrap common container shapes.
        if isinstance(parsed, dict):
            for key in ("steps", "intent_hints", "results", "data"):
                if isinstance(parsed.get(key), list):
                    parsed = parsed[key]
                    break
            else:
                # Single dict — treat as a 1-element batch.
                parsed = [parsed]

        if not isinstance(parsed, list):
            logger.warning(
                "[BatchStandardizer] batch=%d — LLM response is not a "
                "list (type=%s)",
                batch_num, type(parsed).__name__,
            )
            return {}, dict(zero_stats)

        items: List[Dict[str, Any]] = []
        for i, item in enumerate(parsed):
            if not isinstance(item, dict):
                logger.warning(
                    "[BatchStandardizer] batch=%d index=%d — non-dict "
                    "element (type=%s), skipping",
                    batch_num, i, type(item).__name__,
                )
                continue
            items.append(item)

        # (case_id, step_no) → step_index map over the batch (first
        # occurrence wins for duplicate keys within a batch).
        key_to_index: Dict[Tuple[int, int], int] = {}
        for idx, step in enumerate(batch):
            case_id = _coerce_positive_int(step.get("case_id"))
            step_no = _coerce_positive_int(step.get("step_no"))
            if case_id is None or step_no is None:
                continue
            key_to_index.setdefault((case_id, step_no), idx)

        stats = dict(zero_stats)
        hints: Dict[int, Dict[str, Any]] = {}
        positional_items: List[Dict[str, Any]] = []

        # Pass 1: match items that echo (case_id, step_no) by key.
        for item in items:
            echo_case_id = _coerce_positive_int(item.get("case_id"))
            echo_step_no = _coerce_positive_int(item.get("step_no"))
            if echo_case_id is None or echo_step_no is None:
                stats["key_echo_missing"] += 1
                positional_items.append(item)
                continue
            idx = key_to_index.get((echo_case_id, echo_step_no))
            if idx is None:
                logger.warning(
                    "[BatchStandardizer] batch=%d — echoed key "
                    "(case_id=%s, step_no=%s) matches no input step, "
                    "dropping item",
                    batch_num, echo_case_id, echo_step_no,
                )
                continue
            if idx in hints:
                logger.warning(
                    "[BatchStandardizer] batch=%d — duplicate echo "
                    "(case_id=%s, step_no=%s), keeping the first item",
                    batch_num, echo_case_id, echo_step_no,
                )
                continue
            hints[idx] = item
            stats["key_matched"] += 1

        # Pass 2: positional fallback — items without echo fields are
        # assigned, in order, to the remaining unmatched positions.
        if positional_items:
            remaining = [i for i in range(len(batch)) if i not in hints]
            for item, idx in zip(positional_items, remaining):
                hints[idx] = item
                stats["positional_matched"] += 1
            dropped = len(positional_items) - len(remaining)
            if dropped > 0:
                logger.warning(
                    "[BatchStandardizer] batch=%d — %d response item(s) "
                    "without echo left no unmatched position, dropping",
                    batch_num, dropped,
                )

        if len(hints) != len(batch):
            logger.warning(
                "[BatchStandardizer] batch=%d — response length mismatch "
                "(expected %d, got %d). Falling back to per-step for "
                "missing steps.",
                batch_num, len(batch), len(hints),
            )

        # P-Fix-EchoStrip (2026-09-04): the echoed case_id/step_no served
        # their matching purpose (Pass 1 key lookup). Strip them from the
        # stored hints — the hint's true identity is the (case_id, step_no)
        # dict key + the StepNo column persisted alongside it. Left in,
        # these fields flow into the IntentHints Target JSON and trip the
        # whole_case_validator's Check D serialization gate (2 warnings per
        # step → 172/226 dealforce cases blocked on 2026-09-04).
        for hint in hints.values():
            hint.pop("case_id", None)
            hint.pop("step_no", None)

        return hints, stats

    def _parse_single_response(
        self,
        response: str,
        step: StepRef,
        step_num: int,
    ) -> Optional[Dict[str, Any]]:
        """Parse the LLM's single-step response into an IntentHint dict."""
        cleaned = self._strip_markdown_fences(response)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.warning(
                "[Standardize] step=%d — failed to parse LLM response as "
                "JSON: %s (first 200 chars: %s)",
                step_num, exc, cleaned[:200],
            )
            return None

        if isinstance(parsed, dict):
            # Unwrap if wrapped in a single-element list or container.
            if "intent_hint" in parsed and isinstance(parsed["intent_hint"], dict):
                parsed = parsed["intent_hint"]
            return parsed

        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
            return parsed[0]

        logger.warning(
            "[Standardize] step=%d — LLM response is not a dict (type=%s)",
            step_num, type(parsed).__name__,
        )
        return None

    @staticmethod
    def _strip_markdown_fences(text: str) -> str:
        """Remove markdown code fences (```json ... ```) from LLM output."""
        stripped = text.strip()
        if stripped.startswith("```"):
            # Remove opening fence (with optional language tag).
            first_newline = stripped.find("\n")
            if first_newline != -1:
                stripped = stripped[first_newline + 1:]
            # Remove closing fence.
            if stripped.rstrip().endswith("```"):
                stripped = stripped.rstrip()[:-3]
        return stripped.strip()


# ── Top-level entry point (called by _run_standardize_substage) ────────────


def _inject_resolved_urls(
    by_case: Dict[int, List[Dict[str, Any]]], project: str,
    platform: str = "web",
) -> int:
    """P-Fix-MenuResolvedUrlAtImport (2026-09-14): inject resolved_url into
    every menu-family hint in ``by_case`` (mutates in place).

    Runs ``resolve_intent_hint`` (project-scoped) on each entry's Target dict
    and returns the number of steps where a resolved field was newly added.
    Non-blocking per step: a resolver failure logs and leaves the hint
    unchanged so standardization never crashes on it.

    Task 4 (adapt-appium-to-harness): ``platform`` is forwarded so app-case
    hints take the resolver's mobile branch (app:// anchors) instead of the
    Web nav_menu_config lookup.
    """
    resolved_count = 0
    for entries in by_case.values():
        for entry in entries:
            tgt = entry.get("Target")
            if not isinstance(tgt, dict):
                continue
            before = (tgt.get("resolved_url"), tgt.get("resolved_menu_path"))
            try:
                resolve_intent_hint(tgt, project, platform=platform)
            except Exception as exc:  # noqa: BLE001 — non-blocking per step
                logger.warning(
                    "[HarnessStandardize] resolve_intent_hint failed "
                    "step_no=%s: %s", entry.get("StepNo"), exc,
                )
                continue
            if (tgt.get("resolved_url"),
                    tgt.get("resolved_menu_path")) != before:
                resolved_count += 1
    return resolved_count


def batch_standardize_cases(
    *,
    project: str,
    case_ids: List[int],
    backend_api_url: str,
    conn_str: str = "",
    batch_size: int = DEFAULT_BATCH_SIZE,
    single_case: bool = False,
    llm_client: Optional[AzureOpenAIClient] = None,
    cases_json_path: str,
    force: bool = False,
    platform: str = "",
) -> Dict[str, Any]:
    """Top-level entry point for the harness standardize sub-stage.

    Two modes (Theme 1 — chained-file data flow):

    * **Source-driven mode** (full pipeline, ``case_ids`` empty): cases are
      NOT in the DB yet (import_postprocess runs LAST). Reads cases from
      ``cases_json_path`` (``generated_cases_v2.json`` produced by Stage 5
      case_generator), runs BatchStandardizer, injects the LLM-generated
      ``intent_hint`` back into each step, and returns the standardized
      cases via the ``standardized_cases`` key so the caller can write
      ``generated_cases_v2_standardized.json``. No DB persistence (DB is
      empty in this mode).
    * **Incremental mode** (``--case-id``, ``case_ids`` non-empty): cases ARE
      in the DB. Loads IntentHints from DB via API, runs BatchStandardizer,
      and persists the new IntentHints back to DB.

    Args:
        project: Project name (e.g., "testing_coworker").
        case_ids: List of TestCaseEntity.Id values to standardize. Empty in
            source-driven (full-pipeline) mode.
        backend_api_url: Backend API base URL (e.g., "http://localhost:5001").
        conn_str: SQL Server connection string (unused — kept for API
            compatibility with the dispatcher).
        batch_size: Max steps per LLM call (default 20).
        single_case: When True, use per-step LLM calls (skip batch).
            Set when only one case is passed (--case-id mode).
        llm_client: Optional LLM client override (for tests).
        cases_json_path: REQUIRED path to generated_cases_v2.json. In
            source-driven mode this is the PRIMARY and ONLY data source
            (the DB is empty until import_postprocess runs LAST). In
            incremental mode it is unused but required for signature
            uniformity.
        force: Idempotent standardize escape hatch (spec stage-10). When
            False (default), cases stamped ``_db_standardized`` (whose
            IntentHints were restored from the DB at load time) skip the
            LLM entirely — zero quota burned on reruns. True re-standardizes
            everything (``--force-standardize``).
        platform: Prompt platform selector (Task 4, adapt-appium-to-harness).
            Empty (default) = auto-detect per case via ``is_app_case`` —
            source-driven mode partitions the case set so app cases are
            standardized with the Mobile variant prompt and web cases with
            the canonical prompt. "app"/"mobile" forces the Mobile variant
            for all cases; "web" forces the canonical prompt (incremental
            DB mode passes the project-level platform here since case dicts
            are not available).

    Returns:
        Dict with:
          - ``standardized_count``: Number of cases successfully standardized
            (incremental mode: cases whose IntentHints column was persisted).
          - ``total_steps``: Total steps processed.
          - ``cached_count``: Steps served from cache.
          - ``llm_call_count``: LLM calls made.
          - ``failed_count``: Steps that failed standardization.
          - ``hint_gate_rejected``: (source-driven mode only) number of LLM
            hints rejected by the P1-A hint↔action consistency gate (those
            steps keep their generator-issued original ``intent_hint``).
          - ``standardized_cases``: (source-driven mode only) the full case
            list with ``intent_hint`` injected per step, for the caller to
            write to ``generated_cases_v2_standardized.json``.
          - ``idempotent_skipped_count``: (source-driven mode only) number of
            cases skipped because they were already standardized in the DB
            (``_db_standardized`` stamp with ``force=False``) — their hints
            were restored at load time, so the LLM never saw them. Zero on
            first run or when ``force=True``.
          - ``intent_hints_persisted``: (incremental mode only) number of
            cases whose IntentHints column was updated via
            ``POST /TestCase/UpdateIntentHints``.
          - ``tsc_persisted``: (incremental mode only) number of cases whose
            TestStepComplete column was updated via
            ``POST /TestCase/UpdateTestStepComplete``.
          - ``hint_gate_rejected`` / ``unknown_step_dropped`` /
            ``corrupted_action_dropped`` / ``cases_step_count_guarded``:
            (incremental mode only) P0-IncrementalStandardizeGates counters —
            LLM hints rejected per gate before persistence (rejected steps /
            guarded cases keep their existing DB column).
          - ``status``: ``"skipped_llm_failure"`` when the source-level guard
            (Task 3) skipped persistence because the LLM produced zero
            entries. Absent otherwise.
    """
    # ── Source-driven mode (full pipeline): JSON is the PRIMARY and ONLY path.
    # The DB is empty until import_postprocess runs LAST, so we must read
    # cases from generated_cases_v2.json and return the standardized cases
    # for the caller to write the chained output file.
    if not case_ids:
        cases = _load_cases_from_json(cases_json_path)
        if not cases:
            logger.info(
                "[HarnessStandardize] source-driven mode: no cases in %s — "
                "nothing to do",
                cases_json_path,
            )
            return {
                "standardized_count": 0,
                "total_steps": 0,
                "standardized_cases": [],
            }

        # P-BoundaryStandardizeSkip (2026-08-27): boundary expansion cases
        # have synthetic steps (navigate/fill/verify triples) that don't
        # need LLM standardization. Skipping 2016 boundary cases avoids
        # 60+ minutes of LLM calls (at 30 RPM quota) on cases that will
        # bypass the dry_run/audit quality gate anyway (Stage 7 bypass).
        # Boundary cases remain in `cases` so they flow through to the
        # standardized output file — they just don't get intent_hint
        # injection (their steps don't have real intent_hints anyway).
        normal_cases = []
        boundary_cases_skipped = 0
        for c in cases:
            is_boundary = (
                c.get("template_type") == "boundary"
                or c.get("source") == "boundary_expansion"
                or c.get("variant_type") == "boundary"
            )
            if is_boundary:
                boundary_cases_skipped += 1
            else:
                normal_cases.append(c)
        if boundary_cases_skipped:
            logger.info(
                "[HarnessStandardize] skipping %d boundary cases (synthetic "
                "steps, no LLM needed) — standardizing %d normal cases",
                boundary_cases_skipped, len(normal_cases),
            )

        # Idempotent standardize (spec stage-10, cases-only reruns): cases
        # stamped ``_db_standardized`` had their LLM hints restored from the
        # DB IntentHints column at load time (_map_library_row_to_case) —
        # re-invoking the LLM would burn quota to reproduce the same hints.
        # Skip them unless ``force`` (--force-standardize). Skipped cases
        # stay in `cases` and flow through to the standardized output file
        # with their restored hints; only the LLM batch excludes them.
        pending_cases: List[Dict[str, Any]] = []
        idempotent_skipped = 0
        for c in normal_cases:
            if c.get("_db_standardized") and not force:
                idempotent_skipped += 1
            else:
                pending_cases.append(c)
        if idempotent_skipped:
            logger.info(
                "[HarnessStandardize] idempotent skip: %d/%d cases already "
                "standardized in DB (hints restored at load) — use "
                "--force-standardize to re-run the LLM",
                idempotent_skipped, len(normal_cases),
            )
        if idempotent_skipped and not pending_cases:
            # Rerun where every normal case is already DB-standardized —
            # return the full list unchanged with restored hints, zero LLM.
            logger.info(
                "[HarnessStandardize] idempotent skip: all %d normal cases "
                "already standardized in DB — zero LLM calls",
                idempotent_skipped,
            )
            return {
                "standardized_count": len(cases),
                "total_steps": 0,
                "cached_count": 0,
                "llm_call_count": 0,
                "failed_count": 0,
                "hint_gate_rejected": 0,
                "idempotent_skipped_count": idempotent_skipped,
                "standardized_cases": cases,
            }

        # Task 4 (adapt-appium-to-harness): choose the prompt platform per
        # case. Empty ``platform`` auto-detects via is_app_case (case-level
        # platform stamp / app:// StartUrl fallback) and partitions the
        # ALREADY-BUILT step refs so app steps are standardized by the
        # Mobile variant prompt and web steps by the canonical prompt (an
        # explicit value forces one variant). Partitioning the step refs
        # (not the case list) keeps the (case_id, step_no) keys aligned with
        # pending_cases positions for the injection below.
        steps = _build_step_refs_from_cases(pending_cases)
        if not steps:
            logger.warning(
                "[HarnessStandardize] source-driven mode: %d cases but 0 "
                "steps with action text — returning cases unchanged",
                len(cases),
            )
            return {
                "standardized_count": 0,
                "total_steps": 0,
                "standardized_cases": cases,
            }

        forced_platform = str(platform or "").strip().lower()
        if resolve_platform_value(forced_platform) in ("app", "ios"):
            groups: List[Tuple[List[StepRef], str]] = [(steps, "mobile")]
        elif forced_platform == "web":
            groups = [(steps, "web")]
        else:
            try:
                from semantic_harness._90_pipeline.case_importer import (
                    is_app_case,
                )
            except ImportError:  # pragma: no cover — package layout guard
                is_app_case = None  # type: ignore[assignment]
            if is_app_case is not None:
                step_platform = {
                    position_1based: ("app" if is_app_case(c) else "web")
                    for position_1based, c in enumerate(pending_cases, start=1)
                    if isinstance(c, dict)
                }
            else:  # pragma: no cover — package layout guard
                step_platform = {}
            mobile_steps = [
                s for s in steps if step_platform.get(s["case_id"]) == "app"
            ]
            web_steps = [
                s for s in steps if step_platform.get(s["case_id"]) != "app"
            ]
            groups = []
            if mobile_steps:
                groups.append((mobile_steps, "mobile"))
            if web_steps:
                groups.append((web_steps, "web"))

        logger.info(
            "[HarnessStandardize] source-driven mode: loaded %d cases, %d "
            "steps from %s (prompt groups: %s)",
            len(cases),
            len(steps),
            cases_json_path,
            ", ".join(
                f"{group_platform}={len(group_steps)}"
                for group_steps, group_platform in groups
            ),
        )

        # One standardization pass per platform group; result.intent_hints
        # feeds the SAME injection/gate code path below (keyed by
        # (case_id, step_no), so groups cannot cross-contaminate). Counters
        # accumulate across groups exactly as if one batch had run.
        # NOTE: hints accumulate directly on result.intent_hints — do NOT
        # construct BatchResult(intent_hints=<empty dict>): BatchResult
        # stores ``intent_hints or {}``, so an empty dict would be silently
        # replaced by a detached new one and the injection below would see
        # zero hints regardless of LLM output.
        result = BatchResult()
        for group_steps, group_platform in groups:
            if not group_steps:
                continue
            standardizer = BatchStandardizer(
                llm_client=llm_client,
                batch_size=batch_size,
                project=project,
                api_base=backend_api_url,
                platform=group_platform,
            )
            group_result = standardizer.standardize_steps(
                group_steps, single_case=False,
            )
            result.intent_hints.update(group_result.intent_hints)
            result.total_steps += group_result.total_steps
            result.cached_count += group_result.cached_count
            result.llm_call_count += group_result.llm_call_count
            result.failed_count += group_result.failed_count

        # Inject the LLM-generated intent_hints back into each case's steps.
        # P-Fix-InjectIndexMisalign (2026-09-03): steps were built from
        # normal_cases (1-based index over the boundary-FILTERED list), so
        # hints MUST be injected into normal_cases as well. The old call
        # passed the FULL cases list — every case preceding a skipped
        # boundary case shifted the injection target by one, cross-
        # contaminating boundary cases with unrelated LLM hints (e.g. drag
        # hints from CoverageCheck probes landing on "Click header menu"
        # steps → precheck KeyError "action 'drag' not in ACTION_BLOCKS").
        # normal_cases holds the SAME dict objects as cases (append by
        # reference), so injecting into normal_cases updates the shared
        # case objects that flow through to the standardized output file.
        # Injection targets pending_cases — the SAME list the steps were
        # built from (idempotent skip: db-standardized cases keep their
        # restored DB hints and are excluded from the LLM batch).
        injected, gate_rejected = _inject_intent_hints_into_cases(
            pending_cases, result.intent_hints,
        )

        logger.info(
            "[HarnessStandardize] source-driven mode: standardize complete "
            "(%s) — injected intent_hint into %d/%d steps (hint gate "
            "rejected %d)",
            result.as_dict(), injected, result.total_steps, gate_rejected,
        )

        # Source-level empty-result guard (spec Decision 3, Task 3):
        # When LLM produces zero standardized entries (LLM not configured,
        # rate-limited, or unparseable output), mark the status so the caller
        # can detect the LLM failure. In source-driven mode there is NO DB
        # persistence here (cases are not in the DB yet) — DB persistence of
        # IntentHints + TestStepComplete is owned by _persist_to_db, which
        # runs when batch_standardize_cases is invoked AGAIN in incremental
        # mode after import_postprocess has inserted the TestCaseEntity rows.
        if not result.intent_hints and result.llm_call_count == 0:
            logger.warning(
                "[HarnessStandardize] source-driven mode — SKIPPED persist "
                "(llm_failure, 0 entries). Existing IntentHints+TSC preserved."
            )
            return {
                "status": "skipped_llm_failure",
                "standardized_count": 0,
                "total_steps": result.total_steps,
                "cached_count": result.cached_count,
                "llm_call_count": result.llm_call_count,
                "failed_count": result.failed_count,
                "hint_gate_rejected": gate_rejected,
                "idempotent_skipped_count": idempotent_skipped,
                "standardized_cases": cases,
            }

        return {
            "standardized_count": len(cases),
            "total_steps": result.total_steps,
            "cached_count": result.cached_count,
            "llm_call_count": result.llm_call_count,
            "failed_count": result.failed_count,
            "hint_gate_rejected": gate_rejected,
            "idempotent_skipped_count": idempotent_skipped,
            "standardized_cases": cases,
        }

    # ── Incremental mode (--case-id): cases ARE in the DB.
    logger.info(
        "[HarnessStandardize] incremental mode: case_count=%d, project=%s, "
        "batch_size=%d, single_case=%s",
        len(case_ids), project, batch_size, single_case,
    )

    # Auto-detect single-case mode: when only one case is supplied, use
    # per-step LLM calls per spec SubTask 3.5.
    if len(case_ids) == 1 and not single_case:
        single_case = True
        logger.info(
            "[Standardize] single case_id=%s, skip batch (auto-detected)",
            case_ids[0],
        )

    # Load case steps from DB via API.
    steps = _load_case_steps_from_api(case_ids, backend_api_url)
    if not steps:
        logger.warning(
            "[HarnessStandardize] no steps loaded from DB — nothing to "
            "standardize (cases may have NULL IntentHints or backend "
            "unreachable)"
        )
        return {"standardized_count": 0, "total_steps": 0}

    logger.info(
        "[HarnessStandardize] loaded %d steps from %d case(s)",
        len(steps), len(case_ids),
    )

    # Run BatchStandardizer.
    # Task 12.9: pass project + backend_api_url so the standardize prompt
    # gets project knowledge injected into {{#context#}} (aligns harness
    # standardize quality with runtime standardize quality).
    # Task 4 (adapt-appium-to-harness): pass the project-level platform
    # (incremental DB mode has no case dicts for per-case detection).
    standardizer = BatchStandardizer(
        llm_client=llm_client,
        batch_size=batch_size,
        project=project,
        api_base=backend_api_url,
        platform=platform or "web",
    )
    result = standardizer.standardize_steps(steps, single_case=single_case)

    logger.info(
        "[HarnessStandardize] standardize complete: %s",
        result.as_dict(),
    )

    # Source-level empty-result guard (spec Decision 3, Task 3):
    # When LLM produces zero standardized entries (LLM not configured,
    # rate-limited, or unparseable output), skip ALL persistence to preserve
    # existing IntentHints + TestStepComplete in DB.
    if not result.intent_hints and result.llm_call_count == 0:
        logger.warning(
            "[HarnessStandardize] case_ids=%s — SKIPPED persist "
            "(llm_failure, 0 entries). Existing IntentHints+TSC preserved.",
            case_ids,
        )
        return {
            "status": "skipped_llm_failure",
            "standardized_count": 0,
            "total_steps": result.total_steps,
            "cached_count": result.cached_count,
            "llm_call_count": result.llm_call_count,
            "failed_count": result.failed_count,
        }

    # P0-IncrementalStandardizeGates (2026-09-09): the incremental path used
    # to persist LLM output VERBATIM — no P1-A consistency gate (that gate
    # only ran in source-driven injection), no phantom-step/coverage check —
    # and the _merge_hint_with_existing staleness guard AMPLIFIED corruption
    # (garbage verb like "error" != existing verb → merge skipped → corrupted
    # hint wins). Evidence (wave batch 16b36930): P27 cases lost the
    # fill+search step; TaskBoard P19 assertion payloads became the literal
    # string "error". Load existing hints ONCE, gate, then persist the
    # survivors; guarded cases keep their DB column untouched.
    existing_hints = _load_existing_hints_from_api(case_ids, backend_api_url)
    gated_hints, gated_case_ids, gate_stats = _gate_incremental_hints(
        steps, result.intent_hints, existing_hints, case_ids,
    )
    if any(gate_stats.values()):
        logger.warning(
            "[HarnessStandardize] incremental hint gates active: %s",
            gate_stats,
        )

    # P0-Gate: every LLM hint was rejected (or the LLM produced none). The
    # existing DB columns are already the best-known state — skip persistence
    # entirely instead of relying on _persist_to_db's empty-input defensive
    # check (whose log message would mislead here).
    if not gated_hints:
        logger.warning(
            "[HarnessStandardize] no hint survived the incremental gates "
            "(stats=%s) — existing DB columns preserved untouched",
            gate_stats,
        )
        return {
            "standardized_count": 0,
            "intent_hints_persisted": 0,
            "tsc_persisted": 0,
            "total_steps": result.total_steps,
            "cached_count": result.cached_count,
            "llm_call_count": result.llm_call_count,
            "failed_count": result.failed_count,
            **gate_stats,
        }

    # Persist IntentHints + TestStepComplete back to DB via the unified
    # _persist_to_db (Task 1). This is the SINGLE owner of DB persistence for
    # the harness standardize stage — import_postprocess no longer persists
    # IntentHints/TSC separately (Task 2.3).
    # P-Fix-PostMergeValidate (2026-09-10): pass the TestCaseDetail action
    # texts so _persist_to_db can re-validate each merged hint.
    step_actions: Dict[Tuple[int, int], str] = {}
    for s in steps:
        try:
            step_actions[(int(s.get("case_id")), int(s.get("step_no")))] = (
                s.get("action") or ""
            )
        except (TypeError, ValueError):
            continue
    persist_counts = _persist_to_db(
        gated_case_ids, gated_hints, backend_api_url,
        conn_str=conn_str,
        project=project,
        existing_hints=existing_hints,
        step_actions=step_actions,
        platform=platform or "web",
    )

    return {
        "standardized_count": persist_counts["intent_hints_persisted"],
        "intent_hints_persisted": persist_counts["intent_hints_persisted"],
        "tsc_persisted": persist_counts["tsc_persisted"],
        "total_steps": result.total_steps,
        "cached_count": result.cached_count,
        "llm_call_count": result.llm_call_count,
        "failed_count": result.failed_count,
        **gate_stats,
    }


# ── DB API helpers ─────────────────────────────────────────────────────────


# Cache the ApiToken per api_base so we only log in once per pipeline run.
_API_TOKEN_CACHE: Dict[str, str] = {}


def _get_backend_auth_headers(api_base: str) -> Dict[str, str]:
    """Return Authorization headers for backend API calls.

    Logs in via ``POST /User/Login?userName=...&password=...`` using the
    ``HARNESS_PLATFORM_LOGIN_USER``/``HARNESS_PLATFORM_LOGIN_PASSWORD`` env
    vars when set (platform realm, injected by HarnessBLL), falling back to
    the legacy shared ``HARNESS_LOGIN_USER``/``HARNESS_LOGIN_PASSWORD`` (SUT
    app login). The ApiToken is cached per
    api_base to avoid re-logging-in for every API call.

    When credentials are missing or login fails, returns an empty dict
    (the caller proceeds without auth — backend will reject with 401 if
    auth is required, logged as a warning).

    Args:
        api_base: Backend API base URL (e.g. ``http://localhost:5001``).

    Returns:
        Dict with ``{"Authorization": "Bearer <token>"}`` or empty dict.
    """
    if not api_base:
        return {}

    cached = _API_TOKEN_CACHE.get(api_base)
    if cached:
        return {"Authorization": f"Bearer {cached}"}

    if not REQUESTS_AVAILABLE:
        return {}

    # Realm split (Phase E fix, 2026-09-21): HARNESS_LOGIN_USER is the SUT
    # app login (operator-supplied on HarnessConsole — e.g. a Flow TMS
    # account unknown to this backend). Backend PLATFORM login is a
    # different realm: HarnessBLL injects HARNESS_PLATFORM_LOGIN_USER/
    # PASSWORD (appsettings Orchestrator:Harness:DefaultLogin*) for
    # /User/Login + DB Library API reads. Prefer the platform pair when
    # both vars are set; otherwise fall back to the legacy shared pair.
    user = os.environ.get("HARNESS_PLATFORM_LOGIN_USER", "").strip()
    password = os.environ.get("HARNESS_PLATFORM_LOGIN_PASSWORD", "").strip()
    if not user or not password:
        user = os.environ.get("HARNESS_LOGIN_USER", "").strip()
        password = os.environ.get("HARNESS_LOGIN_PASSWORD", "").strip()
    if not user or not password:
        # Legacy fallback: HARNESS_LOGIN_PASS (short form).
        password = os.environ.get("HARNESS_LOGIN_PASS", "").strip()
        if not user or not password:
            logger.warning(
                "[HarnessStandardize] HARNESS_LOGIN_USER/PASSWORD not set — "
                "backend API calls will be unauthenticated (may 401)"
            )
            return {}

    login_url = f"{api_base.rstrip('/')}/User/Login"
    try:
        resp = requests.post(
            login_url,
            params={"userName": user, "password": password},
            timeout=30,
        )
    except requests.RequestException as exc:
        logger.warning(
            "[HarnessStandardize] login request failed: %s", exc
        )
        return {}

    if resp.status_code != 200:
        logger.warning(
            "[HarnessStandardize] login HTTP %d: %s",
            resp.status_code, resp.text[:200],
        )
        return {}

    try:
        payload = resp.json()
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "[HarnessStandardize] login JSON parse error: %s", exc
        )
        return {}

    if not isinstance(payload, dict) or payload.get("Tag") != 1:
        msg = payload.get("Message", "") if isinstance(payload, dict) else ""
        logger.warning(
            "[HarnessStandardize] login failed (Tag!=1): %s", msg
        )
        return {}

    data = payload.get("Data") or {}
    token = ""
    if isinstance(data, dict):
        token = data.get("ApiToken") or data.get("Token") or ""
    if not token:
        logger.warning(
            "[HarnessStandardize] login succeeded but no ApiToken in response"
        )
        return {}

    _API_TOKEN_CACHE[api_base] = token
    logger.info(
        "[HarnessStandardize] logged in as user=%s, ApiToken acquired (cached for this run)",
        user,
    )
    return {"Authorization": f"Bearer {token}"}


def _parse_test_case_detail(detail: str) -> List[StepRef]:
    """Parse TestCaseDetail text into StepRef list.

    TestCaseDetail format (one step per line):
        1.Select 'Testing Coworker' in project navigator
        2.Click header menu 'Test Case Library'
        3.Verify 'Test Case Library' is visible

    This is the ORIGINAL action text with full context (labels, values),
    which gives the LLM enough information to generate high-quality
    IntentHints with proper label/value fields.

    Args:
        detail: TestCaseDetail raw text.

    Returns:
        List of {"step_no": int, "action": str} dicts.
    """
    if not detail:
        return []

    steps: List[StepRef] = []
    # Split by newlines (handle \r\n, \n, \r)
    lines = detail.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    step_re = re.compile(r"^\s*(\d+)\s*[\.\)、]\s*(.+)$")
    for line in lines:
        line = line.strip()
        if not line:
            continue
        m = step_re.match(line)
        if m:
            step_no = int(m.group(1))
            action_text = m.group(2).strip()
            if action_text:
                steps.append({"step_no": step_no, "action": action_text})
        else:
            # Line without step number prefix — skip (not a step)
            logger.debug(
                "[HarnessStandardize] skipping non-step line: %s",
                line[:80],
            )

    # Fallback: if only 1 step was found but the text contains multiple
    # step-number prefixes on a single line (e.g., "1.xxx 2.yyy 3.zzz"),
    # re-split by inline step numbers.
    if len(steps) <= 1:
        inline_re = re.compile(r"(\d+)\s*[\.\)、]\s*")
        inline_matches = inline_re.findall(detail)
        if len(inline_matches) > 1:
            logger.info(
                "[HarnessStandardize] _parse_test_case_detail: single-line "
                "multi-step detected (%d steps), re-splitting inline",
                len(inline_matches),
            )
            # Split by step number prefix, keeping the step text
            parts = re.split(r"\s*(\d+)\s*[\.\)、]\s*", detail)
            steps = []
            # parts looks like: ['', '1', 'step1 text ', '2', 'step2 text ', ...]
            i = 1
            while i + 1 < len(parts):
                try:
                    step_no = int(parts[i])
                except (ValueError, IndexError):
                    i += 2
                    continue
                action_text = parts[i + 1].strip()
                if action_text:
                    steps.append({"step_no": step_no, "action": action_text})
                i += 2

    return steps


def _load_case_steps_from_api(
    case_ids: List[int],
    api_base: str,
) -> List[StepRef]:
    """Load each case's steps from TestCaseDetail via the backend API.

    Uses ``POST /TestCase/GetTestCasePageList`` to fetch TestCaseDetail
    (the original natural-language action text with full context: labels,
    values, target descriptions). This gives the LLM enough information
    to generate high-quality IntentHints with proper label/value fields.

    Previously this function loaded steps from ``GetIntentHints`` (the
    IntentHints column), but when IntentHints had poor-quality data
    (missing label/value), the reconstructed action text was too sparse
    (e.g., "select dropdown") for the LLM to regenerate useful labels.
    This created a vicious cycle: poor IntentHints → sparse action text →
    poorer IntentHints. Loading from TestCaseDetail breaks this cycle by
    always providing the full original action description.

    Args:
        case_ids: List of TestCaseEntity.Id values.
        api_base: Backend API base URL.

    Returns:
        List of StepRef dicts with case_id, step_no, action.
    """
    if not api_base:
        logger.warning(
            "[HarnessStandardize] no backend_api_url — cannot load cases"
        )
        return []

    if not REQUESTS_AVAILABLE:
        logger.warning(
            "[HarnessStandardize] requests not installed — cannot load "
            "cases from DB"
        )
        return []

    steps: List[StepRef] = []
    auth_headers = _get_backend_auth_headers(api_base)

    # Fetch TestCaseDetail for all cases in a single batch request.
    url = f"{api_base.rstrip('/')}/TestCase/GetTestCasePageList"
    body = {
        "PageIndex": 1,
        "PageSize": len(case_ids) + 10,
        "TestCaseIds": [str(cid) for cid in case_ids],
    }
    try:
        resp = requests.post(
            url, json=body, headers=auth_headers, timeout=60,
        )
    except requests.RequestException as exc:
        logger.warning(
            "[HarnessStandardize] GetTestCasePageList failed: %s", exc,
        )
        return []

    if resp.status_code != 200:
        logger.warning(
            "[HarnessStandardize] GetTestCasePageList HTTP %d: %s",
            resp.status_code, resp.text[:200],
        )
        return []

    try:
        payload = resp.json()
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "[HarnessStandardize] GetTestCasePageList JSON parse error: %s",
            exc,
        )
        return []

    data = payload.get("Data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        logger.warning(
            "[HarnessStandardize] GetTestCasePageList — unexpected Data type"
        )
        return []

    # Build a lookup: case_id -> TestCaseDetail
    detail_by_case: Dict[int, str] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        cid = item.get("Id") or item.get("id")
        if cid is None:
            continue
        try:
            cid_int = int(cid)
        except (TypeError, ValueError):
            continue
        detail = item.get("TestCaseDetail") or ""
        detail_by_case[cid_int] = detail

    for case_id in case_ids:
        detail = detail_by_case.get(case_id, "")
        if not detail:
            logger.warning(
                "[HarnessStandardize] case_id=%d — TestCaseDetail is empty, "
                "skipping (cannot standardize without action text)",
                case_id,
            )
            continue

        case_steps = _parse_test_case_detail(detail)
        if not case_steps:
            logger.warning(
                "[HarnessStandardize] case_id=%d — parsed 0 steps from "
                "TestCaseDetail (format unrecognized): %s",
                case_id, detail[:120],
            )
            continue

        for s in case_steps:
            steps.append({
                "case_id": case_id,
                "step_no": s["step_no"],
                "action": s["action"],
            })

        logger.info(
            "[HarnessStandardize] case_id=%d — loaded %d steps from "
            "TestCaseDetail",
            case_id, len(case_steps),
        )

    return steps


def _load_case_steps_from_json(cases_json_path: str) -> List[StepRef]:
    """Load case steps from generated_cases_v2.json (source-driven mode).

    Bug #15: when the DB has no cases yet (import_postprocess runs AFTER
    standardize in the 11-stage pipeline), the standardize stage can still
    run by reading cases directly from the JSON produced by Stage 5
    case_generator.

    The JSON structure is ``{"cases": [case_dict, ...]}`` where each
    case_dict has ``steps`` (list of step dicts with an ``action`` key) and
    ``case_name``. Since JSON cases have no DB case_id, a synthetic
    incrementing index starting from 1 is used.

    Args:
        cases_json_path: Path to generated_cases_v2.json.

    Returns:
        List of StepRef dicts with case_id, step_no, action. Empty when
        the file is missing, unreadable, or contains no steps.
    """
    path = Path(cases_json_path)
    if not path.exists():
        logger.warning(
            "[HarnessStandardize] cases JSON not found: %s", cases_json_path,
        )
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "[HarnessStandardize] cases JSON unreadable (%s): %s",
            cases_json_path, exc,
        )
        return []

    cases = data.get("cases", []) if isinstance(data, dict) else []
    if not isinstance(cases, list):
        return []

    steps: List[StepRef] = []
    for case_index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            continue
        case_steps = case.get("steps") or []
        if not isinstance(case_steps, list):
            continue
        for step_index, step in enumerate(case_steps, start=1):
            if not isinstance(step, dict):
                continue
            action_text = (step.get("action") or "").strip()
            if not action_text:
                continue
            steps.append({
                "case_id": case_index,
                "step_no": step_index,
                "action": action_text,
            })
    return steps


def _load_cases_from_json(cases_json_path: str) -> List[Dict[str, Any]]:
    """Load the full case list from generated_cases_v2.json (source-driven mode).

    Theme 1 (chained-file data flow): the standardize stage reads cases from
    the JSON produced by Stage 5 case_generator, standardizes each step's
    ``intent_hint`` via LLM, and returns the full case list so the caller can
    write ``generated_cases_v2_standardized.json``.

    Unlike ``_load_case_steps_from_json`` (which returns flat StepRef dicts),
    this returns the FULL case dicts so the standardized ``intent_hint`` can
    be injected back into each step and the whole case list re-serialized.

    Args:
        cases_json_path: Path to generated_cases_v2.json.

    Returns:
        The list of case dicts (each with ``steps``). Empty when the file is
        missing, unreadable, or contains no cases.
    """
    path = Path(cases_json_path)
    if not path.exists():
        logger.warning(
            "[HarnessStandardize] cases JSON not found: %s", cases_json_path,
        )
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "[HarnessStandardize] cases JSON unreadable (%s): %s",
            cases_json_path, exc,
        )
        return []

    cases = data.get("cases", []) if isinstance(data, dict) else []
    return cases if isinstance(cases, list) else []


# ── P1-A hint↔action consistency gate (close-quality-loop spec) ────────────

# Canonical IntentHint action verbs the gate knows how to reason about.
_HINT_ACTION_VERB_WHITELIST: frozenset = frozenset({
    "click", "fill", "select", "verify", "navigate", "toggle", "scroll",
    "upload", "wait", "keyboard", "clear", "hover", "drag", "submit",
})

# Ordered keyword→verb derivation rules: (verb, regex, suppressed_verbs).
# Every rule whose regex matches the lowercased action text contributes its
# verb to the derived set; verbs listed in suppressed_verbs are removed at
# the end. Rule ORDER resolves keyword ambiguity: the keyboard rule runs
# first so "press Enter key" derives {keyboard} and suppresses the {click}
# the bare "press" keyword would otherwise contribute via the click rule
# (and the {fill} that "type" would contribute).
_HINT_ACTION_DERIVATION_RULES: Tuple[Tuple[str, Any, frozenset], ...] = (
    (
        "keyboard",
        re.compile(
            r"\b(?:press|hit|type)\b[^.]{0,40}?\bkey(?:s|board)?\b"
            r"|\bkeyboard\b"
            r"|\b(?:press|hit)\s+(?:enter|tab|esc|escape|space)\b"
        ),
        frozenset({"click", "fill"}),
    ),
    (
        "navigate",
        re.compile(
            r"\b(?:navigate\s+to|go\s+to|open|visit|launch)\b"
            r"[^.]{0,60}?\b(?:menu|page|url|website|site|screen|view|form)\b"
            r"|\bnavigate\b"
        ),
        frozenset(),
    ),
    ("verify", re.compile(r"\b(?:verify|check|assert|confirm)\b"), frozenset()),
    (
        "toggle",
        re.compile(r"\b(?:toggle|switch\s+on|switch\s+off|enable|disable)\b"),
        frozenset(),
    ),
    ("scroll", re.compile(r"\bscroll(?:ing)?\b"), frozenset()),
    ("upload", re.compile(r"\bupload(?:ing)?\b"), frozenset()),
    ("wait", re.compile(r"\bwait(?:ing)?\b"), frozenset()),
    ("hover", re.compile(r"\b(?:hover|mouse\s?over)\b"), frozenset()),
    ("drag", re.compile(r"\bdrag(?:ging)?\b"), frozenset()),
    ("submit", re.compile(r"\bsubmit(?:ting)?\b"), frozenset()),
    ("clear", re.compile(r"\bclear(?:ing)?\b"), frozenset()),
    ("select", re.compile(r"\b(?:select|choose|pick)\b"), frozenset()),
    ("fill", re.compile(r"\b(?:fill|enter|type|input)\b"), frozenset()),
    ("click", re.compile(r"\b(?:click|press|tap)\b"), frozenset()),
    # Menu clicks are the suite cases' navigation phrasing ("Click header
    # menu '✅TaskBoard'") and the runtime dispatches menu_item via the
    # navigate action — without this rule G2 rejected every LLM 'navigate'
    # hint for menu steps, G4 then skipped the whole case (standardized=0
    # with 6/6 successful LLM calls, 2026-09-10).
    ("navigate", re.compile(r"\bmenu\b"), frozenset()),
)


def _derive_expected_action_verbs(action_text: str) -> set:
    """Derive the set of plausible IntentHint action verbs from action text.

    Args:
        action_text: The step's raw action text (e.g. "Click 'Save' button").

    Returns:
        Set of whitelisted verbs the action text implies. Empty when no rule
        matches (the gate cannot judge and must pass — never over-block).
    """
    if not action_text:
        return set()
    lowered = action_text.lower()
    # P-Fix-QuotedKeywordExclusion: quoted fragments are element names /
    # expected values, not verbs — 'Upload Files' triggered the upload rule
    # and rejected the LLM's correct click hint. Match on unquoted text only.
    lowered = _strip_quoted_spans(lowered)
    derived: set = set()
    suppressed: set = set()
    for verb, pattern, suppress in _HINT_ACTION_DERIVATION_RULES:
        if pattern.search(lowered):
            derived.add(verb)
            suppressed.update(suppress)
    return derived - suppressed


def _validate_hint_action_consistency(
    hint: Dict[str, Any],
    action_text: str,
) -> bool:
    """P1-A gate: can the hint's action verb be derived from the action text?

    The gate REJECTS (returns False) only when the action text yields at
    least one derivable verb AND the hint's ``action`` verb (lowercased) is
    a whitelisted verb that is NOT among them. It PASSES (returns True) when:
      - the hint has no ``action`` field (nothing to judge);
      - the hint's verb is outside the whitelist (gate vocabulary exhausted);
      - the action text yields no derivable verb (coverage hole → let the
        downstream precheck decide, never over-block).

    Args:
        hint: The LLM-generated IntentHint dict (``action`` key expected).
        action_text: The step's raw action text.

    Returns:
        True when the hint is consistent (or cannot be judged); False when
        the hint's action verb contradicts the derivable verbs.
    """
    if not isinstance(hint, dict):
        return True
    hint_action = hint.get("action")
    if not isinstance(hint_action, str) or not hint_action.strip():
        return True
    hint_verb = hint_action.strip().lower()
    if hint_verb not in _HINT_ACTION_VERB_WHITELIST:
        return True
    expected = _derive_expected_action_verbs(action_text)
    if not expected:
        return True
    return hint_verb in expected


def _coerce_positive_int(value: Any) -> Optional[int]:
    """Coerce a value to a positive int (None when missing/invalid/<=0).

    Used for step_no / case_id normalization: accepts ints, numeric strings
    ("3"), and rejects None, 0, negatives, booleans, and garbage strings.
    """
    if isinstance(value, bool):
        return None
    try:
        coerced = int(value)
    except (TypeError, ValueError):
        return None
    return coerced if coerced > 0 else None


def _effective_step_no(step: Any, position_1based: int, seen_step_nos: set) -> int:
    """P1-C: compute the stable step_no key for one step within its case.

    The raw ``step_no`` is used when it is present (>0, int-coercible) and
    not already taken by an EARLIER step of the same case. Otherwise the
    step's 1-based enumeration position within the case is used as a
    fallback key (bumped past collisions) so every step of a case is
    guaranteed a unique key.

    ``seen_step_nos`` records the returned key (mutated in place). Callers
    MUST pass a fresh set per case and iterate the case's steps in order —
    both ``_build_step_refs_from_cases`` and
    ``_inject_intent_hints_into_cases`` do this, which guarantees the two
    sides share the exact same key space (no silent hint loss/overwrite).

    Args:
        step: One entry of a case's ``steps`` list (dict expected).
        position_1based: The step's 1-based enumeration position in the case.
        seen_step_nos: Keys already claimed by earlier steps of this case.

    Returns:
        The effective step_no key (unique within the case).
    """
    raw = _coerce_positive_int(
        step.get("step_no") if isinstance(step, dict) else None,
    )
    if raw is not None and raw not in seen_step_nos:
        seen_step_nos.add(raw)
        return raw
    fallback = position_1based
    while fallback in seen_step_nos:
        fallback += 1
    seen_step_nos.add(fallback)
    if isinstance(step, dict):
        logger.warning(
            "[StepNoFallback] case step position=%d step_no=%s (%s) — "
            "using fallback step_no=%d",
            position_1based, step.get("step_no"),
            "missing" if raw is None else "duplicate within case",
            fallback,
        )
    return fallback


def _build_step_refs_from_cases(cases: List[Dict[str, Any]]) -> List[StepRef]:
    """Build a StepRef list from full case dicts (source-driven mode).

    Each StepRef uses a 1-based ``case_id`` (the case's position in the list)
    and the step's effective ``step_no`` key: the raw ``step_no`` when it is
    present (>0) and unique within the case, otherwise the step's 1-based
    enumeration position (P1-C stable fallback — see ``_effective_step_no``).
    Steps with empty action text are skipped from the refs but still consume
    their enumeration position so the key space matches
    ``_inject_intent_hints_into_cases``.

    Args:
        cases: Full case dicts (each with a ``steps`` list).

    Returns:
        List of StepRef dicts with case_id, step_no, action.
    """
    steps: List[StepRef] = []
    for case_index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            continue
        case_steps = case.get("steps") or []
        if not isinstance(case_steps, list):
            continue
        seen_step_nos: set = set()
        for position_1based, step in enumerate(case_steps, start=1):
            step_no = _effective_step_no(step, position_1based, seen_step_nos)
            if not isinstance(step, dict):
                continue
            action_text = (step.get("action") or "").strip()
            if not action_text:
                continue
            steps.append({
                "case_id": case_index,
                "step_no": step_no,
                "action": action_text,
            })
    return steps


def _restore_structured_verify_fields(
    original_hint: Any,
    standardized_hint: Dict[str, Any],
) -> Dict[str, Any]:
    """S5g-FixC: restore verify-assertion structure lost by LLM flattening.

    Scenario templates emit STRUCTURED verify hints — a nested
    ``target.type`` (e.g. 'toast') plus an ``assertion`` block
    (``{"operator": "visible", "expected": false}``). The LLM standardize
    stage flattens every hint to target_type/label, and for
    toast/disappears/disabled/row_count assertions the flattened form loses
    the assertion routing: the verify engine then sees
    ``target_type="text", label=""`` and fails with "Text verify requires
    non-empty expected text" (S5g evidence 2026-09-05: 6 P19-Edit cases).

    Restore the structured fields onto the standardized hint when they are
    MISSING there but present in the original:
      - top-level ``assertion`` dict (visible/disappears/disabled/row_count)
      - nested ``target`` dict with a ``type`` (normalize_verify_intent
        prefers nested target.type over flat target_type, verify_intent.py
        L1297 — so restoring it re-routes toast/table verifies correctly)

    The standardized flat fields (context/label/value) are kept for UI
    display; only LOST structure is re-added. Returns the hint unchanged
    when the original carries no structured verify data (e.g. flat
    click/fill hints — zero behavior change).
    """
    if not isinstance(original_hint, dict) or not isinstance(standardized_hint, dict):
        return standardized_hint
    # Assertion semantics only exist on verify steps.
    if str(original_hint.get("action") or "").strip().lower() != "verify":
        return standardized_hint
    orig_target = original_hint.get("target")
    orig_assertion = original_hint.get("assertion")
    has_structured_target = (
        isinstance(orig_target, dict) and bool(orig_target.get("type"))
    )
    if not isinstance(orig_assertion, dict) and not has_structured_target:
        return standardized_hint  # flat original hint — nothing to restore
    restored = dict(standardized_hint)
    if (
        isinstance(orig_assertion, dict)
        and not isinstance(restored.get("assertion"), dict)
    ):
        restored["assertion"] = dict(orig_assertion)
    if has_structured_target and not isinstance(restored.get("target"), dict):
        restored["target"] = dict(orig_target)
    if restored != standardized_hint:
        logger.info(
            "[BatchStandardizer] restored structured verify fields lost by "
            "standardization (target.type=%s assertion.operator=%s)",
            (restored.get("target") or {}).get("type", ""),
            (restored.get("assertion") or {}).get("operator", ""),
        )
    return restored


def _inject_intent_hints_into_cases(
    cases: List[Dict[str, Any]],
    intent_hints: Dict[Tuple[int, int], Dict[str, Any]],
) -> Tuple[int, int]:
    """Inject standardized intent_hints back into case steps (source-driven mode).

    ``intent_hints`` is keyed by ``(case_id, step_no)`` where ``case_id`` is
    the 1-based case index and ``step_no`` the effective step key produced
    by ``_build_step_refs_from_cases`` (same ``_effective_step_no`` fallback
    — P1-C). Before replacing a step's ``intent_hint``, the P1-A consistency
    gate (``_validate_hint_action_consistency``) verifies that the hint's
    action verb is derivable from the step's action text; rejected hints are
    dropped and the step keeps its ORIGINAL ``intent_hint``. Steps not
    present in ``intent_hints`` (e.g. failed standardize) also keep their
    original ``intent_hint``.

    Args:
        cases: Full case dicts (mutated in place).
        intent_hints: Dict mapping (case_id, step_no) → IntentHint dict.

    Returns:
        Tuple of ``(injected, rejected)``: the number of steps that received
        a new ``intent_hint`` and the number of hints rejected by the
        consistency gate.
    """
    injected = 0
    rejected = 0
    # Effective step_no keys per case (computed once per case, deterministically).
    effective_by_case: Dict[int, List[int]] = {}
    for (case_id, step_no), hint in intent_hints.items():
        if not 1 <= case_id <= len(cases):
            continue
        case = cases[case_id - 1]
        if not isinstance(case, dict):
            continue
        case_steps = case.get("steps") or []
        if not isinstance(case_steps, list):
            continue
        if case_id not in effective_by_case:
            seen_step_nos: set = set()
            effective_by_case[case_id] = [
                _effective_step_no(step, position_1based, seen_step_nos)
                for position_1based, step in enumerate(case_steps, start=1)
            ]
        for step, effective_no in zip(case_steps, effective_by_case[case_id]):
            if not isinstance(step, dict):
                continue
            if effective_no != step_no:
                continue
            action_text = (step.get("action") or "").strip()
            if not _validate_hint_action_consistency(hint, action_text):
                rejected += 1
                logger.warning(
                    "[HintConsistencyGate] REJECTED case_id=%s step_no=%s "
                    "hint_action=%s action_text=%s",
                    case_id, step_no,
                    hint.get("action") if isinstance(hint, dict) else hint,
                    action_text,
                )
                break
            # S5g-FixC (2026-09-05): when the original hint carries structured
            # verify data (nested target.type / assertion block) that the LLM
            # flattening lost, restore it onto the standardized hint so the
            # verify engine still routes toast/table/disabled assertions.
            step["intent_hint"] = _restore_structured_verify_fields(
                step.get("intent_hint"), hint,
            )
            injected += 1
            break
    return injected, rejected


def _reconstruct_action_text(entry: Dict[str, Any]) -> str:
    """Reconstruct a reasonable action text from an IntentHintEntry.

    The IntentHintEntry stores:
      - ``Action``: canonical verb (e.g., "click")
      - ``Target``: the intent_hint dict (has type, label, value, etc.)

    For re-standardization, we reconstruct a pseudo action text that gives
    the LLM enough context to regenerate the IntentHint. When the Target
    has a label, we build "<verb> '<label>' <type>"; otherwise we fall
    back to "<verb> <type>" or just "<verb>".
    """
    action_verb = (entry.get("Action") or entry.get("action") or "").strip()
    if not action_verb:
        return ""

    target = entry.get("Target") or entry.get("target")
    if not isinstance(target, dict):
        # When Target is null, the backend API (Task 12.1) synthesized
        # this entry from TestStepComplete: the Action field holds the
        # FULL action text (e.g., "Click 'Login' button"), NOT a
        # canonical verb. Return it as-is so the LLM can re-standardize
        # from the full text. _load_case_steps_from_api logs how many
        # entries hit this synthesized path per case.
        return action_verb

    # Extract label from nested or flat shape.
    label = ""
    sem = target.get("semantic_locator")
    if isinstance(sem, dict):
        label = sem.get("label") or sem.get("text") or ""
    if not label:
        label = target.get("label") or target.get("text") or ""
    # P-Fix-NestedTargetPromotion (2026-09-10): some legacy DB hints carry a
    # doubly-nested shape {"target": {"type": "text", "label": "X"}} where
    # the flat readers above find nothing. Fall back to the inner dict so
    # reconstruction yields "verify 'X' text" instead of a bare verb.
    if not label and isinstance(target.get("target"), dict):
        inner = target["target"]
        label = inner.get("label") or inner.get("text") or ""
    if not label and isinstance(sem, dict) and isinstance(sem.get("target"), dict):
        inner = sem["target"]
        label = inner.get("label") or inner.get("text") or ""

    # Extract target type.
    target_type = target.get("type") or target.get("target_type") or ""
    if not target_type and isinstance(target.get("target"), dict):
        target_type = (
            target["target"].get("type") or target["target"].get("target_type") or ""
        )

    # Extract value (for fill/select steps).
    value = ""
    if isinstance(sem, dict):
        value = target.get("value") or sem.get("value") or ""
    else:
        value = target.get("value") or ""

    # Build action text.
    #
    # P-Fix-WallVerifySemantics (2026-09-10): verify hints carry polarity and
    # marker tokens that the generic "verify '<label>' <type>" template
    # DESTROYS — verify_runtime re-parses the step action text at runtime
    # (P-DefSed contract), so a negative row-absence hint persisted as
    # "verify 'AutoTest-*' row" executes as a POSITIVE visibility check and
    # fails exactly when the wall held (task9b P10 sign inversion), and a
    # table row-survival hint degraded to "verify 'table' table" loses the
    # marker entirely (task9b P3 mangling). Reconstruct the executable wall
    # forms explicitly:
    #   expected=False + row/table/cell → "verify no row containing '<X>'
    #   appears in the table" (absence vacuously passes — verify_runtime
    #   _neg_sem form);
    #   table + value token → "verify the table shows at least 1 row
    #   containing '<X>'" (row_count gte_1 form, fix2 P3 delete wall).
    expected = target.get("expected")
    if action_verb == "verify" and expected is False:
        marker = label or value
        if marker and target_type in ("row", "table", "cell"):
            return f"verify no row containing '{marker}' appears in the table"
        if marker:
            suffix = f" {target_type}" if target_type else ""
            return f"verify '{marker}'{suffix} is not visible"
    if (
        action_verb == "verify"
        and target_type == "table"
        and value
        and expected is not False
        and (not label or label.strip().lower() == "table" or label == value)
    ):
        return f"verify the table shows at least 1 row containing '{value}'"

    parts = [action_verb]
    if label:
        parts.append(f"'{label}'")
    if target_type and target_type != action_verb:
        parts.append(target_type)
    if value and action_verb in ("fill", "select", "upload"):
        parts.append(f"with value '{value}'")

    return " ".join(parts)


def _build_tsc_from_intent_hints(
    case_id: int,
    intent_hints_entries: List[Dict[str, Any]],
) -> str:
    """Build a Base64-encoded TestStepComplete JSON from standardized IntentHints.

    Spec: unify-harness-update-flow-and-promote-intenthint (Task 4).

    The TestStepComplete JSON produced by the harness standardize stage is now
    an EXECUTION SKELETON only: each step carries just enough to drive the
    orchestrator (``step_no`` + ``action`` + empty ``expectation``). The full
    IntentHint dict is NO LONGER embedded in TestStepComplete — it lives
    exclusively in the ``TestCaseEntity.IntentHints`` column (persisted by
    ``_persist_to_db`` via POST /TestCase/UpdateIntentHints). This avoids the
    previous dual-source ambiguity where IntentHint could be read from either
    TestStepComplete.intent_hint (legacy_file) or the IntentHints column (db).

    Output format:

        base64({"steps": [
            {"step_no": 1, "action": "...", "expectation": ""},
            ...
        ], "source": "harness_standardize"})

    Args:
        case_id: Case ID (used only for logging on empty input).
        intent_hints_entries: List of IntentHint entries for this case. Each
            entry has ``StepNo``, ``Action``, ``Target`` (the full IntentHint
            dict, no longer copied into the step), ``LlmFallbackEligible``,
            ``Source``.

    Returns:
        Base64-encoded JSON string. Returns an empty-steps payload when the
        input list is empty so the backend still receives a well-formed JSON.
    """
    steps_out: List[Dict[str, Any]] = []
    for entry in intent_hints_entries:
        # P-Fix-TscActionText: reconstruct full action text from IntentHint
        # fields (verb + label + type + value) instead of using only the
        # canonical verb. Previously action was just "select"/"click"/"verify",
        # making the Test Step column unreadable in Run/Edit View.
        # _reconstruct_action_text builds "click 'Login' button" from the
        # IntentHint Target dict, preserving full context for the UI.
        action_text = _reconstruct_action_text(entry)
        if not action_text:
            # Fallback to raw Action field when reconstruction returns empty
            action_text = entry.get("Action", "")
        step_dict: Dict[str, Any] = {
            "step_no": entry.get("StepNo", 1),
            "action": action_text,
            # Harness standardize stage does not generate expectations; leave
            # blank so the orchestrator does not assert a stale expectation.
            "expectation": "",
        }
        steps_out.append(step_dict)

    payload = {"steps": steps_out, "source": "harness_standardize"}
    raw_json = json.dumps(payload, ensure_ascii=False)
    return base64.b64encode(raw_json.encode("utf-8")).decode("ascii")


def _resolve_conn_str(conn_str: str) -> str:
    """P-Fix-ConnStrFallback (2026-09-11): resolve an empty dispatcher-passed
    conn_str from case_importer.DEFAULT_CONN_STR.

    The dispatcher chain passes conn_str="" (batch_standardize_cases keeps
    it "unused" for API compatibility), but the operator shell / API parent
    process usually HAS HARNESS_DB_CONN_STR set — DEFAULT_CONN_STR resolves
    the same env var. Without this fallback the TSC persist degraded to
    _build_tsc_from_intent_hints, whose skeleton texts lose the verify
    semantics ("verify toast", empty expectation) — task9d P10 evidence.
    """
    if conn_str:
        return conn_str
    try:
        from semantic_harness._90_pipeline.case_importer import (
            DEFAULT_CONN_STR as fallback,
        )
    except ImportError:
        return ""
    return fallback or ""


def _strip_intent_hint_from_tsc(
    case_id: int,
    conn_str: str,
) -> Optional[str]:
    """Load the original TestStepComplete from DB, remove the ``intent_hint``
    field from each step, and return the re-encoded base64 JSON.

    P-Fix-TscPreserveFields (2026-08-21):
    ``_build_tsc_from_intent_hints`` rebuilds TSC from IntentHints entries
    (which only carry step_no + action + target). This LOSES the original
    TSC's ``parameter``, ``contractType``, ``expectation``, ``originalValue``
    fields — all of which are required by the orchestrator at execution time.

    Correct behavior: preserve the original TSC step skeleton intact, and
    ONLY remove the ``intent_hint`` field (since IntentHint now lives in the
    dedicated ``IntentHints`` column per the promote-IntentHint spec).

    This function:
      1. Connects to DB (via pymssql/pyodbc — reuses case_importer._get_connection).
      2. SELECT TestStepComplete FROM TestCaseEntity WHERE Id = case_id.
      3. Base64-decode → JSON parse → remove ``intent_hint`` from each step.
      4. Re-encode → return base64 string.

    Args:
        case_id: TestCaseEntity.Id.
        conn_str: DB connection string (HARNESS_DB_CONN_STR).

    Returns:
        Base64-encoded TSC JSON with intent_hint removed, or None when:
          - conn_str is empty (cannot query DB)
          - case not found
          - TSC is empty/invalid
          - DB connection fails (logged as warning, non-fatal)
    """
    conn_str = _resolve_conn_str(conn_str)
    if not conn_str:
        logger.warning(
            "[HarnessStandardize] case_id=%d — conn_str empty and "
            "HARNESS_DB_CONN_STR unset, cannot load original TSC "
            "(will fall back to _build_tsc_from_intent_hints)",
            case_id,
        )
        return None

    try:
        from semantic_harness._90_pipeline.case_importer import _get_connection
    except ImportError:
        logger.warning(
            "[HarnessStandardize] case_id=%d — cannot import _get_connection",
            case_id,
        )
        return None

    try:
        conn = _get_connection(conn_str)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT TestStepComplete FROM TestCaseEntity WHERE Id = %s",
            (case_id,),
        )
        row = cursor.fetchone()
        conn.close()
    except Exception as exc:
        logger.warning(
            "[HarnessStandardize] case_id=%d — DB query failed: %s",
            case_id, exc,
        )
        return None

    if not row or not row[0]:
        logger.warning(
            "[HarnessStandardize] case_id=%d — original TSC is empty",
            case_id,
        )
        return None

    raw_tsc = row[0]
    if not isinstance(raw_tsc, str):
        raw_tsc = str(raw_tsc)

    # Decode base64 → JSON
    try:
        decoded = base64.b64decode(raw_tsc).decode("utf-8")
        obj = json.loads(decoded)
    except Exception as exc:
        logger.warning(
            "[HarnessStandardize] case_id=%d — TSC decode failed: %s",
            case_id, exc,
        )
        return None

    steps = obj.get("steps") if isinstance(obj, dict) else None
    if not isinstance(steps, list) or not steps:
        logger.warning(
            "[HarnessStandardize] case_id=%d — TSC has no steps",
            case_id,
        )
        return None

    # Remove intent_hint from each step (preserve all other fields).
    removed_count = 0
    for step in steps:
        if isinstance(step, dict) and "intent_hint" in step:
            del step["intent_hint"]
            removed_count += 1

    # Update source to mark standardize pass.
    if isinstance(obj, dict):
        obj["source"] = "harness_standardize"

    raw_json = json.dumps(obj, ensure_ascii=False)
    encoded = base64.b64encode(raw_json.encode("utf-8")).decode("ascii")

    logger.info(
        "[HarnessStandardize] case_id=%d — stripped intent_hint from %d/%d "
        "steps, preserved %d field keys per step (TSC length %d→%d)",
        case_id, removed_count, len(steps),
        len(steps[0]) if steps and isinstance(steps[0], dict) else 0,
        len(raw_tsc), len(encoded),
    )
    return encoded


# P-Fix-HintMergeOnReStandardize (2026-09-05): generation-time semantic
# fields that live in the IntentHints column but CANNOT be recovered from
# TestCaseDetail NL text. When the incremental re-standardize pass rebuilds
# hints from NL text, these fields must be carried over from the existing
# DB entries instead of being silently dropped.
_PROTECTED_HINT_KEYS = (
    "assertion",            # verify semantics: {"operator": "disappears", "expected": false}
    "target",               # nested target dict (toast/table routing)
    "container_anchor",     # recorded container scoping for inline rows
    "semantic_locator",     # recorded locator data
    "dna_id",               # DNA handshake id (step-1 project_selector etc.)
    "dna_params",
    "fallback_ead_alias",
    "project",
    "nl_tools_registry",
    "llm_fallback_eligible",
)


def _load_existing_hints_from_api(
    case_ids: List[int],
    api_base: str,
) -> Dict[int, Dict[int, Dict[str, Any]]]:
    """Load existing IntentHints column entries from DB (merge-protection source).

    Uses ``GET /TestCase/GetIntentHints?caseId=...`` (the same endpoint the
    orchestrator reads at runtime). Returns a dict mapping case_id →
    {step_no → IntentHintEntry dict}. Missing cases / API failures yield no
    entry for that case (merge then degrades to "no existing data" — the
    pre-merge behavior).
    """
    existing: Dict[int, Dict[int, Dict[str, Any]]] = {}
    if not api_base or not REQUESTS_AVAILABLE or not case_ids:
        return existing
    url = f"{api_base.rstrip('/')}/TestCase/GetIntentHints"
    auth_headers = _get_backend_auth_headers(api_base)
    for case_id in case_ids:
        try:
            resp = requests.get(
                url, params={"caseId": case_id},
                headers=auth_headers, timeout=15,
            )
        except requests.RequestException as exc:
            logger.warning(
                "[HarnessStandardize] case_id=%d — GetIntentHints failed: %s",
                case_id, exc,
            )
            continue
        if resp.status_code != 200:
            continue
        try:
            payload = resp.json()
        except ValueError:
            continue
        entries = payload.get("Data") if isinstance(payload, dict) else payload
        if not isinstance(entries, list):
            continue
        by_step: Dict[int, Dict[str, Any]] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                step_no = int(entry.get("StepNo") or 0)
            except (TypeError, ValueError):
                continue
            if step_no > 0:
                by_step[step_no] = entry
        if by_step:
            existing[case_id] = by_step
    return existing


def _merge_hint_with_existing(
    new_hint: Dict[str, Any],
    existing_entry: Any,
) -> Dict[str, Any]:
    """Merge generation-time semantic fields from an existing DB hint entry.

    The IntentHints column is written by case_importer at import time with
    FULL generation semantics (assertion.expected, container_anchor, dna_id,
    ...). The incremental re-standardize pass rebuilds hints from TestCaseDetail
    NL text only — a strictly lossier source. This merge makes the NEW
    (standardized) hint the base and restores protected fields that the LLM
    flattened away, mirroring what _restore_structured_verify_fields does in
    source-driven mode.

    Staleness guard: when the canonical verb changed (existing Action vs new
    action), the step was edited — stale generation-time fields must NOT
    survive, so the new hint is returned untouched.
    """
    if not isinstance(new_hint, dict) or not isinstance(existing_entry, dict):
        return new_hint
    existing_target = (
        existing_entry.get("Target")
        if isinstance(existing_entry.get("Target"), dict)
        else existing_entry.get("target")
    )
    if not isinstance(existing_target, dict) or not existing_target:
        return new_hint

    # Staleness guard: verb mismatch means the step itself changed.
    old_action = str(
        existing_entry.get("Action") or existing_target.get("action") or ""
    ).strip().lower()
    new_action = str(new_hint.get("action") or "").strip().lower()
    if old_action and new_action and old_action != new_action:
        logger.info(
            "[BatchStandardizer] step verb changed '%s'→'%s' — skipping "
            "merge (stale generation-time fields dropped intentionally)",
            old_action, new_action,
        )
        return new_hint

    # Verify steps: restore structured assertion/target lost by LLM flattening
    # (same protection the source-driven pipeline applies at injection time).
    merged = _restore_structured_verify_fields(existing_target, new_hint)

    carried: List[str] = []
    for key in _PROTECTED_HINT_KEYS:
        if key in merged:
            continue
        if key in existing_target:
            val = existing_target[key]
            if val is not None and val != "" and val != {}:
                merged[key] = val
                carried.append(key)
    if carried:
        logger.info(
            "[BatchStandardizer] carried over generation-time fields from "
            "existing IntentHints: %s",
            ", ".join(carried),
        )
    return merged


_MANUAL_EDIT_SOURCE = "manual_edit"
_LABEL_TOKEN_RE = re.compile(r"[a-z0-9]+")
_QUOTED_TEXT_RE = re.compile(r"[\"'\u201c\u201d\u2018\u2019]([^\"'\u201c\u201d\u2018\u2019]+)[\"'\u201c\u201d\u2018\u2019]")
_MIN_LABEL_TOKEN_OVERLAP = 0.5


def _existing_entry_label(entry: Dict[str, Any]) -> str:
    target = entry.get("Target") if isinstance(entry.get("Target"), dict) else {}
    label = target.get("label")
    if not (isinstance(label, str) and label.strip()):
        semantic = target.get("semantic_locator")
        label = semantic.get("label") if isinstance(semantic, dict) else ""
    return label.strip() if isinstance(label, str) else ""


def _existing_entry_matches_action(entry: Dict[str, Any], action_text: str) -> bool:
    """Whether an existing DB hint still describes the step's current action text.

    Unknown action text or an empty label (target-less actions such as back)
    count as a match. Otherwise the label must appear in the action text, a
    quoted phrase of the action must appear in the label, or at least half of
    the label's tokens must occur in the action text.
    """
    label = _existing_entry_label(entry).casefold()
    action = (action_text or "").casefold()
    if not label or not action.strip():
        return True
    if label in action:
        return True
    if any(q.strip() and q.strip() in label for q in _QUOTED_TEXT_RE.findall(action)):
        return True
    label_tokens = set(_LABEL_TOKEN_RE.findall(label))
    if not label_tokens:
        return False
    overlap = label_tokens & set(_LABEL_TOKEN_RE.findall(action))
    return len(overlap) / len(label_tokens) >= _MIN_LABEL_TOKEN_OVERLAP


def _gate_incremental_hints(
    steps: List[StepRef],
    intent_hints: Dict[Tuple[int, int], Dict[str, Any]],
    existing_hints: Dict[int, Dict[int, Dict[str, Any]]],
    case_ids: List[int],
) -> Tuple[Dict[Tuple[int, int], Dict[str, Any]], List[int], Dict[str, int]]:
    """P0-IncrementalStandardizeGates (2026-09-09): quality gates for the
    incremental (--case-id) standardize path.

    The source-driven mode applies the P1-A hint↔action consistency gate at
    injection time (``_inject_intent_hints_into_cases``), but the incremental
    path persisted LLM output VERBATIM. Worse, the
    ``_merge_hint_with_existing`` staleness guard AMPLIFIED corruption: a
    garbage verb like ``"error"`` differs from the existing verb, so the merge
    was skipped and the corrupted hint won. Evidence (wave batch 16b36930):
    P27 cases lost the fill+search step; TaskBoard P19 assertion payloads
    became the literal string ``"error"``.

    Gates (conservative — the existing DB column is always the fallback):

      G1 phantom-step:  hint at a step_no that does not exist in the parsed
        TestCaseDetail steps → dropped (hallucinated/renumbered step).
      G2 consistency:   P1-A gate (``_validate_hint_action_consistency``)
        against the step's action text → dropped step keeps its existing DB
        entry via the partial-failure carry-over in ``_persist_to_db``.
      G3 corruption:    hint's action verb is outside the whitelist while the
        existing entry's verb is whitelisted → corruption, dropped (the
        whitelist-blind spot of G2 is judged against existing evidence here).
      G4 step coverage: after G1-G3, when the case HAS existing DB entries
        and some parsed step would end up with NEITHER a new hint NOR an
        existing entry, the whole case is excluded from persistence (the DB
        column must never gain or lose step coverage). When the case has NO
        existing entries (fresh import), partial hints are kept best-effort —
        dropping them would leave the executor with nothing at all.

    Content-level merges (two steps fused into one hint whose verb is still
    consistent) are NOT detectable here; G4 only guarantees structural step
    coverage, and the merge-protection in ``_merge_hint_with_existing``
    restores lost structured fields.

    Args:
        steps: StepRefs loaded from TestCaseDetail (the structural source of
            truth): ``{case_id, step_no, action}``.
        intent_hints: LLM output keyed by (case_id, step_no).
        existing_hints: DB column snapshot from ``_load_existing_hints_from_api``.
        case_ids: Cases requested for standardization.

    Returns:
        ``(gated_hints, gated_case_ids, stats)`` — the filtered hint dict, the
        cases that may be persisted, and per-gate rejection counters
        (``hint_gate_rejected``, ``unknown_step_dropped``,
        ``corrupted_action_dropped``, ``cases_step_count_guarded``).
    """
    stats = {
        "hint_gate_rejected": 0,
        "unknown_step_dropped": 0,
        "corrupted_action_dropped": 0,
        "cases_step_count_guarded": 0,
    }

    # Structural source of truth per case: step_no → action text.
    parsed: Dict[int, Dict[int, str]] = {}
    for s in steps:
        try:
            cid = int(s.get("case_id"))
            sno = int(s.get("step_no"))
        except (TypeError, ValueError):
            continue
        parsed.setdefault(cid, {})[sno] = (s.get("action") or "").strip()

    new_by_case: Dict[int, Dict[int, Dict[str, Any]]] = {}
    for (case_id, step_no), hint in intent_hints.items():
        new_by_case.setdefault(case_id, {})[step_no] = hint

    gated_hints: Dict[Tuple[int, int], Dict[str, Any]] = {}
    gated_case_ids: List[int] = []
    for case_id in case_ids:
        case_parsed = parsed.get(case_id)
        case_new = new_by_case.get(case_id, {})
        if case_parsed is None:
            # Steps failed to load for this case (empty TestCaseDetail etc.)
            # — nothing to judge; keep current behavior (the carry-over in
            # _persist_to_db preserves the column).
            gated_case_ids.append(case_id)
            for step_no, hint in case_new.items():
                gated_hints[(case_id, step_no)] = hint
            continue
        case_existing = existing_hints.get(case_id, {})

        kept: Dict[int, Dict[str, Any]] = {}
        for step_no, hint in case_new.items():
            # G1 — phantom step.
            if step_no not in case_parsed:
                stats["unknown_step_dropped"] += 1
                logger.warning(
                    "[IncrementalHintGate] DROPPED case_id=%s step_no=%s — "
                    "phantom step (not in TestCaseDetail)",
                    case_id, step_no,
                )
                continue
            # G2 — P1-A hint↔action consistency.
            if not _validate_hint_action_consistency(hint, case_parsed[step_no]):
                stats["hint_gate_rejected"] += 1
                logger.warning(
                    "[IncrementalHintGate] DROPPED case_id=%s step_no=%s — "
                    "hint action %r not derivable from action text %r",
                    case_id, step_no,
                    hint.get("action") if isinstance(hint, dict) else hint,
                    case_parsed[step_no],
                )
                continue
            # G3 — verb corruption judged against existing evidence.
            new_action = (
                str(hint.get("action") or "").strip().lower()
                if isinstance(hint, dict) else ""
            )
            existing_entry = case_existing.get(step_no)
            existing_action = ""
            if isinstance(existing_entry, dict):
                existing_target = (
                    existing_entry.get("Target")
                    if isinstance(existing_entry.get("Target"), dict)
                    else existing_entry.get("target")
                )
                existing_action = str(
                    existing_entry.get("Action")
                    or (
                        existing_target.get("action")
                        if isinstance(existing_target, dict) else ""
                    )
                    or ""
                ).strip().lower()
            if (
                new_action
                and new_action not in _HINT_ACTION_VERB_WHITELIST
                and existing_action in _HINT_ACTION_VERB_WHITELIST
            ):
                stats["corrupted_action_dropped"] += 1
                logger.warning(
                    "[IncrementalHintGate] DROPPED case_id=%s step_no=%s — "
                    "corrupted verb %r (existing entry verb %r is canonical)",
                    case_id, step_no, new_action, existing_action,
                )
                continue
            kept[step_no] = hint

        # G4 — structural step coverage (only when there is existing data to
        # destroy; fresh cases keep partial hints best-effort).
        uncovered = [
            step_no for step_no in case_parsed
            if step_no not in kept and step_no not in case_existing
        ]
        if uncovered and case_existing:
            stats["cases_step_count_guarded"] += 1
            logger.warning(
                "[IncrementalHintGate] SKIPPED case_id=%s — %d parsed step(s) "
                "would lose coverage (missing=%s); existing DB column "
                "preserved untouched",
                case_id, len(uncovered), uncovered,
            )
            continue

        gated_case_ids.append(case_id)
        for step_no, hint in kept.items():
            gated_hints[(case_id, step_no)] = hint

    return gated_hints, gated_case_ids, stats


# ── {timestamp} single-resolution per case (P-Fix-TimestampSkew, 2026-09-10) ─
# Task 9b evidence: the privileged twins kept the raw "{timestamp}" template;
# the runtime resolves each occurrence independently (C# BuiltinVariableManager
# = Unix seconds at use time), so a fill step filled "updated_1789039600" and
# the verify step looked for "updated_1789039601" — a 1s skew that can never
# match (13 deterministic P2 failures). The wall rewrite accidentally fixed
# this by reusing one concrete marker string. Fix: when persisting a case's
# hints, resolve EVERY {timestamp} occurrence in that case to ONE value, and
# prefer an already-concrete marker carried in the case's existing entries so
# a partial re-standardize cannot re-skew fill vs verify.
_CONCRETE_MARKER_PAT = re.compile(r"(?<![0-9])1[7-9][0-9]{8}(?![0-9])")


def _replace_timestamp_in_object(obj: Any, resolved: str) -> bool:
    """Replace every ``{timestamp}`` in strings nested in obj (in place).

    Returns True when at least one occurrence was replaced.
    """
    replaced = False
    if isinstance(obj, dict):
        for key, val in obj.items():
            if isinstance(val, str) and "{timestamp}" in val:
                obj[key] = val.replace("{timestamp}", resolved)
                replaced = True
            else:
                replaced = _replace_timestamp_in_object(val, resolved) or replaced
    elif isinstance(obj, list):
        for idx, val in enumerate(obj):
            if isinstance(val, str) and "{timestamp}" in val:
                obj[idx] = val.replace("{timestamp}", resolved)
                replaced = True
            else:
                replaced = _replace_timestamp_in_object(val, resolved) or replaced
    return replaced


def _resolve_case_timestamps(entries: List[Dict[str, Any]]) -> None:
    """Resolve all ``{timestamp}`` placeholders of ONE case to ONE value.

    Applied to the case's IntentHintEntry list (Target dicts) right before
    persistence; the TestStepComplete texts are rebuilt from the same hints,
    so fill values and verify markers always share one concrete timestamp.
    """
    targets = [e.get("Target") for e in entries if isinstance(e.get("Target"), dict)]
    if not any(
        "{timestamp}" in json.dumps(t, ensure_ascii=False) for t in targets
    ):
        return
    # Prefer an already-concrete marker from carried/existing entries (Unix
    # seconds shape 1[7-9]xxxxxxxx) — re-standardizing a partially carried
    # case must keep the fill/verify pair on the SAME marker.
    resolved: Optional[str] = None
    for t in targets:
        for match in _CONCRETE_MARKER_PAT.findall(json.dumps(t, ensure_ascii=False)):
            resolved = match  # max not needed: any carried marker beats a fresh one
            break
        if resolved:
            break
    if not resolved:
        resolved = str(int(time.time()))
    for t in targets:
        _replace_timestamp_in_object(t, resolved)
    logger.info(
        "[HarnessStandardize] resolved case {timestamp} placeholders to a "
        "single value=%s (fill/verify marker consistency)",
        resolved,
    )


def _stamp_standardizer_version(
    by_case: Dict[int, List[Dict[str, Any]]],
) -> int:
    """P-Fix-StandardizerVersionGate (2026-09-11): stamp the CURRENT
    STANDARDIZER_VERSION into every entry's Target dict.

    Returns the number of stamped entries (Targets that are not dicts —
    e.g. a carried entry whose Target was None — are skipped and NOT
    counted; the runtime version gate ignores entries without a stamp).
    """
    stamped = 0
    for entries in by_case.values():
        for entry in entries:
            target = entry.get("Target")
            if isinstance(target, dict):
                target["standardizer_version"] = STANDARDIZER_VERSION
                stamped += 1
    return stamped


def _persist_to_db(
    case_ids: List[int],
    intent_hints: Dict[Tuple[int, int], Dict[str, Any]],
    api_base: str,
    conn_str: str = "",
    project: Optional[str] = None,
    existing_hints: Optional[Dict[int, Dict[int, Dict[str, Any]]]] = None,
    step_actions: Optional[Dict[Tuple[int, int], str]] = None,
    platform: str = "web",
) -> Dict[str, int]:
    """Persist standardized IntentHints + TestStepComplete to DB (unified).

    Spec: unify-harness-update-flow-and-promote-intenthint (Task 1).

    Replaces the former ``_persist_intent_hints_to_api``. This is the SINGLE
    owner of IntentHints + TestStepComplete DB persistence in the harness
    standardize stage. For each case_id it:

      1. Groups intent_hints by case_id and builds the IntentHintEntry list
         (sorted by StepNo).
      2. Calls ``POST /TestCase/UpdateIntentHints?caseId=...`` to persist the
         IntentHints column (direct SQL endpoint — bypasses SaveForm
         optimistic lock).
      3. Rebuilds TestStepComplete via ``_build_tsc_from_intent_hints`` (an
         execution skeleton WITHOUT the intent_hint field — Task 4) and calls
         ``POST /TestCase/UpdateTestStepComplete?caseId=...`` (also direct
         SQL endpoint).

    The empty-result guard that used to live here (``if not entries: continue``)
    has been REMOVED — the source-level guard in ``batch_standardize_cases``
    (Task 3) now skips persistence entirely when the LLM produces zero
    entries, so this function assumes non-empty input (defensive assert only).

    Args:
        case_ids: List of case IDs that were processed. Each must have at
            least one entry in ``intent_hints`` (caller-enforced guard).
        intent_hints: Dict mapping (case_id, step_no) → IntentHint dict.
            Assumed non-empty (source-level guard in batch_standardize_cases
            skips the call when LLM produced zero entries).
        api_base: Backend API base URL.
        existing_hints: Optional pre-loaded DB column snapshot (P0
            IncrementalStandardizeGates: the incremental gate fetches it once
            and shares the same snapshot with ``_gate_incremental_hints`` —
            avoids a double fetch and keeps both sides consistent). When
            None, it is loaded here as before.

    Returns:
        Dict ``{"intent_hints_persisted": N, "tsc_persisted": M}`` where N is
        the number of cases whose IntentHints column was updated and M is the
        number of cases whose TestStepComplete was updated.
    """
    counts = {"intent_hints_persisted": 0, "tsc_persisted": 0}

    if not api_base:
        logger.warning(
            "[HarnessStandardize] no backend_api_url — cannot persist "
            "(results will be lost)"
        )
        return counts

    if not REQUESTS_AVAILABLE:
        logger.warning(
            "[HarnessStandardize] requests not installed — cannot persist "
            "to DB"
        )
        return counts

    # Defensive assert: the source-level guard (Task 3) should have already
    # skipped when intent_hints is empty. If we ever get here with empty input,
    # bail out rather than overwriting existing DB rows with empty data.
    if not intent_hints:
        logger.warning(
            "[HarnessStandardize] _persist_to_db called with empty "
            "intent_hints — skipping (source-level guard should prevent this)"
        )
        return counts

    # Group IntentHints by case_id (same shape as the former
    # _persist_intent_hints_to_api grouping logic).
    #
    # P-Fix-HintMergeOnReStandardize (2026-09-05): the incremental
    # re-standardize pass rebuilds hints from TestCaseDetail NL text only —
    # a strictly lossier source than the generation-time hints the importer
    # wrote to this column at INSERT time (assertion.expected,
    # container_anchor, dna_id, ...). Load the existing entries BEFORE the
    # overwrite and merge protected fields back into each new hint, so the
    # two writers FUSE instead of the later lossy writer winning.
    # P0-IncrementalStandardizeGates (2026-09-09): the caller may pass a
    # pre-loaded snapshot (shared with the gate) — fetch only when absent.
    if existing_hints is None:
        existing_hints = _load_existing_hints_from_api(case_ids, api_base)

    by_case: Dict[int, List[Dict[str, Any]]] = {}
    for (case_id, step_no), hint in intent_hints.items():
        existing_entry = existing_hints.get(case_id, {}).get(step_no)
        action_text = (step_actions or {}).get((case_id, step_no), "")
        if (
            isinstance(existing_entry, dict)
            and existing_entry.get("Source") == _MANUAL_EDIT_SOURCE
        ):
            if _existing_entry_matches_action(existing_entry, action_text):
                by_case.setdefault(case_id, []).append(existing_entry)
                logger.info(
                    "[HarnessStandardize] case_id=%d step_no=%d — kept "
                    "manual_edit IntentHint (regenerated hint discarded)",
                    case_id, step_no,
                )
                continue
            logger.warning(
                "[HarnessStandardize] case_id=%d step_no=%d — manual_edit "
                "IntentHint label '%s' no longer matches step action '%s'; "
                "replacing with regenerated hint",
                case_id, step_no, _existing_entry_label(existing_entry), action_text,
            )
            existing_entry = None
        if existing_entry is not None:
            hint = _merge_hint_with_existing(hint, existing_entry)
        # P-Fix-PostMergeValidate (2026-09-10): _validate_and_fill_hint only
        # runs right after LLM parsing; the merge above can still re-carry
        # legacy malformed fields (nested "target" dict) and the merge result
        # is persisted VERBATIM. Re-validate against the TestCaseDetail
        # action text so every persisted hint has flat target_type/label
        # filled — this breaks the self-perpetuating corruption loop
        # (malformed hint → sparse TSC action text → sparse re-hint → …).
        if step_actions:
            # P-Fix-EmptyTextDegradedValidate: validate even when the action
            # text is empty — _validate_and_fill_hint runs the hint-internal
            # degraded-form fixes (e.g. empty-valued toast label) in that case.
            action_text = step_actions.get((case_id, step_no), "")
            hint = _validate_and_fill_hint(hint, action_text)
        by_case.setdefault(case_id, []).append({
            "StepNo": step_no,
            "Action": hint.get("action", ""),
            "Target": hint,
            "LlmFallbackEligible": hint.get("llm_fallback_eligible", False),
            "Source": "harness_standardize",
        })

    # P-Fix-HintMergeOnReStandardize (partial-failure guard): UpdateIntentHints
    # replaces the WHOLE column. When the LLM produced no hint for some steps
    # of a case (failed standardization), those steps' existing entries would
    # be silently dropped — carry them over instead.
    for case_id in case_ids:
        covered = {e["StepNo"] for e in by_case.get(case_id, [])}
        for step_no, entry in existing_hints.get(case_id, {}).items():
            if step_no in covered:
                continue
            _carried_text = (step_actions or {}).get((case_id, step_no), "")
            if not _existing_entry_matches_action(entry, _carried_text):
                logger.warning(
                    "[HarnessStandardize] case_id=%d step_no=%d — no new hint "
                    "and existing hint label '%s' does not match step action "
                    "'%s'; dropped instead of carried over",
                    case_id, step_no, _existing_entry_label(entry), _carried_text,
                )
                continue
            if entry.get("Source") == _MANUAL_EDIT_SOURCE:
                by_case.setdefault(case_id, []).append(entry)
                logger.info(
                    "[HarnessStandardize] case_id=%d step_no=%d — no new hint; "
                    "kept manual_edit IntentHint",
                    case_id, step_no,
                )
                continue
            carried_entry = {
                "StepNo": step_no,
                "Action": entry.get("Action", ""),
                "Target": entry.get("Target") or {},
                "LlmFallbackEligible": bool(entry.get("LlmFallbackEligible")),
                "Source": entry.get("Source") or "harness_standardize",
            }
            # P-Fix-CarryoverValidate (2026-09-11): carried entries used to
            # bypass _validate_and_fill_hint, so a legacy malformed hint on a
            # step the incremental LLM pass did not cover was persisted
            # VERBATIM. task9d rerun evidence: a verify-text hint with an
            # empty expected value survived the hint sweep untouched and kept
            # failing at runtime ("Text verify requires non-empty expected
            # text"). Validate carried entries exactly like post-merge new
            # hints (same guard set: menu label, toast, field_error, …).
            if step_actions:
                _carried_text = step_actions.get((case_id, step_no), "")
                _validated = _validate_and_fill_hint(
                    carried_entry["Target"], _carried_text
                )
                carried_entry["Target"] = _validated
                carried_entry["Action"] = _validated.get(
                    "action", carried_entry["Action"]
                )
            by_case.setdefault(case_id, []).append(carried_entry)
            logger.info(
                "[HarnessStandardize] case_id=%d step_no=%d — no new hint "
                "(LLM failure); carried over existing entry (source=%s)",
                case_id, step_no, carried_entry["Source"],
            )

    # P-Fix-TimestampSkew (2026-09-10): resolve {timestamp} ONCE per case
    # across all hints (new + carried) so fill values and verify markers
    # share one concrete timestamp (see _resolve_case_timestamps).
    for case_id in case_ids:
        case_entries = by_case.get(case_id)
        if case_entries:
            _resolve_case_timestamps(case_entries)

    # P-Fix-StandardizerVersionGate (2026-09-11): stamp the CURRENT standardizer
    # version into every persisted entry (new + carried — carried entries run
    # the same guard set via P-Fix-CarryoverValidate, so they legitimately
    # claim conformance). The runtime dirty-flag compares this against
    # IntentHintLoader.CurrentStandardizerVersion: an older stamp means the
    # hints predate a guard upgrade → auto re-standardize via Task 15.2
    # delegation instead of waiting for a manual hint_refresh_sweep.
    # NOT a protected key on purpose: _merge_hint_with_existing must never
    # preserve an older version over the current stamp.
    stamped = _stamp_standardizer_version(by_case)
    logger.info(
        "[HarnessStandardize] stamped standardizer_version=%d on %d entries",
        STANDARDIZER_VERSION, stamped,
    )

    # P-Fix-DnaInjectBatch: Inject dna_id="project_selector" into Step 1
    # (project navigator) for every case. case_importer.py originally emits
    # Step 1 with dna_id="project_selector", Source="harness_dna". But harness
    # standardize regenerates ALL entries with Source="harness_standardize",
    # dropping dna_id. Without dna_id, execution falls to generic menu
    # navigation -> "Menu item 'Testing Coworker' not found".
    # RestoreDnaIdInIntentHints (OrchestratorEngine) only runs in single-case
    # rerun mode, NOT in batch RunSuite standardize. So we inject dna_id here
    # in the unified persistence path to cover both modes.
    #
    # P-Fix-ProjectNavDropdownHallucination (2026-08-31): the guard now lives
    # in _normalize_project_nav_step1() which ALSO catches the dropdown-
    # hallucination variant (action=select, target_type=dropdown,
    # label=<project name>, context/container_anchor="Project navigator")
    # and rewrites it to the canonical menu-navigation form. Previously that
    # variant received no dna_id and failed 100% at Step 1 (batch 39dadc40:
    # 101/753 cases).
    for case_id, entries in by_case.items():
        for entry in entries:
            _normalize_project_nav_step1(entry, project=project)

    # P-Fix-MenuResolvedUrlAtImport (2026-09-14): inject resolved_url into
    # menu-family hints at standardization time. The runtime URL fast-paths
    # (P-Fix-ClickMenuResolvedUrl / P-Fix-ResolvedUrlFastPath) fire ONLY when
    # the persisted hint carries resolved_url; without it a renamed/removed
    # sidebar button hard-fails the step ("Tab/menu 'X' not found" — guard
    # canary 2026-09-14: 4/4 P71-Guard cases failed Step1 after the deployed
    # dealforce app removed the guarded pages' menu entries for the Member
    # account; the guard screens remain reachable via their ?view= URLs).
    # run_pipeline's resolver stage already covers the full-pipeline path;
    # this sweep closes the gap for the incremental/DB path so BOTH import
    # routes persist resolver-complete hints. Idempotent — hints that already
    # carry resolved_url (nested OR flat) are left untouched.
    #
    # P-Fix-NavPolluteNoneProject (2026-09-22): ``project`` is OPTIONAL and
    # defaults to None. configure_for_project(None) used to rebind the
    # module-global nav_menu_config.CURRENT_PROJECT to None and WIPE
    # ROUTE_TO_MENU/ACTUAL_MENUS — poisoning every later consumer in the
    # same process (full-suite pytest runs: ~150 downstream failures in
    # element_case_builder / boundary_params / modal_form_detection …).
    # Guard like case_quality_gate does: only re-scope for a real project.
    if project:
        try:
            from semantic_harness._00_config.nav_menu_config import (
                configure_for_project,
            )
            configure_for_project(project)
        except Exception as exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[HarnessStandardize] nav_menu configure_for_project(%s) failed "
                "(non-blocking): %s", project, exc,
            )
    resolved_count = _inject_resolved_urls(by_case, project, platform=platform)
    if resolved_count:
        logger.info(
            "[HarnessStandardize] resolve_intent_hint injected resolved_url "
            "on %d menu step(s)", resolved_count,
        )

    obtained_at = datetime.now(timezone.utc).isoformat()
    url = f"{api_base.rstrip('/')}/TestCase/UpdateIntentHints"
    auth_headers = _get_backend_auth_headers(api_base)

    for case_id in case_ids:
        entries = by_case.get(case_id, [])
        # Sort by StepNo for deterministic output.
        entries.sort(key=lambda e: e.get("StepNo", 0))

        body = {
            "IntentHints": json.dumps(entries, ensure_ascii=False),
            "ObtainedAtIso": obtained_at,
            "Source": "harness_standardize",
        }

        try:
            resp = requests.post(
                url, params={"caseId": case_id}, json=body,
                headers=auth_headers, timeout=30,
            )
        except requests.RequestException as exc:
            logger.warning(
                "[HarnessStandardize] case_id=%d — persist failed: %s",
                case_id, exc,
            )
            continue

        if resp.status_code == 200:
            payload = resp.json()
            tag = payload.get("Tag") if isinstance(payload, dict) else 0
            if tag == 1:
                counts["intent_hints_persisted"] += 1
                logger.info(
                    "[HarnessStandardize] case_id=%d — persisted %d "
                    "IntentHint entries (obtained_at=%s)",
                    case_id, len(entries), obtained_at,
                )
                # P-Fix-TscPreserveFields (2026-08-21):
                # Previously used _build_tsc_from_intent_hints which rebuilds
                # TSC from IntentHints entries (only step_no + action + empty
                # expectation). This LOSES parameter, contractType, expectation
                # content, originalValue — all required by the orchestrator.
                #
                # New approach: load the original TSC from DB, remove only the
                # intent_hint field from each step (IntentHint now lives in the
                # dedicated IntentHints column), preserve all other fields.
                # Falls back to _build_tsc_from_intent_hints only when DB
                # query fails (e.g., conn_str not set).
                logger.info(
                    "[HarnessStandardize] case_id=%d — TSC persist: "
                    "ENTERING block (tag=1, entries=%d, api_base=%s)",
                    case_id, len(entries), api_base,
                )
                try:
                    tsc_json = _strip_intent_hint_from_tsc(case_id, conn_str)
                    if not tsc_json:
                        # Fallback: rebuild from IntentHints (loses fields, but
                        # better than leaving stale TSC with intent_hint).
                        logger.warning(
                            "[HarnessStandardize] case_id=%d — "
                            "_strip_intent_hint_from_tsc returned None, "
                            "falling back to _build_tsc_from_intent_hints "
                            "(WARNING: parameter/contractType/expectation "
                            "fields will be lost)",
                            case_id,
                        )
                        tsc_json = _build_tsc_from_intent_hints(case_id, entries)
                    tsc_url = f"{api_base.rstrip('/')}/TestCase/UpdateTestStepComplete"
                    logger.info(
                        "[HarnessStandardize] case_id=%d — TSC persist: "
                        "calling POST %s?caseId=%d, tsc_json_len=%d",
                        case_id, tsc_url, case_id, len(tsc_json),
                    )
                    tsc_resp = requests.post(
                        tsc_url, params={"caseId": case_id},
                        json={"TestStepCompleteJson": tsc_json},
                        headers=auth_headers, timeout=30,
                    )
                    logger.info(
                        "[HarnessStandardize] case_id=%d — TSC persist: "
                        "response status=%d, body=%s",
                        case_id, tsc_resp.status_code,
                        tsc_resp.text[:300],
                    )
                    if tsc_resp.status_code == 200:
                        tsc_payload = tsc_resp.json()
                        tsc_tag = (
                            tsc_payload.get("Tag")
                            if isinstance(tsc_payload, dict) else 0
                        )
                        if tsc_tag == 1:
                            counts["tsc_persisted"] += 1
                            logger.info(
                                "[HarnessStandardize] case_id=%d — persisted "
                                "TestStepComplete (%d steps) via "
                                "UpdateTestStepComplete",
                                case_id, len(entries),
                            )
                        else:
                            logger.warning(
                                "[HarnessStandardize] case_id=%d — "
                                "UpdateTestStepComplete Tag=0: %s",
                                case_id,
                                tsc_payload.get("Message", "")
                                if isinstance(tsc_payload, dict) else "",
                            )
                    else:
                        logger.warning(
                            "[HarnessStandardize] case_id=%d — "
                            "UpdateTestStepComplete HTTP %d: %s",
                            case_id, tsc_resp.status_code,
                            tsc_resp.text[:200],
                        )
                except Exception as tsc_exc:
                    logger.warning(
                        "[HarnessStandardize] case_id=%d — "
                        "UpdateTestStepComplete failed (non-blocking): %s",
                        case_id, tsc_exc,
                    )
            else:
                msg = payload.get("Message", "") if isinstance(payload, dict) else ""
                logger.warning(
                    "[HarnessStandardize] case_id=%d — persist Tag=0: %s",
                    case_id, msg,
                )
        else:
            logger.warning(
                "[HarnessStandardize] case_id=%d — persist HTTP %d: %s",
                case_id, resp.status_code, resp.text[:200],
            )

    return counts


__all__ = [
    "BatchResult",
    "BatchStandardizer",
    "DEFAULT_BATCH_SIZE",
    "StepRef",
    "batch_standardize_cases",
    "load_cases_from_json",
    "build_step_refs_from_cases",
    "inject_intent_hints_into_cases",
]
