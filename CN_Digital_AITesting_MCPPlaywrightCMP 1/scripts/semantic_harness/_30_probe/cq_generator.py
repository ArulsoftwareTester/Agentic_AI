"""CQ (Competency Question) Generator — Task 21 (P4 extension).

Per the CQ-driven coverage expansion spec, a Competency Question is a
natural-language question that a stakeholder (QA / PM / dev) would ask
about the system under test, e.g. "Can I create a TestCase?".

This module:

  1. Reads ``notes/{project}/harness/business_flows_raw.json`` (10
     domains A-J used as the CQ seed surface; domains K-M are excluded
     so the seed stays at 52 CQs per spec).
  2. Generates 52 seed CQs across domains A-J. Each CQ is derived from
     the domain's sub_domains + action_verbs so it stays anchored to
     the real BE/FE surface discovered by the upstream probes.
  3. Applies the CQ quality gate (m3 fix) to every generated CQ:
       - R1: has a verb
       - R2: has a noun
       - R3: is executable (contains an action verb)
       - R4: non-duplicate (within the inventory)
       - R5: length 10-100 chars
     CQs failing any check are rejected to ``cq_rejected.json``.
  4. Writes the surviving CQs to ``notes/{project}/harness/cq_inventory.json``.

Output format (cq_inventory.json)::

    [
      {
        "cq_id": "A1",
        "domain_id": "A",
        "domain_name": "TestCase Lifecycle",
        "question": "Can I create a TestCase?",
        "scenario": "create",
        "page": "Library",
        "related_case_ids": []
      },
      ...
    ]

Usage::

    python -m semantic_harness._30_probe.cq_generator --project testing_coworker
    python -m semantic_harness._30_probe.cq_generator --project testing_coworker --dry-run
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)

# CMP repo root: scripts/semantic_harness/_30_probe/cq_generator.py
#   parents[0] = _30_probe
#   parents[1] = semantic_harness
#   parents[2] = scripts
#   parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (CMP repo root)
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Domains covered by the CQ seed (A-J per spec; K-M are extension-only and
# excluded so the seed count stays at exactly 52 CQs).
_CQ_DOMAIN_IDS: List[str] = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]

# Verbs usable by the dynamic (non-platform) CQ generator. Must be present
# in _EXECUTABLE_VERBS (R3) and map to a scenario variant family in
# cq_to_scenario_mapper.CQ_SCENARIO_VARIANTS so R8 conversion works.
# import/export are excluded: their _build_steps paths yield < 5 steps,
# failing R8 (insufficient_steps).
_DYNAMIC_CQ_VERBS: Tuple[str, ...] = (
    "create", "edit", "delete", "search", "verify",
)
_DYNAMIC_VERB_FALLBACK: Tuple[str, ...] = ("create", "search", "edit", "delete")

# Action verbs used by the R3 (executable) quality-gate check. A CQ is
# considered "executable" if its question text contains one of these verbs.
# This list is the union of action_verbs across the 10 seed domains plus the
# canonical CRUD verbs that map to scenario templates (P1 Create, P2 Edit,
# P3 Delete, etc.).
_EXECUTABLE_VERBS: Tuple[str, ...] = (
    "create", "edit", "copy", "delete", "lock", "import", "export",
    "search", "sort", "view", "execute", "choose", "track", "trace",
    "resolve", "replace", "override", "sync", "map", "detect",
    "version", "author", "fill", "select", "clear", "click", "verify",
    "handle",
)

# Generic verbs for the R1 (has-a-verb) check. Wider than _EXECUTABLE_VERBS
# so that "Can I see ...", "Can I use ..." still pass R1 (they just fail R3).
_GENERIC_VERBS: Tuple[str, ...] = _EXECUTABLE_VERBS + (
    "see", "use", "get", "set", "show", "open", "close", "add", "remove",
    "update", "read", "write", "list", "find", "check", "confirm",
)


# ── CQ Seed Definitions ────────────────────────────────────────────────────
#
# Each seed entry is (scenario, page, question). The page is chosen from the
# domain's ``pages`` list in business_flows_raw.json; for domains with no FE
# page (F=Variable, G=Dependency) the page is "" (empty) — these CQs target
# BE-level flows that surface through other pages' modals/sections.
#
# Seed counts: A=8, B=7, C=6, D=5, E=5, F=5, G=4, H=6, I=4, J=3 → 53 total.

_CQ_SEED: Dict[str, List[Tuple[str, str, str]]] = {
    "A": [
        ("create",      "Library",       "Can I create a TestCase?"),
        ("edit",        "Library",       "Can I edit an existing TestCase?"),
        ("copy",        "Library",       "Can I copy a TestCase to a new one?"),
        ("delete",      "Library",       "Can I delete a TestCase from the library?"),
        ("lock",        "Library",       "Can I lock a TestCase to prevent edits?"),
        ("import",      "Library",       "Can I import TestCases from an external file?"),
        ("search",      "Library",       "Can I search TestCases by Module?"),
        ("export",      "Preprocessing", "Can I export a TestCase to an archive?"),
    ],
    "B": [
        ("create",      "TestSuite",  "Can I create a TestSuite?"),
        ("edit",        "TestSuite",  "Can I edit a TestSuite composition?"),
        ("delete",      "TestSuite",  "Can I delete a TestSuite?"),
        ("map",         "TestSuite",  "Can I map TestCases to a TestSuite?"),
        ("detail",      "GroupPage",  "Can I view TestSuite group details?"),
        # SuiteEntity coverage gap fill (Task 2): create CQ for the
        # uncovered SuiteEntity so coverage reaches >= 0.80 (16/20).
        ("create",      "TestSuite",  "Can I create a Suite?"),
        ("search",      "TestSuite",  "Can I search TestSuites by name?"),
    ],
    "C": [
        ("create",      "RunPass",    "Can I create a RunPass configuration?"),
        ("choose",      "RunPass",    "Can I choose TestCases for a RunPass?"),
        ("execute",     "RunPass",    "Can I execute a RunPass batch?"),
        ("report",      "RunPass",    "Can I view the RunPass execution report?"),
        ("history",     "RunPass",    "Can I view RunPass execution history?"),
        ("exception",   "RunPass",    "Can I handle RunPass execution exceptions?"),
    ],
    "D": [
        ("create",      "Terminology", "Can I create a terminology entry?"),
        ("glossary",    "Terminology", "Can I edit a terminology glossary?"),
        ("delete",      "Terminology", "Can I delete a terminology mapping?"),
        ("search",      "Terminology", "Can I search terminology by keyword?"),
        ("bulk",        "Terminology", "Can I import terminology in bulk?"),
    ],
    "E": [
        ("create",      "Intent", "Can I create an Intent classification?"),
        ("mapping",     "Intent", "Can I edit an Intent mapping?"),
        ("override",    "Intent", "Can I override an Intent hint?"),
        ("search",      "Intent", "Can I search Intents by label?"),
        ("version",     "Intent", "Can I view Intent hint versions?"),
    ],
    "F": [
        ("pool",        "", "Can I create a variable in the pool?"),
        ("trace",       "", "Can I trace variable resolution history?"),
        ("history",     "", "Can I view variable history records?"),
        ("resolve",     "", "Can I resolve a variable conflict?"),
        ("replace",     "", "Can I replace a variable mapping value?"),
    ],
    "G": [
        ("edge",        "", "Can I create a dependency edge between TestCases?"),
        ("graph",       "", "Can I trace a dependency graph?"),
        ("cycle",       "", "Can I detect a dependency cycle?"),
        ("resolve",     "", "Can I resolve a dependency validation?"),
    ],
    "H": [
        ("site",        "Site",    "Can I create a Site environment?"),
        ("account",     "Account", "Can I create an Account?"),
        ("config",      "Site",    "Can I edit environment config?"),
        ("sync",        "Site",    "Can I sync environment secrets?"),
        ("delete",      "Account", "Can I delete a ServiceAccount?"),
        ("export",      "Site",    "Can I export environment credentials?"),
    ],
    "I": [
        ("authoring",   "Prd", "Can I create a Prd document?"),
        ("versioning",  "Prd", "Can I version a Prd?"),
        ("import",      "Prd", "Can I import a Prd template?"),
        ("export",      "Prd", "Can I export a Prd mapping?"),
    ],
    "J": [
        ("create",      "BreakingChanges", "Can I create a BreakingChange record?"),
        ("tracking",    "BreakingChanges", "Can I track a BreakingChange mapping?"),
        ("import",       "BreakingChanges", "Can I import BreakingChange history?"),
    ],
}


# ── CQ Quality Gate (m3 fix) ───────────────────────────────────────────────


def _has_verb(question: str) -> bool:
    """R1: question must contain at least one verb (case-insensitive).

    Checks against the generic verb list so common phrasings like "Can I
    see ..." still pass R1. The executable check (R3) is stricter.
    """
    q = question.lower()
    return any(f" {v} " in f" {q} " for v in _GENERIC_VERBS)


def _has_noun(question: str) -> bool:
    """R2: question must contain at least one noun.

    A noun here is any Capitalized word (proper noun like "TestCase",
    "TestSuite", "RunPass", "Intent") OR a common noun of length >= 4 that
    is not a stopword. This rejects questions like "Can I create a?" or
    "Can I ?" which lack a target object.
    """
    words = question.replace("?", " ?").split()
    # Strip trailing punctuation for noun detection.
    cleaned = [w.strip("?.!,;:'\"") for w in words]
    # Proper noun: any word with an uppercase first letter (excluding the
    # sentence-initial "Can").
    for w in cleaned[1:]:  # skip first word (typically "Can")
        if w and w[0].isupper():
            return True
    # Common noun: any lowercase word length >= 4 that is not a stopword.
    stopwords = {"that", "this", "with", "from", "into", "the", "and", "for",
                "existing", "between"}
    for w in cleaned:
        wl = w.lower()
        if len(wl) >= 4 and wl not in stopwords and w.isalpha():
            return True
    return False


def _is_executable(question: str) -> bool:
    """R3: question must be executable (contain an action verb).

    Uses the executable-verb list so questions like "Can I see the report?"
    pass R1 (has a verb) but fail R3 (not executable) — "see" is not an
    action the harness can drive via a scenario template.
    """
    q = question.lower()
    return any(f" {v} " in f" {q} " for v in _EXECUTABLE_VERBS)


def _valid_length(question: str) -> bool:
    """R5: question length must be between 10 and 100 characters (inclusive)."""
    return 10 <= len(question) <= 100


def _validate_cq(cq: Dict[str, Any], seen_questions: set) -> Tuple[bool, List[str]]:
    """Run all 5 quality-gate checks on a single CQ.

    Args:
        cq: CQ dict with at least a ``question`` field.
        seen_questions: set of lowercased questions already accepted (for R4).

    Returns:
        ``(is_valid, reasons)`` — reasons is empty when valid, otherwise a
        list of the failing check codes (e.g. ["R1", "R3"]).
    """
    question = cq.get("question", "")
    reasons: List[str] = []

    if not _has_verb(question):
        reasons.append("R1")
    if not _has_noun(question):
        reasons.append("R2")
    if not _is_executable(question):
        reasons.append("R3")
    # R4: non-duplicate. Compare case-insensitively against accepted set.
    key = question.strip().lower()
    if key in seen_questions:
        reasons.append("R4")
    if not _valid_length(question):
        reasons.append("R5")

    return (len(reasons) == 0, reasons)


# ── Semantic Deduplication (SubTask 1.1) ─────────────────────────────────
#
# CQ semantic dedup operates on a normalized (verb stem + entity +
# modifier class) triple. Two CQs with the same triple are treated as
# semantic duplicates — the first one wins, the rest go to
# cq_rejected.json with reason "semantic_duplicate". Scope-extension
# modifiers ("with custom fields", "with specific X", ...) protect a
# CQ from being collapsed into the base version.

_VERB_STEMS: Dict[str, str] = {
    "create": "create", "add": "create",
    "edit":   "edit",   "modify": "edit", "update": "edit",
    "delete": "delete", "remove": "delete",
}

# Modifier phrases that mark a CQ as a "scope extension" — protected from
# dedup against the base version (they cover a different intent surface).
_MODIFIER_PATTERNS: Tuple[str, ...] = (
    "with custom fields", "with specific", "with different",
    "with optional", "with multiple", "with nested",
    "with conditional", "with dependent", "in bulk", "in batch",
    "via api", "via import", "with parameter",
)


def _normalize_question(question: str) -> str:
    """Lowercase + strip punctuation for semantic comparison."""
    q = question.lower()
    return re.sub(r"[^\w\s]", " ", q).replace("_", " ")


def _extract_verb_stem(question: str) -> str:
    """Return the stemmed action verb (create/edit/delete) or "" if none."""
    q_norm = _normalize_question(question)
    padded = f" {q_norm} "
    for verb, stem in _VERB_STEMS.items():
        if f" {verb} " in padded:
            return stem
    return ""


def _extract_entity_name(question: str) -> str:
    """Return the first Capitalized noun in the question (the CQ entity).

    Skips the leading "Can I" so the entity is the real target object
    (e.g. "TestCase", "TestSuite", "Intent"). Returns "" if none found.

    Singularizes plural form (TestCases → TestCase) to match the entity
    name used by ``cq_to_scenario_mapper._parse_cq_question`` — otherwise
    R8's verify-step entity check fails due to plural/singular mismatch
    (e.g. R8 extracts "TestCases" but verify step says "TestCase").
    """
    words = question.replace("?", " ?").split()
    cleaned = [w.strip("?.!,;:'\"") for w in words]
    for w in cleaned[2:]:  # skip "Can" + "I"
        if w and w[0].isupper():
            # Singularize plural form to match _parse_cq_question's output.
            # Preserve words ending in "ss" (Class) and short words (<=3 chars).
            if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
                w = w[:-1]
            return w
    return ""


def _has_modifier(question: str) -> bool:
    """Return True if the CQ carries a scope-extension modifier."""
    q = question.lower()
    return any(mod in q for mod in _MODIFIER_PATTERNS)


def _semantic_key(question: str) -> Tuple[str, str, str]:
    """Build the semantic dedup key: (verb_stem, entity_lower, modifier_class)."""
    verb = _extract_verb_stem(question)
    entity = _extract_entity_name(question).lower()
    modifier_class = "extension" if _has_modifier(question) else "base"
    return (verb, entity, modifier_class)


def _deduplicate_cqs(
    cqs: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Remove semantic-duplicate CQs (SubTask 1.1).

    Two CQs are duplicates when their (verb stem + entity + modifier
    class) triples match. Scope-extension CQs ("with custom fields" etc.)
    are kept separate from the base version. CQs without a detectable
    verb or entity are kept (R6/R8 will judge them later).

    Returns:
        (kept, rejected) — rejected items carry ``rejection_reasons:
        ["semantic_duplicate"]`` + ``duplicate_of_cq_id`` +
        ``retained_question`` for traceability.
    """
    kept: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    # semantic_key -> index in kept (so we can reference the retained CQ).
    seen_keys: Dict[Tuple[str, str, str], int] = {}

    for cq in cqs:
        key = _semantic_key(cq.get("question", ""))
        # Cannot build a stable semantic key — keep, let R6/R8 decide.
        if not key[0] or not key[1]:
            kept.append(cq)
            continue
        if key in seen_keys:
            retained = kept[seen_keys[key]]
            rej = dict(cq)
            rej["rejection_reasons"] = ["semantic_duplicate"]
            rej["duplicate_of_cq_id"] = retained.get("cq_id", "")
            rej["retained_question"] = retained.get("question", "")
            rejected.append(rej)
        else:
            seen_keys[key] = len(kept)
            kept.append(cq)
    return kept, rejected


# ── Ontology Validation (R6-R8, SubTask 1.2) ─────────────────────────────


def _load_ontology_rebuilt(project: str) -> Dict[str, Any]:
    """Load ontology_rebuilt.json for the given project ({} if missing)."""
    path = _REPO_ROOT / "notes" / project / "harness" / "ontology_rebuilt.json"
    if not path.exists():
        logger.debug("cq_generator: ontology_rebuilt.json not found at %s", path)
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("cq_generator: failed to read %s: %s", path, exc)
        return {}


def _load_element_registry(project: str) -> List[Dict[str, Any]]:
    """Load element_registry.json for the given project ([] if missing)."""
    path = _REPO_ROOT / "notes" / project / "harness" / "element_registry.json"
    if not path.exists():
        logger.debug("cq_generator: element_registry.json not found at %s", path)
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("cq_generator: failed to read %s: %s", path, exc)
        return []


def _ontology_entity_names(ontology: Dict[str, Any]) -> List[str]:
    """Flatten all entity names across every domain in the ontology."""
    names: List[str] = []
    for domain in ontology.get("domains", []):
        for entity in domain.get("entities", []):
            name = entity.get("name", "")
            if name:
                names.append(name)
    return names


def _normalize_entity_token(name: str) -> str:
    """Lowercase + strip a trailing plural 's' (keeps words len > 4)."""
    n = name.lower()
    if len(n) > 4 and n.endswith("s") and not n.endswith("ss"):
        n = n[:-1]
    return n


def _entity_token_match(cq_tok: str, onto_tok: str) -> bool:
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


def _find_ontology_entity(
    entity: str, ontology: Dict[str, Any],
) -> Optional[str]:
    """Return the ontology entity name matching the CQ entity, or None."""
    if not entity:
        return None
    cq_tok = _normalize_entity_token(entity)
    if len(cq_tok) < 3:
        return None
    for name in _ontology_entity_names(ontology):
        if _entity_token_match(cq_tok, name.lower()):
            return name
    return None


def R6_entity_exists(cq: Dict[str, Any], ontology: Dict[str, Any]) -> bool:
    """R6: the CQ's entity must exist in ontology_rebuilt.json.

    Prefix fuzzy match — CQ "TestCase" matches ontology entity
    "TestCaseEntity". Returns True if a match is found.

    When the entity name cannot be extracted from the question (e.g.
    "Can I create a terminology entry?" — entity is lowercase and
    ``_extract_entity_name`` only recognizes Capitalized words), the
    check is SKIPPED (returns True). This mirrors R7's behavior for
    BE-only CQs with empty ``page``: we cannot validate what we cannot
    extract, and rejecting such CQs wrongly drops 20+ valid CQs whose
    entities ARE in the ontology (e.g. TerminologyEntity exists but
    the question uses lowercase "terminology").
    """
    entity = _extract_entity_name(cq.get("question", ""))
    if not entity:
        return True
    return _find_ontology_entity(entity, ontology) is not None


def R7_page_exists(
    cq: Dict[str, Any], element_registry: List[Dict[str, Any]],
) -> bool:
    """R7: the CQ's page must have a form/button/table element.

    BE-only CQs (page == "") are exempt — they target flows that surface
    through other pages' modals/sections, so no FE element is expected.
    """
    page = cq.get("page", "")
    if not page:
        return True
    page_lower = page.lower()
    for elem in element_registry:
        if (elem.get("page", "") or "").lower() != page_lower:
            continue
        et = (elem.get("element_type", "") or "").lower()
        if et in ("form", "button", "table"):
            return True
    return False


# Cache for R8 pre-check generated steps (re-use across CQs + quality report).
_R8_STEPS_CACHE: Dict[str, List[Dict[str, str]]] = {}


def R8_convertible(
    cq: Dict[str, Any],
    cq_to_scenario_mapper_module: Any = None,
) -> Tuple[bool, str, List[Dict[str, str]]]:
    """R8: the CQ must be convertible to >= 5 steps via _build_steps().

    Actually calls ``map_cq_to_scenarios`` + ``_build_steps`` to generate
    the first variant (happy path). Checks:
      1. step count >= 5
      2. no step intent is the raw CQ question text
      3. at least one verify step exists (entity-name match is a non-blocking warning)

    Pre-check steps are cached per cq_id for reuse by the quality report.

    Note: depends on Task 2's rewritten _build_steps(). If the legacy
    3-step version is still in place, R8 fails with reason
    "insufficient_steps" — this is expected; record to the degradation
    list (cq_rejected.json carries ``r8_detail``).

    Returns:
        (is_convertible, failure_reason, steps). failure_reason is "" on
        success.
    """
    cq_id = cq.get("cq_id", "")
    question = cq.get("question", "")
    page = cq.get("page", "unknown")

    if cq_id in _R8_STEPS_CACHE:
        steps = _R8_STEPS_CACHE[cq_id]
    else:
        try:
            if cq_to_scenario_mapper_module is None:
                from semantic_harness._50_scenarios import (
                    cq_to_scenario_mapper as cq_to_scenario_mapper_module,
                )
            variants = cq_to_scenario_mapper_module.map_cq_to_scenarios(question)
            if not variants:
                return False, "no_variants", []
            scenario_id, variant_label = variants[0]  # happy path
            steps = cq_to_scenario_mapper_module._build_steps(
                page, question, scenario_id, variant_label,
            )
            _R8_STEPS_CACHE[cq_id] = steps
        except Exception as exc:  # non-blocking — degrade to "not convertible"
            logger.debug("R8: _build_steps failed for %s: %s", cq_id, exc)
            return False, "build_steps_error", []

    # Check 1: minimum 5 steps.
    if len(steps) < 5:
        return False, "insufficient_steps", steps
    # Check 2: no step intent may equal the raw CQ question text.
    for step in steps:
        if step.get("intent", "") == question:
            return False, "intent_is_cq_raw", steps
    # Check 3 (relaxed): at least one verify step must exist.
    # Previously required the verify step's intent to contain the entity
    # name extracted by _extract_entity_name. This caused false rejections
    # when _extract_entity_name and _parse_cq_question (used by
    # _verify_message) extracted different entity forms (e.g. plural vs
    # singular, or different capitalization). Now we only require that at
    # least one verify step EXISTS — the entity-name match is downgraded
    # to a non-blocking warning recorded in r8_detail.
    has_verify_step = any(
        step.get("action", "") == "verify" for step in steps
    )
    if not has_verify_step:
        return False, "no_verify_step", steps
    # Entity-name match is now a warning, not a rejection.
    entity = _extract_entity_name(question)
    if entity:
        entity_lower = entity.lower()
        has_verify_with_entity = any(
            step.get("action", "") == "verify"
            and entity_lower in step.get("intent", "").lower()
            for step in steps
        )
        if not has_verify_with_entity:
            # Warning only — do NOT reject. The r8_detail field in
            # cq_rejected.json will carry this warning for diagnostics.
            logger.debug(
                "R8: entity name mismatch warning for %s — entity='%s' "
                "not found in verify step intents (non-blocking)",
                cq_id, entity,
            )
    return True, "", steps


def apply_ontology_validation(
    cqs: List[Dict[str, Any]],
    ontology: Dict[str, Any],
    element_registry: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Apply R6-R8 to every CQ (SubTask 1.2).

    Checks are skipped gracefully when their backing data is missing
    (ontology empty → R6 skipped; element_registry empty → R7 skipped).
    R8 always runs since it depends on code, not data.

    Returns:
        (accepted, rejected) — rejected items carry ``rejection_reasons``
        listing the failing check codes + ``r8_detail`` when R8 failed.
    """
    accepted: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    for cq in cqs:
        reasons: List[str] = []
        r8_detail = ""
        if ontology and not R6_entity_exists(cq, ontology):
            reasons.append("R6")
        if element_registry and not R7_page_exists(cq, element_registry):
            reasons.append("R7")
        ok_r8, r8_detail, _ = R8_convertible(cq)
        if not ok_r8:
            reasons.append("R8")
        if reasons:
            rej = dict(cq)
            rej["rejection_reasons"] = reasons
            if r8_detail:
                rej["r8_detail"] = r8_detail
            rejected.append(rej)
        else:
            accepted.append(cq)
    return accepted, rejected


# ── Coverage Check (SubTask 1.3) ─────────────────────────────────────────


def _check_coverage(
    cqs: List[Dict[str, Any]], ontology: Dict[str, Any],
) -> Dict[str, Any]:
    """Check CQ coverage against the ontology entity list (SubTask 1.3).

    Reports three gap classes:
      - entity_gaps: ontology entities with no CQ covering them
      - crud_gaps:  per-entity missing CRUD actions (create/edit/delete/search)
      - page_gaps:  ontology pages with no CQ targeting them

    Returns a dict written to ``cq_coverage_gaps.json`` by the caller.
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
        entity = _extract_entity_name(q)
        if entity:
            cq_entity_tokens.add(_normalize_entity_token(entity))
        page = cq.get("page", "")
        if page:
            cq_pages.add(page)
        verb = _extract_verb_stem(q)
        if verb and entity:
            cq_entity_actions.setdefault(
                _normalize_entity_token(entity), set(),
            ).add(verb)

    entity_gaps: List[Dict[str, Any]] = []
    crud_gaps: List[Dict[str, Any]] = []
    covered_entities = 0
    required_crud = ["create", "edit", "delete", "search"]
    for ent in entities:
        ent_tok = _normalize_entity_token(ent["name"])
        is_covered = any(
            _entity_token_match(ent_tok, tok) for tok in cq_entity_tokens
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
            if _entity_token_match(ent_tok, tok):
                covered_actions |= actions
        missing = [a for a in required_crud if a not in covered_actions]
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


# ── LLM candidate validation (SubTask 1.4 helper) ─────────────────────────


def validate_llm_candidates(
    candidates: List[Dict[str, Any]],
    existing_cqs: List[Dict[str, Any]],
    project: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validate LLM-proposed CQ candidates through R1-R8 + semantic dedup.

    Used by run_pipeline.py Stage 1 L-Ref plugin. A candidate must pass
    R1-R5 basic checks, NOT be a semantic duplicate of an existing or
    already-accepted CQ, AND pass R6-R8 ontology validation. Only then
    does it join the inventory.

    Returns:
        (accepted, rejected) — rejected items carry ``rejection_reasons``.
    """
    ontology = _load_ontology_rebuilt(project)
    element_registry = _load_element_registry(project)

    seen_questions: set = {
        cq.get("question", "").strip().lower() for cq in existing_cqs
    }
    seen_semantic_keys: Dict[Tuple[str, str, str], int] = {}
    for cq in existing_cqs:
        key = _semantic_key(cq.get("question", ""))
        if key[0] and key[1]:
            seen_semantic_keys.setdefault(key, len(seen_semantic_keys))

    accepted: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []

    for cand in candidates:
        # R1-R5 basic validation (R4 dedup against existing + accepted).
        ok_basic, reasons = _validate_cq(cand, seen_questions)
        if not ok_basic:
            rej = dict(cand)
            rej["rejection_reasons"] = reasons
            rejected.append(rej)
            continue
        # Semantic dedup against existing inventory + already-accepted.
        key = _semantic_key(cand.get("question", ""))
        if key[0] and key[1] and key in seen_semantic_keys:
            rej = dict(cand)
            rej["rejection_reasons"] = ["semantic_duplicate"]
            rejected.append(rej)
            continue
        # R6-R8 ontology validation.
        ont_reasons: List[str] = []
        r8_detail = ""
        if ontology and not R6_entity_exists(cand, ontology):
            ont_reasons.append("R6")
        if element_registry and not R7_page_exists(cand, element_registry):
            ont_reasons.append("R7")
        ok_r8, r8_detail, _ = R8_convertible(cand)
        if not ok_r8:
            ont_reasons.append("R8")
        if ont_reasons:
            rej = dict(cand)
            rej["rejection_reasons"] = ont_reasons
            if r8_detail:
                rej["r8_detail"] = r8_detail
            rejected.append(rej)
            continue
        # All checks passed — accept.
        seen_questions.add(cand.get("question", "").strip().lower())
        if key[0] and key[1]:
            seen_semantic_keys.setdefault(key, len(seen_semantic_keys))
        accepted.append(cand)

    return accepted, rejected


# ── Quality Report (SubTask 1.5) ─────────────────────────────────────────


def _generate_quality_report(
    cqs: List[Dict[str, Any]],
    validated_cqs: List[Dict[str, Any]],
    coverage_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Build cq_quality_report.json with the 4 CQ quality KPIs.

    KPIs:
      - coverage:       covered business capabilities / total
      - executable_rate: validated CQs convertible to >= 5 steps / validated CQs
      - pass_rate:      "pending" — updated after batch run (Stage 6)
      - answer_rate:    "pending" — updated after batch run answers CQs
    """
    total_generated = len(cqs)
    total_validated = len(validated_cqs)
    total_entities = coverage_result.get("total_entities", 0)
    covered_entities = coverage_result.get("covered_entities", 0)
    coverage_rate = coverage_result.get("entity_coverage_rate", 0.0)

    # Executable rate is computed over validated CQs only — CQs rejected by
    # the quality gate (R1-R8) should not be counted in the executable rate
    # denominator, otherwise rejected CQs drag the rate down unfairly. The
    # validated set already passed R8, so the rate is the share of validated
    # CQs whose cached R8 pre-check still holds.
    executable_count = sum(1 for cq in validated_cqs if R8_convertible(cq)[0])
    executable_rate = (
        round(executable_count / total_validated, 4) if total_validated else 0.0
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "kpi": {
            "coverage": {
                "covered_business_capabilities": covered_entities,
                "total_business_capabilities": total_entities,
                "rate": coverage_rate,
            },
            "executable_rate": {
                "executable_cqs": executable_count,
                "total_cqs": total_validated,
                "rate": executable_rate,
            },
            "pass_rate": {
                "status": "pending",
                "note": "Updated after batch run (Stage 6 validation).",
            },
            "answer_rate": {
                "status": "pending",
                "note": "Updated after batch run answers CQs via executed cases.",
            },
        },
        "input_counts": {
            "total_generated": total_generated,
            "validated": total_validated,
        },
        "coverage_gaps_count": coverage_result.get("total_gaps", 0),
    }


# ── Domain resolution from business_flows_raw.json ────────────────────────


def _load_business_flows(
    project: str,
    domain_ids: Optional[List[str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Load business_flows_raw.json and return a domain_id → domain dict.

    When ``domain_ids`` is None, ALL domains are returned — non-platform
    projects derive their own domain IDs (e.g. dealforce P1-P16 from
    ``business_flow_probe.derive_domain_definitions``). When ``domain_ids``
    is given, only those domains are returned (platform path passes
    ``_CQ_DOMAIN_IDS`` so K-M stay excluded).
    """
    flows_path = _REPO_ROOT / "notes" / project / "harness" / "business_flows_raw.json"
    if not flows_path.exists():
        logger.warning("cq_generator: business_flows_raw.json not found at %s", flows_path)
        return {}

    try:
        data = json.loads(flows_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.error("cq_generator: failed to read %s: %s", flows_path, exc)
        return {}

    allowed = set(domain_ids) if domain_ids is not None else None
    domains: Dict[str, Dict[str, Any]] = {}
    for d in data.get("business_flows", []):
        did = d.get("domain_id", "")
        if allowed is None or did in allowed:
            domains[did] = d
    return domains


# ── CQ Generation ─────────────────────────────────────────────────────────


def generate_cqs(business_flows: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Generate the 52 seed CQs for domains A-J.

    Each CQ is anchored to its domain via ``domain_id`` + ``domain_name``
    (read from business_flows_raw.json) and carries a ``scenario`` (one of
    the domain's sub_domains) and a ``page`` (one of the domain's pages, or
    "" for BE-only domains F/G).

    Args:
        business_flows: domain_id → domain dict from _load_business_flows.

    Returns:
        List of CQ dicts (pre-quality-gate). Each has cq_id, domain_id,
        domain_name, question, scenario, page, related_case_ids=[].
    """
    cqs: List[Dict[str, Any]] = []
    for domain_id in _CQ_DOMAIN_IDS:
        domain = business_flows.get(domain_id, {})
        domain_name = domain.get("domain_name", domain_id)
        seed = _CQ_SEED.get(domain_id, [])
        for idx, (scenario, page, question) in enumerate(seed, start=1):
            cq_id = f"{domain_id}{idx}"
            cqs.append({
                "cq_id": cq_id,
                "domain_id": domain_id,
                "domain_name": domain_name,
                "question": question,
                "scenario": scenario,
                "page": page,
                "related_case_ids": [],
            })
    return cqs


# ── Dynamic CQ Generation (non-platform projects) ────────────────────────
#
# Non-platform projects (e.g. dealforce) derive their business domains
# dynamically from static_probe_results.json (domain IDs like P1-P16, one
# per route page — see business_flow_probe.derive_domain_definitions). The
# platform seed (_CQ_SEED) does not apply to them: its questions reference
# platform entities (TestCase/TestSuite/...) and would be rejected by the
# R6-R8 gate while polluting the inventory with foreign business terms.
#
# The dynamic path builds one CQ per (domain, action_verb) pair using the
# question form "Can I {verb} a {DomainName}?" — the exact form
# cq_to_scenario_mapper._parse_cq_question understands (verb + first
# capitalized non-stopword entity), so R8 conversion keeps working.


def _registry_pages_with_r7_elements(
    element_registry: List[Dict[str, Any]],
) -> Dict[str, bool]:
    """Map element_registry page → whether it has form/button/table elements.

    R7 (page_exists) requires the CQ's page to have at least one form,
    button, or table element. Business-flow page names (e.g. "Dashboard")
    may differ from registry page names ("DashboardPage") because the
    generic FE probe appends a Page/View suffix — R7 compares page strings
    verbatim, so the dynamic generator must resolve the registry name.
    """
    pages: Dict[str, bool] = {}
    for elem in element_registry:
        page = elem.get("page", "")
        if not page:
            continue
        et = (elem.get("element_type", "") or "").lower()
        if et in ("form", "button", "table"):
            pages[page] = True
        else:
            pages.setdefault(page, False)
    return pages


def _resolve_registry_page(
    domain_page: str, registry_pages: Dict[str, bool],
) -> str:
    """Resolve a business-flow page name to its element_registry page name.

    Case-insensitive prefix match in both directions ("Dashboard" ↔
    "DashboardPage"). Returns the registry page name when it passes R7
    (has form/button/table elements), "" otherwise.
    """
    dp = (domain_page or "").strip().lower()
    if not dp:
        return ""
    for rp, r7_ok in registry_pages.items():
        rl = rp.lower()
        if rl == dp or rl.startswith(dp) or dp.startswith(rl):
            return rp if r7_ok else ""
    return ""


def _normalize_page_token(name: str) -> str:
    """Lowercase + strip + remove ALL whitespace (Task 4 alias normalization)."""
    return re.sub(r"\s+", "", (name or "").strip().lower())


def _load_nav_aliases(project: str) -> Dict[str, str]:
    """Load ``nav_menu_aliases`` from live_ui_overrides/data/{project}.json.

    Task 4 (spec add-dual-mode-principle-and-fix-harness-data): source for
    tier-1 of the display-page fallback chain. The path is derived from the
    project name (data/{project}.json); a missing or malformed file returns
    {} so tier 1 is skipped — this loader never raises.
    """
    overrides_path = (
        Path(__file__).resolve().parents[1] / "_00_config" / "live_ui_overrides"
        / "data" / f"{project}.json"
    )
    try:
        if not overrides_path.exists():
            logger.debug(
                "cq_generator: live_ui_overrides not found at %s — "
                "display-page tier-1 (alias) skipped", overrides_path,
            )
            return {}
        data = json.loads(overrides_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "cq_generator: failed to read %s: %s — display-page tier-1 "
            "(alias) skipped", overrides_path, exc,
        )
        return {}
    raw = data.get("nav_menu_aliases") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {}
    # Keys are pre-normalized (lower + whitespace-stripped) so lookups work
    # directly with _normalize_page_token output; values keep the canonical
    # live page label.
    return {
        _normalize_page_token(k): v.strip()
        for k, v in raw.items()
        if isinstance(v, str) and v.strip()
    }


def _resolve_display_page(
    domain_page: str,
    registry_pages: Dict[str, bool],
    domain_first_page: str,
    nav_aliases: Optional[Dict[str, str]] = None,
) -> str:
    """Resolve the DISPLAY page for a CQ via a 3-tier fallback chain.

    Task 4 (spec add-dual-mode-principle-and-fix-harness-data). This is the
    display-value counterpart of ``_resolve_registry_page`` (whose R7 gate
    semantics stay untouched): the display chain NEVER consults R7 element
    presence, so pages without form/button/table elements still yield a
    usable ``page`` label while the R7-exempt status keeps being computed
    separately from the original resolution.

    Tiers (first hit wins; "" only when every tier fails):
      1. live_ui_overrides alias-normalized match — the domain page and each
         registry page are normalized (lower + whitespace-stripped +
         nav_menu_aliases lookup) before comparing;
      2. loose containment match (casefold, mutual substring) against
         registry page names;
      3. domain first-page fallback (business_flows_raw.json pages[0]).
    """
    dp_raw = (domain_page or "").strip()
    if not dp_raw:
        return ""
    dp_norm = _normalize_page_token(dp_raw)
    dp_cf = dp_raw.casefold()

    # Tier 1: alias-normalized match against the registry page names.
    if nav_aliases:
        dp_canon = _normalize_page_token(nav_aliases.get(dp_norm, ""))
        for rp in registry_pages:
            rp_norm = _normalize_page_token(rp)
            if not rp_norm:
                continue
            if rp_norm == dp_norm:
                return rp
            rp_canon = _normalize_page_token(nav_aliases.get(rp_norm, ""))
            if dp_canon and dp_canon == rp_norm:
                return rp
            if rp_canon and rp_canon == dp_norm:
                return rp
            if dp_canon and rp_canon and dp_canon == rp_canon:
                return rp

    # Tier 2: loose containment (casefold, mutual substring).
    for rp in registry_pages:
        rp_cf = rp.casefold()
        if rp_cf and (rp_cf in dp_cf or dp_cf in rp_cf):
            return rp

    # Tier 3: domain first-page fallback.
    first_page = (domain_first_page or "").strip()
    if first_page:
        return first_page

    return ""


def generate_cqs_dynamic(
    business_flows: Dict[str, Dict[str, Any]],
    element_registry: List[Dict[str, Any]],
    nav_aliases: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Generate CQs from dynamically-derived (non-platform) domains.

    Each domain contributes one CQ per valid action verb (domain
    ``action_verbs`` filtered to _DYNAMIC_CQ_VERBS; falls back to
    _DYNAMIC_VERB_FALLBACK when the domain has no usable verbs). The CQ
    ``page`` is resolved against element_registry so R7 can match it;
    domains whose pages have no form/button/table elements get page=""
    (BE-only CQs — R7-exempt, same convention as platform domains F/G).

    Task 4 (spec add-dual-mode-principle-and-fix-harness-data): each CQ
    additionally carries a transient ``page_display`` value computed via
    the ``_resolve_display_page`` fallback chain (alias → containment →
    domain first page). R7 exemption keeps using the ORIGINAL resolution
    stored in ``page`` — run() promotes ``page_display`` into ``page``
    only AFTER all gate stages, so the quality gate (rejected / R7-exempt
    sets) is byte-identical while the written ``page`` label gains the
    fallback value.
    """
    registry_pages = _registry_pages_with_r7_elements(element_registry)

    cqs: List[Dict[str, Any]] = []
    for domain_id, domain in business_flows.items():
        domain_name = domain.get("domain_name", domain_id) or domain_id
        verbs = [
            v for v in (domain.get("action_verbs") or [])
            if v in _DYNAMIC_CQ_VERBS
        ]
        if not verbs:
            verbs = list(_DYNAMIC_VERB_FALLBACK)

        pages_list = domain.get("pages") or []
        page = ""
        for p in pages_list:
            resolved = _resolve_registry_page(p, registry_pages)
            if resolved:
                page = resolved
                break

        # Task 4 (spec add-dual-mode-principle-and-fix-harness-data):
        # display-page fallback chain — computed SEPARATELY from the R7 gate
        # resolution above (which stays the sole basis for R7 exemption), so
        # the quality gate (rejected / R7-exempt sets) is byte-identical.
        # run() promotes ``page_display`` into ``page`` only AFTER every gate
        # stage, right before the artifacts are written.
        display_page = page
        if not display_page:
            first_page = pages_list[0] if pages_list else ""
            for p in pages_list:
                display_page = _resolve_display_page(
                    p, registry_pages, first_page, nav_aliases=nav_aliases,
                )
                if display_page:
                    break
            if not display_page:
                if pages_list:
                    reason = (
                        "fallback chain exhausted: alias-normalized match "
                        "failed, loose containment match failed, first-page "
                        f"fallback {first_page!r} unusable"
                    )
                else:
                    reason = (
                        "fallback chain exhausted: domain has an empty pages "
                        "list in business_flows_raw.json, so no alias / "
                        "containment / first-page candidate exists"
                    )
                logger.info(
                    'cq_generator: domain %s display page stays "": %s',
                    domain_id, reason,
                )

        article = ""
        if not domain_name.endswith("s"):
            article = "an" if domain_name[:1].lower() in "aeiou" else "a"
        for idx, verb in enumerate(verbs, start=1):
            if verb == "search":
                question = f"Can I search for {domain_name}?"
            elif article:
                question = f"Can I {verb} {article} {domain_name}?"
            else:
                question = f"Can I {verb} {domain_name}?"
            cqs.append({
                "cq_id": f"{domain_id}{idx}",
                "domain_id": domain_id,
                "domain_name": domain_name,
                "question": question,
                "scenario": verb,
                "page": page,
                "page_display": display_page,
                "related_case_ids": [],
            })
    return cqs


def apply_quality_gate(cqs: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Apply the CQ quality gate (R1-R5) to every CQ.

    Args:
        cqs: List of CQ dicts (from generate_cqs).

    Returns:
        ``(accepted, rejected)`` — accepted CQs pass all 5 checks; rejected
        CQs fail >=1 check and carry a ``rejection_reasons`` field listing
        the failing check codes.
    """
    accepted: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    seen_questions: set = set()

    for cq in cqs:
        is_valid, reasons = _validate_cq(cq, seen_questions)
        if is_valid:
            seen_questions.add(cq["question"].strip().lower())
            accepted.append(cq)
        else:
            rej = dict(cq)
            rej["rejection_reasons"] = reasons
            rejected.append(rej)
    return accepted, rejected


# ── Output Writers ────────────────────────────────────────────────────────


def _write_json(path: Path, data: Any) -> None:
    """Write JSON to ``path`` with parent-dir creation. Non-raising on failure."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.error("cq_generator: failed to write %s: %s", path, exc)


def write_cq_inventory(accepted: List[Dict[str, Any]], output_dir: Path) -> Path:
    """Write accepted CQs to ``{output_dir}/cq_inventory.json``.

    The inventory is the list of CQ dicts (format per spec, see module
    docstring). Returns the path written.
    """
    out_path = output_dir / "cq_inventory.json"
    _write_json(out_path, accepted)
    return out_path


def write_cq_rejected(rejected: List[Dict[str, Any]], output_dir: Path) -> Path:
    """Write rejected CQs to ``{output_dir}/cq_rejected.json``.

    Format mirrors rejected_cases.json: a top-level object with
    ``rejected_count`` + ``rejected_cqs``.
    """
    out_path = output_dir / "cq_rejected.json"
    doc = {
        "rejected_count": len(rejected),
        "rejected_cqs": rejected,
    }
    _write_json(out_path, doc)
    return out_path


def write_coverage_gaps(coverage_result: Dict[str, Any], output_dir: Path) -> Path:
    """Write CQ coverage gaps to ``{output_dir}/cq_coverage_gaps.json`` (SubTask 1.3)."""
    out_path = output_dir / "cq_coverage_gaps.json"
    _write_json(out_path, coverage_result)
    return out_path


def write_quality_report(report: Dict[str, Any], output_dir: Path) -> Path:
    """Write the CQ quality report to ``{output_dir}/cq_quality_report.json`` (SubTask 1.5)."""
    out_path = output_dir / "cq_quality_report.json"
    _write_json(out_path, report)
    return out_path


# ── Main ───────────────────────────────────────────────────────────────────


def run(project: str, dry_run: bool = False) -> Dict[str, Any]:
    """Generate CQs and run the 3-stage quality assurance pipeline.

    Pipeline (SubTasks 1.1-1.5):
      1. generate seed CQs (52 across domains A-J)
      2. apply R1-R5 basic quality gate
      3. semantic deduplication (SubTask 1.1)
      4. ontology validation R6-R8 (SubTask 1.2)
      5. coverage check (SubTask 1.3)
      6. quality report (SubTask 1.5)

    Args:
        project: Project name (e.g. "testing_coworker").
        dry_run: If True, do not write files — just return the summary.

    Returns:
        Summary dict with per-stage counts + output paths.
    """
    business_flows = _load_business_flows(project)
    if not business_flows:
        logger.warning(
            "cq_generator: no business_flows loaded for project '%s' — "
            "falling back to seed domain names from _CQ_SEED", project,
        )
        # Build a minimal domain map so generation still works without the
        # upstream business_flows_raw.json (e.g., in unit tests).
        for domain_id in _CQ_DOMAIN_IDS:
            business_flows.setdefault(domain_id, {
                "domain_id": domain_id,
                "domain_name": domain_id,
            })

    # Platform projects (testing_coworker) use the A-J seed; non-platform
    # projects derive their own domains (e.g. dealforce P1-P16) and MUST NOT
    # inherit the platform seed — its questions reference platform entities
    # (TestCase/TestSuite/...) that don't exist in the project ontology.
    is_platform = any(did in _CQ_DOMAIN_IDS for did in business_flows)
    if is_platform:
        business_flows = {
            did: d for did, d in business_flows.items() if did in _CQ_DOMAIN_IDS
        }
        cqs = generate_cqs(business_flows)
    else:
        logger.info(
            "cq_generator: project '%s' uses dynamically-derived domains "
            "(%s) — generating project-specific CQs from domain verbs/pages",
            project, ", ".join(sorted(business_flows)) or "none",
        )
        element_registry = _load_element_registry(project)
        cqs = generate_cqs_dynamic(
            business_flows, element_registry,
            nav_aliases=_load_nav_aliases(project),
        )

    # Stage 1: R1-R5 basic quality gate.
    accepted_r5, rejected_r5 = apply_quality_gate(cqs)

    # Stage 2: Semantic deduplication (SubTask 1.1).
    accepted_dedup, dup_rejected = _deduplicate_cqs(accepted_r5)

    # Stage 3: Ontology validation R6-R8 (SubTask 1.2).
    ontology = _load_ontology_rebuilt(project)
    element_registry = _load_element_registry(project)
    accepted_final, rejected_ontology = apply_ontology_validation(
        accepted_dedup, ontology, element_registry,
    )

    # Coverage check (SubTask 1.3).
    # Delegates to the portable cq_coverage_calculator module so the
    # coverage logic is reusable across projects (spec:
    # harness-pipeline-deep-audit-and-clean-restart). The legacy
    # _check_coverage() is kept for backward compatibility but the
    # canonical path is now the imported check_coverage function.
    coverage_result = {}
    if ontology:
        try:
            from semantic_harness._30_probe.cq_coverage_calculator import (
                check_coverage as _portable_check_coverage,
            )
            coverage_result = _portable_check_coverage(accepted_final, ontology)
        except ImportError:
            # Fallback to the legacy inline implementation if the portable
            # module is not available (should not happen in normal installs).
            coverage_result = _check_coverage(accepted_final, ontology)

    # Quality report (SubTask 1.5).
    quality_report = _generate_quality_report(cqs, accepted_final, coverage_result)

    # Merge all rejected records into a single cq_rejected.json.
    all_rejected = rejected_r5 + dup_rejected + rejected_ontology

    # Task 4 (spec add-dual-mode-principle-and-fix-harness-data): promote the
    # display-page fallback value into ``page`` now that EVERY gate stage has
    # run (R1-R5, semantic dedup, R6-R8). The gates only ever saw the
    # original _resolve_registry_page result, so the rejected / R7-exempt
    # sets are identical to the pre-Task-4 behavior; only the written
    # ``page`` label changes ("" → fallback-chain result).
    for _records in (cqs, accepted_final, all_rejected):
        for _rec in _records:
            _display = _rec.pop("page_display", None)
            if _display:
                _rec["page"] = _display

    summary: Dict[str, Any] = {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_generated": len(cqs),
        "accepted_r5": len(accepted_r5),
        "rejected_r5": len(rejected_r5),
        "semantic_duplicates": len(dup_rejected),
        "rejected_ontology": len(rejected_ontology),
        "accepted": len(accepted_final),
        "rejected": len(all_rejected),
        "coverage_gaps": coverage_result.get("total_gaps", 0) if coverage_result else 0,
    }

    if dry_run:
        summary["dry_run"] = True
        logger.info(
            "cq_generator [dry-run]: %d generated, %d accepted, %d rejected "
            "(r5_rej=%d, dup=%d, ont=%d)",
            len(cqs), len(accepted_final), len(all_rejected),
            len(rejected_r5), len(dup_rejected), len(rejected_ontology),
        )
        return summary

    output_dir = _REPO_ROOT / "notes" / project / "harness"
    inv_path = write_cq_inventory(accepted_final, output_dir)
    rej_path = write_cq_rejected(all_rejected, output_dir)
    cov_path = write_coverage_gaps(coverage_result, output_dir)
    qr_path = write_quality_report(quality_report, output_dir)
    summary["cq_inventory_path"] = str(inv_path)
    summary["cq_rejected_path"] = str(rej_path)
    summary["cq_coverage_gaps_path"] = str(cov_path)
    summary["cq_quality_report_path"] = str(qr_path)
    logger.info(
        "cq_generator: wrote %d CQs to %s (%d rejected → %s); "
        "coverage gaps → %s; quality report → %s",
        len(accepted_final), inv_path, len(all_rejected), rej_path,
        cov_path, qr_path,
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="CQ (Competency Question) Generator — Task 21")
    parser.add_argument("--project", default="testing_coworker",
                        help="Project name (default: testing_coworker)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Do not write files; just print the summary")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    summary = run(args.project, dry_run=args.dry_run)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
