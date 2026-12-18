"""Rule registry — discovers, loads, and runs harness rules by layer.

This module is the entry point for the three-layer rule system:

- ``intent_shape_rules`` — IntentHint field shape compliance.
- ``executor_capability_rules`` — executor template consumes hint fields.
- ``domain_mapping_rules`` — business mappings (menu→URL, label→actual).

Discovery is filesystem-driven: each layer is a subdirectory of ``_45_rules``.
Any ``*.py`` file in a layer (except ``__init__.py`` and ``__pycache__``) is
treated as a rule module. A module is recognized as contributing a rule if it
exposes either:

1. A module-level ``RULE`` instance of a :class:`Rule` class (preferred), or
2. A class defined in the module whose instances expose ``rule_id`` and
   ``check`` (the first such instance found at module scope is used).

The registry is intentionally lazy and tolerant: a module that fails to import
or that does not expose a rule is silently skipped, so a broken rule file never
takes down the whole harness.
"""
from __future__ import annotations

import importlib
import logging
import os
from pathlib import Path
from typing import List, Optional

from semantic_harness._45_rules.rule_base import (
    Rule,
    RuleLevel,
    RuleResult,
    RunContext,
)

logger = logging.getLogger(__name__)

# _45_rules package directory: scripts/semantic_harness/_45_rules/
_RULES_ROOT = Path(__file__).resolve().parent

# The three canonical rule layers. ``load_rules(None)`` scans all three.
LAYERS = (
    "intent_shape_rules",
    "executor_capability_rules",
    "domain_mapping_rules",
)


def detect_run_context() -> RunContext:
    """Detect the current run context from the ``HARNESS_RUN_CONTEXT`` env var.

    Returns:
        ``RunContext.AI_TOOL`` if the env var is set to ``"ai_tool"`` (case
        sensitive), otherwise ``RunContext.WEB_UI`` (the default when the
        variable is unset or set to any other value).
    """
    value = os.environ.get("HARNESS_RUN_CONTEXT")
    if value == RunContext.AI_TOOL.value:
        return RunContext.AI_TOOL
    return RunContext.WEB_UI


def _extract_rule_from_module(module) -> Optional[Rule]:
    """Return the rule object exposed by ``module``, or ``None``.

    Recognition order (first match wins):

    1. A module-level attribute named ``RULE`` that has both ``rule_id`` and a
       callable ``check``. This is the preferred simple pattern.
    2. Any other module-level attribute (typically an instance) that exposes
       both ``rule_id`` and a callable ``check``. Class definitions themselves
       are skipped — only instances are recognized — so authors must
       instantiate their rule class at module scope.
    """
    # 1. Preferred: module-level RULE instance.
    candidate = getattr(module, "RULE", None)
    if _looks_like_rule(candidate):
        return candidate

    # 2. Fall back: scan module attributes for any instance that looks like a rule.
    for attr_name in dir(module):
        if attr_name.startswith("__"):
            continue
        if attr_name == "RULE":
            continue
        attr = getattr(module, attr_name, None)
        if _looks_like_rule(attr):
            return attr

    return None


def _looks_like_rule(obj) -> bool:
    """Return ``True`` if ``obj`` has a ``rule_id`` attr and a callable ``check``."""
    if obj is None:
        return False
    # Skip class objects (we want instances); skip modules/dataclasses.
    if isinstance(obj, type):
        return False
    rule_id = getattr(obj, "rule_id", None)
    check = getattr(obj, "check", None)
    if not isinstance(rule_id, str) or not rule_id:
        return False
    return callable(check)


def load_rules(layer: Optional[str] = None) -> List[Rule]:
    """Load rule objects from one or all layers.

    Args:
        layer: a layer directory name (e.g., ``"intent_shape_rules"``). If
            ``None``, all three canonical layers are scanned.

    Returns:
        A list of rule objects. Empty if the layer directory does not exist or
        contains no recognized rule modules.
    """
    if layer is None:
        layers = list(LAYERS)
    else:
        layers = [layer]

    rules: List[Rule] = []
    for layer_name in layers:
        layer_dir = _RULES_ROOT / layer_name
        if not layer_dir.is_dir():
            # Unknown/missing layer → no rules from it.
            continue
        for entry in sorted(layer_dir.iterdir()):
            if entry.is_dir():
                # Skips __pycache__ and any nested packages.
                continue
            if not entry.is_file():
                continue
            if entry.name == "__init__.py":
                continue
            if not entry.name.endswith(".py"):
                continue
            module_stem = entry.stem
            if module_stem.startswith("__"):
                continue
            full_module = (
                f"semantic_harness._45_rules.{layer_name}.{module_stem}"
            )
            try:
                module = importlib.import_module(full_module)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(
                    "rule_registry: skipping %s (import failed): %s",
                    full_module,
                    exc,
                )
                continue
            rule = _extract_rule_from_module(module)
            if rule is not None:
                rules.append(rule)

    return rules


def check_rules(
    intent_hints: dict,
    snapshot: dict,
    layers: List[str],
    executor_trace: Optional[dict] = None,
) -> List[RuleResult]:
    """Run all rules in ``layers`` and collect their results.

    Args:
        intent_hints: the IntentHint dict for the case under test.
        snapshot: the DOM/account snapshot dict captured at runtime.
        layers: list of layer directory names to scan (e.g.
            ``["intent_shape_rules"]``).
        executor_trace: optional executor trace dict forwarded to each
            ``Rule.check()`` call.

    Returns:
        A list of :class:`RuleResult` from every rule that returned one.
        Exceptions raised by individual rules are caught and logged so one bad
        rule cannot abort the whole pass.
    """
    results: List[RuleResult] = []
    for layer_name in layers:
        rules = load_rules(layer_name)
        for rule in rules:
            try:
                result = rule.check(intent_hints, snapshot, executor_trace)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(
                    "rule_registry: rule %s.check() raised: %s",
                    getattr(rule, "rule_id", "<unknown>"),
                    exc,
                )
                continue
            if result is not None:
                results.append(result)
    return results
