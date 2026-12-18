"""Business entity classifier for ontology generation (spec: strengthen-cq-kpi-achievement).

PORTABLE STANDARD — works for any project, not just the current one.

The source-code scanner (business_flow_probe.scan_entities) picks up ALL EF Core
entity classes, including infrastructure/technical entities that should NOT
participate in CQ coverage calculations. This module classifies entities as
"business" or "technical" using a 4-layer standard:

    Layer 1: Heuristic rules (regex patterns, deterministic, zero LLM cost)
    Layer 2: LLM semantic classification (handles gray-zone entities)
    Layer 3: Project-level override (entity_classification_override.json)
    Layer 4: Persistent cache (entity_classification.json — avoids re-calling LLM)

Classification priority: override > cache > heuristic > LLM

A "business entity" is a domain object that end users interact with through
CRUD operations via the UI. A "technical entity" is infrastructure-only
(users never interact with it directly).

Public API (see ``__all__``):

    - ``classify_entities``        — combined 4-layer entry point.
    - ``filter_business_entities`` — convenience wrapper returning only business names.
    - ``classify_by_heuristic``    — Layer 1 only (deterministic, zero LLM cost).
    - ``classify_with_llm``        — Layer 2 only (LLM, with safe fallback).
    - ``EntityClassification``     — dataclass returned for every entity.
    - ``load_override``            — Layer 3 loader (project-level manual fixes).
    - ``load_cache`` / ``save_cache`` — Layer 4 persistence (avoid re-calling LLM).

Usage::

    from semantic_harness._05_ontology.entity_classifier import classify_entities

    classifications = classify_entities(
        entities=["TestCaseEntity", "TestCaseTempEntity", ...],
        project_dir=harness_dir,
        llm_client=llm_client,
    )
    # classifications = {
    #     "TestCaseEntity": EntityClassification(verdict="business", ...),
    #     "TestCaseTempEntity": EntityClassification(verdict="technical", ...),
    # }
    business_entities = [name for name, c in classifications.items()
                         if c.verdict == "business"]

Cross-Project Migration Guide
-----------------------------

This module is project-agnostic — the heuristic patterns and LLM prompt contain
NO project-specific entity names. To reuse it in another project:

1. Copy the ``semantic_harness/_05_ontology/entity_classifier.py`` file (and its
   parent package ``__init__.py`` files) into the target project, OR install the
   ``semantic_harness`` package on the target project's ``PYTHONPATH``.

2. The only optional dependency is ``semantic_harness._00_common.llm_client``
   (the ``AzureOpenAIClient`` class). If that import fails the module still
   loads — Layer 2 (LLM) gracefully falls back to "business" for gray-zone
   entities, so the rest of the pipeline keeps working without LLM access.

3. From the target project's code, import the public API exactly the same way::

       from semantic_harness._05_ontology.entity_classifier import (
           classify_entities,
           filter_business_entities,
       )

       business_entities = filter_business_entities(
           entities=scanned_entity_names,
           project_dir=harness_dir,           # for override + cache files
           llm_client=llm_client_or_none,     # optional, None => fallback
       )

4. (Optional) Drop a project-specific ``entity_classification_override.json``
   next to the harness dir to manually fix any misclassified entities. Format::

       {"SomeAmbiguousEntity": "technical", "AnotherOne": "business"}

5. (Optional) The first run with LLM enabled writes ``entity_classification.json``
   next to the harness dir; subsequent runs reuse it and skip the LLM call
   entirely. Delete the file to force a fresh LLM classification.

6. (Optional) Replace ``BUSINESS_PATTERNS`` / ``TECHNICAL_PATTERNS`` with the
   target project's naming conventions. The regex tuples are the ONLY
   project-tunable knobs; everything else (priority order, cache format,
   fallback behavior) is project-agnostic by design.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Graceful LLM import — module loads even when LLM is not configured.
try:
    from semantic_harness._00_common.llm_client import AzureOpenAIClient
    _LLM_AVAILABLE = True
except Exception:
    _LLM_AVAILABLE = False


# ─── Public API ───────────────────────────────────────────────────────────
# Symbols exported via ``from ... import *`` and documented in the module
# docstring. Stable surface — external callers (including
# ``business_flow_probe.py`` and other projects importing this module) rely
# on these names. Add new public symbols here when introducing them.
__all__: List[str] = [
    "classify_entities",        # combined 4-layer entry point
    "filter_business_entities", # convenience wrapper → list of business names
    "classify_by_heuristic",    # Layer 1: deterministic regex matching
    "classify_with_llm",        # Layer 2: LLM classification + safe fallback
    "EntityClassification",     # dataclass returned for every entity
    "load_override",            # Layer 3: load project override JSON
    "load_cache",               # Layer 4: load cached LLM classifications
    "save_cache",               # Layer 4: persist classifications to cache
]


# ─── Layer 1: Heuristic Rules (deterministic regex patterns) ──────────────
# These patterns are based on universal naming conventions, not project-specific
# entity names. They work across any project that follows standard .NET / EF Core
# naming conventions.
#
# Each rule: (compiled_regex, reason_string)
# Rules are checked in order — first match wins.

# Technical patterns (high confidence — these are NEVER user-facing business objects)
TECHNICAL_PATTERNS: List[tuple] = [
    # Temp/disposable tables — transient data, never business
    (re.compile(r"Temp(?:Entity)?$", re.IGNORECASE), "temp_disposable_table"),
    # Junction/mapping tables — many-to-many relationship tables, infrastructure
    (re.compile(r"(?:Map|Mapping)(?:Entity)?$", re.IGNORECASE), "junction_mapping_table"),
    (re.compile(r"Relationship(?:Entity)?$", re.IGNORECASE), "relationship_table"),
    (re.compile(r"And\w+Mapping(?:Entity)?$", re.IGNORECASE), "junction_mapping_table"),
    # Log/sync tables — audit infrastructure
    (re.compile(r"(?:Sync)?Log(?:Entity)?$", re.IGNORECASE), "log_sync_table"),
    # Media/storage attachments — binary blobs, not business concepts.
    # Must use $ anchor so "RunResultVideoEntity" matches Video, not RunResult.
    (re.compile(r"(?:Video|Attachment|Blob|FileContent)(?:Entity)?$", re.IGNORECASE), "media_storage"),
    # Internal concurrency state — locks, mutexes, running status.
    # Use search (not $ anchor) so "LoginMutexChainEntity" matches Mutex anywhere.
    (re.compile(r"CurrentRunning", re.IGNORECASE), "internal_running_state"),
    (re.compile(r"(?:Mutex|Semaphore)", re.IGNORECASE), "concurrency_lock"),
    (re.compile(r"Lock(?:Entity|Chain)?$", re.IGNORECASE), "concurrency_lock"),
    # Graph edges — internal graph structure.
    # NO IGNORECASE here: "Edge" (capital E) matches "DependencyEdge" but NOT
    # "Knowledge" (which contains lowercase "edge"). This is intentional.
    (re.compile(r"(?:Dependency)?Edge(?:Entity)?$"), "graph_edge"),
    # Import batch tracking — ETL infrastructure, not user-facing
    (re.compile(r"ImportHistory(?:Entity)?$", re.IGNORECASE), "import_batch_tracking"),
    # Variable/audit history trails — audit trail of another entity's changes.
    # Matches "*VariableHistoryEntity" — the History of a Variable (audit trail).
    (re.compile(r"VariableHistory(?:Entity)?$", re.IGNORECASE), "audit_trail"),
    # Generic history (not RunHistory) — audit trail of changes.
    # Excludes RunHistory (matches BUSINESS first) and ImportHistory (matched above).
    (re.compile(r"(?<!Run)History(?:Entity)?$", re.IGNORECASE), "audit_trail"),
]

# Business patterns (high confidence — these are ALWAYS user-facing)
# Checked FIRST so "RunHistory" matches business before technical "History" catches it.
BUSINESS_PATTERNS: List[tuple] = [
    # Execution history/results — users view test execution records.
    # Use $ anchor so "RunResultVideoEntity" does NOT match (Video matches technical).
    (re.compile(r"RunHistory(?:Entity)?$", re.IGNORECASE), "execution_history"),
    (re.compile(r"RunResult(?!Video)(?:Entity)?$", re.IGNORECASE), "execution_result"),
    # Pre/post processing config — user-defined test configuration
    (re.compile(r"PreProcess(?:Entity|Config)?$", re.IGNORECASE), "preprocessing_config"),
    (re.compile(r"PostProcess(?:Entity|Config)?$", re.IGNORECASE), "postprocessing_config"),
    # References — user-defined test references
    (re.compile(r"Reference(?:Entity)?$", re.IGNORECASE), "user_reference"),
    # Variables (without "History") — user-defined test variables.
    # Negative lookahead prevents matching "VariableHistory" (which is technical).
    (re.compile(r"Variable(?!History)", re.IGNORECASE), "user_defined_variable"),
    # Accounts / environments — user-managed configuration
    (re.compile(r"Account(?:Entity)?$", re.IGNORECASE), "user_account"),
    (re.compile(r"Environment(?:Entity|Config)?$", re.IGNORECASE), "environment_config"),
    (re.compile(r"ServiceAccount(?:Entity)?$", re.IGNORECASE), "service_account"),
]


# ─── Data Structures ───────────────────────────────────────────────────────

@dataclass
class EntityClassification:
    """Result of classifying a single entity."""
    name: str
    verdict: str  # "business" or "technical"
    confidence: str  # "high" (heuristic match) or "medium" (LLM) or "override" (manual)
    source: str  # "heuristic" | "llm" | "override" | "cache"
    reason: str  # human-readable explanation


# ─── Layer 1: Heuristic Classification ─────────────────────────────────────

def classify_by_heuristic(name: str) -> Optional[EntityClassification]:
    """Classify an entity by regex pattern matching.

    Returns EntityClassification if a pattern matches, None if the entity
    falls into the gray zone (needs LLM classification).

    Business patterns are checked FIRST (so "RunHistory" matches business
    before the technical "History" pattern catches it).
    """
    # Check business patterns first (higher priority for positive matches)
    for pattern, reason in BUSINESS_PATTERNS:
        if pattern.search(name):
            return EntityClassification(
                name=name, verdict="business", confidence="high",
                source="heuristic", reason=reason,
            )
    # Check technical patterns
    for pattern, reason in TECHNICAL_PATTERNS:
        if pattern.search(name):
            return EntityClassification(
                name=name, verdict="technical", confidence="high",
                source="heuristic", reason=reason,
            )
    # Gray zone — no heuristic match
    return None


# ─── Layer 3: Project Override ─────────────────────────────────────────────

_OVERRIDE_FILENAME = "entity_classification_override.json"


def load_override(project_dir: Path) -> Dict[str, str]:
    """Load project-level override file.

    Format: {"TestCaseTempEntity": "technical", "CustomEntity": "business"}
    This allows projects to manually fix classifications without modifying code.

    Returns empty dict if file doesn't exist.
    """
    override_path = project_dir / _OVERRIDE_FILENAME
    if not override_path.exists():
        return {}
    try:
        data = json.loads(override_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            logger.info(
                "entity_classifier: loaded %d overrides from %s",
                len(data), override_path.name,
            )
            return {k: v for k, v in data.items() if v in ("business", "technical")}
    except Exception as e:
        logger.warning("entity_classifier: failed to load override file (%s)", e)
    return {}


# ─── Layer 4: Persistent Cache ─────────────────────────────────────────────

_CACHE_FILENAME = "entity_classification.json"


def load_cache(project_dir: Path) -> Dict[str, EntityClassification]:
    """Load cached LLM classifications from previous runs.

    This avoids re-calling the LLM for entities that were already classified.
    Users can also manually edit this file to fix misclassifications.

    Returns empty dict if cache doesn't exist.
    """
    cache_path = project_dir / _CACHE_FILENAME
    if not cache_path.exists():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        result: Dict[str, EntityClassification] = {}
        for name, entry in data.items():
            if isinstance(entry, dict) and "verdict" in entry:
                result[name] = EntityClassification(
                    name=name,
                    verdict=entry.get("verdict", "business"),
                    confidence=entry.get("confidence", "medium"),
                    source=entry.get("source", "cache"),
                    reason=entry.get("reason", ""),
                )
        logger.info(
            "entity_classifier: loaded %d cached classifications from %s",
            len(result), cache_path.name,
        )
        return result
    except Exception as e:
        logger.warning("entity_classifier: failed to load cache (%s)", e)
        return {}


def save_cache(classifications: Dict[str, EntityClassification], project_dir: Path) -> None:
    """Save classifications to cache file for future runs."""
    cache_path = project_dir / _CACHE_FILENAME
    try:
        project_dir.mkdir(parents=True, exist_ok=True)
        serializable = {
            name: {
                "verdict": c.verdict,
                "confidence": c.confidence,
                "source": c.source,
                "reason": c.reason,
            }
            for name, c in classifications.items()
        }
        cache_path.write_text(
            json.dumps(serializable, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info(
            "entity_classifier: saved %d classifications to %s",
            len(serializable), cache_path.name,
        )
    except Exception as e:
        logger.warning("entity_classifier: failed to save cache (%s)", e)


# ─── Layer 2: LLM Semantic Classification ──────────────────────────────────

def classify_with_llm(
    entities: List[str],
    llm_client: Optional[Any] = None,
) -> Dict[str, EntityClassification]:
    """Classify gray-zone entities using LLM semantic understanding.

    Only entities that heuristic rules couldn't classify are sent to LLM
    (minimizes LLM cost). The LLM receives universal classification rules,
    NOT project-specific entity names.

    Returns dict mapping entity_name → EntityClassification.
    If LLM is not configured, all entities default to "business" (safe fallback
    — better to include a technical entity than to miss a business one).
    """
    if not entities:
        return {}

    if not _LLM_AVAILABLE:
        logger.debug("entity_classifier: LLM not available — defaulting gray-zone to business")
        return {
            name: EntityClassification(
                name=name, verdict="business", confidence="low",
                source="fallback", reason="llm_unavailable_default_business",
            )
            for name in entities
        }

    if llm_client is None:
        llm_client = AzureOpenAIClient()
    if not llm_client.is_configured():
        logger.debug("entity_classifier: LLM not configured — defaulting gray-zone to business")
        return {
            name: EntityClassification(
                name=name, verdict="business", confidence="low",
                source="fallback", reason="llm_unconfigured_default_business",
            )
            for name in entities
        }

    entities_block = "\n".join(f"  - {e}" for e in entities)

    # Universal prompt — no project-specific names. Works for any project.
    prompt = f"""You are a software architect classifying domain entities.

Classify each entity as "business" or "technical":

BUSINESS — end users interact with these via CRUD operations through the UI:
  - Core domain objects (the main things the app manages)
  - User-visible records and results
  - User-managed configuration objects
  - Things users create, edit, delete, or view in the UI

TECHNICAL — infrastructure-only, users never interact with these directly:
  - Temp/disposable tables
  - Relationship/mapping junction tables (many-to-many)
  - Internal state tracking (locks, mutexes, running status)
  - Audit/log/sync tables
  - Media/storage attachments (video, blob, file content)
  - History/audit trails of OTHER entities' changes
  - Graph edges or internal data structures

IMPORTANT distinguishing rules:
  - "RunHistory" / "RunResult" = BUSINESS (users view execution records)
  - "VariableHistory" = TECHNICAL (audit trail, not user-facing)
  - "Variable" alone = BUSINESS (users define variables)
  - "Mapping" / "Map" suffix = TECHNICAL (junction table)
  - "CurrentRunning" / "Mutex" / "Lock" = TECHNICAL (internal state)

Entity list:
{entities_block}

Output: one line per entity as "EntityName: business" or "EntityName: technical"
Output ALL entities, no numbering:

"""

    try:
        response = llm_client(prompt, context="entity_classification")
    except Exception as e:
        logger.warning("entity_classifier: LLM call failed (%s) — defaulting to business", e)
        return {
            name: EntityClassification(
                name=name, verdict="business", confidence="low",
                source="fallback", reason=f"llm_error: {e}",
            )
            for name in entities
        }

    if not response or not response.strip():
        logger.warning("entity_classifier: LLM returned empty — defaulting to business")
        return {
            name: EntityClassification(
                name=name, verdict="business", confidence="low",
                source="fallback", reason="llm_empty_response",
            )
            for name in entities
        }

    result: Dict[str, EntityClassification] = {}
    for line in response.strip().splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        parts = line.split(":", 1)
        name = parts[0].strip()
        verdict = parts[1].strip().lower()
        if name and verdict in ("business", "technical"):
            result[name] = EntityClassification(
                name=name, verdict=verdict, confidence="medium",
                source="llm", reason="llm_semantic_classification",
            )

    # Default any unclassified entities to business (safe fallback)
    for name in entities:
        if name not in result:
            result[name] = EntityClassification(
                name=name, verdict="business", confidence="low",
                source="fallback", reason="llm_unclassified_default_business",
            )

    return result


# ─── Combined Entry Point ──────────────────────────────────────────────────

def classify_entities(
    entities: List[str],
    project_dir: Optional[Path] = None,
    llm_client: Optional[Any] = None,
) -> Dict[str, EntityClassification]:
    """Classify a list of entity names using the 4-layer standard.

    Priority: override > cache > heuristic > LLM

    Args:
        entities: List of entity class names to classify.
        project_dir: Harness directory for override/cache files.
            If None, override and cache are skipped.
        llm_client: AzureOpenAIClient for gray-zone classification.
            If None, a new client is created (or fallback if unconfigured).

    Returns:
        Dict mapping entity_name → EntityClassification.
        Every input entity will have a classification (no entity is dropped).
    """
    if not entities:
        return {}

    # Load Layer 3: project override
    overrides: Dict[str, str] = {}
    if project_dir:
        overrides = load_override(project_dir)

    # Load Layer 4: persistent cache
    cache: Dict[str, EntityClassification] = {}
    if project_dir:
        cache = load_cache(project_dir)

    classifications: Dict[str, EntityClassification] = {}
    gray_zone: List[str] = []

    for name in entities:
        # Priority 1: override
        if name in overrides:
            classifications[name] = EntityClassification(
                name=name, verdict=overrides[name], confidence="override",
                source="override", reason="project_override_file",
            )
            continue

        # Priority 2: cache
        if name in cache:
            classifications[name] = cache[name]
            continue

        # Priority 3: heuristic
        heuristic_result = classify_by_heuristic(name)
        if heuristic_result is not None:
            classifications[name] = heuristic_result
            continue

        # Gray zone — needs LLM
        gray_zone.append(name)

    # Layer 2: LLM for gray-zone entities
    if gray_zone:
        logger.info(
            "entity_classifier: %d entities in gray zone (heuristic inconclusive) "
            "— classifying with LLM: %s",
            len(gray_zone), gray_zone,
        )
        llm_results = classify_with_llm(gray_zone, llm_client)
        classifications.update(llm_results)
    else:
        logger.info("entity_classifier: 0 entities in gray zone — no LLM call needed")

    # Save to cache (so next run skips LLM)
    if project_dir and gray_zone:
        # Merge new LLM results into existing cache and save
        all_cache_entries = dict(cache)
        for name in gray_zone:
            if name in classifications:
                all_cache_entries[name] = classifications[name]
        save_cache(all_cache_entries, project_dir)

    # Log summary
    business_count = sum(1 for c in classifications.values() if c.verdict == "business")
    technical_count = sum(1 for c in classifications.values() if c.verdict == "technical")
    logger.info(
        "entity_classifier: classified %d entities → %d business, %d technical",
        len(classifications), business_count, technical_count,
    )

    return classifications


def filter_business_entities(
    entities: List[str],
    project_dir: Optional[Path] = None,
    llm_client: Optional[Any] = None,
) -> List[str]:
    """Convenience wrapper: classify entities and return only business ones.

    This is the main entry point for business_flow_probe.py to call.
    """
    classifications = classify_entities(entities, project_dir, llm_client)
    return [
        name for name in entities
        if classifications.get(name) and classifications[name].verdict == "business"
    ]
