"""Task 12: Augmentation prompt builder for incremental generation mode.

Builds an additional LLM prompt that lists the entities ALREADY COVERED by
existing test cases together with the NEW entities/data discovered from
freshly uploaded documents. The prompt instructs the LLM to generate cases
ONLY for the new entities, preserving the run history of the already-covered
ones (spec section "Auto-Detect Generation Mode").

Inputs:
  - covered_entities:     entity names already backed by existing cases
                          (e.g., ["Project", "Suite", "Case"])
  - new_relationships:    relationships emitted by ``relationship_miner``
                          (dicts with ``source_entity``/``target_entity`` ...)
  - new_data_instances:   new ``DataInstance`` dicts (each with ``entity``)

Output:
  A single string appended to the base generation prompt.

CLI:
    python -m semantic_harness._90_pipeline.augmentation_prompt_builder \
        --covered covered.json --relationships rels.json \
        --instances instances.json --output prompt.txt
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from typing import Any, Dict, List

logger = logging.getLogger(__name__)


# ── Entity extraction helpers ───────────────────────────────────────────────


def extract_covered_entities(cases: List[Dict]) -> List[str]:
    """Return the de-duplicated list of entity names already covered by ``cases``.

    A case is mapped to an entity by inspecting its ``page_name`` field first,
    then falling back to ``entity`` and finally ``module``. Empty/missing
    values are skipped. Order of first appearance is preserved.
    """
    seen: List[str] = []
    seen_set: set[str] = set()
    for case in cases:
        for field in ("page_name", "entity", "module"):
            value = case.get(field)
            if isinstance(value, str):
                value = value.strip()
            if not value:
                continue
            if value in seen_set:
                continue
            seen.append(value)
            seen_set.add(value)
            break  # only one entity per case (first matching field wins)
    return seen


def extract_new_entities(new_data_instances: List[Dict]) -> List[str]:
    """Return the de-duplicated list of entity names found in new data instances.

    Each ``DataInstance`` dict carries an ``entity`` field. Order of first
    appearance is preserved. Exclusion of already-covered entities is handled
    by ``build_augmentation_prompt`` (which has access to ``covered_entities``);
    this helper focuses purely on extraction + de-duplication.
    """
    seen: List[str] = []
    seen_set: set[str] = set()
    for inst in new_data_instances:
        entity = inst.get("entity")
        if isinstance(entity, str):
            entity = entity.strip()
        if not entity or entity in seen_set:
            continue
        seen.append(entity)
        seen_set.add(entity)
    return seen


def _extract_new_entities_filtered(
    new_data_instances: List[Dict], covered_entities: List[str]
) -> List[str]:
    """Internal: extract new entities excluding ``covered_entities``."""
    covered_set = {e for e in covered_entities if e}
    seen: List[str] = []
    seen_set: set[str] = set()
    for inst in new_data_instances:
        entity = inst.get("entity")
        if isinstance(entity, str):
            entity = entity.strip()
        if not entity:
            continue
        if entity in covered_set or entity in seen_set:
            continue
        seen.append(entity)
        seen_set.add(entity)
    return seen


# ── Prompt assembly ─────────────────────────────────────────────────────────


def _count_rows_per_entity(new_data_instances: List[Dict]) -> Dict[str, int]:
    """Count how many data rows are present for each entity name."""
    counter: Counter[str] = Counter()
    for inst in new_data_instances:
        entity = inst.get("entity")
        if isinstance(entity, str):
            entity = entity.strip()
        if entity:
            counter[entity] += 1
    return dict(counter)


def _format_relationship(rel: Dict[str, Any]) -> str:
    """Render a relationship dict as ``source → target`` with optional fields.

    ``relationship_miner`` emits dicts with ``source_entity``/``source_field``
    and ``target_entity``/``target_field``. Field hints are included when
    available so the LLM can wire up the correct columns.
    """
    source = rel.get("source_entity") or "?"
    target = rel.get("target_entity") or "?"
    source_field = rel.get("source_field")
    target_field = rel.get("target_field")
    source_suffix = f".{source_field}" if source_field else ""
    target_suffix = f".{target_field}" if target_field else ""
    return f"{source}{source_suffix} → {target}{target_suffix}"


def build_augmentation_prompt(
    covered_entities: List[str],
    new_relationships: List[Dict],
    new_data_instances: List[Dict],
) -> str:
    """Build the incremental-generation augmentation prompt.

    Parameters mirror the spec "Auto-Detect Generation Mode" section:
      - ``covered_entities``: entities already backed by existing cases
      - ``new_relationships``: relationships discovered by relationship_miner
      - ``new_data_instances``: new DataInstance dicts from uploaded docs

    The returned string is appended to the base generation prompt. When there
    is nothing new to generate (no new entities and no new relationships), an
    empty string is returned so callers can skip the LLM call entirely.
    """
    covered_entities = [e for e in covered_entities if e]
    new_entities = _extract_new_entities_filtered(new_data_instances, covered_entities)
    rows_per_entity = _count_rows_per_entity(new_data_instances)

    # Also surface relationships that reference at least one new entity, so the
    # LLM knows how new entities connect to the existing graph.
    new_entity_set = set(new_entities)
    relevant_relationships: List[Dict] = []
    for rel in new_relationships:
        source = rel.get("source_entity")
        target = rel.get("target_entity")
        if source in new_entity_set or target in new_entity_set:
            relevant_relationships.append(rel)

    if not new_entities and not relevant_relationships:
        logger.info(
            "No new entities or relationships to augment; returning empty prompt."
        )
        return ""

    lines: List[str] = []
    lines.append("INCREMENTAL GENERATION MODE")
    lines.append("")

    # Already-covered entities
    lines.append(
        "The following entities are ALREADY COVERED by existing test cases:"
    )
    if covered_entities:
        for entity in covered_entities:
            lines.append(f"- {entity}")
    else:
        lines.append("- (none)")
    lines.append("")
    lines.append(
        "DO NOT regenerate cases for these entities. Preserve their run history."
    )
    lines.append("")

    # New entities / data
    lines.append("NEW entities/data discovered from uploaded documents:")
    for entity in new_entities:
        row_count = rows_per_entity.get(entity, 0)
        if row_count:
            lines.append(f"- {entity} (from data instances: {row_count} rows)")
        else:
            lines.append(f"- {entity}")
    if relevant_relationships:
        rendered = ", ".join(_format_relationship(r) for r in relevant_relationships)
        lines.append(f"- New relationships: {rendered}")
    if not new_entities and not relevant_relationships:
        lines.append("- (none)")
    lines.append("")

    # Generation instructions
    lines.append("Generate cases ONLY for the NEW entities listed above.")
    lines.append("For each new entity, generate:")
    lines.append("1. CRUD smoke test (create/read/update/delete)")
    lines.append(
        "2. Relationship verification (verify new entity's relationship to existing entities)"
    )
    lines.append("")
    lines.append("Use actual data values from the uploaded documents, NOT placeholders.")

    return "\n".join(lines)


# ── CLI ─────────────────────────────────────────────────────────────────────


def _load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the incremental-generation augmentation prompt (Task 12)."
    )
    parser.add_argument(
        "--covered",
        help="JSON file: list of already-covered entity names OR list of case dicts.",
    )
    parser.add_argument(
        "--relationships",
        default=None,
        help="JSON file: list of relationship dicts from relationship_miner.",
    )
    parser.add_argument(
        "--instances",
        default=None,
        help="JSON file: list of new DataInstance dicts.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Write the prompt to this file instead of stdout.",
    )
    parser.add_argument(
        "--from-cases",
        action="store_true",
        help="Treat --covered as a list of case dicts and derive entities via "
        "extract_covered_entities.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    # Resolve covered entities
    covered_entities: List[str] = []
    if args.covered:
        raw = _load_json(args.covered)
        if args.from_cases:
            covered_entities = extract_covered_entities(raw)
        elif isinstance(raw, list) and raw and isinstance(raw[0], dict):
            # Auto-detect: looks like case dicts
            covered_entities = extract_covered_entities(raw)
        else:
            covered_entities = [str(e) for e in raw]

    new_relationships = _load_json(args.relationships) if args.relationships else []
    new_data_instances = _load_json(args.instances) if args.instances else []

    prompt = build_augmentation_prompt(
        covered_entities, new_relationships, new_data_instances
    )

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(prompt)
        logger.info("Wrote augmentation prompt to %s", args.output)
    else:
        sys.stdout.write(prompt)
        if prompt and not prompt.endswith("\n"):
            sys.stdout.write("\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
