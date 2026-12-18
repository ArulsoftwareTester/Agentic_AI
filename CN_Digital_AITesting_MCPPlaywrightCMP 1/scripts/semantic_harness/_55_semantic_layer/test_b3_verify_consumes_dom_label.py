"""Unit tests for B3 verify-engine dom_label consumption (Task 1.4).

Verifies the three B3-verify deliverables per spec §3.5
(ontology-combat-map-breakpoint-closure):

  1. ``run_pipeline.py`` calls ``reflow_dom_labels`` after
     ``element_registry_build`` (Stage 1) so ontology ``EntityProperty.dom_label``
     is populated before downstream consumption.
  2. ``dom_label_resolver.inject_dom_labels_into_steps`` prefers ``dom_label``
     over the entity/property name when injecting into
     ``step.semantic_locator.label`` (dom_label authoritative).
  3. When ``dom_label`` is empty, the step label falls back to the entity name
     (backward compatible — zero regression).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_55_semantic_layer/test_b3_verify_consumes_dom_label.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    EntityDef,
    EntityHierarchy,
    EntityProperty,
    Ontology,
)
from semantic_harness._55_semantic_layer.dom_label_resolver import (  # noqa: E402
    build_dom_label_index,
    inject_dom_labels_into_steps,
)

RUN_PIPELINE_PATH = (
    Path(__file__).resolve().parent.parent / "_90_pipeline" / "run_pipeline.py"
)


# ── Helpers ───────────────────────────────────────────────────────────────


def _file_contains(path: Path, needle: str) -> bool:
    """Memory-friendly substring scan: iterate lines, break on first match."""
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if needle in line:
                return True
    return False


def _make_step(label: str) -> Dict[str, Any]:
    """Build a step whose target.semantic_locator.label == ``label``.

    Mirrors the shape produced by ``element_case_builder._build_intent_hint_
    from_operation`` (canonical nested shape) and the standardize LLM prompt.
    """
    return {
        "step_no": 1,
        "action": f"Fill 'TC-001' into '{label}'",
        "intent_hint": {
            "action": "fill",
            "target": {
                "type": "form_field",
                "label": label,
                "semantic_locator": {"context": "form", "label": label},
            },
        },
    }


def _ontology_with_prop(name: str, dom_label: str) -> Ontology:
    prop = EntityProperty(name=name, dom_label=dom_label)
    entity = EntityDef(name="TestCase", properties=[prop])
    return Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(entities=[entity]),
    )


# ── Part 1: pipeline integration ─────────────────────────────────────────


def test_pipeline_calls_reflow_dom_labels():
    """run_pipeline.py wires ``reflow_dom_labels`` after element_registry_build."""
    assert RUN_PIPELINE_PATH.exists(), f"run_pipeline.py not found: {RUN_PIPELINE_PATH}"
    assert _file_contains(
        RUN_PIPELINE_PATH, "reflow_dom_labels(_ontology_b3, element_entries)"
    ), "run_pipeline.py must call reflow_dom_labels(ontology, element_entries)"


def test_pipeline_calls_inject_dom_labels_in_standardize():
    """run_pipeline.py wires ``inject_dom_labels_into_steps`` in the standardize stage."""
    assert _file_contains(
        RUN_PIPELINE_PATH, "inject_dom_labels_into_steps(standardized_cases, _ontology_std)"
    ), "run_pipeline.py must call inject_dom_labels_into_steps in _run_standardize_full_pipeline"


# ── Part 2: injection prefers dom_label ──────────────────────────────────


def test_build_dom_label_index_skips_empty_dom_label():
    """Index only includes properties whose dom_label is non-empty."""
    ont = _ontology_with_prop(name="testCaseId", dom_label="Case ID")
    index = build_dom_label_index(ont)
    assert index == {"testcaseid": "Case ID"}


def test_inject_prefers_dom_label_over_entity_name():
    """When EntityProperty.dom_label is set, step.semantic_locator.label becomes
    the dom_label (e.g. "Case ID"), NOT the entity/property name."""
    ont = _ontology_with_prop(name="testCaseId", dom_label="Case ID")
    step = _make_step("testCaseId")  # current label = entity property name
    cases: List[Dict[str, Any]] = [{"case_id": 1, "steps": [step]}]

    injected = inject_dom_labels_into_steps(cases, ont)

    assert injected == 1
    target = step["intent_hint"]["target"]
    assert target["semantic_locator"]["label"] == "Case ID"
    assert target["label"] == "Case ID"  # flat field kept in sync


def test_inject_dom_label_authoritative_name_fallback_comment_contract():
    """Spec §3.5 contract: ``_label = entity_prop.dom_label or entity_prop.name``.
    Here dom_label is authoritative (non-empty) so it wins; the resolved label
    equals dom_label exactly."""
    ont = _ontology_with_prop(name="testCaseId", dom_label="Case ID")
    step = _make_step("testCaseId")
    cases = [{"case_id": 1, "steps": [step]}]
    inject_dom_labels_into_steps(cases, ont)
    resolved = step["intent_hint"]["target"]["semantic_locator"]["label"]
    assert resolved == ("Case ID" or "testCaseId")  # dom_label authoritative


# ── Part 3: backward compat — dom_label empty falls back to entity name ──


def test_inject_falls_back_to_entity_name_when_dom_label_empty():
    """When EntityProperty.dom_label is empty, the step label is left unchanged
    (falls back to the entity name already present — zero regression)."""
    ont = _ontology_with_prop(name="testCaseId", dom_label="")  # no dom_label
    step = _make_step("testCaseId")
    cases = [{"case_id": 1, "steps": [step]}]

    injected = inject_dom_labels_into_steps(cases, ont)

    assert injected == 0  # nothing overridden
    target = step["intent_hint"]["target"]
    assert target["semantic_locator"]["label"] == "testCaseId"  # unchanged
    assert target["label"] == "testCaseId"


def test_inject_no_match_leaves_step_unchanged():
    """When the step's label matches no entity property name, it is untouched."""
    ont = _ontology_with_prop(name="testCaseId", dom_label="Case ID")
    step = _make_step("someOtherField")  # not in ontology
    cases = [{"case_id": 1, "steps": [step]}]

    injected = inject_dom_labels_into_steps(cases, ont)

    assert injected == 0
    assert step["intent_hint"]["target"]["semantic_locator"]["label"] == "someOtherField"


def test_inject_none_ontology_is_noop():
    """None ontology (ontology module unavailable) → no-op, zero regression."""
    step = _make_step("testCaseId")
    cases = [{"case_id": 1, "steps": [step]}]

    injected = inject_dom_labels_into_steps(cases, None)

    assert injected == 0
    assert step["intent_hint"]["target"]["semantic_locator"]["label"] == "testCaseId"


def test_inject_idempotent_when_already_dom_label():
    """Re-running inject when the label already equals dom_label is a no-op."""
    ont = _ontology_with_prop(name="testCaseId", dom_label="Case ID")
    step = _make_step("Case ID")  # already the dom_label
    cases = [{"case_id": 1, "steps": [step]}]

    injected = inject_dom_labels_into_steps(cases, ont)

    assert injected == 0  # already equal — no re-injection
    assert step["intent_hint"]["target"]["semantic_locator"]["label"] == "Case ID"


def test_inject_case_insensitive_match():
    """Matching tolerates PascalCase vs camelCase field-name variations."""
    ont = _ontology_with_prop(name="testCaseId", dom_label="Case ID")
    # Step label uses PascalCase "TestCaseId" — should still match (lowercased).
    step = _make_step("TestCaseId")
    cases = [{"case_id": 1, "steps": [step]}]

    injected = inject_dom_labels_into_steps(cases, ont)

    assert injected == 1
    assert step["intent_hint"]["target"]["semantic_locator"]["label"] == "Case ID"
