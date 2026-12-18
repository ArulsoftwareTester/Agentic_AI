"""Test-Data Relationship Discovery (Task 8 + Task 9).

Discovers data relationships from Excel (.xlsx) workbooks and merges them
into the project ontology. Two complementary signals are used (MVP scope per
spec section "Test-Data Relationship Discovery (MVP — 2 signals)"):

  1. Naming convention: when Sheet "Project" has column "Id" and Sheet "Suite"
     has column "ProjectId", we infer a relationship Project.Id → Suite.ProjectId.
  2. Value overlap: if the values in Suite.ProjectId actually appear in the
     Project.Id value set (>50% overlap), confidence is boosted.

After discovery, linear entity chains (A → B → C) are turned into natural
language scenarios ("Create Project → Add Suite → Add Case → Verify") and
merged back into the Ontology object as triples + scenario_templates.

openpyxl is imported lazily inside the functions that need it so this module
remains import-safe even when openpyxl is not installed.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Data structures ────────────────────────────────────────────────────────


@dataclass
class DiscoveredRelationship:
    """A relationship between two entities discovered from Excel data.

    Example:
        source_entity="Project", source_field="Id",
        target_entity="Suite", target_field="ProjectId",
        confidence=0.8, signals=["naming", "value_overlap"]
    """
    source_entity: str  # e.g., "Project"
    source_field: str   # e.g., "Id"
    target_entity: str  # e.g., "Suite"
    target_field: str   # e.g., "ProjectId"
    confidence: float   # 0.0-1.0
    signals: List[str] = field(default_factory=list)  # ["naming", "value_overlap"]


@dataclass
class SuggestedScenario:
    """A natural-language test scenario derived from an entity chain."""
    path: List[str]     # e.g., ["Project", "Suite", "Case"]
    description: str    # e.g., "Create Project → Add Suite → Add Case → Verify"
    priority_weight: int  # depth * 10 (path length 3 → priority 30)


@dataclass
class DataInstance:
    """A single data row from the Excel workbook, keyed by entity."""
    entity: str
    id_value: Any
    name_value: Any
    row_data: Dict[str, Any] = field(default_factory=dict)


# ── Signal 1: naming convention ────────────────────────────────────────────


def _signal_naming(
    sheets: Dict[str, List[Dict[str, Any]]],
) -> List[DiscoveredRelationship]:
    """Signal 1 — naming convention match.

    For every ordered pair of sheets (A, B) where A's sheet name is the entity
    name (e.g., "Project"), check whether B has a column that matches
    `{A_name}Id` or `{A_name}_id` (case-insensitive). When such a column
    exists AND sheet A has an "Id" column, a candidate relationship is emitted:

        Project.Id → Suite.ProjectId

    Only the naming signal is recorded here; value-overlap verification and
    confidence scoring happen in subsequent stages.
    """
    candidates: List[DiscoveredRelationship] = []
    sheet_names = list(sheets.keys())

    for a_name in sheet_names:
        a_rows = sheets[a_name]
        if not a_rows:
            continue
        a_fields = list(a_rows[0].keys())
        # Locate the primary key column ("Id", case-insensitive) in sheet A
        source_field = next(
            (f for f in a_fields if f.strip().lower() == "id"), None
        )
        if source_field is None:
            continue

        a_lower = a_name.lower()
        for b_name in sheet_names:
            if b_name == a_name:
                continue
            b_rows = sheets[b_name]
            if not b_rows:
                continue
            b_fields = list(b_rows[0].keys())
            # Match `{A_name}Id` or `{A_name}_id` (case-insensitive)
            target_field = None
            for f in b_fields:
                f_norm = f.strip().lower()
                if f_norm == f"{a_lower}id" or f_norm == f"{a_lower}_id":
                    target_field = f
                    break
            if target_field is None:
                continue
            candidates.append(
                DiscoveredRelationship(
                    source_entity=a_name,
                    source_field=source_field,
                    target_entity=b_name,
                    target_field=target_field,
                    confidence=0.5,  # base confidence for naming-only match
                    signals=["naming"],
                )
            )
    return candidates


# ── Signal 2: value overlap ───────────────────────────────────────────────


def _signal_value_overlap(
    sheets: Dict[str, List[Dict[str, Any]]],
    candidates: List[DiscoveredRelationship],
) -> List[DiscoveredRelationship]:
    """Signal 2 — value overlap verification.

    For each candidate produced by `_signal_naming`, check whether the values
    in the target_field column of the target sheet actually appear in the
    source_field column of the source sheet. If overlap exceeds 50%, the
    "value_overlap" signal is added to the candidate (confidence scoring is
    finalized in `_verify_candidate`).

    Returns a new list of candidates (input list is not mutated).
    """
    verified: List[DiscoveredRelationship] = []
    for cand in candidates:
        source_rows = sheets.get(cand.source_entity, [])
        target_rows = sheets.get(cand.target_entity, [])

        # Build source value set (stringified for cross-type comparison)
        source_values = {
            str(r.get(cand.source_field))
            for r in source_rows
            if r.get(cand.source_field) is not None
        }
        target_values = {
            str(r.get(cand.target_field))
            for r in target_rows
            if r.get(cand.target_field) is not None
        }

        new_signals = list(cand.signals)
        if target_values and source_values:
            overlap_ratio = (
                len(source_values & target_values) / len(target_values)
            )
            if overlap_ratio > 0.5:
                new_signals.append("value_overlap")

        verified.append(
            DiscoveredRelationship(
                source_entity=cand.source_entity,
                source_field=cand.source_field,
                target_entity=cand.target_entity,
                target_field=cand.target_field,
                confidence=cand.confidence,
                signals=new_signals,
            )
        )
    return verified


# ── Confidence scoring ────────────────────────────────────────────────────


def _verify_candidate(
    candidate: DiscoveredRelationship,
    sheets: Dict[str, List[Dict[str, Any]]],
) -> DiscoveredRelationship:
    """Verify a candidate and finalize its confidence.

    Scoring rules:
      - naming match only          → 0.5
      - value_overlap only         → 0.3
      - both signals present      → 0.8 (0.5 + 0.3)
      - neither signal            → 0.1 (residual)

    The `sheets` argument is accepted for API symmetry with the spec; it is
    not currently used because `_signal_value_overlap` already recorded the
    overlap signal on the candidate.
    """
    has_naming = "naming" in candidate.signals
    has_value_overlap = "value_overlap" in candidate.signals

    if has_naming and has_value_overlap:
        confidence = 0.8
    elif has_naming:
        confidence = 0.5
    elif has_value_overlap:
        confidence = 0.3
    else:
        confidence = 0.1

    return DiscoveredRelationship(
        source_entity=candidate.source_entity,
        source_field=candidate.source_field,
        target_entity=candidate.target_entity,
        target_field=candidate.target_field,
        confidence=confidence,
        signals=list(candidate.signals),
    )


# ── Main entry: discover from .xlsx ───────────────────────────────────────


def discover_relationships(
    xlsx_path: str,
) -> Tuple[List[DiscoveredRelationship], List[DataInstance]]:
    """Read an .xlsx workbook and discover entity relationships.

    Each worksheet becomes one entity (sheet name = entity name). The first
    row is treated as the header (field names). Subsequent rows are converted
    into `DataInstance` records.

    The discovery pipeline runs:
      1. `_signal_naming`     → naming-based candidates
      2. `_signal_value_overlap` → add value_overlap signal where applicable
      3. `_verify_candidate`   → finalize confidence per candidate

    Args:
        xlsx_path: Absolute path to the .xlsx workbook.

    Returns:
        Tuple of (discovered relationships, all data instances across sheets).

    Raises:
        ImportError: when openpyxl is not installed.
        FileNotFoundError: when the xlsx_path does not exist.
    """
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "openpyxl is required to parse .xlsx workbooks. "
            "Install with: pip install openpyxl"
        ) from exc

    path = Path(xlsx_path)
    if not path.exists():
        raise FileNotFoundError(f"Workbook not found: {xlsx_path}")

    wb = load_workbook(filename=str(path), data_only=True)

    sheets: Dict[str, List[Dict[str, Any]]] = {}
    data_instances: List[DataInstance] = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue

        # First row = header. Stringify and drop trailing None columns.
        raw_header = list(rows[0])
        header = [
            (str(c).strip() if c is not None else "")
            for c in raw_header
        ]

        sheet_rows: List[Dict[str, Any]] = []
        for row in rows[1:]:
            if row is None or all(c is None for c in row):
                continue  # skip empty rows
            row_dict: Dict[str, Any] = {}
            for i, h in enumerate(header):
                if h == "":
                    continue  # skip blank header columns
                row_dict[h] = row[i] if i < len(row) else None
            sheet_rows.append(row_dict)

            # Build a DataInstance — id/name are best-effort lookups
            id_value = (
                row_dict.get("Id")
                or row_dict.get("ID")
                or row_dict.get("id")
            )
            name_value = (
                row_dict.get("Name")
                or row_dict.get("name")
                or row_dict.get("Title")
            )
            data_instances.append(
                DataInstance(
                    entity=sheet_name,
                    id_value=id_value,
                    name_value=name_value,
                    row_data=row_dict,
                )
            )

        sheets[sheet_name] = sheet_rows

    wb.close()

    # Discovery pipeline
    candidates = _signal_naming(sheets)
    verified = _signal_value_overlap(sheets, candidates)
    relationships = [_verify_candidate(c, sheets) for c in verified]

    logger.info(
        "[relationship_miner] Discovered %d relationship(s) from %d sheet(s) "
        "(%d data instances)",
        len(relationships),
        len(sheets),
        len(data_instances),
    )
    return relationships, data_instances


# ── Scenario suggestion ───────────────────────────────────────────────────


def suggest_scenarios(
    relationships: List[DiscoveredRelationship],
) -> List[SuggestedScenario]:
    """Build linear entity chains from relationships and emit NL scenarios.

    Only linear chains are followed (A → B → C). At each step the current
    node must have exactly one successor and the next node must not yet be in
    the path (cycle guard). Branching nodes (out-degree > 1) terminate the
    chain so each emitted path is a single non-forking line.

    Each chain becomes:
        description: "Create {A} → Add {B} → Add {C} → Verify"
        priority_weight: depth * 10 (depth == len(path), so length 3 → 30)
    """
    # Build adjacency map from relationships
    adj: Dict[str, List[str]] = {}
    for rel in relationships:
        adj.setdefault(rel.source_entity, []).append(rel.target_entity)

    # Roots = source entities that are never a target
    sources = {r.source_entity for r in relationships}
    targets = {r.target_entity for r in relationships}
    roots = [s for s in sources if s not in targets]

    scenarios: List[SuggestedScenario] = []
    for root in roots:
        path: List[str] = [root]
        visited = {root}
        current = root
        # Follow single-successor chain only
        while current in adj and len(adj[current]) == 1:
            nxt = adj[current][0]
            if nxt in visited:
                break  # cycle guard
            path.append(nxt)
            visited.add(nxt)
            current = nxt

        if len(path) >= 2:
            parts = [f"Create {path[0]}"]
            parts.extend(f"Add {entity}" for entity in path[1:])
            parts.append("Verify")
            scenarios.append(
                SuggestedScenario(
                    path=path,
                    description=" → ".join(parts),
                    priority_weight=len(path) * 10,
                )
            )
    return scenarios


# ── Merge into ontology ───────────────────────────────────────────────────


def merge_into_ontology(
    ontology: Any,
    relationships: List[DiscoveredRelationship],
    data_instances: List[DataInstance],
    scenarios: List[SuggestedScenario],
) -> Any:
    """Merge discovered relationships, data instances, and scenarios into an
    existing Ontology object.

    Merge targets (all best-effort; missing fields are skipped gracefully):
      - relationships → ontology.triples with predicate="references" and
        attributes.source="relationship_miner".
      - linear entity chains (A → B → C) → ontology.triples with
        predicate="contains".
      - data_instances → ontology.test_data (if the field exists and is a
        list). Otherwise, fall back to attaching a `data_instances` attribute
        list on each matching EntityDef in entity_hierarchy.entities.
      - scenarios → ontology.scenario_templates (if the field exists). If the
        ontology has no scenario_templates attribute, the original ontology
        is returned unchanged (per spec).

    Args:
        ontology: An Ontology object (Pydantic model or duck-typed equivalent).
        relationships: Discovered relationships from `discover_relationships`.
        data_instances: Data instances from `discover_relationships`.
        scenarios: Suggested scenarios from `suggest_scenarios`.

    Returns:
        The modified ontology (mutated in place where possible).
    """
    try:
        from semantic_harness._05_ontology.ontology_schema import (
            AssertionType,
            EntityDef,
            ExpectedOutcome,
            RelationType,
            ScenarioTemplate,
            ScenarioVariation,
            Triple,
        )
    except ImportError:
        # Cannot locate ontology schema — fall back to duck-typed attributes.
        Triple = None  # type: ignore[assignment]
        RelationType = None  # type: ignore[assignment]
        ScenarioTemplate = None  # type: ignore[assignment]
        ScenarioVariation = None  # type: ignore[assignment]
        ExpectedOutcome = None  # type: ignore[assignment]
        AssertionType = None  # type: ignore[assignment]
        EntityDef = None  # type: ignore[assignment]

    has_scenario_templates = (
        hasattr(ontology, "scenario_templates")
        and isinstance(ontology.scenario_templates, list)
    )
    # Per spec: if scenario_templates field is absent, return the original
    # ontology unchanged. We still allow the case where it exists but is empty.
    if not has_scenario_templates:
        return ontology

    def _make_triple(subject: str, predicate: str, obj: str,
                    attributes: Dict[str, Any]) -> Any:
        """Build a Triple using the imported schema, or a plain dict fallback."""
        if Triple is not None and RelationType is not None:
            return Triple(
                subject=subject,
                predicate=predicate,  # type: ignore[arg-type]
                object=obj,
                attributes=attributes,
            )
        return {
            "subject": subject,
            "predicate": predicate,
            "object": obj,
            "attributes": attributes,
        }

    # 1. relationships → ontology.triples (predicate="references")
    triples_list = getattr(ontology, "triples", None)
    if isinstance(triples_list, list):
        for rel in relationships:
            triples_list.append(
                _make_triple(
                    rel.source_entity,
                    RelationType.REFERENCES.value
                    if RelationType is not None
                    else "references",
                    rel.target_entity,
                    {
                        "source": "relationship_miner",
                        "source_field": rel.source_field,
                        "target_field": rel.target_field,
                        "confidence": rel.confidence,
                        "signals": list(rel.signals),
                    },
                )
            )

    # 2. linear chains → ontology.triples (predicate="contains")
    if isinstance(triples_list, list):
        adj: Dict[str, List[str]] = {}
        for rel in relationships:
            adj.setdefault(rel.source_entity, []).append(rel.target_entity)
        sources_set = {r.source_entity for r in relationships}
        targets_set = {r.target_entity for r in relationships}
        roots = [s for s in sources_set if s not in targets_set]
        for root in roots:
            path = [root]
            visited = {root}
            current = root
            while current in adj and len(adj[current]) == 1:
                nxt = adj[current][0]
                if nxt in visited:
                    break
                path.append(nxt)
                visited.add(nxt)
                current = nxt
            for i in range(len(path) - 1):
                triples_list.append(
                    _make_triple(
                        path[i],
                        RelationType.CONTAINS.value
                        if RelationType is not None
                        else "contains",
                        path[i + 1],
                        {"source": "relationship_miner"},
                    )
                )

    # 3. data_instances → ontology.test_data (preferred) or
    #    entity_hierarchy.entities attributes (fallback)
    test_data = getattr(ontology, "test_data", None)
    if isinstance(test_data, list):
        for inst in data_instances:
            test_data.append(
                {
                    "entity": inst.entity,
                    "id_value": inst.id_value,
                    "name_value": inst.name_value,
                    "row_data": dict(inst.row_data),
                    "source": "relationship_miner",
                }
            )
    else:
        # Fallback: attach a `data_instances` side-list to each matching
        # EntityDef. Pydantic models reject arbitrary setattr, so wrap in
        # try/except and silently skip when the model forbids extras.
        entity_hierarchy = getattr(ontology, "entity_hierarchy", None)
        entities = (
            getattr(entity_hierarchy, "entities", None)
            if entity_hierarchy is not None
            else None
        )
        if isinstance(entities, list):
            instances_by_entity: Dict[str, List[Dict[str, Any]]] = {}
            for inst in data_instances:
                instances_by_entity.setdefault(inst.entity, []).append(
                    {
                        "id_value": inst.id_value,
                        "name_value": inst.name_value,
                        "row_data": dict(inst.row_data),
                    }
                )
            for ent in entities:
                ent_name = getattr(ent, "name", None)
                if ent_name is None:
                    continue
                bucket = instances_by_entity.get(ent_name)
                if not bucket:
                    continue
                try:
                    # Pydantic v2 BaseModel forbids setattr of unknown fields
                    # unless model_config.extra == "allow"; this will raise
                    # ValueError for the strict schema, in which case we
                    # fall through and skip silently.
                    existing = getattr(ent, "data_instances", None)
                    if existing is None:
                        setattr(ent, "data_instances", bucket)
                    elif isinstance(existing, list):
                        existing.extend(bucket)
                except (TypeError, ValueError, AttributeError):
                    # Strict Pydantic model — cannot attach extra attribute.
                    # Skip silently; the data remains available via the
                    # DataInstance list returned by discover_relationships().
                    continue

    # 4. scenarios → ontology.scenario_templates
    if ScenarioTemplate is not None and (
        ScenarioVariation is not None
        and ExpectedOutcome is not None
        and AssertionType is not None
    ):
        for sc in scenarios:
            flow_name = f"chain_{sc.path[0]}_to_{sc.path[-1]}"
            try:
                ontology.scenario_templates.append(
                    ScenarioTemplate(
                        flow=flow_name,
                        variation=ScenarioVariation.HAPPY_PATH,
                        description=sc.description,
                        required_data=[],
                        expected_outcome=ExpectedOutcome(
                            assertion=AssertionType.STATE_CHANGED,
                        ),
                        priority="P2",
                    )
                )
            except Exception as exc:  # pragma: no cover — defensive
                logger.warning(
                    "[relationship_miner] Failed to append scenario "
                    "template for path %s: %s",
                    sc.path,
                    exc,
                )
    else:
        # Fallback: append plain dicts if the schema is unavailable
        for sc in scenarios:
            ontology.scenario_templates.append(
                {
                    "flow": f"chain_{sc.path[0]}_to_{sc.path[-1]}",
                    "variation": "happy_path",
                    "description": sc.description,
                    "priority_weight": sc.priority_weight,
                    "source": "relationship_miner",
                }
            )

    return ontology


# ── CLI ────────────────────────────────────────────────────────────────────


def _serialize_relationship(rel: DiscoveredRelationship) -> Dict[str, Any]:
    return {
        "source_entity": rel.source_entity,
        "source_field": rel.source_field,
        "target_entity": rel.target_entity,
        "target_field": rel.target_field,
        "confidence": rel.confidence,
        "signals": list(rel.signals),
    }


def _serialize_scenario(sc: SuggestedScenario) -> Dict[str, Any]:
    return {
        "path": list(sc.path),
        "description": sc.description,
        "priority_weight": sc.priority_weight,
    }


def _serialize_data_instance(inst: DataInstance) -> Dict[str, Any]:
    return {
        "entity": inst.entity,
        "id_value": inst.id_value,
        "name_value": inst.name_value,
    }


def _run_cli(argv: Optional[List[str]] = None) -> int:
    """Command-line entry point.

    Usage:
        python -m semantic_harness._05_ontology.relationship_miner \
            path/to/data.xlsx [--ontology ontology.yaml] [--output out.json]
    """
    parser = argparse.ArgumentParser(
        description=(
            "Discover test-data relationships from an Excel workbook and "
            "(optionally) merge them into an ontology."
        ),
    )
    parser.add_argument("xlsx_path", help="Path to the .xlsx workbook")
    parser.add_argument(
        "--ontology",
        default=None,
        help="Optional path to an ontology.yaml/.json to merge results into.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output JSON path. When omitted, results are printed to stdout.",
    )
    args = parser.parse_args(argv)

    relationships, data_instances = discover_relationships(args.xlsx_path)
    scenarios = suggest_scenarios(relationships)

    result: Dict[str, Any] = {
        "relationships": [_serialize_relationship(r) for r in relationships],
        "scenarios": [_serialize_scenario(s) for s in scenarios],
        "data_instances": [
            _serialize_data_instance(d) for d in data_instances
        ],
    }

    if args.ontology:
        try:
            from semantic_harness._05_ontology.ontology_loader import (
                load_ontology,
            )

            ontology = load_ontology(args.ontology)
            merged = merge_into_ontology(
                ontology, relationships, data_instances, scenarios
            )
            result["merged_ontology"] = (
                merged.model_dump()  # type: ignore[attr-defined]
                if hasattr(merged, "model_dump")
                else str(merged)
            )
        except Exception as exc:
            logger.error(
                "[relationship_miner] Failed to load/merge ontology %s: %s",
                args.ontology,
                exc,
            )
            result["merge_error"] = str(exc)

    payload = json.dumps(result, default=str, indent=2, ensure_ascii=False)
    if args.output:
        Path(args.output).write_text(payload, encoding="utf-8")
        logger.info(
            "[relationship_miner] Wrote %d relationships, %d scenarios to %s",
            len(relationships),
            len(scenarios),
            args.output,
        )
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(_run_cli())
