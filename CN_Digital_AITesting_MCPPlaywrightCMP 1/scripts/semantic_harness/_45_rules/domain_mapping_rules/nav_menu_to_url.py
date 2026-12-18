"""Rule DM_001: nav menu resolved_url must match the configured route URL.

The IntentHint for a menu step carries a ``resolved_url`` that the executor
``page.goto()``s to skip slow label clicks. That URL must match the
single-source-of-truth mapping in ``nav_menu_config``:

    label (menu)  →  page_name  (MENU_TO_ROUTE)
    page_name     →  expected_url (ROUTE_TO_URL)

A mismatch means the intent_resolver produced a URL that does not correspond
to the menu label's real page — the case would navigate to the wrong page or
404. A missing ``resolved_url`` is a WARNING (the executor can still click
the label, just slower).

See spec: P-DomainMapping (Task 3).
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
    """Return the inner ``target`` dict from a step, or ``None``."""
    target_field = step.get("Target")
    if not isinstance(target_field, dict):
        return None
    inner = target_field.get("target")
    if isinstance(inner, dict):
        return inner
    return None


class NavMenuToUrlRule:
    """BLOCKING: menu resolved_url must match the configured route URL."""

    rule_id = "DM_001_nav_menu_to_url"
    level = RuleLevel.BLOCKING

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        # 1. Import nav_menu_config (guarded — config may change).
        try:
            from semantic_harness._00_config.nav_menu_config import (
                MENU_TO_ROUTE,
                ROUTE_TO_URL,
            )
        except Exception as exc:  # pragma: no cover - defensive
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.WARNING,
                message=(
                    f"Could not import nav_menu_config mappings ({exc!r}); "
                    f"cannot verify menu→URL mapping."
                ),
                fix_hint=(
                    "Ensure semantic_harness._00_config.nav_menu_config "
                    "exposes MENU_TO_ROUTE and ROUTE_TO_URL."
                ),
            )

        # 2. Scan intent for menu steps.
        menu_targets: List[dict] = []
        for step in _extract_steps(intent):
            target = _get_target(step)
            if target and target.get("type") == "menu":
                menu_targets.append(target)

        # 5. No menu steps.
        if not menu_targets:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="No menu steps in intent; rule not applicable.",
            )

        # 3 & 4. Check each menu step.
        for target in menu_targets:
            label = target.get("label", "")
            resolved_url = target.get("resolved_url")

            if resolved_url is None:
                # 4. Menu step without resolved_url → WARNING.
                return RuleResult(
                    rule_id=self.rule_id,
                    level=RuleLevel.WARNING,
                    message=(
                        f"Menu step label='{label}' has no resolved_url; "
                        f"executor must fall back to slow label clicks."
                    ),
                    fix_hint="intent_resolver should inject resolved_url for menu target",
                    evidence=f"label={label}, resolved_url=<missing>",
                )

            # 3. Look up expected url via label → page_name → url.
            page_name = MENU_TO_ROUTE.get(label)
            if page_name is None:
                return RuleResult(
                    rule_id=self.rule_id,
                    level=RuleLevel.WARNING,
                    message=(
                        f"Menu label '{label}' not found in MENU_TO_ROUTE; "
                        f"cannot verify resolved_url='{resolved_url}'."
                    ),
                    fix_hint=(
                        "Add the menu label to ROUTE_TO_MENU in nav_menu_config.py."
                    ),
                    evidence=f"label={label} not in MENU_TO_ROUTE",
                )
            expected_url = ROUTE_TO_URL.get(page_name)
            if expected_url is None:
                return RuleResult(
                    rule_id=self.rule_id,
                    level=RuleLevel.WARNING,
                    message=(
                        f"page_name '{page_name}' (from menu '{label}') has no "
                        f"entry in ROUTE_TO_URL; cannot verify resolved_url."
                    ),
                    fix_hint="Add the route URL to ROUTE_TO_URL in nav_menu_config.py.",
                    evidence=f"page_name={page_name} not in ROUTE_TO_URL",
                )
            if resolved_url != expected_url:
                return RuleResult(
                    rule_id=self.rule_id,
                    level=RuleLevel.BLOCKING,
                    message=(
                        f"Menu step label='{label}' resolved_url='{resolved_url}' "
                        f"does not match expected URL '{expected_url}' "
                        f"(page_name='{page_name}')."
                    ),
                    fix_hint=(
                        "Update intent_resolver to set resolved_url to the "
                        f"configured value '{expected_url}'."
                    ),
                    evidence=(
                        f"label={label}, resolved_url={resolved_url}, "
                        f"expected={expected_url}, page_name={page_name}"
                    ),
                )

        # 6. All menu steps pass.
        return RuleResult(
            rule_id=self.rule_id,
            level=RuleLevel.INFO,
            message=(
                f"All {len(menu_targets)} menu step(s) have a resolved_url "
                f"matching the configured route URL."
            ),
        )


RULE = NavMenuToUrlRule()
