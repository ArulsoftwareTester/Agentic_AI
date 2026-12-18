"""
Engine-Layer Self-Healing for Playwright Script Execution.

Applied when script execution fails. Strategies are tried in diagnosis-driven
order (P1 enhancement):
1. detect_async_navigation — URL changed during failed script (auto-nav happened)
2. wait_for_navigation — re-exec with no_wait_after + wait_for_url after click
3. retry_with_force_click — re-exec with force=True on click calls
4. retry_with_extended_timeout — re-exec with 2x timeout

The strategy ORDER is determined by `page_diagnoser._build_strategy_order`
based on real-time page diagnosis (link_type majority, overlay presence).
On diagnosis failure, falls back to default order (zero regression).

This is the ONLY self-healing mechanism. Scripts themselves are pure native
Playwright code and do NOT contain self-healing logic.

Design principles:
- Single file, ~250 lines, easy to maintain
- Diagnosis-driven strategy ordering (P1)
- Maximum 3 re-executions per failed script
- Returns diagnostics on which strategy healed the failure
"""

import asyncio
import logging
import re
from typing import Any, Awaitable, Callable, Dict, List

# Support both package import (from .page_diagnoser) and direct module import
# (when tests add src/playwright_server to sys.path and import engine_self_healing)
try:
    from .page_diagnoser import (
        PageDiagnosis,
        _build_strategy_order,
        diagnose_page,
        diagnosis_to_dict,
    )
except ImportError:  # pragma: no cover - direct module import path
    from page_diagnoser import (
        PageDiagnosis,
        _build_strategy_order,
        diagnose_page,
        diagnosis_to_dict,
    )

logger = logging.getLogger(__name__)

# Default strategy order (used when diagnosis is empty/fallback).
# Diagnosis-driven ordering may permute this list, but the set is always the same.
DEFAULT_STRATEGIES: List[str] = [
    "detect_async_navigation",
    "wait_for_navigation",
    "retry_with_force_click",
    "retry_with_extended_timeout",
]

# Errors that indicate navigation may have interrupted the script
# (element not found after click, timeout waiting for selector, etc.)
_NAVIGATION_ERROR_PATTERNS = [
    "timeout",
    "not visible",
    "not found",
    "element is not attached",
    "waiting for selector",
    "waiting for element",
]

# Regex to detect and sanitize legacy click_with_self_heal calls in locked scripts.
# Old locked scripts may contain: diag = await click_with_self_heal(page, locator, timeout=15000)
#   followed by: if not diag.success: await locator.click(timeout=15000)
# This pattern replaces the entire block with a pure native click.
_LEGACY_SELF_HEAL_PATTERN = re.compile(
    r"#\s*P4:.*\n\s*diag\s*=\s*await\s+click_with_self_heal\([^)]+\)\s*\n"
    r"\s*if\s+not\s+diag\.success:\s*\n"
    r"\s*try:\s*\n"
    r"\s*await\s+\w+\.click\([^)]+\)\s*\n"
    r"\s*except\s+Exception:\s*\n"
    r"\s*pass\s*\n",
    re.DOTALL,
)

# Simpler pattern: just the click_with_self_heal call line (fallback)
_LEGACY_SELF_HEAL_CALL_PATTERN = re.compile(
    r"diag\s*=\s*await\s+click_with_self_heal\([^)]+\)\s*\n"
)


def sanitize_legacy_script(script: str) -> str:
    """Sanitize legacy locked scripts that contain click_with_self_heal calls.

    Old locked scripts (pre-P0 cleanup) may contain calls to the removed
    click_with_self_heal function. This function replaces those calls with
    pure native Playwright clicks, ensuring legacy locked scripts remain
    executable without the injected function.

    Args:
        script: The script string that may contain legacy click_with_self_heal calls.

    Returns:
        Sanitized script string with click_with_self_heal replaced by native clicks.
    """
    if "click_with_self_heal" not in script:
        return script

    # Pattern 1: Full block with P4 comment + diag assignment + if not diag.success fallback
    def _replace_full_block(m: re.Match) -> str:
        # Extract the locator and timeout from the fallback click call
        block = m.group(0)
        click_match = re.search(r"await\s+(\w+)\.click\(([^)]+)\)", block)
        if click_match:
            locator = click_match.group(1)
            args = click_match.group(2)
            return f"await {locator}.click({args})\n"
        return "await last_locator.click(timeout=15000)\n"

    script = _LEGACY_SELF_HEAL_PATTERN.sub(_replace_full_block, script)

    # Pattern 2: Standalone click_with_self_heal call (without the if not diag.success block)
    # Replace with a comment indicating it was sanitized
    script = _LEGACY_SELF_HEAL_CALL_PATTERN.sub(
        "# [sanitized] click_with_self_heal removed, using native click below\n",
        script,
    )

    # Also remove any remaining references to diag.success that would cause NameError
    script = re.sub(
        r"if\s+not\s+diag\.success:\s*\n\s*try:\s*\n\s*await\s+\w+\.click\([^)]+\)\s*\n\s*except\s+Exception:\s*\n\s*pass\s*\n",
        "",
        script,
    )

    # P1.5: Remove residual "if diag.success:" blocks that reference undefined `diag`
    # These remain after click_with_self_heal call was sanitized. The block structure is:
    #   # [sanitized] click_with_self_heal removed, using native click below
    #   if diag.success:
    #       return json.dumps({"status": "passed"})
    #   # Self-heal failed: ... (optional comment lines)
    #   if click_sel == "a":
    #       return json.dumps({"status": "failed", ...})
    # Replace the whole block with a native click + return passed
    script = re.sub(
        r"#\s*\[sanitized\][^\n]*\n"
        r"\s*if\s+diag\.success:\s*\n"
        r"\s*return\s+json\.dumps\([^)]+\)\s*\n"
        r"(?:\s*#[^\n]*\n)*"  # optional comment lines
        r"\s*(?:if\s+click_sel\s*==\s*['\"]a['\"]:\s*\n\s*return\s+json\.dumps\([^)]+\)\s*\n)?",
        "await el.click(timeout={FAST_TIMEOUT})\n"
        "                                    return json.dumps({\"status\": \"passed\"})\n",
        script,
    )

    # P1.6: Remove any remaining bare "if diag.success:" or "if not diag.success:" references
    # that would cause NameError (defensive cleanup)
    script = re.sub(
        r"\s*if\s+(not\s+)?diag\.success:\s*\n\s*[^#\n]*\n",
        "\n",
        script,
    )

    return script


def _is_navigation_related_error(error: str) -> bool:
    """Check if error suggests navigation interrupted script execution."""
    error_lower = error.lower()
    return any(pattern in error_lower for pattern in _NAVIGATION_ERROR_PATTERNS)


async def heal_and_retry(
    page: Any,
    script: str,
    url_before: str,
    original_error: str,
    exec_fn: Callable[[str], Awaitable[Dict[str, Any]]],
) -> Dict[str, Any]:
    """Try each self-healing strategy, return first success or last failure.

    Strategy order is determined by real-time page diagnosis (P1):
    - diagnose_page classifies link_type majority + overlay presence
    - _build_strategy_order reorders strategies based on diagnosis
    - On diagnosis failure, falls back to DEFAULT_STRATEGIES (zero regression)

    Args:
        page: Playwright Page object.
        script: Original script string (pure native, no injected functions).
        url_before: URL before script execution (for navigation detection).
        original_error: Error message from first execution.
        exec_fn: Async callable(script: str) -> Dict[str, Any] that executes script on page.
            The dict has "status" ("passed"/"failed") and optionally "error".

    Returns:
        Dict with:
        - "status": "passed" or "failed"
        - "error": error message (if failed)
        - "healed_by": strategy name (if healed)
        - "diagnosis": link_type_majority (for observability)
        - "note": additional info
    """
    # P1: Diagnose page before selecting strategy order
    diagnosis = await diagnose_page(page, url_before, script)
    strategy_order = _build_strategy_order(diagnosis)
    logger.info(
        f"[EngineSelfHeal] Diagnosis: majority={diagnosis.link_type_majority} "
        f"overlay={diagnosis.has_overlay} hash_changed={diagnosis.url_hash_changed} "
        f"source={diagnosis.diagnosis_source} | strategy_order={strategy_order}"
    )

    # Iterate strategies in diagnosis-driven order
    for strategy_name in strategy_order:
        # Strategy 1 (detect_async_navigation) is zero-cost: no re-exec,
        # just check if URL already changed during the failed execution.
        if strategy_name == "detect_async_navigation":
            url_after = page.url
            if url_after != url_before and _is_navigation_related_error(
                original_error
            ):
                logger.info(
                    f"[EngineSelfHeal] Strategy detect_async_navigation: "
                    f"URL changed {url_before} -> {url_after}, "
                    f"error is navigation-related"
                )
                try:
                    await page.wait_for_load_state(
                        "domcontentloaded", timeout=10000
                    )
                    await asyncio.sleep(0.5)  # SPA route settle
                    return {
                        "status": "passed",
                        "healed_by": "detect_async_navigation",
                        "diagnosis": diagnosis.link_type_majority,
                        "note": f"URL changed to {url_after}",
                    }
                except Exception as e:
                    logger.debug(
                        f"[EngineSelfHeal] detect_async_navigation "
                        f"wait_for_load_state failed: {e}"
                    )
                    continue  # fall through to next strategy

        # Strategies 2-4: re-execute with script modifications
        healed_script = _apply_strategy(script, strategy_name, url_before)
        if healed_script == script:
            logger.debug(
                f"[EngineSelfHeal] Strategy {strategy_name}: "
                f"not applicable, skipping"
            )
            continue

        logger.info(
            f"[EngineSelfHeal] Retrying with strategy: {strategy_name}"
        )
        try:
            result = await exec_fn(healed_script)
            if result.get("status") == "passed":
                result["healed_by"] = strategy_name
                result["diagnosis"] = diagnosis.link_type_majority
                logger.info(
                    f"[EngineSelfHeal] Strategy {strategy_name} SUCCEEDED "
                    f"(diagnosis={diagnosis.link_type_majority})"
                )
                return result
            logger.debug(
                f"[EngineSelfHeal] Strategy {strategy_name} failed: "
                f"{result.get('error', 'unknown')}"
            )
        except Exception as e:
            logger.debug(
                f"[EngineSelfHeal] Strategy {strategy_name} exception: {e}"
            )
            continue

    logger.warning(
        f"[EngineSelfHeal] All strategies exhausted. "
        f"Diagnosis={diagnosis.link_type_majority}, "
        f"original error: {original_error}"
    )
    return {
        "status": "failed",
        "error": original_error,
        "diagnosis": diagnosis.link_type_majority,
        "note": "All self-healing strategies exhausted",
    }


def _apply_strategy(script: str, strategy_name: str, url_before: str = "") -> str:
    """Apply strategy transformation to script.

    Args:
        script: Original script string.
        strategy_name: Strategy to apply.
        url_before: URL before execution (used by wait_for_navigation).

    Returns:
        Modified script string. Returns original script if strategy not applicable.
    """
    if strategy_name == "retry_with_force_click":
        return _apply_force_click(script)

    if strategy_name == "retry_with_extended_timeout":
        return _apply_extended_timeout(script)

    if strategy_name == "wait_for_navigation":
        return _apply_wait_for_navigation(script, url_before)

    return script


def _apply_force_click(script: str) -> str:
    """Add force=True to click() calls that don't already have it.

    Handles all click() variants:
    - .click() → .click(force=True)
    - .click(timeout=5000) → .click(force=True, timeout=5000)
    - .click(no_wait_after=True) → .click(force=True, no_wait_after=True)
    Skips: .click(force=True, ...) (already has force)
    """
    if ".click(" not in script:
        return script

    def add_force(match: re.Match) -> str:
        full = match.group(0)
        # Already has force=True, skip
        if "force=True" in full:
            return full
        args = match.group(1).strip()
        if args:
            return f".click(force=True, {args})"
        return ".click(force=True)"

    # Match .click( ... ) — non-greedy, handles single-line calls
    return re.sub(r"\.click\(([^)]*)\)", add_force, script)


def _apply_extended_timeout(script: str) -> str:
    """Double all timeout= keyword argument values in the script.

    Pattern: `timeout=X` -> `timeout=2X`
    Only matches keyword argument `timeout=`, not positional args in wait_for_timeout(X).
    """
    if "timeout=" not in script:
        return script

    def double_timeout(match: re.Match) -> str:
        value = int(match.group(1))
        return f"timeout={value * 2}"

    return re.sub(r"timeout=(\d+)", double_timeout, script)


def _apply_wait_for_navigation(script: str, url_before: str = "") -> str:
    """Add no_wait_after=True to first click() and wait_for_url after it.

    Playwright best practice for SPA navigation:
    1. click(no_wait_after=True) — let click return immediately
    2. page.wait_for_url(url_pattern) — explicitly wait for URL change

    This avoids the common issue where click() waits for navigation that
    never triggers a load event (SPA route change).

    Args:
        script: Original script string.
        url_before: URL before execution. If provided, wait for URL to differ
            from this value. Otherwise wait for any URL change.
    """
    if "wait_for_url" in script or ".click(" not in script:
        return script

    # Build the wait_for_url line
    # Use a string comparison to avoid lambda closure issues with page.url
    if url_before:
        # Escape quotes in URL for safe embedding
        safe_url = url_before.replace("'", "\\'")
        wait_call = (
            f"await page.wait_for_url("
            f"lambda u: u != '{safe_url}', timeout=10000)"
        )
    else:
        wait_call = "await page.wait_for_url(lambda u: u != page.url, timeout=10000)"

    lines = script.split("\n")
    for i, line in enumerate(lines):
        if ".click(" in line and "await" in line:
            indent = len(line) - len(line.lstrip())

            # Add no_wait_after=True to this click() call (if not present)
            if "no_wait_after" not in line:
                lines[i] = _add_no_wait_after_to_click(line)

            # Insert wait_for_url after the click line
            wait_line = " " * indent + wait_call
            lines.insert(i + 1, wait_line)
            break

    return "\n".join(lines)


def _add_no_wait_after_to_click(line: str) -> str:
    """Add no_wait_after=True to a click() call in the given line."""
    # Find .click( in the line
    click_match = re.search(r"\.click\(([^)]*)\)", line)
    if not click_match:
        return line

    args = click_match.group(1).strip()
    if args:
        new_call = f".click(no_wait_after=True, {args})"
    else:
        new_call = ".click(no_wait_after=True)"

    return line[: click_match.start()] + new_call + line[click_match.end():]
