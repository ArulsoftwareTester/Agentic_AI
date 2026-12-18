"""Rule EC_001: menu resolved_url must be checked before label clicks.

Executor template (page_template.py.tpl) anti-pattern: the
``_navigate_menu`` helper performs many label-click / hover attempts and
only checks ``target['resolved_url']`` near the end (~L1738 in the bug
template). Cases whose target carries a ``resolved_url`` should short-circuit
to ``page.goto(resolved_url)`` FIRST; otherwise they waste time clicking
fallbacks that cannot match before falling back to the URL.

This rule reads the static scan result (``scan_resolved_url_position``)
from ``executor_trace['resolved_url_position']`` and asserts:

  - ``resolved_url_line`` is present (the template actually checks it), and
  - ``prior_label_click_lines`` is empty (no label-click attempt happens
    before the resolved_url check).

See spec: P-ExecutorCapabilities (Task 2 + Task 3).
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


def _get_target(step: dict) -> Optional[dict]:
    """Return the inner ``target`` dict from a step, or ``None``.

    Step shape: ``{"Target": {"action": ..., "target": {...}}}``.
    """
    target_field = step.get("Target")
    if not isinstance(target_field, dict):
        return None
    inner = target_field.get("target")
    if isinstance(inner, dict):
        return inner
    return None


class MenuResolvedUrlUsedFirstRule:
    """BLOCKING: the executor template must check resolved_url first."""

    rule_id = "EC_001_menu_resolved_url_priority"
    level = RuleLevel.BLOCKING

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        # 1. Cannot check without an executor trace carrying the scan.
        if executor_trace is None:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="No executor_trace provided; cannot verify resolved_url position.",
            )
        position = executor_trace.get("resolved_url_position")
        if not isinstance(position, dict):
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="executor_trace has no resolved_url_position; cannot verify.",
            )

        # 2. Scan intent for menu steps.
        menu_steps = [
            s
            for s in _extract_steps(intent)
            if _get_target(s) is not None
            and _get_target(s).get("type") == "menu"
        ]
        if not menu_steps:
            # 7. Not applicable.
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="No menu steps in intent; rule not applicable.",
            )

        resolved_url_line = position.get("resolved_url_line")
        prior_label_click_lines = position.get("prior_label_click_lines") or []

        # 4. Template never checks resolved_url.
        if resolved_url_line is None:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.BLOCKING,
                message=(
                    "Template never checks target['resolved_url'] in "
                    "_navigate_menu, so menu steps that carry a resolved_url "
                    "cannot short-circuit and fall back to slow label-clicks."
                ),
                fix_hint="Add resolved_url check to _navigate_menu in page_template.py.tpl",
                evidence="resolved_url_line=None (not found in template)",
            )

        # 5. Label clicks happen before the resolved_url check.
        if prior_label_click_lines:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.BLOCKING,
                message=(
                    f"Template performs {len(prior_label_click_lines)} "
                    f"label-click/hover attempt(s) at lines "
                    f"{prior_label_click_lines} BEFORE checking resolved_url "
                    f"at line {resolved_url_line}."
                ),
                fix_hint=(
                    "Move `_resolved_url = target.get('resolved_url')` to the "
                    "TOP of _navigate_menu, before any label-click/hover "
                    "attempts."
                ),
                evidence=(
                    f"prior_label_click_lines={prior_label_click_lines}, "
                    f"resolved_url_line={resolved_url_line}"
                ),
            )

        # 6. Good pattern: resolved_url checked first.
        return RuleResult(
            rule_id=self.rule_id,
            level=RuleLevel.INFO,
            message=(
                f"Template checks resolved_url at line {resolved_url_line} "
                f"before any label-click attempts."
            ),
        )


RULE = MenuResolvedUrlUsedFirstRule()
