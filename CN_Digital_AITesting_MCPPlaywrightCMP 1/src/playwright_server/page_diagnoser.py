"""
Page Diagnoser for Engine-Layer Self-Healing.

Single-purpose module that performs a real-time, lightweight (<50ms) page
diagnosis when a script execution fails. The diagnosis drives strategy
reordering in `engine_self_healing.heal_and_retry`.

Design principles:
- Single `page.evaluate` call, never raises
- Returns `PageDiagnosis` dataclass with link_type majority + overlay + hash
- On any error (page closed, evaluate failed), returns empty diagnosis
  → caller falls back to default strategy order (zero regression)
"""

import logging
from dataclasses import dataclass, asdict
from typing import Any, List
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


@dataclass
class PageDiagnosis:
    """Result of a single page diagnosis call.

    Fields are intentionally simple primitives for easy logging/serialization.
    """

    link_type_majority: str  # "real_link" | "spa_link" | "mixed" | "unknown"
    has_overlay: bool        # loading mask / modal visible
    url_hash_changed: bool   # page.url hash differs from url_before
    has_click_in_script: bool  # script contains .click(
    visible_link_count: int  # for logging
    diagnosis_source: str    # "real_diagnosis" | "fallback_empty"


# JavaScript executed in a single page.evaluate call.
# Returns counts of real_link vs spa_link, overlay visibility, and current URL.
_DIAGNOSE_JS = """(urlBefore) => {
    const links = Array.from(document.querySelectorAll('a'));
    const visible = links.filter(a => {
        try {
            const r = a.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
        } catch (e) {
            return false;
        }
    });
    let real = 0, spa = 0;
    visible.forEach(a => {
        const href = a.getAttribute('href') || '';
        // real_link: has a navigable URL (not '#', not 'javascript:', not root-relative)
        const hasRealHref = href && href !== '#'
            && !href.startsWith('javascript:')
            && !href.startsWith('/');
        if (hasRealHref) real++; else spa++;
    });
    // Check overlay presence (Element Plus + Ant Design + generic)
    const overlay = document.querySelector(
        '.el-loading-mask, .ant-modal-wrap, .el-overlay, .ant-spin-container'
    );
    let overlayVisible = false;
    if (overlay) {
        try {
            overlayVisible = overlay.offsetParent !== null;
        } catch (e) {
            overlayVisible = false;
        }
    }
    return {
        real_link_count: real,
        spa_link_count: spa,
        has_overlay: overlayVisible,
        current_url: window.location.href,
        current_hash: window.location.hash
    };
}"""


def _empty_diagnosis(script: str, reason: str) -> PageDiagnosis:
    """Build an empty diagnosis used when diagnosis cannot be performed.

    The empty diagnosis causes `_build_strategy_order` to return the default
    order, identical to pre-P1 behavior — zero regression risk.
    """
    return PageDiagnosis(
        link_type_majority="unknown",
        has_overlay=False,
        url_hash_changed=False,
        has_click_in_script=".click(" in script,
        visible_link_count=0,
        diagnosis_source=f"fallback_empty:{reason}",
    )


def _classify_majority(real_count: int, spa_count: int) -> str:
    """Classify link type majority from counts.

    Rules:
    - 0 visible links → "unknown"
    - one side > 2x the other → that side wins
    - otherwise → "mixed"
    """
    total = real_count + spa_count
    if total == 0:
        return "unknown"
    if real_count > 0 and spa_count == 0:
        return "real_link"
    if spa_count > 0 and real_count == 0:
        return "spa_link"
    # Both non-zero: check 2x majority
    if real_count >= spa_count * 2:
        return "real_link"
    if spa_count >= real_count * 2:
        return "spa_link"
    return "mixed"


def _hash_changed(url_before: str, current_hash: str) -> bool:
    """Check if URL hash changed between url_before and current_hash.

    current_hash comes from window.location.hash which includes the leading '#'.
    urlparse().fragment does NOT include the '#', so we strip it for comparison.
    Malformed URLs (no scheme/netloc) conservatively return False.
    """
    if not url_before or not current_hash:
        return False
    try:
        parsed = urlparse(url_before)
        # Malformed URL (no scheme and no netloc) → can't reliably compare
        if not parsed.scheme and not parsed.netloc:
            return False
        before_hash = parsed.fragment
        # Normalize: strip leading '#' from current_hash (JS includes it)
        normalized_current = current_hash.lstrip("#")
        return before_hash != normalized_current
    except Exception:
        return False


async def diagnose_page(
    page: Any, url_before: str, script: str
) -> PageDiagnosis:
    """Perform a single page.evaluate diagnosis, <50ms, never raises.

    Args:
        page: Playwright Page object.
        url_before: URL before the failed script execution.
        script: The failed script string (used to detect .click( presence).

    Returns:
        PageDiagnosis with link_type_majority, has_overlay, url_hash_changed,
        has_click_in_script, visible_link_count, diagnosis_source.
        On any error, returns empty diagnosis (fallback to default order).
    """
    try:
        # Fast-fail if page is closed (TargetClosedError etc.)
        if page.is_closed():
            return _empty_diagnosis(script, "page_closed")

        result = await page.evaluate(_DIAGNOSE_JS, url_before)

        real_count = int(result.get("real_link_count", 0))
        spa_count = int(result.get("spa_link_count", 0))
        has_overlay = bool(result.get("has_overlay", False))
        current_hash = str(result.get("current_hash", ""))
        current_url = str(result.get("current_url", ""))

        majority = _classify_majority(real_count, spa_count)
        hash_changed = _hash_changed(url_before, current_hash)

        diagnosis = PageDiagnosis(
            link_type_majority=majority,
            has_overlay=has_overlay,
            url_hash_changed=hash_changed,
            has_click_in_script=".click(" in script,
            visible_link_count=real_count + spa_count,
            diagnosis_source="real_diagnosis",
        )
        logger.info(
            f"[Diagnoser] real={real_count} spa={spa_count} "
            f"majority={majority} overlay={has_overlay} "
            f"hash_changed={hash_changed} url={current_url[:80]}"
        )
        return diagnosis

    except Exception as e:
        logger.debug(f"[Diagnoser] evaluate failed: {e}")
        return _empty_diagnosis(script, "evaluate_failed")


def _build_strategy_order(diagnosis: PageDiagnosis) -> List[str]:
    """Build strategy order based on page diagnosis.

    Always returns a list of 4 strategy names (permutation of STRATEGIES).
    On empty/fallback diagnosis, returns default order (zero regression).

    Strategy selection logic:
    - spa_link + click in script → wait_for_navigation first
      (SPA route changes need explicit wait_for_url)
    - overlay present → force_click first
      (overlay interception is the most likely cause)
    - real_link majority → default order (detect_async is optimal)
    - default → default order
    """
    base = [
        "detect_async_navigation",
        "wait_for_navigation",
        "retry_with_force_click",
        "retry_with_extended_timeout",
    ]

    # Fallback diagnosis → default order (identical to pre-P1 behavior)
    if diagnosis.diagnosis_source != "real_diagnosis":
        return base

    # SPA links + click in script → wait_for_navigation first
    if diagnosis.link_type_majority == "spa_link" and diagnosis.has_click_in_script:
        return [
            "wait_for_navigation",
            "detect_async_navigation",
            "retry_with_force_click",
            "retry_with_extended_timeout",
        ]

    # Overlay present → force_click first (bypass interception)
    if diagnosis.has_overlay:
        return [
            "retry_with_force_click",
            "wait_for_navigation",
            "detect_async_navigation",
            "retry_with_extended_timeout",
        ]

    # real_link majority + URL changed → detect_async first (zero-cost win)
    # This is the default order, but explicit for clarity.
    if diagnosis.link_type_majority == "real_link":
        return base

    # Default (mixed / unknown with real diagnosis)
    return base


def diagnosis_to_dict(diagnosis: PageDiagnosis) -> dict:
    """Convert PageDiagnosis to dict for logging/serialization."""
    return asdict(diagnosis)
