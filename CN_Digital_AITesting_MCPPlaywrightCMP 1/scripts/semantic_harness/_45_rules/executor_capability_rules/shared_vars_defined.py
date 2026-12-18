"""Rule EC_002: shared UI helper variables must be defined in the template.

The executor template references shared helpers like
``_container_first_column`` and ``_highlight``. If these are used but never
defined (neither as a module-level assignment nor as a ``def``/``async def``)
in the template or in the prepended ``shared_ui_helpers.py.tpl``, every step
that touches them raises ``NameError`` at runtime.

This rule reads the static scan result (``scan_shared_vars``) from
``executor_trace['shared_vars']`` and asserts ``defined == True``.

See spec: P-ExecutorCapabilities (Task 2 + Task 3).
"""
from __future__ import annotations

from typing import Optional

from semantic_harness._45_rules.rule_base import RuleLevel, RuleResult


class SharedVarsDefinedRule:
    """BLOCKING: shared UI helper variables must be defined in the template."""

    rule_id = "EC_002_shared_vars_defined"
    level = RuleLevel.BLOCKING

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        # 1. Cannot check without executor trace.
        if executor_trace is None:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="No executor_trace provided; cannot verify shared vars.",
            )
        shared_vars = executor_trace.get("shared_vars")
        if not isinstance(shared_vars, dict):
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="executor_trace has no shared_vars; cannot verify.",
            )

        # 2. defined == False → BLOCKING.
        if not shared_vars.get("defined", False):
            missing = shared_vars.get("missing") or []
            missing_str = ", ".join(missing) if missing else "(unknown)"
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.BLOCKING,
                message=(
                    f"Shared UI helper variable(s) not defined in template: "
                    f"{missing_str}. Steps referencing them raise NameError "
                    f"at runtime."
                ),
                fix_hint="Add variable definitions to shared_ui_helpers.py.tpl",
                evidence=f"missing={missing}",
            )

        # 3. All defined.
        return RuleResult(
            rule_id=self.rule_id,
            level=RuleLevel.INFO,
            message="All shared UI helper variables are defined in the template.",
        )


RULE = SharedVarsDefinedRule()
