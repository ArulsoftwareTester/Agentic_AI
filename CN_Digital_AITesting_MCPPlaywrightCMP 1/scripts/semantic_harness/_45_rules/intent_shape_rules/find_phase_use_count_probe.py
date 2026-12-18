"""Rule IS_003: Find phase should use count() probe, not hover(timeout=N).

This is a *positive* rule (intent_shape layer) absorbed from the excellent
``_locate_page_button`` algorithm in page_template.py.tpl (L146-263). That
algorithm implements the P1-FindDoSplit principle:

    is_visible(timeout=N) is an actionability wait (wait_for(state="visible")).
    Using it for existence probing is an anti-pattern — N priority checks
    serially accumulate to N×timeout worst case (e.g. 7×2s = 14s).

    count() is an instant snapshot. Find phase complexity drops from
    O(N×timeout) to O(N). Hit-and-return: zero accumulated wait.

The correct pattern (from `_locate_page_button`):

    _btn = page.get_by_role("button", name=button_text).first
    if await _btn.count() > 0:
        return _btn   # ← instant, zero wait

The anti-pattern (observed in `_navigate_menu` L1664-1696):

    for _submenu in page.locator(".el-submenu__title").all():
        await _submenu.hover(timeout=2000)   # ← accumulates 2s per miss
        await page.wait_for_timeout(100)

This rule reads the static scan result (``scan_hover_anti_patterns``) from
``executor_trace['hover_anti_patterns']`` and warns when hover-based existence
probing is detected in the Find phase. It is WARNING (not BLOCKING) because
the template may still function — just slowly — and an automatic fix is not
guaranteed to be correct (the hover may serve a real hover-to-expand purpose,
not existence probing). Per the "宁缺勿滥" principle: when the rule cannot
determine whether a hover is probing or expanding, it warns for human review
rather than auto-fixing.

See spec: P-RuleAbsorption (Task 12) — "从历史优秀算法吸收（全自动）".
"""
from __future__ import annotations

from typing import Any, List, Optional

from semantic_harness._45_rules.rule_base import RuleLevel, RuleResult


def _extract_steps(intent: Any) -> List[dict]:
    """Return the list of step dicts from ``intent``.

    ``intent`` is documented as a bare list of step dicts (IntentHint shape).
    A dict wrapping the list under a ``"steps"`` key is also accepted for
    robustness. Returns an empty list for anything else.
    """
    if isinstance(intent, list):
        return [s for s in intent if isinstance(s, dict)]
    if isinstance(intent, dict):
        steps = intent.get("steps")
        if isinstance(steps, list):
            return [s for s in steps if isinstance(s, dict)]
    return []


class FindPhaseUseCountProbeRule:
    """WARNING: Find phase should use count() probe instead of hover(timeout=N).

    This is a positive rule — it describes the correct pattern (count() instant
    snapshot, hit-and-return) and warns when the executor template deviates by
    using ``.hover(timeout=N)`` for existence probing in the Find phase.

    The rule applies when the intent contains any step (the Find phase is
    universal — every case has one). It reads the hover anti-pattern scan
    from ``executor_trace['hover_anti_patterns']`` (produced by
    :func:`template_scanner.scan_hover_anti_patterns`).
    """

    rule_id = "IS_003_find_phase_use_count_probe"
    level = RuleLevel.WARNING

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        # 1. Cannot check without executor trace carrying the hover scan.
        if executor_trace is None:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="No executor_trace provided; cannot verify Find phase probe pattern.",
            )
        hover_scan = executor_trace.get("hover_anti_patterns")
        if not isinstance(hover_scan, dict):
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="executor_trace has no hover_anti_patterns; cannot verify.",
            )

        # 2. Rule applies only when the intent has at least one step (Find
        #    phase is universal). No steps → not applicable.
        steps = _extract_steps(intent)
        if not steps:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="No steps in intent; rule not applicable.",
            )

        # 3. Extract anti-patterns detected by scan_hover_anti_patterns.
        anti_patterns = hover_scan.get("anti_patterns") or []
        total_hovers = hover_scan.get("total_hovers", 0)

        # 4. No anti-patterns → INFO (template follows the count() probe pattern).
        if not anti_patterns:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message=(
                    f"No hover(timeout=N) anti-patterns detected in Find phase "
                    f"(scanned {total_hovers} hover call(s)). Template follows "
                    f"the count() probe pattern from _locate_page_button."
                ),
                evidence=(
                    f"anti_patterns=[], total_hovers={total_hovers}"
                ),
            )

        # 5. Anti-patterns found → WARNING. Per "宁缺勿滥", do not auto-fix —
        #    the hover may serve a real expand purpose, not existence probing.
        lines = [str(ap.get("line", "?")) for ap in anti_patterns if isinstance(ap, dict)]
        timeouts = [
            str(ap.get("timeout", 0))
            for ap in anti_patterns
            if isinstance(ap, dict) and ap.get("timeout")
        ]
        line_summary = ", ".join(lines) if lines else "(unknown)"
        timeout_summary = ", ".join(timeouts) if timeouts else "(template vars)"

        return RuleResult(
            rule_id=self.rule_id,
            level=RuleLevel.WARNING,
            message=(
                f"{len(anti_patterns)} hover(timeout=N) anti-pattern(s) detected "
                f"in Find phase at line(s) [{line_summary}]. The executor uses "
                f"hover accumulation (timeout=[{timeout_summary}]) instead of the "
                f"count() instant-snapshot probe pattern. This causes O(N×timeout) "
                f"worst-case delay in the Find phase."
            ),
            fix_hint=(
                "Replace hover(timeout=N) existence probing with "
                "`if await locator.count() > 0:` then act — see "
                "_locate_page_button (page_template.py.tpl L146-263) for the "
                "correct count() probe pattern."
            ),
            evidence=(
                f"anti_patterns={len(anti_patterns)}, lines=[{line_summary}], "
                f"total_hovers={total_hovers}"
            ),
        )


RULE = FindPhaseUseCountProbeRule()
