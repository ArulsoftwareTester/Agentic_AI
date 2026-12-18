"""NLConverter — converts recorded element features into TestStepItem[].

Two-tier conversion:
    1. LLM batch conversion (single OpenAI call for all features) — produces
       natural-language step descriptions that match hand-written case style.
    2. Rule-engine fallback — deterministic conversion based on element
       features. Used when the LLM call fails, times out, or returns invalid
       JSON.

Label priority (applied by both tiers):
    aria_label > label_for > placeholder > parent_text > text

Output format (v3.0 — no ``source`` field):
    {
        "step_no": 1,
        "action": "Click 'Submit' button",
        "expectation": "",
        "parameter": ""
    }

Usage:
    converter = NLConverter()
    steps = await converter.convert(features_list)
    # steps = [{"step_no": 1, "action": "...", ...}, ...]

步步沉淀概念映射：
    本文件负责：IntentHint 生成 / 操作类型推断 / 目标名称提取 / 上下文识别
        - IntentHint：意图的结构化 JSON（{ action, target, context }）
        - 操作类型：意图里的动词（fill / click / select）
        - 目标名称：意图里的名词（"用户名" / "提交按钮"）
        - 上下文：目标在什么容器里（form / table / page）
    关键方法：
        - convert_single_step(features) — 单步 features → intent_hint dict
          （三层兜底：rule engine <10ms → template matching <20ms → LLM async 不阻塞）
        - convert(features_list) — 批量 features → TestStepItem[]（LLM 优先 + rule fallback）
        - _resolve_label(features) — 目标名称提取（aria_label > label_for > placeholder > parent_text > text）
    输入：录制采集的 element features dict（tag/role/text/aria_label/placeholder/...）
    输出：intent_hint dict（action="click", target={type, text, selector, semantic_locator}, context="form"）
    例子：
        输入 features = {event:"click", tag:"button", aria_label:"提交", ...}
        → intent_hint = {action:"click", target:{type:"button", text:"提交",
                            semantic_locator:{context:"form", role:"button"}}, context:"form"}
        → TestStepItem = {step_no:1, action:"Click '提交' button", ...}
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

# P-Fix-EnvLoad: ensure .env is loaded before any NLConverter instance reads
# os.environ. Without this, NLConverter may be instantiated by recorder_tools
# before playwright_manager's load_dotenv() runs, causing "No OPENAI_API_KEY"
# and forcing all recordings through the rule engine (no LLM conversion).
load_dotenv()

from src.log import logger


# ─── Label priority constants ───────────────────────────────────────────────

# Order matters: first non-empty value wins.
# P-Fix-LabelFallback: added title_attr, data_tooltip, icon_label between
# placeholder and parent_text. These new sources (from JS recorder) cover
# icon-only buttons, shadcn Tooltip-driven buttons, and SVG-icon buttons
# that previously fell back to tag name → "Click 'button' button".
# P-Fix-RowLabel: added row_label and dialog_heading after parent_text.
# These contextual labels rescue icon-only buttons in tables/modals that
# have no accessible name at all (e.g., a row's Edit button with no aria-label).
_LABEL_PRIORITY_KEYS = (
    "aria_label",
    "label_for",
    "label_aria_labelledby",
    "placeholder",
    "title_attr",
    "data_tooltip",
    "parent_text",
    "icon_label",
    "row_label",
    "dialog_heading",
    "text",
)


def _strip_heading_from_parent_text(parent_text: str, heading: str) -> str:
    """Defensively strip a known heading text from parent_text.

    Even with container_anchor present, parent_text may still leak the heading
    (e.g., when the heading is a previous sibling of the button's parent).
    This strips the heading prefix to keep parent_text short and meaningful.

    Example:
        parent_text = "QA\\n\\nQA duties surcharge...\\nActive\\nEdit\\nDelete"
        heading = "QA"
        → returns "QA duties surcharge...\\nActive\\nEdit\\nDelete"
        (still long, but at least the heading is removed)
    """
    if not parent_text or not heading:
        return parent_text
    s = str(parent_text)
    h = str(heading).strip()
    if not h:
        return parent_text
    # Strip leading heading text followed by whitespace
    if s.startswith(h):
        s = s[len(h):].lstrip()
    # Also strip any \\n\\n heading occurrence mid-string (defensive)
    return s


_ICON_ACTION_MAP = {
    # Lucide / Heroicons / Font Awesome icon name → human-readable action
    "pencil": "Edit",
    "edit": "Edit",
    "pen": "Edit",
    "square-pen": "Edit",
    "trash": "Delete",
    "trash-2": "Delete",
    "garbage": "Delete",
    "plus": "Add",
    "plus-circle": "Add",
    "plus-square": "Add",
    "add": "Add",
    "x": "Close",
    "x-circle": "Close",
    "close": "Close",
    "check": "Confirm",
    "check-circle": "Confirm",
    "save": "Save",
    "download": "Download",
    "upload": "Upload",
    "search": "Search",
    "filter": "Filter",
    "refresh": "Refresh",
    "rotate-ccw": "Refresh",
    "eye": "View",
    "eye-off": "Hide",
    "copy": "Copy",
    "clipboard": "Copy",
    "clipboard-copy": "Copy",
    "settings": "Settings",
    "gear": "Settings",
    "cog": "Settings",
    "more-vertical": "More",
    "more-horizontal": "More",
    "ellipsis": "More",
    "chevron-right": "Expand",
    "chevron-down": "Collapse",
    "chevron-left": "Back",
    "arrow-right": "Next",
    "arrow-left": "Previous",
    "external-link": "Open",
    "link": "Link",
    "info": "Info",
    "help": "Help",
    "question": "Help",
    "alert": "Alert",
    "bell": "Notify",
    "user": "User",
    "users": "Users",
    "log-out": "Logout",
    "log-in": "Login",
    "menu": "Menu",
}


def _infer_icon_action(icon_label: str) -> str:
    """Map an SVG icon class name (e.g., 'pencil') to a human-readable action verb.

    Returns the mapped name (e.g., 'Edit') or the original label if no mapping
    exists. This is used as the LAST-RESORT label for icon-only buttons that
    have no accessible name at all.
    """
    if not icon_label:
        return ""
    key = icon_label.strip().lower().replace("_", "-")
    return _ICON_ACTION_MAP.get(key, icon_label.capitalize())


def _resolve_label(features: Dict[str, Any]) -> str:
    """Resolve the element label using the spec priority chain.

    Priority: aria_label > label_for > label_aria_labelledby > placeholder >
    title_attr > data_tooltip > icon_label > parent_text > text.
    Falls back to the tag name if all are empty.

    P-Fix-ContainerAnchor: when container_anchor is present (the element is
    inside a card/section with a heading), skip parent_text entirely and
    strip the heading text defensively from any remaining source. parent_text
    includes the heading text (e.g., "QA\\n\\nQA duties surcharge..."), which
    would leak the heading into the label and cause button-not-found errors.
    The heading is captured separately as container_anchor.heading.
    """
    has_anchor = bool(features.get("container_anchor"))
    anchor_heading = ""
    if has_anchor:
        anchor = features.get("container_anchor") or {}
        anchor_heading = (anchor.get("heading") or "").strip()

    for key in _LABEL_PRIORITY_KEYS:
        # Skip parent_text when we have a container anchor
        if has_anchor and key == "parent_text":
            continue
        val = features.get(key)
        if not (val and isinstance(val, str) and val.strip()):
            continue
        v = val.strip()
        # P-Fix-ParentTextTooLong: when parent_text is a long multi-line blob
        # (e.g., table row data "QA332221\nQA — applies a 1.13x22211 multiplier..."),
        # skip it and let icon_label or other sources take over. Only use
        # parent_text when it is a short, meaningful label.
        # Heuristic: skip if length > 40 AND contains newline (row data),
        # or if length > 60 (too long regardless of newlines).
        # "Edit Multiplier\n\nEdit Multiplier" (33 chars) passes because it's
        # short enough to be a meaningful label (duplicate text is acceptable).
        if key == "parent_text" and ((len(v) > 40 and "\n" in v) or len(v) > 60):
            continue
        # P-Fix-ParentTextNewline: parent_text often contains tooltip text
        # duplicated across lines (e.g., "Edit Multiplier\n\nEdit Multiplier"
        # when the button sits inside a tooltip wrapper). Take only the first
        # non-empty line as the label to avoid \n leaking into action text
        # ("Click 'Edit Multiplier\nEdit Multiplier' button") and breaking
        # button.text() matching downstream in step_verifier / page_template.
        if key == "parent_text" and "\n" in v:
            first_line = v.split("\n")[0].strip()
            if not first_line:
                continue
            v = first_line
        # P-Fix-HeadingLeak: even for non-parent_text sources, strip the
        # heading text if it appears as a prefix (defensive — heading may
        # have leaked into text/icon_label via DOM structure).
        # If stripping leaves an empty string (value was exactly the heading),
        # continue to the next priority source instead of returning the heading.
        if has_anchor and anchor_heading and v.startswith(anchor_heading):
            stripped = v[len(anchor_heading):].lstrip()
            if not stripped:
                # Value was exactly the heading — skip to next source
                continue
            v = stripped
        # P-Fix-IconOnlyButton: when icon_label is a raw CSS class name
        # (e.g., "pencil" from class="lucide lucide-pencil"), map it to a
        # human-readable action verb (pencil → "Edit"). This is the
        # LAST-RESORT label for icon-only buttons with no accessible name.
        if key == "icon_label":
            mapped = _infer_icon_action(v)
            if mapped:
                v = mapped
        return v
    # P-Fix-AnchorFallback: when all label sources are empty (icon-only /
    # no-label controls like shadcn Switch), use the container_anchor.heading
    # as the label so the step is still meaningful — e.g. "Toggle 'QA duties'
    # switch" instead of "Toggle 'button' switch".
    if anchor_heading:
        return anchor_heading
    # Ultimate fallback — use tag so the step is still readable
    return features.get("tag", "element")


def _truncate(value: str, max_len: int = 120) -> str:
    """Truncate a string to max_len characters with ellipsis."""
    if not value:
        return ""
    s = str(value).strip()
    return s[:max_len] + "…" if len(s) > max_len else s


# ─── Rule engine (fallback) ─────────────────────────────────────────────────

def _rule_convert_single(features: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a single feature dict to a TestStepItem using hardcoded rules.

    Rules (per spec):
        click  → "Click '{label}' button"  /  "Click '{text}' link"
        input  → "Fill '{label}' input with '{value}'"
        change → "Select '{value}' from '{label}' dropdown"
        date_pick → "Select date '{value}' from '{label}' date picker"
        click on submenu_title → "Expand '{menu_path}' menu"
        click on menu_item with menu_path → "Navigate to '{menu_path}' menu"
    """
    event = (features.get("event") or "").lower()
    tag = (features.get("tag") or "").lower()
    role = (features.get("role") or "").lower()
    input_type = (features.get("type") or "").lower()
    # P-Fix-SwitchLabel: detect shadcn Switch (button.peer.h-6.w-11 or
    # role="switch") and HTML checkbox so the rule engine emits a Toggle
    # action instead of "Click 'button' button" for these no-label controls.
    cls_lower = (features.get("class") or "").lower()
    is_switch = (
        role == "switch"
        or (tag == "button" and "peer" in cls_lower and "h-6" in cls_lower and "w-11" in cls_lower)
    )
    is_checkbox = input_type == "checkbox"
    label = _resolve_label(features)
    value = _truncate(features.get("value", ""), 80)
    menu_context = features.get("menu_context", "")
    menu_path = features.get("menu_path", "")

    # P-Fix: menu navigation — submenu expansion vs leaf navigation
    if event == "click" and menu_context == "submenu_title":
        action = f"Expand '{menu_path or label}' menu"
        return {"step_no": 0, "action": action, "expectation": "", "parameter": ""}
    if event == "click" and menu_path:
        action = f"Navigate to '{menu_path}' menu"
        return {"step_no": 0, "action": action, "expectation": "", "parameter": ""}

    if event == "click":
        # P-Fix-SwitchLabel: toggle controls use "Toggle" verb and the
        # control's target_type as the noun, not "Click 'button' button".
        # Plan-B: when the switch has no label (typical shadcn Switch with
        # no aria-label), use the "Toggle switch in [heading] container" convention
        # syntax so LLM/template can generate a Chained Locator.
        if is_switch:
            container_anchor = features.get("container_anchor") or {}
            anchor_heading = (container_anchor.get("heading") or "").strip()
            # Check if label was resolved from the anchor heading (fallback)
            # vs a real aria-label. If label == anchor_heading, the switch
            # has no real label → use convention syntax.
            has_real_label = bool(label) and label != anchor_heading and label != features.get("tag", "")
            if has_real_label:
                action = f"Toggle '{label}' switch"
            elif anchor_heading:
                # Convention syntax: "Toggle switch in [heading] container"
                # This tells the LLM/template to use Chained Locator
                action = f"Toggle switch in [{anchor_heading}] container"
            else:
                # No label and no container anchor — last resort
                action = f"Toggle '{label}' switch"
        elif is_checkbox:
            # Plan-B: checkbox inside a fieldset/container with heading —
            # convention syntax "Toggle checkbox in [heading] fieldset"
            container_anchor = features.get("container_anchor") or {}
            anchor_heading = (container_anchor.get("heading") or "").strip()
            container_type = (container_anchor.get("container_type") or "").strip().lower()
            has_real_label = bool(label) and label != anchor_heading and label != features.get("tag", "")
            if has_real_label:
                action = f"Toggle '{label}' checkbox"
            elif anchor_heading:
                _ct = container_type or "container"
                action = f"Toggle checkbox in [{anchor_heading}] {_ct}"
            else:
                action = f"Toggle '{label}' checkbox"
        elif input_type == "radio":
            # Plan-B: radio inside a fieldset/container with heading —
            # convention syntax "Select '<value>' radio in [heading] fieldset"
            container_anchor = features.get("container_anchor") or {}
            anchor_heading = (container_anchor.get("heading") or "").strip()
            container_type = (container_anchor.get("container_type") or "").strip().lower()
            if anchor_heading:
                _ct = container_type or "fieldset"
                action = f"Select '{value or label}' radio in [{anchor_heading}] {_ct}"
            else:
                action = f"Select '{value or label}' radio"
        elif tag == "li" or role == "listitem":
            # Plan-B: click on a list item inside a stepper —
            # convention syntax "Click step in [step_label] stepper"
            container_anchor = features.get("container_anchor") or {}
            anchor_heading = (container_anchor.get("heading") or "").strip()
            container_type = (container_anchor.get("container_type") or "").strip().lower()
            if anchor_heading and (container_type == "stepper" or tag == "li"):
                _ct = container_type if container_type and container_type != "stepper" else "container"
                action = f"Click step in [{anchor_heading}] {_ct}"
            else:
                action = f"Click '{label}'"
        elif tag == "a":
            # Links vs buttons — links use text, buttons use resolved label
            text = _truncate(features.get("text", ""), 80) or label
            # Plan-B: icon button (with aria-label/icon_label but no visible text)
            # inside a table row — convention syntax "Click '<icon>' icon in [row_text] row"
            container_anchor = features.get("container_anchor") or {}
            anchor_heading = (container_anchor.get("heading") or "").strip()
            container_type = (container_anchor.get("container_type") or "").strip().lower()
            _is_icon = (
                bool(features.get("icon_label"))
                or (features.get("aria_label") and not text)
            )
            if _is_icon and anchor_heading and container_type == "row":
                action = f"Click '{label}' icon in [{anchor_heading}] row"
            else:
                action = f"Click '{text}' link"
        elif tag == "option" or role == "option":
            # P-Fix-OptionClickSemantics: click on [role="option"] / <option>
            # must be "Select", not "Click 'X' button".
            #
            # Problem: Radix/Headless UI/shadcn/ui comboboxes fire click (not
            # change) when user selects an option. The pointerdown pre-snapshot
            # fix correctly captures the div[role=option] element, but the
            # NLConverter rule engine treated it as a generic click → generated
            # "Click 'Data Annotation' button" — semantically wrong.
            #
            # Fix: reuse the same select semantics as the change event branch.
            # This makes the action description match user intent: "Select
            # 'Data Annotation' from '...' dropdown".
            #
            # P-Fix-ComboboxTriggerLabel: prefer the combobox trigger's label
            # (e.g., "Filter by Service Type") over the option's text (e.g.,
            # "RLHF") as the dropdown label. The trigger label is captured
            # by _onPointerDown when user clicks the combobox trigger button.
            #
            # Evidence (runGuid=d157f95d, 2026-07-24):
            #   Before: "Select 'RLHF' from 'RLHF' dropdown" (label=value=wrong)
            #   After:  "Select 'RLHF' from 'Filter by Service Type' dropdown"
            trigger_label = (features.get("combobox_trigger_label") or "").strip()
            container_anchor = features.get("container_anchor") or {}
            anchor_heading = (container_anchor.get("heading") or "").strip()
            if trigger_label:
                action = f"Select '{value or label}' from '{trigger_label}' dropdown"
            elif anchor_heading:
                action = f"Select '{value or label}' in [{anchor_heading}] dropdown"
            else:
                action = f"Select '{value or label}' from '{label}' dropdown"
            parameter = value or ""
            return {"step_no": 0, "action": action, "expectation": "", "parameter": parameter}
        else:
            # Plan-B: icon button (button with aria-label but no visible text)
            # inside a table row — convention syntax "Click '<icon>' icon in [row_text] row"
            container_anchor = features.get("container_anchor") or {}
            anchor_heading = (container_anchor.get("heading") or "").strip()
            container_type = (container_anchor.get("container_type") or "").strip().lower()
            _is_icon = (
                bool(features.get("icon_label"))
                or (features.get("aria_label") and not _truncate(features.get("text", ""), 80))
            )
            if _is_icon and anchor_heading and container_type == "row":
                action = f"Click '{label}' icon in [{anchor_heading}] row"
            else:
                action = f"Click '{label}' button"
        parameter = ""
    elif event == "input":
        action = f"Fill '{label}' input with '{value}'"
        parameter = value
    elif event == "change":
        # P-Fix-ChangeOnInput: change event on <input> tag (not <select>) —
        # treat as fill, not dropdown select. Some search boxes fire 'change'
        # instead of 'input' (e.g., Ant Design Search fires change on Enter).
        # Without this, the rule engine generates "Select 'QA' from '...'
        # dropdown" for a text input → execution looks for a <select> and fails.
        if tag == "input":
            action = f"Fill '{label}' input with '{value}'"
        else:
            # Plan-B: change on a <select>/<combobox> with container_anchor —
            # convention syntax "Select '<value>' in [label] dropdown"
            container_anchor = features.get("container_anchor") or {}
            anchor_heading = (container_anchor.get("heading") or "").strip()
            if anchor_heading:
                action = f"Select '{value}' in [{anchor_heading}] dropdown"
            else:
                action = f"Select '{value}' from '{label}' dropdown"
        parameter = value
    elif event == "date_pick":
        # P-Fix: date picker — synthetic event from deferred input value read
        action = f"Select date '{value}' from '{label}' date picker"
        parameter = value
    else:
        # Unknown event — emit a generic click-style step
        action = f"Click '{label}'"
        parameter = ""

    return {
        "step_no": 0,  # Assigned by caller
        "action": action,
        "expectation": "",
        "parameter": parameter,
    }


def _rule_convert(features_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rule-engine batch conversion (deterministic fallback)."""
    steps = []
    for idx, features in enumerate(features_list, start=1):
        step = _rule_convert_single(features)
        step["step_no"] = idx
        steps.append(step)
    return steps


# ─── Intent hint (stepwise-sedimentation v2.0) ─────────────────────────────
# convert_single_step returns an intent_hint dict (NOT a TestStepItem).
# Used by RecordingSedimentationService for per-step capability sedimentation.
# Three-layer fallback: rule engine (<10ms) → template matching (<20ms) → LLM async.


# Predefined intent templates keyed by (context, action_type).
# Layer 2 uses these to fill in semantic_locator.context when Layer 1 can't
# infer a target_type from tag/role alone.
_INTENT_TEMPLATES: Dict[str, Dict[str, Any]] = {
    # form context
    "form:click":    {"target_type": "button",   "semantic_locator": {"context": "form"}},
    "form:fill":     {"target_type": "input",    "semantic_locator": {"context": "form"}},
    "form:select":   {"target_type": "select",   "semantic_locator": {"context": "form"}},
    "form:verify":   {"target_type": "element",  "semantic_locator": {"context": "form"}},
    # table context
    "table:click":   {"target_type": "button",   "semantic_locator": {"context": "table"}},
    "table:fill":    {"target_type": "input",    "semantic_locator": {"context": "table"}},
    "table:select":  {"target_type": "select",   "semantic_locator": {"context": "table"}},
    "table:verify":  {"target_type": "element",  "semantic_locator": {"context": "table"}},
    # menu context
    "menu:click":    {"target_type": "menu_item", "semantic_locator": {"context": "menu"}},
    "menu:navigate": {"target_type": "menu_item", "semantic_locator": {"context": "menu"}},
    # modal context
    "modal:click":   {"target_type": "button",   "semantic_locator": {"context": "modal"}},
    "modal:fill":    {"target_type": "input",    "semantic_locator": {"context": "modal"}},
    "modal:verify":  {"target_type": "element",  "semantic_locator": {"context": "modal"}},
    # page context
    "page:navigate":     {"target_type": "page",        "semantic_locator": {"context": "page"}},
    "page:verify":       {"target_type": "element",     "semantic_locator": {"context": "page"}},
    "page:click":        {"target_type": "button",      "semantic_locator": {"context": "page"}},
    # P-Fix: date picker — synthetic date_pick event from recorder
    "page:select_date":  {"target_type": "datepicker",  "semantic_locator": {"context": "page"}},
    "form:select_date":  {"target_type": "datepicker",  "semantic_locator": {"context": "form"}},
    "modal:select_date": {"target_type": "datepicker",  "semantic_locator": {"context": "modal"}},
}


def _resolve_action_type(features: Dict[str, Any]) -> str:
    """Resolve the user action type from features.

    Prefers ``action_type`` (stepwise-sedimentation v2.0 spec), falls back to
    ``event`` (existing recorder). Normalizes event values: input→fill,
    change→select, date_pick→select_date.

    Returns one of: click / fill / select / select_date / navigate / verify / "".
    """
    action_type = str(features.get("action_type") or "").lower().strip()
    if action_type:
        return action_type
    event = str(features.get("event") or "").lower().strip()
    if event == "input":
        return "fill"
    if event == "change":
        return "select"
    # P-Fix: date_pick is a synthetic event from the recorder's date picker
    # handler. Normalize to select_date so downstream layers can match it.
    if event == "date_pick":
        return "select_date"
    return event  # click, etc. (or "" if empty)


# P-Fix-TargetTypeAliases (Task 10): LLM may emit target_type aliases that
# are not in the canonical supported set. This mapping normalizes them so
# downstream consumers (templates, CapabilityLearned, verify_runtime) see a
# consistent vocabulary. P-NormalizeToggle in the execution template also
# handles "toggle" → "switch" at render time; this Python-side normalization
# is an earlier defense that covers all downstream paths.
_TARGET_TYPE_ALIASES: Dict[str, str] = {
    "toggle": "switch",
    "radio_button": "radio",
    "icon": "icon_button",
    "action_icon": "icon_button",
}


def _normalize_target_type(target_type: Optional[str]) -> Optional[str]:
    """Map LLM-emitted target_type aliases to the canonical supported set.

    Returns the canonical target_type (e.g., "switch" for "toggle") or the
    input unchanged if no alias matches. None/empty input is returned as-is.
    """
    if not target_type:
        return target_type
    return _TARGET_TYPE_ALIASES.get(target_type, target_type)


# P-Fix-TargetTypeRecognition (Task 10): control types recognized by
# _infer_target_type. Must match the JS recorder's inferTargetType priority
# (recording_manager.py L700-765). Used by the log statement to distinguish
# newly-recognized types from pre-existing ones.
_NEW_TARGET_TYPES = frozenset({"radio", "icon_button", "slider"})


def _infer_target_type(
    tag: str,
    role: str,
    input_type: str,
    cls: str = "",
    text: str = "",
    icon_label: str = "",
) -> Optional[str]:
    """Infer target_type from HTML tag, ARIA role, and input type.

    Returns one of: button / link / select / option / input / checkbox /
    radio / menu_item / switch / icon_button / slider, or None if no match.

    P-Fix-TargetTypeRecognition (Task 10): extended to recognize shadcn
    no-label controls matching the JS recorder's inferTargetType priority
    (recording_manager.py L700-765). Priority order (first match wins):
        1. switch      — role="switch" or peer.h-6.w-11 (shadcn Switch)
        2. radio       — role="radio" or peer.h-4.w-4 (NOT rounded-sm)
        3. checkbox    — role="checkbox" or peer.h-4.w-4.rounded-sm
        4. icon_button — BUTTON with empty text and svg descendant (lucide
                         class or no class). Detected via icon_label presence
                         when text is empty (JS recorder populates icon_label
                         from SVG title/aria-label/class name).
        5. slider      — role="slider" or SPAN with "slider" in class
        6. button      — default fallback for BUTTON / role="button"
    Native HTML inputs (<input type="checkbox"/"radio">) without an
    overriding ARIA role fall through to the input_type-based check and
    are preserved as checkbox/radio.
    """
    _cls_lower = (cls or "").lower()
    _cls_tokens = set(_cls_lower.split())

    def _has_token(token: str) -> bool:
        return token in _cls_tokens

    # 1. switch — shadcn Switch (button.peer.h-6.w-11) or WAI-ARIA switch
    if role == "switch":
        return "switch"
    if tag == "button" and _has_token("peer") and _has_token("h-6") and _has_token("w-11"):
        return "switch"

    # 2. radio — shadcn RadioGroup item: button[role="radio"] or peer.h-4.w-4
    # Distinguished from checkbox by absence of rounded-sm (shadcn radio
    # uses rounded-full).
    if role == "radio":
        logger.info(
            f"[NLConverter] recognized target_type=radio from features "
            f"(role={role}, class={cls})"
        )
        return "radio"
    if (
        tag == "button"
        and _has_token("peer")
        and _has_token("h-4")
        and _has_token("w-4")
        and not _has_token("rounded-sm")
    ):
        logger.info(
            f"[NLConverter] recognized target_type=radio from features "
            f"(role={role}, class={cls})"
        )
        return "radio"

    # 3. checkbox — shadcn Checkbox: button[role="checkbox"] or
    # peer.h-4.w-4.rounded-sm.
    if role == "checkbox":
        return "checkbox"
    if (
        tag == "button"
        and _has_token("peer")
        and _has_token("h-4")
        and _has_token("w-4")
        and _has_token("rounded-sm")
    ):
        return "checkbox"

    # 4. icon_button — BUTTON whose only visible content is an icon.
    # Requires text and icon_label kwargs; if not provided, falls through
    # to the default "button" branch (backward compatible). The JS recorder
    # populates icon_label from SVG title/aria-label/class name, so a
    # non-empty icon_label on a textless button indicates an icon-only
    # button. The JS additionally checks the svg class for "lucide" or
    # empty, but the Python features dict doesn't carry the svg class
    # directly; icon_label presence is the proxy.
    if tag == "button" and not (text or "").strip() and (icon_label or "").strip():
        logger.info(
            f"[NLConverter] recognized target_type=icon_button from features "
            f"(role={role}, class={cls})"
        )
        return "icon_button"

    # 5. slider — WAI-ARIA slider (works for span/button hosts) or SPAN
    # whose class contains "slider" (custom slider implementations).
    if role == "slider":
        logger.info(
            f"[NLConverter] recognized target_type=slider from features "
            f"(role={role}, class={cls})"
        )
        return "slider"
    if tag == "span" and "slider" in _cls_lower:
        logger.info(
            f"[NLConverter] recognized target_type=slider from features "
            f"(role={role}, class={cls})"
        )
        return "slider"

    # 6. Existing fallbacks (preserved for backward compatibility)
    # Native HTML checkbox/radio via input_type (<input type="checkbox">)
    if input_type in ("checkbox", "radio"):
        return input_type
    if tag == "button" or role == "button":
        return "button"
    if tag == "a":
        return "link"
    if tag == "select":
        return "select"
    if tag == "option" or role == "option":
        return "option"
    # Text-like inputs (empty type defaults to text)
    if tag == "input" and input_type in (
        "", "text", "email", "password", "search", "tel", "url", "number",
    ):
        return "input"
    if tag == "textarea":
        return "input"
    if role in ("menuitem", "menuitemcheckbox", "menuitemradio"):
        return "menu_item"
    return None


def _infer_action_from_target(target_type: Optional[str]) -> Optional[str]:
    """Infer action from target_type when action_type is not explicitly given."""
    if target_type in ("checkbox", "radio", "button", "link", "menu_item", "switch"):
        return "click"
    if target_type in ("select", "option"):
        return "select"
    if target_type == "input":
        return "fill"
    return None


def _attach_recorded_locator(
    semantic_locator: Dict[str, Any],
    selector: str,
    recorded_locator: Optional[Dict[str, Any]],
) -> None:
    """Attach recorded_locator to semantic_locator, mirroring selector if needed.

    Per spec (Recorder Selector-First Location, Phase 2):
    - If recorded_locator is present (dict), attach it to semantic_locator.
    - If recorded_locator is missing css_selector but target.selector is
      present, mirror selector into recorded_locator.css_selector. This
      ensures the template can always read recorded_locator.css_selector
      regardless of which path built the IntentHint.
    - Works on a shallow copy so the caller's features dict is not mutated.
    """
    has_selector = bool(selector)
    if not recorded_locator and not has_selector:
        return
    rl = dict(recorded_locator) if isinstance(recorded_locator, dict) else {}
    if has_selector and not rl.get("css_selector"):
        rl["css_selector"] = selector
    if rl:
        semantic_locator["recorded_locator"] = rl


def _build_intent_hint(
    action: str,
    target_type: str,
    text: str,
    selector: str,
    context: str,
    role: str = "",
    source: str = "rule",
    needs_llm_refinement: bool = False,
    container_anchor: Optional[Dict[str, Any]] = None,
    recorded_locator: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a standardized intent_hint dict (stepwise-sedimentation v2.0).

    P-Fix-ContainerAnchor: container_anchor carries the card/section heading
    context captured by the recorder. When target_type is "switch" (a
    no-label control), MCP templates use container_anchor to locate the
    element via Playwright Chained Locators (container:has(heading) child).

    P-Fix-RecordedLocator: recorded_locator carries the recorder's best
    selector + ordinal info into semantic_locator so execution templates can
    use selector-first location (spec Phase 2).
    """
    semantic_locator: Dict[str, Any] = {
        "context": context,
        "role": role,
    }
    if container_anchor:
        semantic_locator["container_anchor"] = container_anchor
    _attach_recorded_locator(semantic_locator, selector, recorded_locator)
    return {
        "action": action,
        "target": {
            "type": target_type,
            "text": text,
            "selector": selector,
            "semantic_locator": semantic_locator,
        },
        "context": context,
        "source": source,
        "needs_llm_refinement": needs_llm_refinement,
    }


# Action types that Layer 1 can confidently handle. Non-standard actions
# (e.g. "drag", "hover") fall through to Layer 2 / Layer 3.
# P-Fix-ClearAction: added "clear" as a first-class action so "Clear the
# search input field" / "清除搜索框" map to action=clear (locator.clear()),
# not action=fill (fill("")) which is unreliable for React-controlled inputs.
_KNOWN_ACTIONS = frozenset({"click", "fill", "select", "select_date", "navigate", "verify", "clear"})


# P-Fix-ClearAction: keywords (English + Chinese) that indicate a clear action.
# When the action text or button text contains any of these, the NL converter
# maps the intent to action="clear" instead of action="fill" or "click".
# Matching is case-insensitive whole-word match (avoids false positive on
# "clearance" / "nuclear").
_CLEAR_KEYWORDS_EN = ("clear", "clear input", "clear field", "clear search",
                      "clear text", "clear value", "reset input", "reset field",
                      "empty input", "empty field", "erase text", "remove text")
_CLEAR_KEYWORDS_ZH = ("清除", "清空", "重置输入", "清空输入", "清空搜索",
                      "清空文本", "删除内容", "清除搜索", "清空字段")


def _rule_infer_intent(features: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Layer 1: Rule-based intent inference (<10ms).

    Uses ``features.action_type`` (if provided) + ``features.tag`` /
    ``features.role`` / ``features.type`` to infer action and target_type.

    Layer 1 SUCCEEDS only when it can confidently infer BOTH action and
    target_type. If action is known but target_type can't be inferred from
    tag/role (e.g. tag=div), Layer 1 returns None so Layer 2 can fill in the
    target_type from a (context, action) template.

    Returns an intent_hint dict (source='rule') or None if no rule matches.
    """
    tag = str(features.get("tag") or "").lower()
    role = str(features.get("role") or "").lower()
    input_type = str(features.get("type") or "").lower()
    cls = str(features.get("class") or "")
    context = str(features.get("context") or "page").lower()
    text = str(features.get("text") or "")
    selector = str(features.get("selector") or "")

    # P-Fix-TargetTypeRecognition (Task 10): pass text + icon_label so
    # _infer_target_type can detect icon_button (BUTTON with empty text and
    # svg descendant). Other new types (radio/checkbox/slider) are detected
    # from role/class only.
    target_type = _infer_target_type(
        tag, role, input_type, cls,
        text=features.get("text", ""),
        icon_label=features.get("icon_label", ""),
    )
    action_type = _resolve_action_type(features)

    # Determine action: prefer explicit action_type (if standard), else infer
    # from tag/role. Non-standard action_type → action stays None → Layer 2.
    action: Optional[str] = None
    if action_type and action_type in _KNOWN_ACTIONS:
        action = action_type
    elif not action_type:
        action = _infer_action_from_target(target_type)

    # P-Fix-OptionClickSemantics: when target_type is "option", force action
    # to "select" regardless of the event type.
    #
    # Problem: Radix/Headless UI/shadcn/ui comboboxes fire `click` (not
    # `change`) when user selects an option. The pointerdown pre-snapshot
    # fix correctly captures div[role=option], but the event type is "click"
    # → _resolve_action_type returns "click" → intent.action = "click"
    # → downstream generates "Click 'X' button" instead of "Select 'X'".
    #
    # Fix: when target_type == "option", override action to "select".
    # This is semantically correct: clicking an option IS a select action,
    # regardless of whether the framework fires click or change.
    #
    # Evidence (runGuid=cfd8a498, 2026-07-24):
    #   RAW: tag=div role=option value='Content Moderation' event=click
    #   Before fix: intent.action = "click" → "Click 'Content Moderation' button"
    #   After fix:  intent.action = "select" → "Select 'Content Moderation'"
    if target_type == "option" and action != "select":
        action = "select"

    # Layer 1 needs BOTH action and target_type to succeed confidently.
    # If either is missing, defer to Layer 2 (template matching).
    if action is None or target_type is None:
        return None

    # P-Fix-ContainerAnchor: pass container_anchor from features to intent_hint.
    # This is critical for no-label controls (switch) inside containers (card).
    container_anchor = features.get("container_anchor")
    # P-Fix-RecordedLocator: pass recorded_locator from features to intent_hint
    # so execution templates can use selector-first location (spec Phase 2).
    recorded_locator = features.get("recorded_locator")

    return _build_intent_hint(
        action=action,
        target_type=target_type,
        text=text,
        selector=selector,
        context=context,
        role=role,
        source="rule",
        needs_llm_refinement=False,
        container_anchor=container_anchor,
        recorded_locator=recorded_locator,
    )


def _template_match_intent(features: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Layer 2: Template-based intent matching (<20ms).

    Matches ``(context, action_type)`` to a predefined intent template and
    fills in target_type + semantic_locator when Layer 1 couldn't infer them.

    Returns an intent_hint dict (source='template') or None if no template
    matches.
    """
    context = str(features.get("context") or "page").lower()
    action_type = _resolve_action_type(features)
    if not action_type:
        return None

    key = f"{context}:{action_type}"
    template = _INTENT_TEMPLATES.get(key)
    if template is None:
        return None

    tag = str(features.get("tag") or "").lower()
    role = str(features.get("role") or "").lower()
    input_type = str(features.get("type") or "").lower()
    cls = str(features.get("class") or "")
    text = str(features.get("text") or "")
    selector = str(features.get("selector") or "")

    # Prefer Layer 1's tag-based target_type if available; fall back to template
    # P-Fix-TargetTypeRecognition (Task 10): pass text + icon_label so
    # icon_button detection works in Layer 2 as well.
    inferred_type = _infer_target_type(
        tag, role, input_type, cls,
        text=features.get("text", ""),
        icon_label=features.get("icon_label", ""),
    )
    target_type = inferred_type or template.get("target_type", "element")

    # P-Fix-Subtype: for date picker events, refine target_type based on
    # picker_subtype (from findPickerInput: date/datetime/range/time) and
    # cell_type (from isDatePickerCell: date/time/year/month/decade/quarter/week).
    # This lets CapabilityLearned distinguish 6+ date control types instead of
    # collapsing them all into one "datepicker" bucket.
    if action_type == "select_date":
        picker_subtype = str(features.get("picker_subtype") or "").lower().strip()
        cell_type = str(features.get("cell_type") or "").lower().strip()
        # picker_subtype takes priority (describes the control type),
        # cell_type is secondary (describes what was clicked).
        _subtype = picker_subtype or cell_type or "date"
        _subtype_map = {
            "date": "datepicker",
            "datetime": "datetimepicker",
            "range": "rangepicker",
            "time": "timepicker",
            "year": "yearpicker",
            "month": "monthpicker",
            "decade": "decadepicker",
            "quarter": "quarterpicker",
            "week": "weekpicker",
        }
        target_type = _subtype_map.get(_subtype, "datepicker")

    semantic_locator = {"context": context, "role": role}
    # Merge template's semantic_locator (template values win on conflict)
    semantic_locator.update(template.get("semantic_locator", {}))

    # P-Fix-ContainerAnchor: pass container_anchor from features.
    container_anchor = features.get("container_anchor")
    if container_anchor:
        semantic_locator["container_anchor"] = container_anchor
    # P-Fix-RecordedLocator: pass recorded_locator from features to
    # semantic_locator so execution templates can use selector-first
    # location (spec Phase 2). Mirror selector into css_selector if missing.
    _attach_recorded_locator(semantic_locator, selector, features.get("recorded_locator"))

    return {
        "action": action_type,
        "target": {
            "type": target_type,
            "text": text,
            "selector": selector,
            "semantic_locator": semantic_locator,
        },
        "context": context,
        "source": "template",
        "needs_llm_refinement": False,
    }


# ─── LLM prompt ─────────────────────────────────────────────────────────────

_LLM_SYSTEM_PROMPT = """You are a test automation expert. Convert recorded browser user actions into standardized test step descriptions.

Each input action has element features: event type (click/input/change/date_pick), tag, type, class, text, aria_label, role, placeholder, label_for, label_aria_labelledby, title_attr, data_tooltip, icon_label, parent_text, container_heading, value, menu_context, menu_path, etc.

Conversion rules:
- click event on <a> → "Click '{text}' link" (use the link's visible text)
- click event on other elements → "Click '{label}' button" (use resolved label)
- click event on button[role="switch"] or button.peer.h-6.w-11 (shadcn Switch) WITH aria_label → "Toggle '{aria_label}' switch"
- click event on button[role="switch"] WITHOUT aria_label but WITH container_anchor.heading → "Toggle switch in [{heading}] card" (convention syntax for no-label controls)
- click event on input[type="checkbox"] → "Toggle '{label}' checkbox"
- input event → "Fill '{label}' input with '{value}'"
- change event → "Select '{value}' from '{label}' dropdown"
- date_pick event → "Select date '{value}' from '{label}' date picker"
- click with menu_context=submenu_title → "Expand '{menu_path}' menu"
- click with menu_path (leaf menu item) → "Navigate to '{menu_path}' menu"

Convention syntax "Toggle switch in [heading] container":
- Used when a label-less control (no aria-label/label-for) is nested in a container with a heading
- 6 supported scenarios (recorder-emitted for click/change events):
  * "Toggle switch in [heading] container"     — shadcn Switch, label-less
  * "Toggle checkbox in [heading] fieldset"     — checkbox inside <fieldset> with <legend>
  * "Select '<value>' radio in [heading] fieldset" — radio inside <fieldset> with <legend>
  * "Click '<icon>' icon in [row_text] row"     — icon button (aria-label) inside <tr>
  * "Click step in [step_label] stepper"        — <li> step inside <ol>/<ul>
  * "Select '<value>' in [label] dropdown"      — option in <select>/<combobox>
- container_type values (case-insensitive):
  * "container" (default) — try all tags
  * "card"     — prefer div
  * "section"  — prefer section
  * "fieldset" — prefer fieldset (uses <legend>)
  * "row"      — prefer tr
  * "column"   — prefer th/td (used for verify:cell, not recorder-emitted)
- The "Verify cell in [column_header] column" scenario is LLM-only (verify
  actions are not recorded, they are user-authored or LLM-generated)

Label priority (use the first non-empty value):
1. aria_label
2. label_for (text from associated <label for>)
3. label_aria_labelledby (text from aria-labelledby target)
4. placeholder
5. title_attr (native HTML title attribute)
6. data_tooltip (shadcn/Radix Tooltip content)
7. icon_label (SVG title, SVG aria-label, or sr-only text inside the element)
8. parent_text (only when container_heading is absent)
9. text

Output format — return ONLY a JSON object (no markdown, no explanation):
{
  "steps": [
    {"step_no": 1, "action": "Click 'Submit' button", "expectation": "", "parameter": ""},
    {"step_no": 2, "action": "Fill 'Username' input with 'testuser'", "expectation": "", "parameter": "testuser"},
    {"step_no": 3, "action": "Select date '2026-07-09' from 'Start Date' date picker", "expectation": "", "parameter": "2026-07-09"},
    {"step_no": 4, "action": "Navigate to 'Settings > Workspace Settings' menu", "expectation": "", "parameter": ""}
  ]
}

Rules:
- step_no starts at 1 and increments sequentially.
- expectation is always "" (empty string) — filled by the user later.
- parameter is the input/selected value for input/change/date_pick events, "" for click.
- Keep labels concise (trim whitespace, max 80 chars).
- CRITICAL: Label MUST be the element's actual text/aria_label/placeholder. Do NOT expand, infer, or rewrite based on context. If button text is "Edit", the label is "Edit" — NOT "Edit Multiplier", "Edit User", or any context-derived name. The test executor matches label against the live DOM; an inferred label will not be found and the step will fail.
- CRITICAL: parent_text is for fallback disambiguation only, NOT a source for label expansion. Never use parent_text words to extend the label.
- menu_path is a breadcrumb like "Settings > Workspace Settings" — use it verbatim in the action.
- CRITICAL — ORDER PRESERVATION:
  1. Output steps in the EXACT same order as the input features. step_no 1 corresponds to the FIRST input feature, step_no 2 to the SECOND, and so on.
  2. Do NOT reorder, merge, split, or drop steps. Each input feature MUST produce exactly ONE output step at the same position.
  3. Do NOT group similar actions (e.g., two clicks must remain two separate steps, not one combined step).
  4. The total number of output steps MUST equal the number of input features. If you receive N input features, you MUST output exactly N steps.
  5. If an input feature is ambiguous, still output a step for it at the same position — never skip or move it.
"""

_LLM_USER_TEMPLATE = "Convert these {count} recorded actions into test steps:\n\n{features_json}"


def _build_llm_messages(features_list: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Build the OpenAI chat messages for LLM conversion."""
    # Strip raw fields the LLM doesn't need (keeps token usage low)
    slim = []
    for f in features_list:
        # P-Fix-ContainerAnchor: when container_anchor is present, skip
        # parent_text. parent_text includes the heading text (e.g.,
        # "QA\n\nQA duties surcharge..."), which would leak the heading
        # into the label. The heading is captured separately.
        has_anchor = bool(f.get("container_anchor"))
        # P-Fix-IconOnlyButton: apply the same parent_text length filter as
        # _resolve_label. When parent_text is a long multi-line blob (table
        # row data), skip it and keep icon_label so the LLM uses the icon name.
        # When parent_text is a short meaningful label (< 40 chars or no
        # newline), clear icon_label so the LLM doesn't pick the raw CSS
        # class name ("pencil") over the meaningful parent_text ("Edit Multiplier").
        raw_parent_text = (f.get("parent_text") or "").strip()
        parent_too_long = (len(raw_parent_text) > 40 and "\n" in raw_parent_text) or len(raw_parent_text) > 60
        effective_parent_text = raw_parent_text if (not has_anchor and not parent_too_long) else ""
        # P-Fix-ParentTextNewline: parent_text often contains tooltip text
        # duplicated across lines (e.g., "Edit Multiplier\n\nEdit Multiplier").
        # Take only the first non-empty line so the LLM doesn't include \n
        # in label and produce action text like "Click 'Edit Multiplier\nEdit
        # Multiplier' button" that breaks button.text() matching downstream.
        if effective_parent_text and "\n" in effective_parent_text:
            first_line = effective_parent_text.split("\n")[0].strip()
            if first_line:
                effective_parent_text = first_line
            else:
                effective_parent_text = ""
        effective_icon_label = (f.get("icon_label") or "").strip() if not effective_parent_text else ""

        entry = {
            "event": f.get("event", ""),
            "tag": f.get("tag", ""),
            "type": f.get("type", ""),
            "text": _truncate(f.get("text", ""), 80),
            "aria_label": _truncate(f.get("aria_label", ""), 80),
            "role": f.get("role", ""),
            "placeholder": _truncate(f.get("placeholder", ""), 80),
            "label_for": _truncate(f.get("label_for", ""), 80),
            "label_aria_labelledby": _truncate(f.get("label_aria_labelledby", ""), 80),
            # P-Fix-LabelFallback: pass new label sources to LLM so it can
            # pick a meaningful label for icon-only / tooltip-driven buttons
            # instead of falling back to tag name.
            "title_attr": _truncate(f.get("title_attr", ""), 80),
            "data_tooltip": _truncate(f.get("data_tooltip", ""), 80),
            "icon_label": _truncate(effective_icon_label, 80),
            "value": _truncate(f.get("value", ""), 80),
            "href": f.get("href", ""),
            # P-Fix: menu context for submenu navigation
            "menu_context": f.get("menu_context", ""),
            "menu_path": f.get("menu_path", ""),
        }
        if effective_parent_text:
            entry["parent_text"] = _truncate(effective_parent_text, 80)
        elif has_anchor:
            # Provide container_anchor.heading to LLM so it knows the card
            # context (but not the full parent_text which leaks heading).
            entry["container_heading"] = (f.get("container_anchor") or {}).get("heading", "")
        slim.append(entry)
    features_json = json.dumps(slim, ensure_ascii=False, indent=2)
    user_msg = _LLM_USER_TEMPLATE.format(count=len(slim), features_json=features_json)
    return [
        {"role": "system", "content": _LLM_SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]


def _parse_llm_response(raw: str, expected_count: int) -> Optional[List[Dict[str, Any]]]:
    """Parse the LLM response into a list of TestStepItem dicts.

    Returns ``None`` if parsing fails or the output doesn't match the expected
    schema. The caller will then fall back to the rule engine.
    """
    if not raw or not isinstance(raw, str):
        return None

    text = raw.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first line (```json or ```) and last line (```)
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines).strip()

    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        # Try to extract JSON object from surrounding text
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                obj = json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                return None
        else:
            return None

    if not isinstance(obj, dict):
        return None

    steps = obj.get("steps")
    if not isinstance(steps, list):
        return None

    result = []
    for idx, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            return None
        action = step.get("action")
        if not action or not isinstance(action, str):
            return None
        result.append({
            "step_no": idx,
            "action": str(action).strip(),
            "expectation": str(step.get("expectation", "") or ""),
            "parameter": str(step.get("parameter", "") or ""),
        })

    if not result:
        return None
    return result


# ─── NLConverter ────────────────────────────────────────────────────────────

class NLConverter:
    """Converts recorded features to TestStepItem[] via LLM, with rule fallback.

    The LLM call is sync (OpenAI client) but wrapped in ``asyncio.to_thread``
    so the converter is async-friendly. On any exception (timeout, invalid
    JSON, missing API key), the rule engine kicks in.
    """

    # LLM call timeout (seconds) — the spec targets < 5s conversion latency.
    LLM_TIMEOUT_SECONDS = 15

    def __init__(
        self,
        model: str = "gpt-5.2",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ):
        """
        Args:
            model: Azure OpenAI deployment name (gpt-5.2 by default).
            api_key: Azure OpenAI key. Defaults to ``OPENAI_API_KEY`` env var.
            base_url: Azure OpenAI endpoint. Defaults to ``OPENAI_API_BASE`` env var
                      (fallback: https://xiao-me6mfnnq-eastus2.services.ai.azure.com).
        """
        self._model = model
        self._api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self._base_url = base_url or os.environ.get("OPENAI_API_BASE", "https://xiao-me6mfnnq-eastus2.services.ai.azure.com")
        self._api_version = os.environ.get("OPENAI_API_VERSION", "2025-04-01-preview")

    async def convert(self, features: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Convert a list of element-feature dicts into TestStepItem[].

        Tries LLM first, falls back to the rule engine on any failure.
        Returns at least one step per input feature (1:1 mapping guaranteed
        by the rule engine; LLM may merge/drop but the rule engine is the
        safety net).

        P-Fix-IntentBridge: regardless of LLM/rule path, attach an
        ``intent_hint`` dict to every TestStepItem by calling
        ``convert_single_step(features)``. This bridges the recorder→
        TestStepComplete intent_hint passage that was previously broken
        (the rule engine and LLM parser only produced {step_no, action,
        expectation, parameter}, losing container_anchor + recorded_locator).
        The intent_hint carries the recorder-captured locator + container
        anchor so the backend can use them for FastPath / LLM routing
        instead of re-parsing the action text (which loses semantic info).
        """
        if not features:
            return []

        # P-Fix-IntentAlignment: helper to detect action/event mismatch
        # caused by LLM reordering steps. Compares the LLM-generated step's
        # action verb against the feature's event type and logs a WARNING
        # when they disagree. This is forensic only — the caller enforces a
        # strict count check that rejects misaligned LLM output entirely.
        # However, even with matching counts, the LLM could swap two steps
        # of the same verb (e.g., two clicks); the label comparison below
        # surfaces that case for diagnosis.
        _ACTION_VERB_TO_EVENT = {
            "click": "click",
            "fill": "input",
            "select date": "date_pick",
            "select": "change",
            "navigate": "click",  # menu navigation is a click event
            "expand": "click",    # menu expansion is a click event
            "toggle": "click",    # switch/checkbox toggle is a click event
        }

        # P-Fix-LLMActionPostProcess: post-process LLM-generated action text
        # to correct common LLM misunderstandings. The LLM may not recognize
        # DOM semantics (role=switch, change-on-input) and generate wrong
        # action verbs. This function fixes the action text in-place so the
        # execution engine gets the right verb.
        #
        # Cases handled:
        #   1. role="switch" (shadcn Switch) → LLM says "Click '...' button"
        #      → fix to "Toggle '...' switch"
        #   2. change event on <input> tag → LLM says "Select ... from ...
        #      dropdown" → fix to "Fill '...' input with '...'"
        #   3. click event on <input type=checkbox> → LLM says "Click '...'
        #      button" → fix to "Toggle '...' checkbox"
        def _post_process_llm_action(step: Dict[str, Any], feat: Dict[str, Any]) -> None:
            action = step.get("action") or ""
            if not action:
                return
            role = (feat.get("role") or "").lower()
            tag = (feat.get("tag") or "").lower()
            event = (feat.get("event") or "").lower()
            input_type = (feat.get("type") or "").lower()
            cls_lower = (feat.get("class") or "").lower()
            is_switch = (
                role == "switch"
                or (tag == "button" and "peer" in cls_lower and "h-6" in cls_lower and "w-11" in cls_lower)
            )
            is_checkbox = input_type == "checkbox"
            action_lower = action.lower()

            # Case 1: switch → Toggle
            if is_switch and action_lower.startswith("click ") and "button" in action_lower:
                label = _resolve_label(feat)
                step["action"] = f"Toggle '{label}' switch"
                logger.info(
                    f"[NLConverter] post-process: switch detected → "
                    f"'{action}' → '{step['action']}'"
                )
                return

            # Case 2: change on input → Fill (not Select dropdown)
            if event == "change" and tag == "input" and action_lower.startswith("select "):
                label = _resolve_label(feat)
                value = _truncate(feat.get("value", ""), 80)
                step["action"] = f"Fill '{label}' input with '{value}'"
                step["parameter"] = value
                logger.info(
                    f"[NLConverter] post-process: change-on-input → "
                    f"'{action}' → '{step['action']}'"
                )
                return

            # Case 3: checkbox → Toggle checkbox
            if is_checkbox and event == "click" and action_lower.startswith("click ") and "button" in action_lower:
                label = _resolve_label(feat)
                step["action"] = f"Toggle '{label}' checkbox"
                logger.info(
                    f"[NLConverter] post-process: checkbox detected → "
                    f"'{action}' → '{step['action']}'"
                )
                return

            # P-Fix-OptionClickSemantics: role="option" / <option> click →
            # Select (not "Click 'X' button"). Radix/shadcn combobox fires
            # click (not change) when user selects an option. The LLM sees
            # event=click and generates "Click 'X' button" — semantically
            # wrong. Fix to "Select 'X' from 'label' dropdown".
            #
            # P-Fix-ComboboxTriggerLabel: prefer the trigger label (captured
            # at pointerdown time) over the option text as the dropdown
            # label. Without this, the description uses the option's own
            # text as both value and label → "Select 'RLHF' from 'RLHF'
            # dropdown" (wrong — should be "Filter by Service Type").
            is_option = (tag == "option" or role == "option")
            if is_option and event == "click" and action_lower.startswith("click "):
                label = _resolve_label(feat)
                value = _truncate(feat.get("value", ""), 80) or label
                trigger_label = (feat.get("combobox_trigger_label") or "").strip()
                container_anchor = feat.get("container_anchor") or {}
                anchor_heading = (container_anchor.get("heading") or "").strip()
                if trigger_label:
                    step["action"] = f"Select '{value}' from '{trigger_label}' dropdown"
                elif anchor_heading:
                    step["action"] = f"Select '{value}' in [{anchor_heading}] dropdown"
                else:
                    step["action"] = f"Select '{value}' from '{label}' dropdown"
                step["parameter"] = value
                logger.info(
                    f"[NLConverter] post-process: option click → "
                    f"'{action}' → '{step['action']}'"
                )
                return

        def _log_action_intent_alignment(idx: int, step: Dict[str, Any], feat: Dict[str, Any]) -> None:
            try:
                action_text = (step.get("action") or "").strip().lower()
                event = (feat.get("event") or "").strip().lower()
                # Extract the leading verb (first word, before any quote)
                verb = ""
                for v in ("fill", "select date", "select", "navigate", "expand", "toggle", "click"):
                    if action_text.startswith(v):
                        verb = v
                        break
                expected_event = _ACTION_VERB_TO_EVENT.get(verb, "")
                if expected_event and event and expected_event != event:
                    # Extract label from action (text inside first '...' pair)
                    label_in_action = ""
                    if "'" in step.get("action", ""):
                        parts = step.get("action", "").split("'", 2)
                        if len(parts) >= 2:
                            label_in_action = parts[1]
                    feature_label = _resolve_label(feat)
                    logger.warning(
                        f"[NLConverter] action/event mismatch at step {idx + 1}: "
                        f"action={step.get('action')!r} (verb={verb!r} expects event={expected_event!r}) "
                        f"but feature event={event!r} label={feature_label!r} "
                        f"action_label={label_in_action!r} — possible LLM reorder"
                    )
            except Exception:
                pass  # Diagnostic only — never break the main flow

        # Helper: attach intent_hint to each step from the corresponding features.
        # LLM may merge/drop steps; we attach by index when counts match, else
        # attach to as many as possible (best-effort).
        #
        # P-Fix-RecordIntentHint: attach the recorder-produced intent under
        # TWO keys:
        #   - "intent_hint" (camelCase): consumed by the standardize pass and
        #     LLM routing. May be overwritten by the backend LLM re-parse.
        #   - "record_intenthint" (immutable): preserves the recorder's original
        #     output including recorded_locator + container_anchor. The backend
        #     standardize pass MUST NOT overwrite this field; it is the
        #     authoritative source of recorder-captured selector data.
        # When a user edits a step (changing action/parameter), the backend
        # clears record_intenthint to signal "the recorder data is stale".
        #
        # P-Fix-IntentAlignment: emit a diagnostic log comparing each step's
        # action verb (Click/Fill/Select/Navigate/Toggle/Expand) against the
        # matched feature's event (click/input/change/date_pick). A mismatch
        # (e.g., action="Fill..." paired with event="click") signals that the
        # LLM reordered steps and `_attach_intent_hints` paired them by index
        # incorrectly. The caller (convert) also enforces a strict count check;
        # this log provides additional forensic evidence for debugging.
        def _attach_intent_hints(steps: List[Dict[str, Any]]) -> None:
            for idx, step in enumerate(steps):
                if idx < len(features):
                    try:
                        feat = features[idx]
                        intent_hint = self.convert_single_step(feat)
                        # P-Fix-JsonString: serialize intent_hint and
                        # record_intenthint as JSON STRINGS (not objects).
                        # The backend RecordedStepItem.IntentHint and
                        # RecordIntentHint are C# string properties — ASP.NET
                        # Core's System.Text.Json cannot deserialize a JSON
                        # object into a string property (it silently returns
                        # ""). By serializing here, the JSON payload reaches
                        # the backend as a plain string value that maps cleanly
                        # to the string property. ParseHintToken / SerializeIntentHint
                        # on the backend both handle string-typed JSON correctly.
                        hint_json = json.dumps(intent_hint, ensure_ascii=False)
                        step["intent_hint"] = hint_json
                        # Immutable recorder output — survives standardize
                        step["record_intenthint"] = hint_json
                        # P-Fix-SwitchPostProcess: LLM may not recognize
                        # role="switch" (shadcn Switch) and generate
                        # "Click '...' button" for a toggle. Post-process to
                        # correct the action text so execution uses the right
                        # Toggle verb. Also fix change-on-input (LLM may
                        # generate "Select ... from ... dropdown" for a text
                        # input that fired a change event).
                        _post_process_llm_action(step, feat)
                        # P-Fix-IntentAlignment: diagnostic log to detect
                        # action/event mismatch caused by LLM reordering.
                        _log_action_intent_alignment(idx, step, feat)
                    except Exception as ex:
                        logger.warning(
                            f"[NLConverter] intent_hint attach failed for step {idx + 1}: {ex!r}"
                        )

        # Empty input → empty output
        if not self._api_key:
            logger.info("[NLConverter] No OPENAI_API_KEY — using rule engine")
            steps = _rule_convert(features)
            _attach_intent_hints(steps)
            return steps

        try:
            llm_result = await asyncio.wait_for(
                self._call_llm(features),
                timeout=self.LLM_TIMEOUT_SECONDS,
            )
            if llm_result is not None:
                # P-Fix-OrderPreservation: enforce 1:1 mapping between LLM
                # output and input features. If the LLM reordered, merged,
                # split, or dropped steps, the count will not match and we
                # CANNOT safely attach intent_hints by index. Reject and
                # fall back to the deterministic rule engine (which is
                # guaranteed to produce exactly len(features) steps in
                # input order).
                if len(llm_result) != len(features):
                    logger.warning(
                        f"[NLConverter] LLM step count mismatch — "
                        f"got {len(llm_result)} steps for {len(features)} features; "
                        f"LLM likely reordered/merged/dropped steps. "
                        f"Falling back to rule engine to preserve 1:1 intent alignment."
                    )
                else:
                    logger.info(
                        f"[NLConverter] LLM conversion succeeded count={len(llm_result)} "
                        f"(matches features count={len(features)})"
                    )
                    _attach_intent_hints(llm_result)
                    return llm_result
            else:
                logger.warning("[NLConverter] LLM returned unparseable output — falling back to rule engine")
        except asyncio.TimeoutError:
            logger.warning(f"[NLConverter] LLM timed out ({self.LLM_TIMEOUT_SECONDS}s) — falling back to rule engine")
        except Exception as ex:
            logger.warning(f"[NLConverter] LLM call failed ({ex!r}) — falling back to rule engine")

        steps = _rule_convert(features)
        _attach_intent_hints(steps)
        return steps

    # ─── stepwise-sedimentation v2.0: convert_single_step ──────────────────
    # Returns an intent_hint dict (NOT a TestStepItem). Used by
    # RecordingSedimentationService for per-step capability sedimentation.
    # Three-layer fallback: rule engine → template matching → LLM async.

    def convert_single_step(self, features: Dict[str, Any]) -> Dict[str, Any]:
        """Convert a single recorded step's features into an intent_hint.

        Three-layer fallback (per spec §7.5):
            Layer 1 (Rule Engine, <10ms): Infer intent from tag/role/type.
            Layer 2 (Template Matching, <20ms): Match (context, action) to
                predefined templates.
            Layer 3 (LLM Async, non-blocking): Return a fallback intent marked
                ``needs_llm_refinement=True`` and schedule a fire-and-forget
                LLM refinement. The current step recording is NOT blocked.

        Args:
            features: Element features dict with keys like action_type, tag,
                role, text, selector, context, page_url, timestamp.

        Returns:
            intent_hint dict:
            {
                "action": "click",
                "target": {
                    "type": "button",
                    "text": "Submit",
                    "selector": "button:has-text('Submit')",
                    "semantic_locator": {"context": "form", "role": "button"}
                },
                "context": "form",
                "source": "rule",  # rule / template / fallback
                "needs_llm_refinement": false
            }

        Any exception is swallowed and a fallback intent is returned
        (action="unknown", source="fallback") — this method never raises.
        """
        try:
            if not features or not isinstance(features, dict):
                logger.warning(
                    "[NLConverter] convert_single_step received empty/non-dict features"
                )
                return self._fallback_intent({})

            # Layer 1: Rule engine (<10ms)
            intent = _rule_infer_intent(features)
            if intent is not None:
                logger.info(
                    f"[NLConverter] layer=rule, action={intent['action']}"
                )
                return intent

            # Layer 2: Template matching (<20ms)
            intent = _template_match_intent(features)
            if intent is not None:
                logger.info(
                    f"[NLConverter] layer=template, action={intent['action']}"
                )
                return intent

            # Layer 3: LLM async (non-blocking)
            # Return a fallback immediately + schedule fire-and-forget LLM
            # refinement. The recording is NOT blocked.
            fallback = self._fallback_intent(features)
            fallback["needs_llm_refinement"] = True
            logger.info(
                f"[NLConverter] layer=llm(fallback), action={fallback['action']}, "
                f"needs_llm_refinement=true"
            )
            self._schedule_llm_refinement(features, fallback)
            return fallback
        except Exception as ex:
            # Constraint: any exception is swallowed → fallback intent
            logger.warning(
                f"[NLConverter] convert_single_step failed ({ex!r}) — returning fallback"
            )
            safe = features if isinstance(features, dict) else {}
            return self._fallback_intent(safe)

    def _fallback_intent(self, features: Dict[str, Any]) -> Dict[str, Any]:
        """Build a fallback intent_hint (action=unknown, source=fallback).

        Used when all three layers fail or an exception is raised. The
        returned intent is safe to feed downstream but carries no semantic
        information — the caller should check ``needs_llm_refinement``.
        """
        context = str(features.get("context") or "page").lower()
        text = str(features.get("text") or "")
        selector = str(features.get("selector") or "")
        role = str(features.get("role") or "").lower()
        # P-Fix-ContainerAnchor: preserve container_anchor even in fallback
        # so MCP templates can still locate no-label controls.
        container_anchor = features.get("container_anchor")
        semantic_locator: Dict[str, Any] = {
            "context": context,
            "role": role,
        }
        if container_anchor:
            semantic_locator["container_anchor"] = container_anchor
        # P-Fix-RecordedLocator: preserve recorded_locator even in fallback
        # so execution templates can use selector-first location (spec Phase 2).
        _attach_recorded_locator(semantic_locator, selector, features.get("recorded_locator"))
        return {
            "action": "unknown",
            "target": {
                "type": "element",
                "text": text,
                "selector": selector,
                "semantic_locator": semantic_locator,
            },
            "context": context,
            "source": "fallback",
            "needs_llm_refinement": False,
        }

    def _schedule_llm_refinement(
        self, features: Dict[str, Any], fallback: Dict[str, Any]
    ) -> None:
        """Schedule async LLM refinement (fire-and-forget, non-blocking).

        Must NOT block or raise. If a running event loop is available, the
        refinement is scheduled via ``create_task``; otherwise it is deferred
        to the caller (which can check ``needs_llm_refinement`` and handle it
        via the sedimentation service's async queue).
        """
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._refine_via_llm_async(features, fallback))
            logger.debug("[NLConverter] scheduled LLM refinement task")
        except RuntimeError:
            # No running event loop — caller handles via needs_llm_refinement
            logger.debug(
                "[NLConverter] no running loop — LLM refinement deferred to caller"
            )
        except Exception as ex:
            logger.debug(
                f"[NLConverter] LLM refinement scheduling skipped ({ex!r})"
            )

    async def _refine_via_llm_async(
        self, features: Dict[str, Any], fallback: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Layer 3: Async LLM refinement of the fallback intent.

        Phase 1 stub: logs and returns the fallback unchanged. The actual LLM
        call will be wired when RecordingSedimentationService integrates this
        converter (it owns the async queue and the per-step LLM prompt). This
        method must NOT raise — failures are logged and the fallback is kept.
        """
        try:
            if not self._api_key:
                logger.debug(
                    "[NLConverter] LLM refinement skipped — no API key"
                )
                return fallback
            # Phase 1 stub — returns fallback unchanged. When a real LLM call
            # is wired, replace `refined = fallback` with the LLM result.
            logger.debug(
                "[NLConverter] LLM refinement stub called — returning fallback"
            )
            refined = fallback
            # P-Fix-TargetTypeAliases (Task 10): normalize LLM-emitted
            # target_type aliases (toggle/radio_button/icon/action_icon) to
            # the canonical supported set. Applies to the LLM refinement
            # path so downstream consumers see a consistent vocabulary.
            refined = self._normalize_intent_target_type(refined)
            # P-Fix-RecordedLocator (spec Phase 2, SubTask 2.3): restore
            # recorded_locator if the LLM dropped it. Programmatic copy-back
            # is safer than asking the LLM to preserve the field.
            return self._restore_recorded_locator(refined, fallback)
        except Exception as ex:
            logger.warning(
                f"[NLConverter] LLM refinement failed ({ex!r}) — keeping fallback"
            )
            return fallback

    @staticmethod
    def _normalize_intent_target_type(intent: Dict[str, Any]) -> Dict[str, Any]:
        """Apply _TARGET_TYPE_ALIASES to an intent_hint's target.type.

        Maps LLM-emitted target_type aliases (toggle, radio_button, icon,
        action_icon) to the canonical supported set (switch, radio,
        icon_button). Defensive: never raises on malformed intent shape.

        Called by _refine_via_llm_async after the LLM returns a refined
        intent, before recorded_locator restoration.
        """
        try:
            target = intent.get("target") or {}
            raw_type = target.get("type")
            if not raw_type or not isinstance(raw_type, str):
                return intent
            normalized = _normalize_target_type(raw_type)
            if normalized != raw_type:
                target["type"] = normalized
                intent["target"] = target
                logger.info(
                    f"[NLConverter] normalized target_type: "
                    f"{raw_type!r} → {normalized!r}"
                )
        except Exception:
            # Defensive: never let normalization break the refinement flow
            pass
        return intent

    @staticmethod
    def _restore_recorded_locator(
        refined: Dict[str, Any], fallback: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Restore recorded_locator into a refined intent if LLM dropped it.

        Per spec (Phase 2, SubTask 2.3): the LLM refinement path must not
        lose recorded_locator. After LLM refinement, if the refined
        IntentHint lacks recorded_locator but the fallback had it, copy it
        over programmatically. This is safer than asking the LLM to preserve
        the field.

        Called by _refine_via_llm_async before returning the refined intent.
        """
        try:
            fallback_sl = (
                (fallback.get("target") or {}).get("semantic_locator") or {}
            )
            fallback_rl = fallback_sl.get("recorded_locator")
            if not fallback_rl:
                return refined
            refined_target = refined.setdefault("target", {})
            refined_sl = refined_target.setdefault("semantic_locator", {})
            if not refined_sl.get("recorded_locator"):
                refined_sl["recorded_locator"] = fallback_rl
        except Exception:
            # Defensive: never let restoration break the refinement flow
            pass
        return refined

    async def _call_llm(self, features: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
        """Call the LLM synchronously (in a worker thread) and parse the result."""
        messages = _build_llm_messages(features)
        # OpenAI client is sync — run in a thread to avoid blocking the event loop
        raw = await asyncio.to_thread(self._call_openai_sync, messages)
        return _parse_llm_response(raw, expected_count=len(features))

    def _call_openai_sync(self, messages: List[Dict[str, str]]) -> str:
        """Synchronous Azure OpenAI call (runs in a worker thread)."""
        from openai import AzureOpenAI

        client = AzureOpenAI(
            azure_endpoint=self._base_url,
            api_key=self._api_key,
            api_version=self._api_version,
        )
        response = client.chat.completions.create(
            model=self._model,
            messages=messages,
            response_format={"type": "text"},
            max_completion_tokens=4096,
            temperature=0.1,
        )
        if response.choices and response.choices[0].message:
            return response.choices[0].message.content or ""
        return ""


# ─── Module-level convenience function ──────────────────────────────────────

_default_converter: Optional[NLConverter] = None


def convert_features(features: List[Dict[str, Any]]) -> "asyncio.Future[List[Dict[str, Any]]]":
    """Convenience wrapper: convert features using a shared NLConverter instance.

    Returns a coroutine (awaitable) so callers can ``await convert_features(...)``.
    """
    global _default_converter
    if _default_converter is None:
        _default_converter = NLConverter()
    return _default_converter.convert(features)
