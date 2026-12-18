"""Test script for entity_classifier — runs the 4-layer standard on the current
project's actual entities and prints a classification report.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._05_ontology.test_entity_classifier

Or standalone::

    python test_entity_classifier.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

# Add scripts dir to path for standalone execution
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._05_ontology.entity_classifier import (
    classify_by_heuristic,
    classify_entities,
    EntityClassification,
)

# ─── Expected classification (manually verified) ───────────────────────────
# These are the CORRECT classifications for the current project's 29 entities.
# The test checks that entity_classifier produces the same results.
EXPECTED_BUSINESS = {
    "TestCaseEntity",
    "TestCaseRunHistoryEntity",
    "TestCaseRunResultEntity",
    "TestCasePreProcessEntity",
    "TestCaseReferenceEntity",
    "SuiteEntity",
    "BatchRunEntity",
    "TermKnowledgeEntity",
    "TerminologyEntity",
    "IntentEntity",
    "TestCaseVariableEntity",
    "AccountEntity",
    "EnvironmentEntity",
    "ServiceAccountEntity",
    "BreakingChangeEntity",
    "CapabilityGapEntity",
    "CapabilityLearnedEntity",
}

EXPECTED_TECHNICAL = {
    "TestCaseCurrentRunningEntity",
    "TestCaseLoginMutexChainEntity",
    "TestCaseTempEntity",
    "TestCaseRunResultVideoEntity",
    "SuitTestCaseMapEntity",
    "BatchRunRelationShipEntity",
    "IntentMappingEntity",
    "TestCaseVariableHistoryEntity",
    "TestCaseDependencyEdge",
    "SiteAwareSyncLogEntity",
    "BreakingChangeAndTestCaseMappingEntity",
    "BreakingChangeImportHistoryEntity",
}


def load_entities_from_ontology() -> List[str]:
    """Load entity names from ontology_rebuilt.json."""
    ontology_path = (
        Path(__file__).resolve().parents[3]
        / "notes" / "testing_coworker" / "harness" / "ontology_rebuilt.json"
    )
    if not ontology_path.exists():
        print(f"[ERROR] ontology_rebuilt.json not found: {ontology_path}")
        sys.exit(1)

    data = json.loads(ontology_path.read_text(encoding="utf-8"))
    entities: List[str] = []
    for domain in data.get("domains", []):
        for entity in domain.get("entities", []):
            name = entity.get("name", "")
            if name:
                entities.append(name)
    return entities


def test_heuristic_only(entities: List[str]) -> Dict[str, Tuple[str, str]]:
    """Run Layer 1 (heuristic) only — no LLM, no cache, no override."""
    results: Dict[str, Tuple[str, str]] = {}
    for name in entities:
        classification = classify_by_heuristic(name)
        if classification is None:
            results[name] = ("gray_zone", "")
        else:
            results[name] = (classification.verdict, classification.reason)
    return results


def test_full_classification(entities: List[str]) -> Dict[str, EntityClassification]:
    """Run full 4-layer classification (heuristic → LLM → override → cache)."""
    harness_dir = (
        Path(__file__).resolve().parents[3]
        / "notes" / "testing_coworker" / "harness"
    )
    return classify_entities(entities, project_dir=harness_dir)


def print_heuristic_report(entities: List[str]) -> None:
    """Print Layer 1 heuristic-only classification report."""
    print("=" * 72)
    print("LAYER 1: HEURISTIC CLASSIFICATION (no LLM, deterministic)")
    print("=" * 72)

    results = test_heuristic_only(entities)

    business = [(n, r[1]) for n, r in results.items() if r[0] == "business"]
    technical = [(n, r[1]) for n, r in results.items() if r[0] == "technical"]
    gray_zone = [n for n, r in results.items() if r[0] == "gray_zone"]

    print(f"\nBusiness ({len(business)}):")
    for name, reason in sorted(business):
        print(f"  [BUSINESS] {name:45s} ← {reason}")

    print(f"\nTechnical ({len(technical)}):")
    for name, reason in sorted(technical):
        print(f"  [TECHNICAL] {name:45s} ← {reason}")

    print(f"\nGray Zone ({len(gray_zone)} — need LLM):")
    for name in sorted(gray_zone):
        print(f"  [GRAY]    {name}")

    print(f"\nSummary: {len(business)} business + {len(technical)} technical "
          f"+ {len(gray_zone)} gray_zone = {len(entities)} total")
    print(f"LLM cost: {len(gray_zone)} entities to classify "
          f"({'0 — no LLM needed' if not gray_zone else '1 batch call'})")
    print()


def print_full_report(entities: List[str]) -> None:
    """Print full 4-layer classification report."""
    print("=" * 72)
    print("FULL 4-LAYER CLASSIFICATION (heuristic → LLM → override → cache)")
    print("=" * 72)

    results = test_full_classification(entities)

    business = [(n, c) for n, c in results.items() if c.verdict == "business"]
    technical = [(n, c) for n, c in results.items() if c.verdict == "technical"]

    print(f"\nBusiness ({len(business)}):")
    for name, c in sorted(business):
        print(f"  [BUSINESS] {name:45s} | {c.source:10s} | {c.confidence:8s} | {c.reason}")

    print(f"\nTechnical ({len(technical)}):")
    for name, c in sorted(technical):
        print(f"  [TECHNICAL] {name:45s} | {c.source:10s} | {c.confidence:8s} | {c.reason}")

    print(f"\nSummary: {len(business)} business + {len(technical)} technical "
          f"= {len(entities)} total")
    print()


def verify_against_expected(entities: List[str]) -> bool:
    """Verify heuristic classification against manually-verified expected results."""
    print("=" * 72)
    print("VERIFICATION: heuristic results vs. expected (manually verified)")
    print("=" * 72)

    results = test_heuristic_only(entities)
    all_passed = True
    misclassifications = []

    for name in entities:
        actual_verdict = results[name][0]
        if name in EXPECTED_BUSINESS:
            expected = "business"
        elif name in EXPECTED_TECHNICAL:
            expected = "technical"
        else:
            # Entity not in expected sets — skip (might be new)
            continue

        # gray_zone is acceptable for entities that need LLM
        if actual_verdict == "gray_zone":
            status = "GRAY (will use LLM)"
            # gray_zone is OK — LLM will handle it
        elif actual_verdict == expected:
            status = "PASS"
        else:
            status = f"FAIL (expected {expected})"
            misclassifications.append((name, expected, actual_verdict))
            all_passed = False

        print(f"  {name:45s} expected={expected:10s} actual={actual_verdict:10s} {status}")

    print()
    if misclassifications:
        print(f"[FAIL] {len(misclassifications)} misclassifications:")
        for name, expected, actual in misclassifications:
            print(f"  - {name}: expected={expected}, actual={actual}")
    else:
        print("[PASS] All heuristic classifications match expected (or are gray_zone)")
    print()
    return all_passed


def main() -> None:
    """Run all classification tests and print reports."""
    print("Entity Classifier Test — Current Project")
    print(f"Project: testing_coworker")
    print()

    # Load actual entities from ontology
    entities = load_entities_from_ontology()
    print(f"Loaded {len(entities)} entities from ontology_rebuilt.json")
    print(f"Expected: {len(EXPECTED_BUSINESS)} business + {len(EXPECTED_TECHNICAL)} technical = {len(EXPECTED_BUSINESS) + len(EXPECTED_TECHNICAL)}")
    print()

    # Check for unexpected entities
    expected_all = EXPECTED_BUSINESS | EXPECTED_TECHNICAL
    new_entities = [e for e in entities if e not in expected_all]
    missing_entities = [e for e in expected_all if e not in entities]
    if new_entities:
        print(f"[INFO] New entities in ontology not in expected sets: {new_entities}")
    if missing_entities:
        print(f"[WARN] Expected entities missing from ontology: {missing_entities}")
    print()

    # Layer 1: heuristic only
    print_heuristic_report(entities)

    # Verify against expected
    verify_against_expected(entities)

    # Full 4-layer (includes LLM for gray zone)
    # Note: this will call LLM if configured; skip if not
    print("Note: Full 4-layer classification requires LLM configuration.")
    print("Running full classification (will use fallback if LLM not configured)...")
    print()
    print_full_report(entities)


if __name__ == "__main__":
    main()
