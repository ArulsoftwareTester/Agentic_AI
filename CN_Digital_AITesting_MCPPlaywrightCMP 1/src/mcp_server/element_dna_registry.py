"""element_dna_registry.py — Element DNA Registry loader and query API.

Loads DNA YAML files (global + per_project), merges them with per_project priority,
and provides lookup / strategy chain / miss recording / source hash utilities.

Architecture:
    - Global DNA: scripts/semantic_harness/_00_config/element_dna/global.yaml
                  Contains cross-project standard control localization patterns.
    - Per-project DNA: {project}.yaml in same directory.
                  Contains project-specific overrides and additions.
    - Merge rule: per_project.localization_strategies prepended BEFORE global
                  (per_project has higher priority). Other fields: per_project
                  overrides global (per_project wins where present, global
                  fills gaps).

Usage:
    from src.mcp_server.element_dna_registry import (
        load_registry, lookup, get_strategy_chain,
        record_miss, compute_source_hash, resolve_dna_params,
    )

    # Load merged registry for a project
    registry = load_registry(project="testing_coworker")

    # Query a single DNA record
    dna = lookup("project_selector", project="testing_coworker",
                 params={"project_name": "Testing Coworker"})

    # Get strategy chain (per_project first, global last)
    chain = get_strategy_chain("project_selector", project="testing_coworker")
"""
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)

__all__ = [
    "load_registry",
    "lookup",
    "get_candidates",
    "get_strategy_chain",
    "record_miss",
    "compute_source_hash",
    "resolve_dna_params",
]


# === Path resolution (based on __file__, no hardcoded absolute paths) ===
# src/mcp_server/element_dna_registry.py ->
#   ../../scripts/semantic_harness/_00_config/element_dna/
_DNA_DIR = (
    Path(__file__).parent.parent.parent
    / "scripts"
    / "semantic_harness"
    / "_00_config"
    / "element_dna"
)


# Fields in localization_strategies that lookup() substitutes when params given.
# These are the well-known selector/template fields where {param} placeholders
# are expected (e.g., {project_name} in item_selector).
_TARGET_SUBSTITUTION_FIELDS = frozenset({
    "target",
    "item_selector",
    "container_selector",
    "target_text_pattern",
    "trigger_selector",
    "menu_selector",
})


# ============================================================================
# 1. load_registry
# ============================================================================

def load_registry(project: str = "") -> Dict[str, Any]:
    """Load DNA registry (global + per_project merged).

    Args:
        project: Project name (e.g., "testing_coworker"). If empty, only the
                 global DNA is loaded.

    Returns:
        Dict with shape {"elements": [{id, description, ...}, ...]}.
        Empty dict if global.yaml not found or empty.
    """
    global_path = _DNA_DIR / "global.yaml"
    global_data = _load_yaml(global_path)

    if not global_data:
        return {}

    global_elements = global_data.get("elements", []) or []

    if not project:
        return {"elements": [dict(e) for e in global_elements]}

    per_project_path = _DNA_DIR / f"{project}.yaml"
    per_project_data = _load_yaml(per_project_path)

    if not per_project_data:
        return {"elements": [dict(e) for e in global_elements]}

    per_project_elements = per_project_data.get("elements", []) or []
    merged_elements = _merge_dna_elements(global_elements, per_project_elements)

    return {"elements": merged_elements}


# ============================================================================
# 2. lookup
# ============================================================================

def lookup(
    dna_id: str,
    project: str = "",
    params: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Query a single DNA record (per_project + global merged).

    Args:
        dna_id: DNA element id (e.g., "project_selector").
        project: Project name for per_project merge.
        params: If non-empty, variable substitution is applied to
                localization_strategies' target / item_selector /
                container_selector / target_text_pattern / trigger_selector /
                menu_selector fields.

    Returns:
        DNA record dict (deep copy, safe to mutate), or None if dna_id
        not found.
    """
    registry = load_registry(project=project)

    for elem in registry.get("elements", []):
        if elem.get("id") == dna_id:
            result = _deep_copy_element(elem)
            if params:
                result["localization_strategies"] = _substitute_strategy_fields(
                    result.get("localization_strategies", []) or [],
                    params,
                )
            return result

    return None


# ============================================================================
# 2b. get_candidates  (intent-hint-dna-reference-mandate Phase 3)
# ============================================================================

def get_candidates(
    dna_id: str,
    project: str = "",
) -> Dict[str, Any]:
    """Get candidate_labels + fallback_ead_alias for a dna_id.

    Phase 3 (intent-hint-dna-reference-mandate): the executor calls this to
    pull the full candidate label set for a dna_id, then iterates the labels
    instead of strict-matching a single literal. Aggregates candidate_labels
    across ALL localization_strategies of the element (dedup, order-preserving).

    Args:
        dna_id: DNA element id (e.g., "save_button").
        project: Project name for per_project merge.

    Returns:
        Dict with shape:
            {"candidate_labels": [...], "fallback_ead_alias": str|None,
             "component_type": str|None, "dna_id": str}
        Empty dict ({} ) if dna_id not found. candidate_labels is empty list
        when the element has no candidate_labels in any strategy.
    """
    record = lookup(dna_id, project=project)
    if not record:
        return {}

    candidates: List[str] = []
    seen: set = set()
    for strat in record.get("localization_strategies", []) or []:
        params = strat.get("params", {}) or {}
        for c in params.get("candidate_labels", []) or []:
            if isinstance(c, str) and c not in seen:
                seen.add(c)
                candidates.append(c)

    return {
        "dna_id": dna_id,
        "candidate_labels": candidates,
        "fallback_ead_alias": record.get("fallback_ead_alias"),
        "component_type": record.get("component_type"),
    }


# ============================================================================
# 3. get_strategy_chain
# ============================================================================

def get_strategy_chain(
    dna_id: str,
    project: str = "",
) -> List[Dict[str, Any]]:
    """Get strategy chain (merged, per_project strategies first).

    Args:
        dna_id: DNA element id.
        project: Project name for per_project merge.

    Returns:
        localization_strategies list (per_project first, global last).
        Empty list if dna_id not found or has no strategies.
    """
    record = lookup(dna_id, project=project)
    if not record:
        return []
    return record.get("localization_strategies", []) or []


# ============================================================================
# 4. record_miss
# ============================================================================

def record_miss(dna_id: str, discovery_source: str = "runtime") -> None:
    """Record a DNA miss (for self-healing trigger).

    Writes a warning log. Does NOT immediately trigger a re-scan
    (self-healing is triggered via manual command).

    Args:
        dna_id: DNA element id that was not found.
        discovery_source: Where the miss was discovered
                          (e.g., "runtime", "scan", "import").
    """
    logger.warning(
        f"DNA miss: dna_id={dna_id}, source={discovery_source}"
    )


# ============================================================================
# 5. compute_source_hash
# ============================================================================

def compute_source_hash(source_files: List[str]) -> str:
    """Compute aggregated SHA256 hash of source file contents.

    For each file in source_files:
        1. Read file content (bytes)
        2. Compute SHA256 of content
    Then concatenate all per-file hex digests and compute the final SHA256.

    Args:
        source_files: List of file paths (relative to cwd or absolute).

    Returns:
        Hex digest of aggregated SHA256. Returns SHA256 of empty string
        if source_files is empty. Missing files contribute SHA256 of empty
        bytes (with a warning log).
    """
    if not source_files:
        return hashlib.sha256(b"").hexdigest()

    per_file_hashes: List[str] = []
    for file_path in source_files:
        try:
            with open(file_path, "rb") as f:
                content = f.read()
            per_file_hashes.append(hashlib.sha256(content).hexdigest())
        except FileNotFoundError:
            logger.warning(f"Source file not found for hash: {file_path}")
            per_file_hashes.append(hashlib.sha256(b"").hexdigest())
        except Exception as e:
            logger.error(f"Failed to read source file {file_path}: {e}")
            per_file_hashes.append(hashlib.sha256(b"").hexdigest())

    concatenated = "".join(per_file_hashes).encode("utf-8")
    return hashlib.sha256(concatenated).hexdigest()


# ============================================================================
# 6. resolve_dna_params
# ============================================================================

def resolve_dna_params(
    dna_id: str,
    params: Dict[str, Any],
    project: str = "",
) -> Dict[str, Any]:
    """Resolve variable placeholders in dna_params.

    Substitutes {param_name} placeholders in ALL string values within
    localization_strategies (recursively, including nested params and
    custom_steps).

    Args:
        dna_id: DNA element id.
        params: Variable name -> value mapping.
        project: Project name for per_project merge.

    Returns:
        DNA record dict with all string placeholders in
        localization_strategies substituted. Empty dict if dna_id not found.
    """
    record = lookup(dna_id, project=project)
    if not record:
        return {}

    record["localization_strategies"] = _substitute_all_strings(
        record.get("localization_strategies", []) or [],
        params or {},
    )
    return record


# ============================================================================
# Internal helpers
# ============================================================================

def _load_yaml(path: Path) -> Dict[str, Any]:
    """Load YAML file safely. Returns empty dict on error or empty file."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        logger.debug(f"YAML file not found: {path}")
        return {}
    except Exception as e:
        logger.error(f"Failed to load YAML {path}: {e}")
        return {}


def _merge_dna_elements(
    global_elements: List[Dict[str, Any]],
    per_project_elements: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Merge global and per_project element lists.

    Merge rules:
        - Match elements by `id`
        - localization_strategies: per_project prepended BEFORE global
          (per_project has higher priority)
        - Other fields: per_project overrides global (per_project wins where
          present, global fills gaps)
        - Elements only in global: kept as-is
        - Elements only in per_project: added to result
    """
    per_by_id: Dict[str, Dict[str, Any]] = {
        e["id"]: e for e in per_project_elements if "id" in e
    }

    result: List[Dict[str, Any]] = []
    merged_ids: set = set()

    # Process global elements first (preserves order)
    for g_elem in global_elements:
        if "id" not in g_elem:
            result.append(dict(g_elem))
            continue
        g_id = g_elem["id"]
        merged_ids.add(g_id)
        if g_id in per_by_id:
            result.append(_merge_single_element(g_elem, per_by_id[g_id]))
        else:
            result.append(dict(g_elem))

    # Add per_project-only elements (not in global)
    for p_elem in per_project_elements:
        if "id" not in p_elem:
            continue
        if p_elem["id"] not in merged_ids:
            result.append(dict(p_elem))

    return result


def _merge_single_element(
    global_elem: Dict[str, Any],
    per_project_elem: Dict[str, Any],
) -> Dict[str, Any]:
    """Merge a single element: per_project overrides global.

    Special case: localization_strategies - per_project prepended BEFORE
    global. Other fields: per_project wins where present, global fills gaps.
    Dict fields are deep-merged (per_project wins on conflict).
    """
    merged: Dict[str, Any] = dict(global_elem)

    for key, p_val in per_project_elem.items():
        if key == "localization_strategies":
            g_strats = global_elem.get("localization_strategies", []) or []
            p_strats = p_val or []
            merged["localization_strategies"] = list(p_strats) + list(g_strats)
        elif isinstance(p_val, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **p_val}
        else:
            merged[key] = p_val

    return merged


def _substitute_strategy_fields(
    strategies: List[Dict[str, Any]],
    params: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Substitute {param} placeholders in target/item_selector-like fields.

    Only substitutes the well-known selector fields (see
    _TARGET_SUBSTITUTION_FIELDS) inside each strategy's `params` dict and
    `custom_steps[].target`. Other fields are left untouched.
    """
    result: List[Dict[str, Any]] = []
    for strat in strategies:
        new_strat = dict(strat)

        # Substitute in strategy.params (selector fields)
        strat_params = new_strat.get("params")
        if isinstance(strat_params, dict):
            new_params = dict(strat_params)
            for field_name in _TARGET_SUBSTITUTION_FIELDS:
                if field_name in new_params:
                    new_params[field_name] = _substitute_string(
                        new_params[field_name], params
                    )
            new_strat["params"] = new_params

        # Substitute in custom_steps[].target
        custom_steps = new_strat.get("custom_steps")
        if isinstance(custom_steps, list):
            new_steps = []
            for step in custom_steps:
                if isinstance(step, dict):
                    new_step = dict(step)
                    if "target" in new_step:
                        new_step["target"] = _substitute_string(
                            new_step["target"], params
                        )
                    new_steps.append(new_step)
                else:
                    new_steps.append(step)
            new_strat["custom_steps"] = new_steps

        result.append(new_strat)
    return result


def _substitute_all_strings(
    obj: Any,
    params: Dict[str, Any],
) -> Any:
    """Recursively substitute {param} placeholders in all string values."""
    if isinstance(obj, str):
        return _substitute_string(obj, params)
    if isinstance(obj, list):
        return [_substitute_all_strings(item, params) for item in obj]
    if isinstance(obj, dict):
        return {
            key: _substitute_all_strings(val, params)
            for key, val in obj.items()
        }
    return obj


def _substitute_string(
    value: str,
    params: Dict[str, Any],
) -> str:
    """Substitute {param_name} placeholders in a string.

    Uses str.format_map with a safe dict so missing keys leave the
    placeholder intact (instead of raising KeyError). On any format error
    (e.g., unmatched braces), the original value is returned unchanged.
    """
    if not isinstance(value, str):
        return value
    if not params:
        return value
    if "{" not in value:
        return value

    class _SafeDict(dict):
        def __missing__(self, key):
            return "{" + key + "}"

    try:
        return value.format_map(_SafeDict(params))
    except (KeyError, IndexError, ValueError):
        return value


def _deep_copy_element(elem: Dict[str, Any]) -> Dict[str, Any]:
    """Create a deep copy of an element dict (safe to mutate).

    Uses json roundtrip for deep copy (handles nested dicts/lists/scalars).
    Falls back to shallow copy on serialization error.
    """
    try:
        return json.loads(json.dumps(elem))
    except (TypeError, ValueError):
        return dict(elem)
