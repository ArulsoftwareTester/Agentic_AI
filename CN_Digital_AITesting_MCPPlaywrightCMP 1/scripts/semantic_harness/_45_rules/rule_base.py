"""Rule base definitions — shared primitives for the harness rule system.

This module defines the vocabulary used by every rule in the three-layer
registry (intent_shape_rules / executor_capability_rules / domain_mapping_rules):

- ``RuleLevel``: severity constants (BLOCKING / WARNING / INFO).
- ``RunContext``: where the harness is currently executing (ai_tool vs web_ui).
- ``RuleResult``: dataclass returned by every ``Rule.check()`` call.
- ``Rule``: Protocol describing the shape a rule object must satisfy.
- ``is_blocking``: convenience helper to test whether a result is BLOCKING.

Note: ``RuleLevel`` is intentionally a plain class with string constants (not an
Enum) so that rule authors can write ``level="BLOCKING"`` literals in YAML-style
config without import boilerplate, and so serialized results stay JSON-friendly.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Protocol


class RuleLevel:
    """Severity levels for rule results.

    - ``BLOCKING``: stops the pipeline; the case must not proceed until fixed.
    - ``WARNING``: case may proceed, but a human should review.
    - ``INFO``: observation only, no action required.
    """

    BLOCKING = "BLOCKING"
    WARNING = "WARNING"
    INFO = "INFO"


class RunContext(Enum):
    """Where the harness is currently executing.

    Read from the ``HARNESS_RUN_CONTEXT`` environment variable by
    :func:`rule_registry.detect_run_context`. Some rules are scoped to a
    specific context (e.g., a rule that only makes sense when the AI tool is
    driving the browser).
    """

    AI_TOOL = "ai_tool"
    WEB_UI = "web_ui"


@dataclass
class RuleResult:
    """Outcome of running a single rule.

    Attributes:
        rule_id: id of the rule that produced this result (matches ``Rule.rule_id``).
        level: one of :class:`RuleLevel` constants.
        message: human-readable explanation of the finding.
        fix_hint: short suggestion for how to fix the issue (optional).
        evidence: a snippet/reference substantiating the finding (optional).
    """

    rule_id: str
    level: str
    message: str
    fix_hint: str = ""
    evidence: str = ""


class Rule(Protocol):
    """Protocol every rule object must satisfy.

    A rule may be implemented either as:

    1. A module-level ``RULE`` instance (preferred for simple rules)::

           RULE = _MyRule()

    2. A class whose instances expose ``rule_id`` and ``check``.

    The registry (:func:`rule_registry.load_rules`) recognizes both patterns.
    """

    rule_id: str
    level: str

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        """Evaluate this rule against the given inputs.

        Args:
            intent: the IntentHint dict for the case under test.
            snapshot: the DOM/account snapshot dict captured at runtime.
            executor_trace: optional trace from the executor (template, steps,
                locator resolutions). May be ``None`` for static checks.

        Returns:
            A :class:`RuleResult` describing the finding.
        """
        ...


def is_blocking(result: RuleResult) -> bool:
    """Return ``True`` if ``result.level`` equals :attr:`RuleLevel.BLOCKING`."""
    return result.level == RuleLevel.BLOCKING
