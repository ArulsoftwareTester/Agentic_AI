"""CQ coverage calculator — portable module for CQ→entity coverage KPI.

PORTABLE STANDARD — works for any project, not just the current one.

This module computes the coverage KPI used by the CQ Quality Assurance
stage (Stage 1.6 of the harness pipeline). It measures how well the
generated Competency Questions (CQs) cover the business entities in the
rebuilt ontology.

The coverage KPI is one of the 4 CQ quality KPIs (spec:
cq-quality-assurance-and-supervision-gate-convergence):

    KPI            Formula                                         Target
    ─────────────  ──────────────────────────────────────────────  ──────
    coverage       covered_entities / total_entities               ≥ 0.80
    executable     executable_cqs / validated_cqs                  ≥ 0.95
    pass_rate      passed_cases / total_cases (post batch run)     ≥ 0.70
    answer_rate    answered_cases / total_cases (post batch run)   = 1.00

This module owns the ``coverage`` KPI calculation. The other three KPIs
are computed elsewhere (cq_generator._generate_quality_report assembles
all 4 into cq_quality_report.json).

What "coverage" means
---------------------
A business entity is "covered" when at least one CQ targets it. CQ→entity
matching uses bidirectional fuzzy token match (handles the "Entity" suffix
convention and substring overlap for compound names like "Suite" inside
"TestSuite"). This is intentionally fuzzy — exact-string matching would
miss obvious pairs like "TestCase" (CQ) vs "TestCaseEntity" (ontology).

Three gap classes are reported:
    - entity_gaps: ontology entities with NO CQ covering them
    - crud_gaps:   per-entity missing CRUD actions (create/edit/delete/search)
    - page_gaps:   ontology pages with NO CQ targeting them

Public API (see ``__all__``):

    - ``check_coverage``            — main entry point (CQs + ontology → report)
    - ``compute_coverage_rate``     — convenience: just the rate (0.0–1.0)
    - ``extract_entity_from_cq``    — helper: parse CQ question → entity name
    - ``extract_verb_from_cq``      — helper: parse CQ question → CRUD verb stem
    - ``normalize_entity_token``    — helper: lowercase + strip plural
    - ``entity_token_match``        — helper: bidirectional fuzzy match

Usage::

    from semantic_harness._30_probe.cq_coverage_calculator import check_coverage

    report = check_coverage(
        cqs=[{"question": "Can I create a TestCase?", "page": "TestCase"}],
        ontology=ontology_rebuilt_dict,  # from ontology_rebuilder.rebuild_ontology()
    )
    # report = {
    #     "total_entities": 17,
    #     "covered_entities": 16,
    #     "entity_coverage_rate": 0.9412,
    #     "entity_gaps": [...],
    #     "crud_gaps": [...],
    #     "page_gaps": [...],
    #     "total_gaps": 12,
    # }

Cross-Project Migration Guide
-----------------------------

This module is project-agnostic — it operates on a generic ``ontology``
dict (domains → entities → mapped_pages) and a list of CQ dicts
(question + page). No project-specific assumptions are baked in.

To reuse in another project:

1. Copy ``semantic_harness/_30_probe/cq_coverage_calculator.py`` (and its
   parent package ``__init__.py`` files) into the target project, OR
   install the ``semantic_harness`` package on the target project's
   ``PYTHONPATH``.

2. Ensure the target project produces an ``ontology_rebuilt.json`` (via
   ``ontology_rebuilder.rebuild_ontology()`` or equivalent). The ontology
   dict must have the shape::

       {
           "domains": [
               {
                   "domain_id": "A",
                   "entities": [{"name": "TestCaseEntity", "valid": true, ...}],
                   "pages": ["TestCase", ...],
               },
               ...
           ]
       }

3. From the target project's code, import and call::

       from semantic_harness._30_probe.cq_coverage_calculator import check_coverage

       report = check_coverage(cqs=cq_list, ontology=ontology_dict)
       coverage_rate = report["entity_coverage_rate"]

4. (Optional) Tune ``REQUIRED_CRUD_ACTIONS`` if the target project has
   different CRUD verbs (e.g., "archive" / "restore" instead of "delete").
   The default is ["create", "edit", "delete", "search"].

5. (Optional) Tune ``VERB_STEMS`` if the target project's CQ templates use
   different verb synonyms. The default maps create/add→create,
   edit/modify/update→edit, delete/remove→delete.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

logger = logging.getLogger(__name__)

__all__: List[str] = [
    "check_coverage",
    "compute_coverage_rate",
    "extract_entity_from_cq",
    "extract_verb_from_cq",
    "normalize_entity_token",
    "entity_token_match",
    "REQUIRED_CRUD_ACTIONS",
    "VERB_STEMS",
]


# ── Project-tunable constants ─────────────────────────────────────────────

# CRUD verbs that every business entity should ideally be covered for.
# Missing verbs become crud_gaps entries (NON-BLOCKING — advisory only).
REQUIRED_CRUD_ACTIONS: List[str] = ["create", "edit", "delete", "search"]

# CQ verb synonyms → canonical CRUD stem. Used to map CQ phrasing to the
# required CRUD actions above. Add project-specific synonyms here.
VERB_STEMS: Dict[str, str] = {
    "create": "create", "add": "create",
    "edit":   "edit",   "modify": "edit", "update": "edit",
    "delete": "delete", "remove": "delete",
    "search": "search", "filter": "search", "find": "search",
}


# ── Internal helpers ──────────────────────────────────────────────────────


def _normalize_question(question: str) -> str:
    """Lowercase + strip punctuation for semantic comparison."""
    q = question.lower()
    return re.sub(r"[^\w\s]", " ", q).replace("_", " ")


def normalize_entity_token(name: str) -> str:
    """Lowercase + strip a trailing plural 's' (keeps words len > 4).

    Examples:
        "TestCase"     → "testcase"
        "TestSuites"   → "testsuite"
        "Data"         → "data"   (len <= 4, no strip)
    """
    n = name.lower()
    if len(n) > 4 and n.endswith("s") and not n.endswith("ss"):
        n = n[:-1]
    return n


def entity_token_match(cq_tok: str, onto_tok: str) -> bool:
    """Bidirectional fuzzy match between a CQ entity token and ontology token.

    Handles the ontology convention of entity names carrying an "Entity"
    suffix (e.g. CQ "TestCase" matches "TestCaseEntity"). Uses prefix
    match first, then substring with a min overlap of 4 to catch "Suite"
    inside "TestSuite".
    """
    if not cq_tok or not onto_tok:
        return False
    # Strip trailing "entity" suffix for a base-form comparison.
    base = onto_tok[:-6] if onto_tok.endswith("entity") else onto_tok
    # Direct prefix match (handles TestCase → TestCaseEntity).
    if onto_tok.startswith(cq_tok) or cq_tok.startswith(onto_tok):
        return True
    if base and (base.startswith(cq_tok) or cq_tok.startswith(base)):
        return True
    # Substring match with min overlap 4 (handles Suite inside TestSuite).
    if len(cq_tok) >= 4 and (cq_tok in onto_tok or (base and cq_tok in base)):
        return True
    if len(base) >= 4 and base in cq_tok:
        return True
    return False


def extract_entity_from_cq(question: str) -> str:
    """Return the first Capitalized noun in the CQ question (the entity).

    Skips the leading "Can I" so the entity is the real target object
    (e.g. "TestCase", "TestSuite", "Intent"). Returns "" if none found.
    """
    words = question.replace("?", " ?").split()
    cleaned = [w.strip("?.!,;:'\"") for w in words]
    for w in cleaned[2:]:  # skip "Can" + "I"
        if w and w[0].isupper():
            return w
    return ""


def extract_verb_from_cq(question: str) -> str:
    """Return the stemmed action verb (create/edit/delete/search) or "" if none."""
    q_norm = _normalize_question(question)
    padded = f" {q_norm} "
    for verb, stem in VERB_STEMS.items():
        if f" {verb} " in padded:
            return stem
    return ""


# ── Main entry points ─────────────────────────────────────────────────────


def check_coverage(
    cqs: List[Dict[str, Any]], ontology: Dict[str, Any],
) -> Dict[str, Any]:
    """Check CQ coverage against the ontology entity list.

    Reports three gap classes:
      - entity_gaps: ontology entities with no CQ covering them
      - crud_gaps:  per-entity missing CRUD actions (create/edit/delete/search)
      - page_gaps:  ontology pages with no CQ targeting them

    Args:
        cqs: List of CQ dicts. Each must have ``question`` (str) and
            optionally ``page`` (str). Example::
                {"question": "Can I create a TestCase?", "page": "TestCase"}
        ontology: The rebuilt ontology dict (from
            ``ontology_rebuilder.rebuild_ontology()``). Must have a
            ``domains`` list, each with ``entities`` and ``pages``.

    Returns:
        Coverage report dict with keys:
            - checked_at (ISO timestamp)
            - total_entities (int)
            - covered_entities (int)
            - entity_coverage_rate (float, 0.0–1.0)
            - entity_gaps (list of {entity, domain_id, reason})
            - crud_gaps (list of {entity, domain_id, missing_actions, covered_actions})
            - page_gaps (list of {page, reason})
            - total_gaps (int)
    """
    entities: List[Dict[str, Any]] = []
    ontology_pages: set = set()
    for domain in ontology.get("domains", []):
        for entity in domain.get("entities", []):
            if entity.get("valid", True):
                entities.append({
                    "name": entity.get("name", ""),
                    "domain_id": domain.get("domain_id", ""),
                    "mapped_pages": entity.get("mapped_pages", []),
                })
        for page in domain.get("pages", []):
            ontology_pages.add(page)

    total_entities = len(entities)

    # Build CQ-side coverage maps.
    cq_entity_tokens: set = set()
    cq_pages: set = set()
    cq_entity_actions: Dict[str, set] = {}
    for cq in cqs:
        q = cq.get("question", "")
        entity = extract_entity_from_cq(q)
        if entity:
            cq_entity_tokens.add(normalize_entity_token(entity))
        page = cq.get("page", "")
        if page:
            cq_pages.add(page)
        verb = extract_verb_from_cq(q)
        if verb and entity:
            cq_entity_actions.setdefault(
                normalize_entity_token(entity), set(),
            ).add(verb)

    entity_gaps: List[Dict[str, Any]] = []
    crud_gaps: List[Dict[str, Any]] = []
    covered_entities = 0
    for ent in entities:
        ent_tok = normalize_entity_token(ent["name"])
        is_covered = any(
            entity_token_match(ent_tok, tok) for tok in cq_entity_tokens
        )
        if is_covered:
            covered_entities += 1
        else:
            entity_gaps.append({
                "entity": ent["name"],
                "domain_id": ent["domain_id"],
                "reason": "no_cq_covers_entity",
            })
        covered_actions: set = set()
        for tok, actions in cq_entity_actions.items():
            if entity_token_match(ent_tok, tok):
                covered_actions |= actions
        missing = [a for a in REQUIRED_CRUD_ACTIONS if a not in covered_actions]
        if missing:
            crud_gaps.append({
                "entity": ent["name"],
                "domain_id": ent["domain_id"],
                "missing_actions": missing,
                "covered_actions": sorted(covered_actions),
            })

    page_gaps = sorted(ontology_pages - cq_pages)

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "total_entities": total_entities,
        "covered_entities": covered_entities,
        "entity_coverage_rate": (
            round(covered_entities / total_entities, 4) if total_entities else 0.0
        ),
        "entity_gaps": entity_gaps,
        "crud_gaps": crud_gaps,
        "page_gaps": [
            {"page": p, "reason": "no_cq_targets_page"} for p in page_gaps
        ],
        "total_gaps": len(entity_gaps) + len(crud_gaps) + len(page_gaps),
    }


def compute_coverage_rate(
    cqs: List[Dict[str, Any]], ontology: Dict[str, Any],
) -> float:
    """Convenience wrapper: return just the coverage rate (0.0–1.0).

    Use this when you only need the KPI value and not the full gap report.
    Equivalent to ``check_coverage(cqs, ontology)["entity_coverage_rate"]``.
    """
    return check_coverage(cqs, ontology).get("entity_coverage_rate", 0.0)


# ── CLI entry point (standalone usage) ────────────────────────────────────


def main(argv: List[str] | None = None) -> int:
    """Standalone CLI: compute coverage from on-disk JSON files.

    Usage::

        python -m semantic_harness._30_probe.cq_coverage_calculator \\
            --project testing_coworker

    Reads ``cq_inventory.json`` and ``ontology_rebuilt.json`` from
    ``notes/{project}/harness/`` and prints the coverage report.
    """
    import argparse

    parser = argparse.ArgumentParser(
        description="Compute CQ coverage KPI from on-disk artifacts.",
    )
    parser.add_argument(
        "--project", default="testing_coworker",
        help="Project name (default: testing_coworker).",
    )
    parser.add_argument(
        "--harness-dir", default=None,
        help="Override harness dir (default: notes/{project}/harness/).",
    )
    args = parser.parse_args(argv)

    harness_dir = Path(args.harness_dir) if args.harness_dir else (
        Path("notes") / args.project / "harness"
    )

    cq_path = harness_dir / "cq_inventory.json"
    ontology_path = harness_dir / "ontology_rebuilt.json"

    if not cq_path.exists():
        logger.error("cq_inventory.json not found at %s", cq_path)
        return 1
    if not ontology_path.exists():
        logger.error("ontology_rebuilt.json not found at %s", ontology_path)
        return 1

    cqs = json.loads(cq_path.read_text(encoding="utf-8"))
    ontology = json.loads(ontology_path.read_text(encoding="utf-8"))

    report = check_coverage(cqs, ontology)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
