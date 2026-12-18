"""Ontology applier — Phase 0.

Single entry point for injecting ontology into 5 downstream pipeline stages
(per spec §0 "Wire ontology into 5 pipeline stages"):

  1. static_probe: entity_hierarchy marks parent-page guards as preconditions
  2. case_generator: page_dependencies generate navigation context steps;
     test_data_naming injects {prefix}-{timestamp} into fill steps;
     test_data (Task 5) injects field-specific actual values from
     ontology.test_data / scenario_templates.required_data into fill steps
     when available (falls back to naming convention otherwise);
     entity_context adds parent-entity notes to fill/verify steps (G4)
  3. dry_run: test_data_naming generates mock data with correct naming convention
  4. gap_aggregator: core_flows priority weights Pareto ranking (P1 > P5)
  5. cluster_fix_dispatcher: core_flows priority guides which gap to fix first

Each function is a pure transform: takes ontology + stage input, returns modified
output. Does not mutate the ontology object.

Per spec §0 "Ontology Layer Foundation".

G3 (2026-08-02): page_dependencies now drives multi-level navigation chain.
When a page depends on a parent page (e.g., TestCasePage depends_on
ProjectHostDetail), the first navigation step is expanded into a multi-step
chain: navigate to parent → select item → navigate to child. This ensures
each case's steps have proper context and can actually reach the target page.

G4 (2026-08-02): entity_context metadata now influences step content. Fill
steps on child-entity pages get a parent-entity context note in the expected
field, so the executor knows the fill happens within a parent context.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._05_ontology.ontology_schema import Ontology

logger = logging.getLogger(__name__)


def _get_menu_label(page: str) -> str:
    """Resolve a page/route name to its nav menu display label.

    Falls back to the page name itself when nav_menu_config is unavailable
    or the page is not in the menu (e.g., detail pages accessed via row click).
    """
    try:
        from semantic_harness._00_config.nav_menu_config import get_menu_label
        label = get_menu_label(page)
        if label:
            return label
    except ImportError:
        pass
    return page


def _label_variants(label: str) -> List[str]:
    """Return normalization variants of a step label for field-name matching.

    A fill step's ``label`` may be a UI display string ("Project Name") while
    the ontology's field_values / case_test_data are keyed by entity field
    names ("project_name", "ProjectName", or "Project Name"). This helper
    returns reasonable normalization variants so callers can try each one
    when looking up an actual value for the step.

    Variants (in priority order):
      1. Original label as-is (exact case-sensitive match)
      2. Lowercased
      3. Lowercased with spaces → underscores ("Project Name" → "project_name")
      4. Lowercased with underscores → spaces ("project_name" → "project name")
    """
    if not label:
        return []
    lower = label.lower()
    return [label, lower, lower.replace(" ", "_"), lower.replace("_", " ")]


def _resolve_field_value(
    label: str,
    case_test_data: Dict[str, Any],
    field_values: Dict[str, str],
) -> Optional[str]:
    """Resolve an actual data value for a fill step label (Task 5).

    Tries multiple normalization variants and substring fallback so a UI
    label like "Project Name" matches field keys like "project_name",
    "ProjectName", or "project name". Case-level test_data takes precedence
    over ontology-level field_values (per-case overrides win).

    Args:
        label: Step's ``label`` field (UI display string)
        case_test_data: Per-case dict of {field_name: actual_value} overrides
        field_values: Ontology-level dict of {field_name: actual_value}
            built from ontology.test_data / data_instances /
            scenario_templates.required_data

    Returns:
        The matched actual value (a non-empty string), or None if no match.
    """
    # 1. Direct variant match in case_test_data (per-case overrides)
    for variant in _label_variants(label):
        val = case_test_data.get(variant)
        if isinstance(val, str) and val:
            return val
    # 2. Direct variant match in ontology field_values
    label_lower = label.lower() if label else ""
    for variant in _label_variants(label):
        val = field_values.get(variant)
        if isinstance(val, str) and val:
            return val
    # 3. Substring fallback on lowercased forms (e.g., "Project Name" contains
    #    "name", or "id" is contained in "ProjectId")
    if label_lower:
        for fname, fval in field_values.items():
            if not fname:
                continue
            if fname in label_lower or label_lower in fname:
                if isinstance(fval, str) and fval:
                    return fval
        for k, v in case_test_data.items():
            if not isinstance(k, str) or not k:
                continue
            k_lower = k.lower()
            if k_lower in label_lower or label_lower in k_lower:
                if isinstance(v, str) and v:
                    return v
    return None


def _build_navigation_chain(
    page: str,
    depends_on: List[str],
    original_action: str,
    original_expected: str,
) -> List[Dict[str, Any]]:
    """G3: Build a multi-step navigation chain for pages with dependencies.

    When a page depends on a parent page (e.g., TestCasePage depends_on
    ProjectHostDetail), direct menu navigation may not work — the user must
    first navigate to the parent, select an item, then navigate to the child.

    This function expands the single navigation step into a chain:
      1. Navigate to the parent page (via header menu)
      2. Click on the first item in the list to enter the detail page
      3. Click the child page's tab/link in the detail page

    Uses natural user language (NOT developer jargon like "Select parent
    entity").

    Args:
        page: Target page name (e.g., "TestCasePage")
        depends_on: List of parent page names from ontology
        original_action: The original navigation action text
        original_expected: The original expected result text

    Returns:
        List of navigation step dicts. Returns [original] (single step) if
        depends_on is empty or the original action is not a navigation step.
    """
    if not depends_on:
        return [{"action": original_action, "expected": original_expected}]

    # Only expand if the original step looks like a navigation step
    nav_keywords = ("Click header menu", "Hover", "Navigate to")
    if not any(kw in original_action for kw in nav_keywords):
        return [{"action": original_action, "expected": original_expected}]

    parent_page = depends_on[0]  # Use first parent (primary dependency)
    parent_label = _get_menu_label(parent_page)
    page_label = _get_menu_label(page)

    steps: List[Dict[str, Any]] = []

    # Step 1: Navigate to parent page via header menu
    steps.append({
        "action": f"Click header menu '{parent_label}'",
        "expected": f"{parent_label} page loads with a list of items",
    })

    # Step 2: Select an item to enter the detail page (parent → detail)
    # Use natural language: "Click on the first item" not "Select parent entity"
    steps.append({
        "action": f"Click on the first item in the {parent_label} list to enter its detail page",
        "expected": f"{parent_page} detail page loads",
    })

    # Step 3: Navigate to the child page via tab/link in the detail page
    # Replace the original "Click header menu 'X'" with a detail-page navigation
    steps.append({
        "action": f"Click the '{page_label}' tab or link in the detail page to navigate to the {page_label} page",
        "expected": original_expected or f"{page_label} page loads",
    })

    return steps


# ── 1. static_probe ───────────────────────────────────────────────────────

def apply_to_static_probe(
    ontology: Ontology, probe_config: Dict[str, Any]
) -> Dict[str, Any]:
    """Inject entity_hierarchy into static_probe config.

    Marks parent-page guards as preconditions: for each page with `depends_on`,
    records that navigating to the parent page is a precondition for probing
    the child page.

    Args:
        ontology: project ontology (entity_hierarchy used)
        probe_config: static_probe config dict. May contain:
            - "guards": list of guard dicts (each with "page", "condition", ...)
            - other stage-specific fields (preserved unchanged)

    Returns:
        Modified probe_config with added `precondition_pages` field:
        {child_page: [parent_page1, parent_page2], ...}
    """
    result = dict(probe_config)  # shallow copy — don't mutate caller's dict

    precondition_pages: Dict[str, List[str]] = {}
    for dep in ontology.entity_hierarchy.page_dependencies:
        if dep.depends_on:
            precondition_pages[dep.page] = list(dep.depends_on)

    result["precondition_pages"] = precondition_pages

    # Also tag individual guards that match parent pages as preconditions
    guards = result.get("guards")
    if isinstance(guards, list):
        parent_set = {p for parents in precondition_pages.values() for p in parents}
        tagged = []
        for guard in guards:
            if not isinstance(guard, dict):
                tagged.append(guard)
                continue
            g = dict(guard)
            if g.get("page") in parent_set:
                g["is_precondition"] = True
            tagged.append(g)
        result["guards"] = tagged

    return result


# ── 2. case_generator ─────────────────────────────────────────────────────

def apply_to_case_generator(
    ontology: Ontology, cases: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Inject ontology into case_generator output.

    "Select parent entity" precondition step generation is REMOVED. Rationale:
      - "Select parent entity (XxxList)" is developer jargon, not a real user
        action. User feedback: "代码气息太严重了" (too code-smelly).
      - Pages accessible from the sidebar menu don't need parent context
        selection — the "Navigate to 'XxxPage'" step already handles page
        navigation.
      - The "Switch to project" locked step already handles project context.
      - Generating 6 precondition steps for one page (CaseList/GroupList/
        LibraryList/SuiteList/TestList/TestCaseList) is pure noise that
        inflates step count and breaks lock-table alignment.

    The ontology's page_dependencies is still used by apply_to_static_probe
    (Stage 1) for guard marking, just NOT for generating test case steps.

    Ontology metadata injection: each case gets:
      - `depends_on`: list of parent pages (from page_dependencies triples)
      - `priority_weight`: numeric priority from core_flows (1=P1, 5=P5)
      - `entity_context`: entity hierarchy info (parent entity, id_field)
    This metadata drives runtime sequencing and Pareto ranking without
    generating code-smelly precondition steps.

    Remaining transformation:
      - test_data_naming: inject {prefix}-{timestamp} into fill step values
        (replaces ad-hoc {timestamp} injection).
      - test_data (Task 5): when actual data values are available, inject
        field-specific actual values into fill steps (e.g.,
        fill(project_name, "Testing Coworker")) instead of generic
        placeholders (e.g., "test_project_1" or {prefix}-{timestamp}).
        Actual values are inferred (no schema change) from:
          1. ontology.test_data list (attached by relationship_miner or
             test fixtures): {entity, id_value, name_value, row_data}
          2. entity_hierarchy.entities[i].data_instances (fallback path)
          3. ontology.scenario_templates[].required_data[].value (literal
             values only — {templates} and @references skipped)
          4. case["test_data"] dict (per-case override; cases are plain
             dicts and may carry test_data from upstream stages)
        Falls back to the naming fill_value when no actual data matches the
        fill step's label (case-insensitive, with substring fallback so
        "Project Name" matches "project_name").

    Args:
        ontology: project ontology
        cases: list of case dicts. Each case may have:
            - "page": page name (used for depends_on + priority lookup)
            - "steps": list of step dicts (each with "action", "value", ...)
            - "test_data": optional dict of {field_name: actual_value}
              overrides for fill step injection (Task 5)

    Returns:
        Modified cases list with fill values injected + ontology metadata.
        Original list is not mutated. No precondition steps are prepended.
    """
    if not cases:
        return []

    naming = ontology.test_data_naming
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    fill_value = naming.format.format(prefix=naming.prefix, timestamp=timestamp)

    # ── Task 5: build field→actual-value map for test_data injection ──
    # Per spec "ontology-doc-relation-discovery-and-harness-tsc" §"Intent-
    # Driven Case Generation from Imported Data": fill steps SHALL reference
    # actual imported data values (e.g., fill(project_name, "Testing Coworker"))
    # NOT generic placeholders (e.g., "test_project_1" or {prefix}-{timestamp}).
    #
    # The Ontology schema does NOT declare a `test_data` field (adding it
    # would be a breaking schema change). So we infer actual data values
    # from existing ontology fields, in this priority order:
    #   1. getattr(ontology, "test_data", None) — list of {entity, id_value,
    #      name_value, row_data} dicts attached by relationship_miner (Path B
    #      document inference) or by test fixtures. Each instance contributes
    #      values keyed by the entity's id_field / label_field / row_data
    #      field names.
    #   2. getattr(ent, "data_instances", None) — fallback attached to each
    #      EntityDef in entity_hierarchy.entities when test_data is absent
    #      (relationship_miner L535-576).
    #   3. ontology.scenario_templates[].required_data[].value — literal
    #      values only (skip {templates} and @references which are expanded
    #      elsewhere).
    # Lookup is case-insensitive; substring matching is used as a fallback
    # so a step label like "Project Name" matches a field name "project_name".
    field_values: Dict[str, str] = {}

    # Source 1: ontology.test_data list (preferred — bulk imported data)
    extra_test_data = getattr(ontology, "test_data", None)
    if isinstance(extra_test_data, list):
        # Build entity → EntityDef lookup to resolve id_field / label_field
        entity_field_map: Dict[str, Tuple[str, str]] = {}
        for ent in ontology.entity_hierarchy.entities:
            entity_field_map[ent.name] = (ent.id_field, ent.label_field)
        for inst in extra_test_data:
            if not isinstance(inst, dict):
                continue
            entity_name = inst.get("entity", "")
            id_field, label_field = entity_field_map.get(
                entity_name, ("Id", "Name")
            )
            id_value = inst.get("id_value")
            name_value = inst.get("name_value")
            if isinstance(id_value, str) and id_value:
                field_values.setdefault(id_field.lower(), id_value)
            if isinstance(name_value, str) and name_value:
                field_values.setdefault(label_field.lower(), name_value)
            # row_data carries all imported field→value pairs
            row_data = inst.get("row_data")
            if isinstance(row_data, dict):
                for k, v in row_data.items():
                    if isinstance(k, str) and isinstance(v, str) and v:
                        field_values.setdefault(k.lower(), v)

    # Source 2: EntityDef.data_instances fallback (per-entity attached list)
    for ent in ontology.entity_hierarchy.entities:
        instances = getattr(ent, "data_instances", None)
        if not isinstance(instances, list):
            continue
        id_field = ent.id_field
        label_field = ent.label_field
        for inst in instances:
            if not isinstance(inst, dict):
                continue
            id_value = inst.get("id_value")
            name_value = inst.get("name_value")
            if isinstance(id_value, str) and id_value:
                field_values.setdefault(id_field.lower(), id_value)
            if isinstance(name_value, str) and name_value:
                field_values.setdefault(label_field.lower(), name_value)
            row_data = inst.get("row_data")
            if isinstance(row_data, dict):
                for k, v in row_data.items():
                    if isinstance(k, str) and isinstance(v, str) and v:
                        field_values.setdefault(k.lower(), v)

    # Source 3: scenario_templates.required_data (literal values only)
    for scenario in ontology.scenario_templates:
        for req in scenario.required_data:
            val = req.value
            if not val or not isinstance(val, str):
                continue
            # Skip template variables ({...}) and cross-references (@...)
            # — those are expanded/resolved elsewhere, not literal values.
            if val.startswith("{") and val.endswith("}"):
                continue
            if val.startswith("@"):
                continue
            field_values.setdefault(req.field.lower(), val)

    # Build lookup maps from ontology triples (unified relationship API)
    depends_on_map: Dict[str, List[str]] = {}
    for triple in ontology.to_triples():
        if triple.predicate.value == "depends_on":
            depends_on_map.setdefault(triple.subject, []).append(triple.object)

    # Build entity context map from HAS_PARENT triples
    entity_context_map: Dict[str, Dict[str, str]] = {}
    for triple in ontology.to_triples():
        if triple.predicate.value == "has_parent":
            entity_context_map[triple.subject] = {
                "parent_entity": triple.object,
                **triple.attributes,
            }

    result: List[Dict[str, Any]] = []
    for case in cases:
        if not isinstance(case, dict):
            result.append(case)
            continue
        new_case = dict(case)
        steps = case.get("steps", [])
        new_steps: List[Dict[str, Any]] = []

        # Strip any existing "Select parent entity" precondition steps that
        # were generated by older versions of this function. This cleans up
        # cases that were imported before the fix.
        for step in steps:
            if not isinstance(step, dict):
                new_steps.append(step)
                continue
            action = step.get("action", "")
            # Skip ontology-sourced "Select parent entity" preconditions
            if (
                step.get("is_precondition") is True
                and step.get("source") == "ontology"
                and "Select parent entity" in action
            ):
                logger.debug(
                    "Stripped code-smell precondition step: %s", action[:80]
                )
                continue
            new_steps.append(step)

        # Inject test_data into fill steps (Task 5).
        # Priority: case-level test_data > ontology field_values (test_data
        # list / data_instances / scenario_templates.required_data) >
        # naming fill_value ({prefix}-{timestamp}).
        # This satisfies the spec contract "fill steps use actual values
        # (e.g., 'Testing Coworker') NOT generic placeholders (e.g.,
        # 'test_project_1')" when actual data is available; falls back to
        # the naming convention when no actual data exists for the field.
        case_test_data = case.get("test_data")
        if not isinstance(case_test_data, dict):
            case_test_data = {}
        for i, step in enumerate(new_steps):
            if not isinstance(step, dict):
                continue
            action = step.get("action", "")
            # Heuristic: any fill/clear/keyboard action with a placeholder value
            if action in ("fill", "clear", "keyboard") and "value" in step:
                val = step.get("value")
                if isinstance(val, str) and (
                    "{timestamp}" in val or "{prefix}" in val or val == ""
                ):
                    new_steps[i] = dict(step)
                    # Resolve an actual value for this field if available.
                    # _resolve_field_value handles label/field-name variations
                    # (spaces vs underscores, case differences) and prefers
                    # case-level test_data over ontology-level field_values.
                    label = step.get("label", "") or ""
                    actual_value = _resolve_field_value(
                        label, case_test_data, field_values
                    )
                    new_steps[i]["value"] = (
                        actual_value if actual_value else fill_value
                    )

        # Inject ontology metadata (depends_on, priority_weight, entity_context).
        page = case.get("page", "")
        deps: List[str] = []
        entity_ctx: Optional[Dict[str, str]] = None
        if page:
            # depends_on: parent pages from ontology triples
            deps = depends_on_map.get(page, [])
            if deps:
                new_case["depends_on"] = deps
            # priority_weight: from core_flows (1=P1 highest, 5=P5, 3=default)
            new_case["priority_weight"] = ontology.page_priority(page)
            # entity_context: parent entity info if page matches an entity
            if page in entity_context_map:
                entity_ctx = entity_context_map[page]
                new_case["entity_context"] = entity_ctx

        # G3: Expand navigation steps for pages with dependencies.
        # If the page has depends_on, the first navigation step is expanded into
        # a multi-step chain (parent → detail → child) so the case can actually
        # reach the target page. Steps are renumbered after expansion.
        if deps and new_steps:
            first = new_steps[0]
            if isinstance(first, dict):
                first_action = first.get("action", "")
                first_expected = first.get("expected", "")
                nav_chain = _build_navigation_chain(page, deps, first_action, first_expected)
                if len(nav_chain) > 1:
                    # Preserve metadata from the original first step
                    first_meta = {k: v for k, v in first.items()
                                  if k not in ("step_no", "action", "expected")}
                    expanded: List[Dict[str, Any]] = []
                    for nav_step in nav_chain:
                        s = dict(nav_step)
                        s.update(first_meta)
                        expanded.append(s)
                    new_steps = expanded + new_steps[1:]
                    logger.debug(
                        "G3: Expanded navigation for page %r (depends_on %s): "
                        "%d steps → %d steps",
                        page, deps, 1, len(nav_chain),
                    )

        # G4: Add entity context notes to fill steps.
        # If the case operates on a child entity (e.g., TestCase under TestSuite),
        # add a parent-entity context note to fill step expected fields so the
        # executor knows the action happens within a parent context.
        if entity_ctx:
            parent_entity = entity_ctx.get("parent_entity", "")
            if parent_entity:
                for i, step in enumerate(new_steps):
                    if not isinstance(step, dict):
                        continue
                    action = step.get("action", "")
                    # Only annotate fill/verify steps (not navigation)
                    if action in ("fill", "clear", "keyboard"):
                        expected = step.get("expected", "")
                        if expected and parent_entity not in expected:
                            new_steps[i] = dict(step)
                            new_steps[i]["expected"] = (
                                f"{expected} (within the {parent_entity} context)"
                            )

        # G7 (2026-08-02): Attach core_flow context to the case.
        # P1 flow  → prepend navigate + append verify + rename "[FlowName] case_name"
        # P2-P5    → add flow_attribution metadata only (no step changes)
        # No flow  → unchanged
        # Per user feedback: "为什么会产生这样的步骤，完全是没有逻辑的" — attaching
        # flow context makes each step's purpose answerable ("this navigate starts
        # the CreateTestCase flow"). P1 gets full step context; lower-priority
        # flows get metadata-only to avoid step-count bloat.
        new_case["steps"] = new_steps  # apply_flow_context reads case["steps"]
        try:
            from semantic_harness._05_ontology.flow_context_resolver import (
                apply_flow_context,
            )
            new_case = apply_flow_context(new_case, ontology)
        except ImportError:
            logger.debug("flow_context_resolver unavailable — skipping G7")
        # Pull possibly-updated steps back into the local var for renumber below
        new_steps = new_case.get("steps", new_steps)

        # Renumber step_no sequentially (1-based) after all transforms
        for i, step in enumerate(new_steps, start=1):
            if isinstance(step, dict):
                step["step_no"] = i

        new_case["steps"] = new_steps
        result.append(new_case)

    # Sort cases by priority_weight (P1 first) — Pareto ranking.
    # NOTE: this sort + return must be OUTSIDE the for-case loop, otherwise
    # only the first case is processed and returned (pre-existing indent bug
    # fixed 2026-08-02 — was masked by single-case tests).
    result.sort(key=lambda c: c.get("priority_weight", 3) if isinstance(c, dict) else 3)

    return result


# ── 3. dry_run ────────────────────────────────────────────────────────────

def apply_to_dry_run(
    ontology: Ontology, mock_config: Dict[str, Any]
) -> Dict[str, Any]:
    """Inject test_data_naming into dry_run mock config.

    Generates mock data values using the naming convention format, so dry_run
    produces realistic test data (e.g., "AutoTest-20260730143022" instead of
    generic "test_value").

    Args:
        ontology: project ontology (test_data_naming used)
        mock_config: dry_run mock config dict. May contain:
            - "fields": list of field names needing mock values
            - other stage-specific fields (preserved unchanged)

    Returns:
        Modified mock_config with added `mock_values` dict mapping field names
        to generated mock values following the naming convention.
    """
    result = dict(mock_config)

    naming = ontology.test_data_naming
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    base_value = naming.format.format(prefix=naming.prefix, timestamp=timestamp)

    mock_values: Dict[str, str] = {}
    fields = result.get("fields", [])
    if isinstance(fields, list):
        for i, field in enumerate(fields):
            field_name = field if isinstance(field, str) else str(field)
            # Append index for uniqueness across multiple fields
            mock_values[field_name] = f"{base_value}-{i}" if i > 0 else base_value

    result["mock_values"] = mock_values
    result["naming_convention"] = {
        "prefix": naming.prefix,
        "unique_strategy": naming.unique_strategy,
        "format": naming.format,
    }

    return result


# ── 4. gap_aggregator ─────────────────────────────────────────────────────

def apply_to_gap_aggregator(
    ontology: Ontology, gaps: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Apply core_flows priority weighting to Pareto ranking of gaps.

    P1 flow failures rank higher (sorted first) than P5 flow failures. This
    focuses fix effort on the most critical user paths first.

    Args:
        ontology: project ontology (core_flows used)
        gaps: list of gap dicts. Each gap may have:
            - "page": page name (looked up in core_flows)
            - "count": failure count (secondary sort key)
            - other gap fields (preserved)

    Returns:
        New list of gaps sorted by priority (P1 first), then by failure count
        (descending). Each gap dict has an added `priority_weight` field
        (1=P1=highest, 5=P5, 9=unknown).
    """
    if not gaps:
        return []

    annotated: List[Dict[str, Any]] = []
    for gap in gaps:
        if not isinstance(gap, dict):
            continue
        g = dict(gap)
        page = g.get("page", "")
        weight = ontology.page_priority(page)
        g["priority_weight"] = weight
        annotated.append(g)

    # Sort: lower weight (P1) first, then higher count first (Pareto)
    annotated.sort(key=lambda g: (
        g.get("priority_weight", 9),
        -(g.get("count", 0) if isinstance(g.get("count"), (int, float)) else 0),
    ))

    return annotated


# ── 5. cluster_fix_dispatcher ─────────────────────────────────────────────

def apply_to_cluster_fix_dispatcher(
    ontology: Ontology, fixes: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Apply core_flows priority to cluster_fix_dispatcher fix ordering.

    Higher-priority (P1) gaps are fixed first, so the most critical user paths
    are repaired before edge cases.

    Args:
        ontology: project ontology (core_flows used)
        fixes: list of fix dicts. Each fix may have:
            - "page": page name (looked up in core_flows)
            - "gap_type": type of gap
            - other fix fields (preserved)

    Returns:
        New list of fixes sorted by priority (P1 first). Each fix dict has an
        added `priority_weight` field.
    """
    if not fixes:
        return []

    annotated: List[Dict[str, Any]] = []
    for fix in fixes:
        if not isinstance(fix, dict):
            continue
        f = dict(fix)
        page = f.get("page", "")
        weight = ontology.page_priority(page)
        f["priority_weight"] = weight
        annotated.append(f)

    # Sort: lower weight (P1) first — fix critical paths before edge cases
    annotated.sort(key=lambda f: f.get("priority_weight", 9))

    return annotated
