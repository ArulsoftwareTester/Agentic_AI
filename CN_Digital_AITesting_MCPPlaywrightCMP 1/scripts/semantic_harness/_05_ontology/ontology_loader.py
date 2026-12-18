"""Ontology loader — backward-compatibility shim.

DEPRECATED: This module has been renamed to `ontology_manager.py` (Phase 1
Task 1.1). All loader/manager logic now lives in `ontology_manager.py`.

This shim re-exports the public API so existing imports continue to work:
    from semantic_harness._05_ontology.ontology_loader import load_ontology
    from semantic_harness._05_ontology.ontology_loader import save_ontology
    from semantic_harness._05_ontology.ontology_loader import ontology_yaml_path
    from semantic_harness._05_ontology.ontology_loader import (
        build_write_permissions_section,   # Phase P0 (write-permission matrix)
    )
    from semantic_harness._05_ontology.ontology_loader import ontology_full_payload

New code should import directly from `ontology_manager`:
    from semantic_harness._05_ontology.ontology_manager import analyze_and_generate

Per spec Phase 1 Task 1.1.
"""
from __future__ import annotations

from semantic_harness._05_ontology.ontology_manager import (  # noqa: F401
    analyze_and_generate,
    build_write_permissions_section,
    load_ontology,
    ontology_full_payload,
    ontology_yaml_path,
    save_ontology,
)

__all__ = [
    "analyze_and_generate",
    "build_write_permissions_section",
    "load_ontology",
    "ontology_full_payload",
    "ontology_yaml_path",
    "save_ontology",
]
