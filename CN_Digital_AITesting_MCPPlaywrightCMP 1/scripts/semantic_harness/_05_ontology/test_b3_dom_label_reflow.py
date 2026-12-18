"""Unit tests for B3 DOM-Truth Field Alignment (Task 1.3).

Verifies the four B3 deliverables per spec §3 (ontology-combat-map-breakpoint-closure):

  1. ``EntityProperty`` (ontology_schema.py) has ``dom_label`` /
     ``dom_selector_hint`` / ``dom_source`` fields, all defaulting to empty.
  2. ``ElementEntry`` (element_registry_builder.py) has a ``dom_source`` field
     defaulting to empty.
  3. fe_probe outputs ``dom_source`` for ``<Form.Item label="Case ID">``
     extraction (real small-sample integration test using
     ``probe_page_component``).
  4. Stage 0 reflow: an ``ElementEntry`` with ``label="Case ID"`` +
     ``field_name="testCaseId"`` produces ``EntityProperty.dom_label="Case ID"``
     via ``ontology_manager.reflow_dom_labels``.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_b3_dom_label_reflow.py -v
"""
from __future__ import annotations

import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_manager import reflow_dom_labels  # noqa: E402
from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    EntityDef,
    EntityHierarchy,
    EntityProperty,
    Ontology,
)
from semantic_harness._10_source_probe.fe_probe import probe_page_component  # noqa: E402
from semantic_harness._10_source_probe.static_probe import LabelEntry  # noqa: E402
from semantic_harness._15_semantic_model.element_registry_builder import (  # noqa: E402
    ElementEntry,
    build_element_registry,
)


# ── Part 3: EntityProperty schema ─────────────────────────────────────────


def test_entity_property_defaults_all_empty():
    """EntityProperty constructed with no args has all B3 fields empty."""
    ep = EntityProperty()
    assert ep.name == ""
    assert ep.dom_label == ""
    assert ep.dom_selector_hint == ""
    assert ep.dom_source == ""


def test_entity_property_roundtrip_preserves_dom_fields():
    """model_dump → model_validate roundtrip preserves the three B3 fields."""
    ep = EntityProperty(
        name="testCaseId",
        dom_label="Case ID",
        dom_selector_hint="form item[label='Case ID']",
        dom_source="fe_probe:TestCaseForm.tsx:L42",
    )
    dumped = ep.model_dump(mode="json")
    assert dumped["dom_label"] == "Case ID"
    assert dumped["dom_selector_hint"] == "form item[label='Case ID']"
    assert dumped["dom_source"] == "fe_probe:TestCaseForm.tsx:L42"

    restored = EntityProperty.model_validate(dumped)
    assert restored == ep
    assert restored.dom_source == "fe_probe:TestCaseForm.tsx:L42"


def test_entity_property_partial_input_uses_defaults():
    """Partial input (only name) leaves B3 fields at their empty defaults."""
    ep = EntityProperty.model_validate({"name": "testCaseId"})
    assert ep.name == "testCaseId"
    assert ep.dom_label == ""
    assert ep.dom_selector_hint == ""
    assert ep.dom_source == ""


def test_entity_def_has_properties_field_default_empty():
    """EntityDef exposes ``properties`` defaulting to an empty list."""
    e = EntityDef(name="TestCase")
    assert hasattr(e, "properties")
    assert e.properties == []


def test_entity_def_properties_default_is_independent_per_instance():
    """default_factory=list yields a fresh list per instance (no shared alias)."""
    a = EntityDef(name="A")
    b = EntityDef(name="B")
    a.properties.append(EntityProperty(name="x"))
    assert b.properties == []  # isolated — mutation does not leak


def test_legacy_ontology_without_properties_loads_clean():
    """A legacy ontology dict without ``properties`` on entities deserializes
    without error and defaults ``properties`` to an empty list (zero regression).
    """
    ont = Ontology.model_validate({
        "project": "demo",
        "entity_hierarchy": {"entities": [{"name": "TestCase"}]},
    })
    assert ont.entity_hierarchy.entities[0].properties == []


def test_ontology_with_nested_entity_properties_roundtrip():
    """Ontology with nested entity properties roundtrips correctly."""
    ont = Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(
            entities=[
                EntityDef(
                    name="TestCase",
                    properties=[
                        EntityProperty(
                            name="testCaseId",
                            dom_label="Case ID",
                            dom_selector_hint="form item[label='Case ID']",
                            dom_source="fe_probe:TestCaseForm.tsx:L42",
                        )
                    ],
                )
            ],
        ),
    )
    dumped = ont.model_dump(mode="json")
    assert (
        dumped["entity_hierarchy"]["entities"][0]["properties"][0]["dom_label"]
        == "Case ID"
    )
    restored = Ontology.model_validate(dumped)
    prop = restored.entity_hierarchy.entities[0].properties[0]
    assert isinstance(prop, EntityProperty)
    assert prop.dom_label == "Case ID"
    assert prop.dom_source == "fe_probe:TestCaseForm.tsx:L42"


# ── Part 2: ElementEntry.dom_source ────────────────────────────────────────


def test_element_entry_dom_source_default_empty():
    """ElementEntry constructed with required fields has dom_source empty."""
    e = ElementEntry(
        element_id="abc123",
        page="TestCase",
        element_type="form_field",
        label="Case ID",
        field_name="testCaseId",
    )
    assert e.dom_source == ""


def test_element_entry_dom_source_in_to_dict():
    """ElementEntry.to_dict() includes dom_source in the serialized output."""
    e = ElementEntry(
        element_id="abc123",
        page="TestCase",
        element_type="form_field",
        label="Case ID",
        field_name="testCaseId",
        dom_source="fe_probe:TestCaseForm.tsx:L42",
    )
    d = e.to_dict()
    assert "dom_source" in d
    assert d["dom_source"] == "fe_probe:TestCaseForm.tsx:L42"


def test_label_entry_dom_source_default_empty():
    """LabelEntry (static_probe) constructed minimally has dom_source empty."""
    le = LabelEntry(
        page_name="TestCase",
        label="Case ID",
        label_type="form_label",
    )
    assert le.dom_source == ""


# ── Part 1: fe_probe outputs dom_source (real small-sample) ────────────────


_SAMPLE_TSX = """\
import React from 'react';
import { Form, Input, Button } from 'antd';

const TestCaseForm: React.FC = () => (
  <Form>
    <Form.Item label="Case ID" name="testCaseId">
      <Input />
    </Form.Item>
    <Form.Item label="Case Name" name="testCaseName">
      <Input />
    </Form.Item>
  </Form>
);
export default TestCaseForm;
"""


def test_fe_probe_outputs_dom_source_for_form_item():
    """fe_probe sets ``dom_source`` on LabelEntry for <Form.Item label=...>.

    Real small-sample integration test: writes a tiny .tsx file to a temp
    directory and invokes ``probe_page_component``. Verifies the format
    ``fe_probe:{file_name}:L{label_start_line}`` and that the label / name
    extraction still works (no new DOM scan logic — reuses attrs["label"]).
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        tsx_path = tmp_dir / "TestCaseForm.tsx"
        tsx_path.write_text(_SAMPLE_TSX, encoding="utf-8")

        labels, _components = probe_page_component(
            page_file=tsx_path,
            page_name="TestCase",
            fe_src_path=tmp_dir,
        )

    form_labels = [l for l in labels if l.element_type == "form_field"]
    assert len(form_labels) == 2, f"expected 2 form_fields, got {len(form_labels)}"

    by_label = {l.label: l for l in form_labels}
    assert "Case ID" in by_label
    assert "Case Name" in by_label

    case_id = by_label["Case ID"]
    # Field name + label extraction (existing behavior — must still work)
    assert case_id.field_name == "testCaseId"
    assert case_id.label == "Case ID"
    # B3 new field: dom_source populated using scan_file.name + start_line
    assert case_id.dom_source.startswith("fe_probe:TestCaseForm.tsx:L"), (
        f"dom_source prefix wrong: {case_id.dom_source!r}"
    )
    # The line number must be a positive integer (the Form.Item opening line)
    line_str = case_id.dom_source.rsplit(":L", 1)[1]
    line_no = int(line_str)
    assert line_no > 0
    # Sanity: Case ID Form.Item is on line 6 in the sample above
    # (line 1=import, 2=import, 3=blank, 4=const, 5=<Form>, 6=<Form.Item Case ID>)
    assert line_no == 6, f"expected Case ID Form.Item on L6, got L{line_no}"

    case_name = by_label["Case Name"]
    assert case_name.field_name == "testCaseName"
    assert case_name.dom_source.startswith("fe_probe:TestCaseForm.tsx:L")
    assert case_name.dom_source != case_id.dom_source  # distinct lines


def test_build_element_registry_propagates_dom_source():
    """build_element_registry propagates LabelEntry.dom_source to ElementEntry.

    Verifies the dict-form propagation (the form used by run_pipeline — label
    registry is loaded from JSON as a list of dicts). Also covers the
    element_registry.json round-trip via ElementEntry.to_dict().
    """
    le = LabelEntry(
        page_name="TestCase",
        label="Case ID",
        label_type="form_label",
        element_id="abc123",
        element_type="form_field",
        field_name="testCaseId",
        source_file="/x/TestCaseForm.tsx",
        source_line_range="6-8",
        dom_source="fe_probe:TestCaseForm.tsx:L6",
    )
    # Pipeline path: LabelEntry → asdict → build_element_registry → ElementEntry.
    # run_pipeline.py loads label_registry from JSON (list of dicts), so we
    # convert via asdict to mirror the real serialization boundary.
    label_registry_dicts = [asdict(le)]
    entries = build_element_registry(label_registry_dicts, [], [])
    assert len(entries) == 1
    assert entries[0].dom_source == "fe_probe:TestCaseForm.tsx:L6"
    # to_dict round-trip (used when serializing element_registry.json)
    d = entries[0].to_dict()
    assert d["dom_source"] == "fe_probe:TestCaseForm.tsx:L6"

    # Dict-form path: dict (post-to_dict/JSON) → build_element_registry
    entries_from_dict = build_element_registry([d], [], [])
    assert len(entries_from_dict) == 1
    assert entries_from_dict[0].dom_source == "fe_probe:TestCaseForm.tsx:L6"


# ── Part 4: Stage 0 reflow_dom_labels ─────────────────────────────────────


def test_reflow_matches_field_name_to_property_name():
    """ElementEntry.label="Case ID" + field_name="testCaseId" →
    EntityProperty.dom_label="Case ID"."""
    prop = EntityProperty(name="testCaseId")
    entity = EntityDef(name="TestCase", properties=[prop])
    ont = Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(entities=[entity]),
    )
    element_entries = [
        ElementEntry(
            element_id="abc123",
            page="TestCase",
            element_type="form_field",
            label="Case ID",
            field_name="testCaseId",
            dom_source="fe_probe:TestCaseForm.tsx:L7",
        )
    ]

    reflowed = reflow_dom_labels(ont, element_entries)
    assert reflowed == 1
    assert prop.dom_label == "Case ID"
    assert prop.dom_source == "fe_probe:TestCaseForm.tsx:L7"
    assert prop.dom_selector_hint == "form item[label='Case ID']"


def test_reflow_accepts_dict_form_element_registry():
    """reflow_dom_labels accepts plain dicts (loaded from
    element_registry.json) — the JSON-roundtrip integration path."""
    prop = EntityProperty(name="testCaseName")
    entity = EntityDef(name="TestCase", properties=[prop])
    ont = Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(entities=[entity]),
    )
    element_entries_dicts = [
        {
            "element_id": "def456",
            "page": "TestCase",
            "element_type": "form_field",
            "label": "Case Name",
            "field_name": "testCaseName",
            "dom_source": "fe_probe:TestCaseForm.tsx:L10",
        }
    ]
    reflowed = reflow_dom_labels(ont, element_entries_dicts)
    assert reflowed == 1
    assert prop.dom_label == "Case Name"
    assert prop.dom_source == "fe_probe:TestCaseForm.tsx:L10"


def test_reflow_skips_when_no_match():
    """When no element_registry entry matches prop.name, prop is untouched."""
    prop = EntityProperty(name="nonExistentField")
    entity = EntityDef(name="TestCase", properties=[prop])
    ont = Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(entities=[entity]),
    )
    element_entries = [
        ElementEntry(
            element_id="abc123",
            page="TestCase",
            element_type="form_field",
            label="Case ID",
            field_name="testCaseId",
            dom_source="fe_probe:TestCaseForm.tsx:L7",
        )
    ]
    reflowed = reflow_dom_labels(ont, element_entries)
    assert reflowed == 0
    assert prop.dom_label == ""
    assert prop.dom_source == ""
    assert prop.dom_selector_hint == ""


def test_reflow_skips_when_label_empty():
    """When the matched entry has an empty label, prop is untouched
    (verify engine falls back to entity name — zero regression)."""
    prop = EntityProperty(name="testCaseId")
    entity = EntityDef(name="TestCase", properties=[prop])
    ont = Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(entities=[entity]),
    )
    element_entries = [
        ElementEntry(
            element_id="abc123",
            page="TestCase",
            element_type="form_field",
            label="",  # empty label — should not reflow
            field_name="testCaseId",
            dom_source="fe_probe:TestCaseForm.tsx:L7",
        )
    ]
    reflowed = reflow_dom_labels(ont, element_entries)
    assert reflowed == 0
    assert prop.dom_label == ""


def test_reflow_skips_when_element_registry_empty():
    """Empty element_registry is a no-op (legacy behavior — zero regression)."""
    prop = EntityProperty(name="testCaseId")
    entity = EntityDef(name="TestCase", properties=[prop])
    ont = Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(entities=[entity]),
    )
    reflowed = reflow_dom_labels(ont, [])
    assert reflowed == 0
    assert prop.dom_label == ""


def test_reflow_skips_legacy_entity_without_properties():
    """Legacy entities (no ``properties`` field authored) are skipped."""
    # Legacy ontology.yaml: entity has no properties key
    ont = Ontology.model_validate({
        "project": "demo",
        "entity_hierarchy": {"entities": [{"name": "TestCase"}]},
    })
    element_entries = [
        ElementEntry(
            element_id="abc123",
            page="TestCase",
            element_type="form_field",
            label="Case ID",
            field_name="testCaseId",
            dom_source="fe_probe:TestCaseForm.tsx:L7",
        )
    ]
    # No exception, no reflow (entity has no properties to mutate)
    reflowed = reflow_dom_labels(ont, element_entries)
    assert reflowed == 0


def test_reflow_multiple_entities_and_properties():
    """Reflow iterates all entities and all properties, returning total count."""
    ont = Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(
            entities=[
                EntityDef(
                    name="TestCase",
                    properties=[
                        EntityProperty(name="testCaseId"),
                        EntityProperty(name="testCaseName"),
                        EntityProperty(name="noMatch"),
                    ],
                ),
                EntityDef(
                    name="TestSuite",
                    properties=[
                        EntityProperty(name="suiteId"),
                    ],
                ),
            ]
        ),
    )
    element_entries = [
        ElementEntry(
            element_id="1", page="TestCase", element_type="form_field",
            label="Case ID", field_name="testCaseId",
            dom_source="fe_probe:A.tsx:L1",
        ),
        ElementEntry(
            element_id="2", page="TestCase", element_type="form_field",
            label="Case Name", field_name="testCaseName",
            dom_source="fe_probe:A.tsx:L5",
        ),
        ElementEntry(
            element_id="3", page="TestSuite", element_type="form_field",
            label="Suite ID", field_name="suiteId",
            dom_source="fe_probe:B.tsx:L2",
        ),
    ]
    reflowed = reflow_dom_labels(ont, element_entries)
    assert reflowed == 3  # 3 matches (noMatch skipped)

    # Verify each match
    tc_props = {p.name: p for p in ont.entity_hierarchy.entities[0].properties}
    assert tc_props["testCaseId"].dom_label == "Case ID"
    assert tc_props["testCaseName"].dom_label == "Case Name"
    assert tc_props["noMatch"].dom_label == ""  # untouched

    ts_props = ont.entity_hierarchy.entities[1].properties
    assert ts_props[0].dom_label == "Suite ID"
    assert ts_props[0].dom_source == "fe_probe:B.tsx:L2"


def test_reflow_idempotent():
    """Calling reflow twice yields the same result (no double-counting)."""
    prop = EntityProperty(name="testCaseId")
    entity = EntityDef(name="TestCase", properties=[prop])
    ont = Ontology(
        project="demo",
        entity_hierarchy=EntityHierarchy(entities=[entity]),
    )
    element_entries = [
        ElementEntry(
            element_id="1", page="TestCase", element_type="form_field",
            label="Case ID", field_name="testCaseId",
            dom_source="fe_probe:A.tsx:L1",
        )
    ]
    first = reflow_dom_labels(ont, element_entries)
    second = reflow_dom_labels(ont, element_entries)
    assert first == 1
    assert second == 1  # second call overwrites with same value
    assert prop.dom_label == "Case ID"
