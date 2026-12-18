"""Rule DM_002: form fill labels must match the frontend element registry.

The IntentHint for a fill step carries a ``label`` (e.g., "Case ID") that
the executor uses to locate the input. If that label does not match any
label in ``element_registry.json`` (the pipeline-generated inventory of the
real frontend), the executor's ``get_by_label`` / placeholder fallback may
find nothing or the wrong field.

A mismatch is a WARNING (not BLOCKING) — a soft warning because the executor
may still locate the field via placeholder/aria-label, so the case is not
guaranteed to fail.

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


# element_type values that represent form fields (fillable inputs).
# Only these entries' labels are matched against fill steps, so a fill
# label that coincidentally matches a button/table-column label does
# not produce a false positive. ``input`` is included for test fixtures
# and legacy registries; real registries use ``form_field``.
_FORM_FIELD_ELEMENT_TYPES = frozenset({"form_field", "input", "search_input"})


class FormLabelToActualRule:
    """WARNING: fill labels should match the frontend element registry."""

    rule_id = "DM_002_form_label_matches_frontend"
    level = RuleLevel.WARNING

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        # 1. Get element_registry from snapshot.
        element_registry = None
        if isinstance(snapshot, dict):
            element_registry = snapshot.get("element_registry")
        if not element_registry:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="No element_registry in snapshot; cannot verify labels.",
            )

        # 2. Scan intent for fill/input steps.
        fill_labels: List[str] = []
        for step in _extract_steps(intent):
            target = _get_target(step)
            if target and target.get("type") == "input":
                label = target.get("label")
                if label:
                    fill_labels.append(label)

        # 5. No fill steps.
        if not fill_labels:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message="No fill steps in intent; rule not applicable.",
            )

        # 3. Case-insensitive exact match against element_registry form-field
        #    labels. Only form-field-like entries are considered so a fill label
        #    that coincidentally matches a button/table-column label does not
        #    produce a false positive.
        registry_labels = set()
        for entry in element_registry:
            if isinstance(entry, dict):
                etype = entry.get("element_type", "")
                if etype and etype not in _FORM_FIELD_ELEMENT_TYPES:
                    continue
                lbl = entry.get("label")
                if isinstance(lbl, str):
                    registry_labels.add(lbl.lower())

        for label in fill_labels:
            if label.lower() not in registry_labels:
                sample = sorted(registry_labels)[:5]
                return RuleResult(
                    rule_id=self.rule_id,
                    level=RuleLevel.WARNING,
                    message=(
                        f"Fill label '{label}' not found in element_registry "
                        f"(sample available: {sample})."
                    ),
                    fix_hint="Use actual label from frontend (check element_registry.json)",
                    evidence=(
                        f"label='{label}' not in registry "
                        f"(checked against {len(registry_labels)} labels)"
                    ),
                )

        # 4. All fill labels match.
        return RuleResult(
            rule_id=self.rule_id,
            level=RuleLevel.INFO,
            message=(
                f"All {len(fill_labels)} fill label(s) match the element_registry."
            ),
        )


RULE = FormLabelToActualRule()
