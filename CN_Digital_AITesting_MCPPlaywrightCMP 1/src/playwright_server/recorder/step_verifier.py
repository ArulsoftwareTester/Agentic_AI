"""Step Verifier — lightweight probe validation for recorded steps.

After recording completes and NL conversion produces TestStepItem[], this
module verifies each step by probing the live DOM (page.evaluate) to check
if the target element actually exists. It does NOT click or fill — only
checks element presence (count > 0).

This catches the #1 recorder bug: LLM inferring a label that doesn't match
any real DOM element (e.g., "Edit Multiplier" when the button text is just
"Edit"). Without verification, the bad label is inserted into TestStepComplete
and the step fails on the next run.

Limitation: the page state at stop_recording time may differ from when each
step was recorded (user may have navigated across pages). Steps whose
elements are on a different page will show "not found on current page" —
this is a false positive for cross-page steps. The warning text notes this.

Usage:
    from .step_verifier import verify_steps_with_probe
    verified = await verify_steps_with_probe(page, steps)
    # steps now have `verify_warning` field (None if OK, string if not found)
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from src.log import logger

# ─── JS probe: check if a target element exists on the current page ───
# Reuses the same text-match strategy as control_inspector.py's _PROBE_JS
# Strategy C, but returns only found/not-found (no DOM walk-up).
_PROBE_JS = """(args) => {
  const label = (args.label || '').toLowerCase();
  const action = args.action || 'click';
  if (!label) return { found: true, reason: 'no_label' };

  function isVisible(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0
      && getComputedStyle(el).visibility !== 'hidden'
      && getComputedStyle(el).display !== 'none';
  }

  // Strategy A: input/textarea/select with placeholder/aria-label (fill/select)
  if (action === 'fill' || action === 'select') {
    const inputs = document.querySelectorAll('input, textarea, select');
    for (const inp of inputs) {
      if (!isVisible(inp)) continue;
      const ph = (inp.placeholder || '').toLowerCase();
      const al = (inp.getAttribute('aria-label') || '').toLowerCase();
      if (ph && ph.includes(label)) return { found: true, reason: 'placeholder_match' };
      if (al && al.includes(label)) return { found: true, reason: 'aria_label_match' };
    }
  }

  // Strategy B: label[for] -> input
  const labels = document.querySelectorAll('label');
  for (const lab of labels) {
    if (!isVisible(lab)) continue;
    const txt = (lab.innerText || '').trim().toLowerCase();
    if (!txt || !txt.includes(label)) continue;
    const forId = lab.getAttribute('for');
    if (forId) {
      const inp = document.getElementById(forId);
      if (inp && isVisible(inp)) return { found: true, reason: 'label_for_match' };
    }
    const inner = lab.querySelector('input, textarea, select');
    if (inner && isVisible(inner)) return { found: true, reason: 'label_nested_match' };
  }

  // Strategy C: text match on clickable elements (click)
  if (action === 'click') {
    // Check buttons, links, role=button, and shadcn cards
    const candidates = document.querySelectorAll(
      'button, a, [role="button"], div.rounded-lg.border.bg-card'
    );
    for (const el of candidates) {
      if (!isVisible(el)) continue;
      const txt = (el.innerText || el.textContent || '').trim();
      if (!txt) continue;
      // Exact or partial match (label is the button text, should match closely)
      if (txt.toLowerCase() === label) return { found: true, reason: 'exact_text_match' };
      if (txt.toLowerCase().includes(label) && txt.length < 200) {
        return { found: true, reason: 'partial_text_match' };
      }
    }
  }

  // Strategy D: text match on any small leaf element (fallback for click)
  if (action === 'click') {
    const leaves = document.querySelectorAll('div, span, label, p, td, th, h1, h2, h3, h4, h5, h6');
    for (const el of leaves) {
      if (!isVisible(el)) continue;
      if (el.children.length > 3) continue;
      const txt = (el.innerText || '').trim();
      if (!txt) continue;
      if (txt.toLowerCase().includes(label) && txt.length < 100) {
        return { found: true, reason: 'leaf_text_match' };
      }
    }
  }

  return { found: false, reason: 'not_found' };
}"""


def _extract_label_and_action(step_action: str) -> tuple[str, str]:
    """Extract (action_type, label) from a step action string.

    Examples:
        "Click 'Submit' button" → ("click", "Submit")
        "Fill 'Username' input with 'testuser'" → ("fill", "Username")
        "Select 'Active' from 'Status' dropdown" → ("select", "Status")
        "Navigate to 'Settings > Users' menu" → ("navigate", "")
    """
    if not step_action:
        return "", ""

    # Click 'X' button/link/tab/menu
    m = re.match(r"Click\s+'([^']+)'", step_action, re.IGNORECASE)
    if m:
        return "click", m.group(1)

    # Fill 'X' input with 'Y'
    m = re.match(r"Fill\s+'([^']+)'", step_action, re.IGNORECASE)
    if m:
        return "fill", m.group(1)

    # Select 'Y' from 'X' dropdown
    m = re.match(r"Select\s+[^']+from\s+'([^']+)'", step_action, re.IGNORECASE)
    if m:
        return "select", m.group(1)

    # Select date 'Y' from 'X' date picker
    m = re.match(r"Select\s+date\s+[^']+from\s+'([^']+)'", step_action, re.IGNORECASE)
    if m:
        return "select", m.group(1)

    # Navigate / Expand menu — skip verification (navigation target)
    if re.match(r"(Navigate|Expand)\s+", step_action, re.IGNORECASE):
        return "navigate", ""

    return "", ""


async def verify_steps_with_probe(page, steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Verify each step by probing the live DOM for the target element.

    Adds `verify_warning` field to each step:
      - None if the element was found (or step is navigation type)
      - String warning if the element was not found

    Does NOT modify the action text or label — only adds diagnostic info.

    Args:
        page: Playwright Page object (must be the same page used during recording).
        steps: List of TestStepItem dicts.

    Returns:
        The same list with `verify_warning` field added to each step.
    """
    if not steps:
        return steps

    try:
        if not page or page.is_closed():
            logger.warning("[StepVerifier] page closed — skipping verification")
            for s in steps:
                s["verify_warning"] = None
            return steps
    except Exception:
        for s in steps:
            s["verify_warning"] = None
        return steps

    verified_count = 0
    warning_count = 0

    for step in steps:
        action_text = step.get("action", "")
        action_type, label = _extract_label_and_action(action_text)

        # Skip navigation/menu steps — can't verify on current page
        if action_type == "navigate" or not label:
            step["verify_warning"] = None
            continue

        try:
            result = await page.evaluate(_PROBE_JS, {"label": label, "action": action_type})
            if result and result.get("found"):
                step["verify_warning"] = None
                verified_count += 1
                logger.info(
                    f"[StepVerifier] step_no={step.get('step_no')} "
                    f"label='{label}' action={action_type} → FOUND ({result.get('reason')})"
                )
            else:
                warning = (
                    f"Element '{label}' ({action_type}) not found on current page. "
                    f"This may be a recorder label inference error "
                    f"(check if '{label}' matches the actual button/input text). "
                    f"If this step is on a different page, this warning can be ignored."
                )
                step["verify_warning"] = warning
                warning_count += 1
                logger.warning(
                    f"[StepVerifier] step_no={step.get('step_no')} "
                    f"label='{label}' action={action_type} → NOT FOUND"
                )
        except Exception as ex:
            step["verify_warning"] = None
            logger.error(f"[StepVerifier] step_no={step.get('step_no')} probe error: {ex}")

    logger.info(
        f"[StepVerifier] verification complete: "
        f"{verified_count} found, {warning_count} warnings, "
        f"{len(steps) - verified_count - warning_count} skipped"
    )
    return steps
