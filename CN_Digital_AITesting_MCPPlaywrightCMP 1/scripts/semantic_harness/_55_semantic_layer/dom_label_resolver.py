"""DomLabel resolver — B3 verify-engine label injection (spec §3.5).

Consumes ``ontology.EntityProperty.dom_label`` (populated by Stage 0 reflow
via :func:`semantic_harness._05_ontology.ontology_manager.reflow_dom_labels`)
and injects it into each step's ``intent_hint.target.semantic_locator.label``,
so the verify engine searches the DOM for the actual rendered text
(e.g. "Case ID") instead of the semantic entity-name / field-name key
(e.g. "testCaseId"). This eliminates the U1 Verify-Engine-error_message
failure root cause per spec §3 (B3 — DOM-Truth Field Alignment).

Why a standalone helper (logic is dispersed)
-------------------------------------------
The step ``semantic_locator.label`` is currently set in multiple places
(``element_case_builder._build_intent_hint_from_operation``,
``scenario_templates._derive_intent_hint_from_action``, the standardize LLM
prompt, ...) from the operation/field name — there is no single
``entity_prop.name -> semantic_locator.label`` injection site to edit in
place. This helper is the single authoritative dom_label consumer that runs
*after* the standardize stage has produced ``intent_hint`` shapes, so all
code paths converge through one dom_label injection point.

Integration point
-----------------
Wired into ``run_pipeline._run_standardize_full_pipeline`` AFTER
``batch_standardize_cases`` regenerates intent_hints and BEFORE the chained
output file (``generated_cases_v2_standardized.json``) is written. The
``reflow_dom_labels`` call (Stage 1, after ``element_registry_build``) MUST
run first so ``entity_prop.dom_label`` is populated.

Backward compatibility
----------------------
When ``ontology`` is None, has no ``dom_label`` entries, or no property name
matches the step's current label, the step is left unchanged — verify falls
back to the original entity-name behaviour (zero regression). Matching is by
``prop.name == current_label`` (case-insensitive). Note: this differs from
``reflow_dom_labels``, which joins on ``field_name == prop.name`` (case-
sensitive). The right operand is the same (``prop.name``), but the left
operand and case strategy differ.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _entity_properties(ontology: Any) -> List[Any]:
    """Yield all EntityProperty objects across the ontology's entities.

    Supports both pydantic Ontology (attribute access) and dict form loaded
    from YAML (dict access). Returns [] when ontology is None or malformed.
    """
    if ontology is None:
        return []
    hierarchy = getattr(ontology, "entity_hierarchy", None)
    if hierarchy is None and isinstance(ontology, dict):
        hierarchy = ontology.get("entity_hierarchy")
    entities: List[Any] = []
    if isinstance(hierarchy, dict):
        entities = hierarchy.get("entities", []) or []
    else:
        entities = getattr(hierarchy, "entities", None) or []
    props: List[Any] = []
    for ent in entities:
        ent_props: List[Any] = []
        if isinstance(ent, dict):
            ent_props = ent.get("properties", []) or []
        else:
            ent_props = getattr(ent, "properties", None) or []
        props.extend(ent_props)
    return props


def build_dom_label_index(ontology: Any) -> Dict[str, str]:
    """Map ``EntityProperty.name`` -> ``dom_label`` (non-empty only).

    Case-insensitive keys (lowercased) so the index tolerates PascalCase vs
    camelCase field-name variations. First match wins, consistent with
    ``reflow_dom_labels``.
    """
    index: Dict[str, str] = {}
    for prop in _entity_properties(ontology):
        name = ""
        dom_label = ""
        if isinstance(prop, dict):
            name = prop.get("name", "") or ""
            dom_label = prop.get("dom_label", "") or ""
        else:
            name = getattr(prop, "name", "") or ""
            dom_label = getattr(prop, "dom_label", "") or ""
        if name and dom_label:
            index.setdefault(name.lower(), dom_label)
    return index


def inject_dom_labels_into_steps(
    cases: List[Dict[str, Any]],
    ontology: Any,
) -> int:
    """Inject ``EntityProperty.dom_label`` into each step's ``semantic_locator.label``.

    Implements spec §3.5 (B3 — verify engine consumes dom_label). For each
    step, the current ``target.semantic_locator.label`` (or flat
    ``target.label``) is treated as the entity property name; if the ontology
    has a non-empty ``dom_label`` for that name, the step's label is replaced
    with ``dom_label`` (dom_label authoritative, name fallback — zero
    regression when no match).

    Args:
        cases: list of case dicts (mutated in place). Each case has ``steps``;
            each step has ``intent_hint.target`` with a ``semantic_locator``
            dict (canonical) or a flat ``label`` field.
        ontology: Ontology instance with reflowed ``dom_label`` fields, or
            None / dict form / None (no-op when empty).

    Returns:
        Number of steps whose label was overridden with ``dom_label``.
    """
    if not cases:
        return 0
    index = build_dom_label_index(ontology)
    if not index:
        logger.debug(
            "[B3-inject] ontology has no dom_label entries — skipping injection"
        )
        return 0

    injected = 0
    for case in cases:
        if not isinstance(case, dict):
            continue
        steps = case.get("steps")
        if not isinstance(steps, list):
            continue
        for step in steps:
            if not isinstance(step, dict):
                continue
            ih = step.get("intent_hint")
            if not isinstance(ih, dict):
                continue
            target = ih.get("target")
            if not isinstance(target, dict):
                continue
            semantic = target.get("semantic_locator")
            # Resolve the current label (canonical nested shape, then flat).
            if isinstance(semantic, dict):
                cur_label = semantic.get("label") or ""
            else:
                cur_label = target.get("label") or ""
            if not cur_label:
                continue
            dom_label = index.get(cur_label.lower())
            if not dom_label or dom_label == cur_label:
                continue  # no override available / already equal (idempotent)
            # dom_label authoritative, entity name fallback (spec §3.5).
            # `or cur_label` would be dead code here: the guard above
            # (`if not dom_label or dom_label == cur_label: continue`)
            # guarantees dom_label is non-empty and != cur_label. The name
            # fallback is instead realised by build_dom_label_index skipping
            # empty dom_label entries.
            _label = dom_label
            if isinstance(semantic, dict):
                semantic["label"] = _label
            # Keep flat target.label in sync (some consumers read the flat
            # field — e.g. IntentResolver menu fallback).
            target["label"] = _label
            injected += 1
    if injected:
        logger.info(
            "[B3-inject] injected dom_label into %d step(s) "
            "(dom_label authoritative, entity name fallback)",
            injected,
        )
    return injected


# TODO(B3-phase2): Once _build_intent_hint_from_operation gains access to the
# ontology EntityProperty (currently it only has the operation dict), inject
# dom_label at build time so the standardize LLM prompt already sees the
# DOM-rendered label. Until then, this resolver is the single post-standardize
# injection point and covers all step code paths.
