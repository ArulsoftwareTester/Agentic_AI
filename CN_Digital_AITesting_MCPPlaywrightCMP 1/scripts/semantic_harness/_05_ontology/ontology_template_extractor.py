"""Ontology template extractor — spec `ontology-llm-augmentation-and-scale`
Phase 4 SubTask 4.1.

Extracts reusable entity / scenario / workflow patterns from a mature
project's ontology (testing_coworker) and writes them as versioned YAML
template files to ``config/ontology_templates/``. Templates use
``{placeholder}`` variables for project-specific values so they can be
reused across projects (Phase 4 SubTask 4.3 bootstrap).

Three template categories are extracted:

  1. **Entity templates** — common entity property patterns. e.g. the
     testing_coworker ontology has many entities that share
     ``id_field="Id"`` + ``label_field="<Name>Field"`` → extracted as a
     ``named_entity`` template with variables ``{entity_name}`` /
     ``{label_field}`` so a new project can stamp its own entity names
     into the pattern. Entities with a ``parent`` field yield an
     ``owned_entity`` template (parent-child relationship).

  2. **Scenario templates** — common page/route patterns derived from
     ``core_flows``. The testing_coworker ontology has Create / Delete /
     Edit / Search / Export actions repeated across many entities →
     extracted as ``list_page_create``, ``list_page_delete``,
     ``list_page_edit``, ``list_page_search``, ``list_page_export``
     templates. Each describes the page structure (table + action button
     + confirmation) with variables for entity/page/selector.

  3. **Workflow templates** — common task flows. The ontology's
     ``workflow_templates`` (login / form_submit / table_filter) are
     generalised into templates with variables for the concrete data keys
     so a new project can reuse the same step sequence with its own
     fields.

Per spec §"Requirement: Cross-Project Ontology Template": templates are
the input for the new-project bootstrap (SubTask 4.3) where the LLM
scans new project source code, matches patterns against the template
library, and generates an initial ``ontology.yaml`` tagged with
``template_source: <template_name>``.

This is a STANDALONE tool — it does NOT modify the existing pipeline
files. Downstream stages consume the YAML files written by
``write_template_library``.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

from semantic_harness._05_ontology.ontology_manager import (
    load_ontology as _load_ontology_from_manager,
)

logger = logging.getLogger(__name__)


# ── Template version ─────────────────────────────────────────────────────

_TEMPLATE_VERSION = "1.0"


# ── Public API: load ontology ────────────────────────────────────────────


def load_ontology(
    project: str, config_dir: Optional[str] = None,
) -> Optional[Any]:
    """Load a project's ontology.yaml.

    Thin wrapper around ``ontology_manager.load_ontology`` so this module
    has a single entry point (keeps the standalone tool self-contained).
    Returns the ``Ontology`` model or ``None`` when the file is absent /
    invalid (degraded mode — caller returns empty template lists).
    """
    return _load_ontology_from_manager(project, config_dir)


# ── Entity template extraction ───────────────────────────────────────────
#
# Identifies common entity property patterns across the ontology's
# ``entity_hierarchy.entities`` list. Entities in testing_coworker fall
# into three recurring shapes:
#
#   - NamedEntity:    id_field="Id" + label_field="<EntityName>Field"
#                     (the dominant pattern — most entities match it).
#   - OwnedEntity:    has a non-null ``parent`` (parent-child hierarchy,
#                     e.g. TestSuite parent=ProjectHost).
#   - StandaloneEntity: no parent, top-level (e.g. Account, Environment).
#
# Each shape is generalised into a template with ``{variables}`` so a
# new project can substitute its own entity names / label fields while
# keeping the same structural pattern.


def extract_entity_templates(
    ontology: Optional[Any],
    source_project: str = "testing_coworker",
) -> List[Dict[str, Any]]:
    """Extract reusable entity property templates from the ontology.

    Scans ``ontology.entity_hierarchy.entities`` for recurring property
    patterns (id_field + label_field + parent) and emits one template
    per pattern. Templates use variables for project-specific values so
    they generalise across projects.

    Args:
        ontology: the loaded ``Ontology`` model (None → empty list).
        source_project: name stamped into each template's
            ``source_project`` field for provenance tracking.

    Returns:
        List of entity template dicts. Each dict has: template_id,
        version, source_project, pattern_kind, entity_properties,
        variables, occurrence_count, description.
    """
    if ontology is None:
        return []

    entities = (
        getattr(getattr(ontology, "entity_hierarchy", None), "entities", [])
        or []
    )
    if not entities:
        return []

    # Bucket entities by pattern shape.
    named: List[Dict[str, Any]] = []
    owned: List[Dict[str, Any]] = []
    standalone: List[Dict[str, Any]] = []
    for ent in entities:
        name = (getattr(ent, "name", "") or "").strip()
        if not name:
            continue
        id_field = (getattr(ent, "id_field", "") or "Id").strip()
        label_field = (getattr(ent, "label_field", "") or "").strip()
        parent = (getattr(ent, "parent", "") or "").strip()
        record = {
            "name": name,
            "id_field": id_field,
            "label_field": label_field,
            "parent": parent,
        }
        if parent:
            owned.append(record)
        else:
            standalone.append(record)
        # NamedEntity pattern: id_field="Id" + label_field non-empty and
        # ends with "Name" (the dominant testing_coworker convention).
        if id_field == "Id" and label_field and label_field.endswith("Name"):
            named.append(record)

    templates: List[Dict[str, Any]] = []

    if named:
        templates.append(_make_entity_template(
            template_id="named_entity",
            pattern_kind="named_entity",
            source_project=source_project,
            occurrence_count=len(named),
            entity_properties=[
                {
                    "name": "{entity_name}",
                    "id_field": "Id",
                    "label_field": "{entity_name}Name",
                    "dom_selector_hint": "input[name='{field}']",
                },
            ],
            variables=["entity_name", "field"],
            description=(
                "Entity with Id primary key + <Entity>Name display label. "
                "Dominant pattern in testing_coworker (ProjectHost, TestSuite, "
                "TestCase, Account, Environment, etc.)."
            ),
        ))

    if owned:
        templates.append(_make_entity_template(
            template_id="owned_entity",
            pattern_kind="owned_entity",
            source_project=source_project,
            occurrence_count=len(owned),
            entity_properties=[
                {
                    "name": "{entity_name}",
                    "parent": "{parent_entity}",
                    "id_field": "Id",
                    "label_field": "{entity_name}Name",
                },
            ],
            variables=["entity_name", "parent_entity"],
            description=(
                "Entity that belongs to a parent entity (parent-child "
                "hierarchy, one-to-many). e.g. TestSuite parent=ProjectHost, "
                "TestCase parent=TestSuite."
            ),
        ))

    if standalone:
        templates.append(_make_entity_template(
            template_id="standalone_entity",
            pattern_kind="standalone_entity",
            source_project=source_project,
            occurrence_count=len(standalone),
            entity_properties=[
                {
                    "name": "{entity_name}",
                    "parent": None,
                    "id_field": "Id",
                    "label_field": "{entity_name}Name",
                },
            ],
            variables=["entity_name"],
            description=(
                "Top-level entity with no parent (root of an entity "
                "hierarchy). e.g. Project, Account, Environment."
            ),
        ))

    return templates


def _make_entity_template(
    template_id: str,
    pattern_kind: str,
    source_project: str,
    occurrence_count: int,
    entity_properties: List[Dict[str, Any]],
    variables: List[str],
    description: str,
) -> Dict[str, Any]:
    """Build an entity template dict with the canonical fields."""
    return {
        "template_id": template_id,
        "version": _TEMPLATE_VERSION,
        "source_project": source_project,
        "kind": "entity",
        "pattern_kind": pattern_kind,
        "occurrence_count": occurrence_count,
        "entity_properties": entity_properties,
        "variables": variables,
        "description": description,
    }


# ── Scenario template extraction ─────────────────────────────────────────
#
# Identifies common page/route patterns from ``ontology.core_flows``. The
# testing_coworker ontology repeats the same action verbs across many
# entities (Create/Delete/Edit/Search/Export), each following the same
# page structure (list page + action button + confirmation/form). These
# are extracted as scenario templates with variables for the concrete
# entity / page / ui_selector so a new project can stamp its own values.
#
# Legacy flows (action is None — e.g. Login, ManageSuiteCases) are
# generalised into a ``navigation_flow`` template.

# Mapping from CoreFlowAction → scenario template id + page structure.
# Keys are the action verbs in ontology_schema.CoreFlowAction.
_ACTION_SCENARIO_MAP: Dict[str, Dict[str, Any]] = {
    "create": {
        "template_id": "list_page_create",
        "page_structure": ["list_table", "add_button", "create_form", "submit"],
        "assertion": "list_contains",
        "description": (
            "List page with an add button that opens a create form. "
            "Submit creates the entity and the list shows the new row."
        ),
    },
    "delete": {
        "template_id": "list_page_delete",
        "page_structure": ["list_table", "delete_button", "confirm_dialog"],
        "assertion": "no_change_or_list_updated",
        "description": (
            "List page with a delete button per row that opens a "
            "confirmation dialog. Confirm removes the row from the list."
        ),
    },
    "edit": {
        "template_id": "list_page_edit",
        "page_structure": ["list_table", "edit_button", "edit_form", "save"],
        "assertion": "state_changed",
        "description": (
            "List page with an edit button per row that opens an edit "
            "form. Save updates the row in the list."
        ),
    },
    "search": {
        "template_id": "list_page_search",
        "page_structure": ["list_table", "search_input"],
        "assertion": "list_contains",
        "description": (
            "List page with a search/filter input. Entering text "
            "filters the table rows to matching entries."
        ),
    },
    "filter": {
        "template_id": "list_page_filter",
        "page_structure": ["list_table", "filter_controls"],
        "assertion": "list_contains",
        "description": (
            "List page with filter controls (dropdowns / checkboxes). "
            "Applying filters narrows the table rows."
        ),
    },
    "export": {
        "template_id": "list_page_export",
        "page_structure": ["list_table", "export_button", "download"],
        "assertion": "state_changed",
        "description": (
            "List page with an export button that triggers a file "
            "download (Excel/CSV) of the table data."
        ),
    },
    "navigate": {
        "template_id": "navigation_flow",
        "page_structure": ["entry_page", "navigation_target"],
        "assertion": "navigation_ok",
        "description": (
            "Pure navigation flow between pages with no entity mutation. "
            "Verifies the target page loads."
        ),
    },
}


def extract_scenario_templates(
    ontology: Optional[Any],
    source_project: str = "testing_coworker",
) -> List[Dict[str, Any]]:
    """Extract reusable page/route scenario templates from core_flows.

    Groups ``ontology.core_flows`` by their ``action`` verb and emits one
    scenario template per action kind. Each template describes the page
    structure (table + button + form/dialog) with variables for the
    concrete entity / page / ui_selector so a new project can stamp its
    own values.

    Args:
        ontology: the loaded ``Ontology`` model (None → empty list).
        source_project: name stamped into each template's
            ``source_project`` field for provenance tracking.

    Returns:
        List of scenario template dicts. Each dict has: template_id,
        version, source_project, kind, action, page_structure,
        assertion, variables, occurrence_count, example_flows, description.
    """
    if ontology is None:
        return []

    core_flows = getattr(ontology, "core_flows", []) or []
    if not core_flows:
        return []

    # Bucket flows by action verb. ``action`` may be None for legacy
    # flows (Login, ManageSuiteCases) — these go into the "navigate"
    # bucket so they still yield a navigation_flow template.
    by_action: Dict[str, List[Dict[str, Any]]] = {}
    for flow in core_flows:
        name = (getattr(flow, "name", "") or "").strip()
        if not name:
            continue
        action = (getattr(flow, "action", "") or "").strip() or "navigate"
        by_action.setdefault(action, []).append({
            "name": name,
            "pages": list(getattr(flow, "pages", []) or []),
            "entity": (getattr(flow, "entity", "") or "").strip(),
            "ui_selector": (getattr(flow, "ui_selector", "") or "").strip(),
            "priority": getattr(flow, "priority", "P3"),
        })

    templates: List[Dict[str, Any]] = []
    for action, flows in by_action.items():
        spec = _ACTION_SCENARIO_MAP.get(action)
        if spec is None:
            # Unknown action verb — fall back to navigation_flow shape.
            spec = _ACTION_SCENARIO_MAP["navigate"]
        template_id = spec["template_id"]
        # Disambiguate template_id when multiple actions share the
        # navigation_flow shape (so each gets a distinct file name).
        if action not in ("navigate",) and template_id == "navigation_flow":
            template_id = f"navigation_flow_{action}"
        # Pick the first flow as the concrete example (variables are
        # derived from its fields — generalised into placeholders).
        example = flows[0]
        templates.append(_make_scenario_template(
            template_id=template_id,
            source_project=source_project,
            action=action,
            page_structure=list(spec["page_structure"]),
            assertion=spec["assertion"],
            occurrence_count=len(flows),
            example_flows=[f["name"] for f in flows[:5]],  # cap for brevity
            variables=_scenario_variables(action, example),
            description=spec["description"],
        ))

    return templates


def _scenario_variables(action: str, example: Dict[str, Any]) -> List[str]:
    """Return the variable list for a scenario template.

    Variables are the project-specific placeholders a new project stamps
    when reusing the template. The common set is entity / page /
    ui_selector; create/edit/delete add the form field variable.
    """
    base = ["entity", "page", "ui_selector"]
    if action in ("create", "edit"):
        base.append("form_field")
    if action == "delete":
        base.append("confirm_label")
    if action == "search" or action == "filter":
        base.append("filter_keyword")
    if action == "export":
        base.append("export_format")
    return base


def _make_scenario_template(
    template_id: str,
    source_project: str,
    action: str,
    page_structure: List[str],
    assertion: str,
    occurrence_count: int,
    example_flows: List[str],
    variables: List[str],
    description: str,
) -> Dict[str, Any]:
    """Build a scenario template dict with the canonical fields."""
    return {
        "template_id": template_id,
        "version": _TEMPLATE_VERSION,
        "source_project": source_project,
        "kind": "scenario",
        "action": action,
        "page_structure": page_structure,
        "assertion": assertion,
        "variables": variables,
        "occurrence_count": occurrence_count,
        "example_flows": example_flows,
        "description": description,
    }


# ── Workflow template extraction ─────────────────────────────────────────
#
# Generalises the ontology's ``workflow_templates`` (login / form_submit /
# table_filter) into reusable templates with variables for the concrete
# data keys. The testing_coworker ontology already declares these three
# core workflows; extraction adds the variable layer so a new project
# can reuse the same step sequence with its own fields.


def extract_workflow_templates(
    ontology: Optional[Any],
    source_project: str = "testing_coworker",
) -> List[Dict[str, Any]]:
    """Extract reusable workflow templates from the ontology.

    Reads ``ontology.workflow_templates`` and generalises each into a
    template with variables for the concrete data keys (username /
    password for login, form_data for form_submit, filter_keyword for
    table_filter). The step sequence is preserved verbatim since it is
    already generic (navigate → fill → submit → verify).

    Args:
        ontology: the loaded ``Ontology`` model (None → empty list).
        source_project: name stamped into each template's
            ``source_project`` field for provenance tracking.

    Returns:
        List of workflow template dicts. Each dict has: template_id,
        version, source_project, kind, workflow_kind, steps,
        required_data, expected_outcome, variables, description.
    """
    if ontology is None:
        return []

    wts = getattr(ontology, "workflow_templates", []) or []
    if not wts:
        return []

    templates: List[Dict[str, Any]] = []
    for wt in wts:
        wt_id = (getattr(wt, "id", "") or "").strip()
        if not wt_id:
            # Derive a stable id from the name when empty.
            name = (getattr(wt, "name", "") or "").strip()
            wt_id = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower() or "workflow"
        kind = (getattr(wt, "kind", "") or "").strip()
        steps = list(getattr(wt, "steps", []) or [])
        required_data = list(getattr(wt, "required_data", []) or [])
        expected_outcome = (getattr(wt, "expected_outcome", "") or "").strip()
        variables = _workflow_variables(wt_id, required_data)
        templates.append({
            "template_id": f"workflow_{wt_id}",
            "version": _TEMPLATE_VERSION,
            "source_project": source_project,
            "kind": "workflow",
            "workflow_kind": kind,
            "steps": steps,
            "required_data": required_data,
            "expected_outcome": expected_outcome,
            "variables": variables,
            "description": _workflow_description(wt_id, kind, expected_outcome),
        })

    return templates


def _workflow_variables(wt_id: str, required_data: List[str]) -> List[str]:
    """Return the variable list for a workflow template.

    For the three canonical workflows (login / form_submit /
    table_filter) the variables mirror the required_data keys. For any
    other workflow, fall back to the required_data list verbatim.
    """
    canonical = {
        "login": ["username", "password"],
        "form_submit": ["form_data"],
        "table_filter": ["filter_keyword"],
    }
    if wt_id in canonical:
        return canonical[wt_id]
    return list(required_data)


def _workflow_description(wt_id: str, kind: str, expected_outcome: str) -> str:
    """Human-readable description for a workflow template."""
    descriptions = {
        "login": (
            "Authentication workflow: navigate to login page, fill "
            "credentials, submit, verify redirect to home. Variables: "
            "username, password."
        ),
        "form_submit": (
            "Form submit workflow: fill form fields, click save, verify "
            "success toast. Variables: form_data."
        ),
        "table_filter": (
            "Table filter workflow: enter filter text in a list page, "
            "verify the table shows only matching rows. Variables: "
            "filter_keyword."
        ),
    }
    if wt_id in descriptions:
        return descriptions[wt_id]
    if expected_outcome:
        return f"Reusable {kind} workflow. Expected outcome: {expected_outcome}."
    return f"Reusable {kind} workflow."


# ── Output: write template library ────────────────────────────────────────


def template_library_dir(config_dir: Optional[str] = None) -> Path:
    """Return the path to the ``ontology_templates/`` directory.

    Resolves relative to this file:
      scripts/semantic_harness/_05_ontology/ontology_template_extractor.py
      → ../../../../config/ontology_templates/

    When ``config_dir`` is provided, the templates directory is
    ``<config_dir>/ontology_templates`` (sibling of scan_profiles).
    """
    here = Path(__file__).resolve().parent  # .../_05_ontology
    cmp_root = here.parent.parent.parent  # → CMP repo root
    base = Path(config_dir) if config_dir else cmp_root / "config"
    return base / "ontology_templates"


def write_template_library(
    templates: List[Dict[str, Any]],
    output_dir: Optional[str] = None,
) -> List[Path]:
    """Write each template to a versioned YAML file in ``output_dir``.

    Each template is written as ``<template_id>.yaml`` so downstream
    stages can load individual templates by id. An ``index.yaml`` file
    is also written listing all templates for discoverability.

    Args:
        templates: list of template dicts (entity / scenario / workflow).
        output_dir: directory to write to (None = default
            ``config/ontology_templates/``).

    Returns:
        List of written file paths (one per template + the index file).
    """
    if yaml is None:
        raise ImportError("PyYAML not installed. Run: pip install pyyaml")

    out_dir = Path(output_dir) if output_dir else template_library_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    written: List[Path] = []
    index_entries: List[Dict[str, Any]] = []
    for tmpl in templates:
        template_id = tmpl.get("template_id", "template")
        if not template_id:
            continue
        file_path = out_dir / f"{template_id}.yaml"
        payload = dict(tmpl)
        payload["extracted_at"] = datetime.now(
            timezone.utc
        ).isoformat(timespec="seconds")
        text = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
        file_path.write_text(text, encoding="utf-8")
        written.append(file_path)
        index_entries.append({
            "template_id": template_id,
            "version": tmpl.get("version", _TEMPLATE_VERSION),
            "kind": tmpl.get("kind", ""),
            "source_project": tmpl.get("source_project", ""),
            "file": file_path.name,
        })

    # Write an index file for discoverability.
    index_path = out_dir / "index.yaml"
    index_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "total_templates": len(templates),
        "by_kind": _count_by_kind(templates),
        "templates": index_entries,
    }
    index_text = yaml.safe_dump(
        index_payload, sort_keys=False, allow_unicode=True
    )
    index_path.write_text(index_text, encoding="utf-8")
    written.append(index_path)

    logger.info(
        "[template_extractor] wrote %d templates + index to %s "
        "(by_kind=%s)",
        len(templates), out_dir, _count_by_kind(templates),
    )
    return written


def _count_by_kind(templates: List[Dict[str, Any]]) -> Dict[str, int]:
    """Count templates by their ``kind`` field (entity/scenario/workflow)."""
    counts: Dict[str, int] = {}
    for tmpl in templates:
        kind = tmpl.get("kind", "unknown")
        counts[kind] = counts.get(kind, 0) + 1
    return counts


# ── Orchestrator ─────────────────────────────────────────────────────────


def extract_all_templates(
    project: str,
    config_dir: Optional[str] = None,
    *,
    output_dir: Optional[str] = None,
    write_files: bool = True,
) -> Dict[str, Any]:
    """Top-level: load ontology → extract all 3 template kinds → write.

    This is the single entry point for SubTask 4.1. It:
      1. Loads the project ontology (empty result when file absent).
      2. Extracts entity / scenario / workflow templates.
      3. Optionally writes each template to ``ontology_templates/`` as
         a versioned YAML file + an ``index.yaml`` for discoverability.

    Args:
        project: project name (e.g., ``testing_coworker``).
        config_dir: override scan_profiles directory (None = auto-detect).
        output_dir: override templates output directory (None = default
            ``config/ontology_templates/``).
        write_files: when False, skip writing YAML files (return only).

    Returns:
        Dict with keys: project, source_project, generated_at,
        entity_templates, scenario_templates, workflow_templates,
        total_templates, by_kind, written_files (empty list when
        ``write_files`` is False).
    """
    ontology = load_ontology(project, config_dir)
    source_project = project

    entity_templates = extract_entity_templates(ontology, source_project)
    scenario_templates = extract_scenario_templates(ontology, source_project)
    workflow_templates = extract_workflow_templates(ontology, source_project)
    all_templates = entity_templates + scenario_templates + workflow_templates

    written_files: List[str] = []
    if write_files and all_templates:
        paths = write_template_library(all_templates, output_dir)
        written_files = [str(p) for p in paths]

    return {
        "project": project,
        "source_project": source_project,
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "entity_templates": entity_templates,
        "scenario_templates": scenario_templates,
        "workflow_templates": workflow_templates,
        "total_templates": len(all_templates),
        "by_kind": _count_by_kind(all_templates),
        "written_files": written_files,
    }


__all__ = [
    "extract_all_templates",
    "extract_entity_templates",
    "extract_scenario_templates",
    "extract_workflow_templates",
    "load_ontology",
    "template_library_dir",
    "write_template_library",
]
