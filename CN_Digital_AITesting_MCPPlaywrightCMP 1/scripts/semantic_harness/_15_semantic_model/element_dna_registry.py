"""Element DNA Registry loader — Phase 2A.

Loads DNA (Dynamic Natural Anchor) records from YAML files in
``_00_config/element_dna/`` and provides O(1) lookup by ``id``.

DNA files:
  - ``global.yaml``: cross-project standard control localization patterns
    (human-maintained, promoted from per-project after review).
  - ``{project}.yaml``: project-specific overrides and additions. Project
    entries are merged ON TOP of global entries (project takes precedence).

Each DNA record has an ``id`` field (e.g., ``"project_selector"``) that
uniquely identifies a localization pattern. The ``lookup`` function is used
by supervision Check 20 to verify that every ``intent_hint.dna_id``
referenced in a case step actually exists in the registry.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore


# ── Path resolution ─────────────────────────────────────────────────────────

def _element_dna_dir() -> Path:
    """Resolve the element_dna config directory.

    Located at ``scripts/semantic_harness/_00_config/element_dna/`` relative
    to the CMP repo root.
    """
    here = Path(__file__).resolve().parent  # .../semantic_harness/_15_semantic_model
    # _15_semantic_model → semantic_harness → _00_config → element_dna
    return here.parent / "_00_config" / "element_dna"


# ── Registry cache (lazy-loaded) ────────────────────────────────────────────

# Cache: {project_name (or "") → {dna_id → record_dict}}
_REGISTRY_CACHE: Dict[str, Dict[str, Dict[str, Any]]] = {}


def _load_registry(project: str = "") -> Dict[str, Dict[str, Any]]:
    """Load and cache the DNA registry for a project.

    Merges ``global.yaml`` (base) with ``{project}.yaml`` (overrides) if the
    project file exists. Project entries override global entries with the
    same ``id`` (shallow merge at the element level — project fields win).

    Args:
        project: Project name (e.g., ``"testing_coworker"``). Empty string
            loads only the global registry.

    Returns:
        Dict mapping ``dna_id`` → DNA record dict. Empty dict if YAML files
        are missing or PyYAML is not installed.
    """
    cache_key = project or ""
    if cache_key in _REGISTRY_CACHE:
        return _REGISTRY_CACHE[cache_key]

    registry: Dict[str, Dict[str, Any]] = {}

    if yaml is None:
        _REGISTRY_CACHE[cache_key] = registry
        return registry

    dna_dir = _element_dna_dir()

    # 1. Load global.yaml (base layer)
    global_path = dna_dir / "global.yaml"
    if global_path.exists():
        try:
            global_data = yaml.safe_load(global_path.read_text(encoding="utf-8"))
            if isinstance(global_data, dict):
                for element in global_data.get("elements", []) or []:
                    if isinstance(element, dict):
                        eid = element.get("id", "")
                        if eid:
                            registry[str(eid)] = element
        except (OSError, yaml.YAMLError):
            pass  # Malformed YAML → treat as empty registry

    # 2. Load {project}.yaml (override layer)
    if project:
        project_path = dna_dir / f"{project}.yaml"
        if project_path.exists():
            try:
                project_data = yaml.safe_load(
                    project_path.read_text(encoding="utf-8")
                )
                if isinstance(project_data, dict):
                    for element in project_data.get("elements", []) or []:
                        if isinstance(element, dict):
                            eid = element.get("id", "")
                            if not eid:
                                continue
                            # Shallow merge: project fields override global
                            base = dict(registry.get(str(eid), {}))
                            base.update(element)
                            registry[str(eid)] = base
            except (OSError, yaml.YAMLError):
                pass  # Malformed project YAML → keep global entries

    _REGISTRY_CACHE[cache_key] = registry
    return registry


# ── Public API ──────────────────────────────────────────────────────────────

def lookup(dna_id: str, project: str = "") -> Optional[Dict[str, Any]]:
    """Look up a DNA record by id from global + project YAML files.

    Searches the merged registry (``global.yaml`` base + ``{project}.yaml``
    overrides). Returns the DNA record dict if found, ``None`` otherwise.

    Args:
        dna_id: DNA identifier (e.g., ``"project_selector"``).
        project: Project name for project-specific overrides. Empty string
            searches only the global registry.

    Returns:
        DNA record dict if ``dna_id`` exists in the registry, else ``None``.
    """
    if not dna_id:
        return None
    registry = _load_registry(project)
    return registry.get(dna_id)


def clear_cache() -> None:
    """Clear the registry cache. Useful for tests that swap YAML files."""
    _REGISTRY_CACHE.clear()


__all__ = ["lookup", "clear_cache"]
