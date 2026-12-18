"""P8 (v6 Spec) Test Impact Map generator.

Maps helper/template/four_tuple → affected case_ids so a developer who
edits a helper can answer "which cases should I regression-test?" without
manually inspecting every case.

Build procedure (spec L529-533):
  1. Parse all .py.tpl files → helper definitions + invocations (P7 manifest)
  2. Query DB CapabilityLearnedEntity → (project, context, action, target_type)
     four-tuples + the template that rendered each
  3. Query DB TestCaseEntity → for each case, derive its project_name (via
     ProjectId → ProjectEntity.Name lookup) → map to templates → helpers
  4. Write test_impact_map.json

Key constraints (spec L535-541):
  - Map is auto-generated, NEVER hand-edited
  - Map is regenerated on every MCP startup (reflects current DB + templates)
  - Map is dev-time only — runtime does NOT consult it for case execution
  - Map errs toward false positives (run extra case = safe; missed case = unsafe)
  - No C# mirror code generated (verified — map is JSON, not C#)

This module was extracted from ``template_base.py`` for readability
(spec v6 P9 follow-up: "different layers in different folders").

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P8 (L478-557)
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .backends import (
    fetch_capability_learned_list,
    fetch_project_list,
    fetch_testcase_list,
)
from .helper_manifest import generate_helper_manifest

logger = logging.getLogger(__name__)


def parse_template_key_to_project_context(
    template_key: str,
) -> Tuple[Optional[str], Optional[str]]:
    """Parse a P7 manifest template_key into (project, context).

    Examples::

        "shared_ui_helpers.py.tpl"  → (None, None)    # shared by ALL projects
        "centrifuge_pricing.page"   → ("centrifuge_pricing", "page")
        "oneforma.table"           → ("oneforma", "table")
        "intune.intune_page"       → ("intune", "intune_page")
        "verify_engine.verify_runtime" → (None, "verify_engine")
            # verify_engine is project-agnostic → all projects affected

    Args:
        template_key: P7 manifest identifier (from template_key()).

    Returns:
        (project, context) tuple. Either may be None for shared / cross-project
        templates. Caller treats None project as "all projects" and None
        context as "all contexts" when expanding to case_ids.
    """
    if template_key == "shared_ui_helpers.py.tpl":
        return (None, None)  # shared — affects all projects, all contexts
    if "." not in template_key:
        return (None, None)
    first, rest = template_key.split(".", 1)
    if first == "verify_engine":
        # verify_runtime.py.tpl is used by every project's verify steps
        # → affects all projects. context="verify_engine" is informational only.
        return (None, "verify_engine")
    return (first, rest)


def generate_test_impact_map(helper_manifest: Optional[dict] = None) -> dict:
    """Generate the test impact map dict (P8 spec).

    Builds three mappings:

      - ``helpers``: ``{helper_name: [case_id, ...]}`` — cases affected by
        a change to this helper.
      - ``templates``: ``{template_file: [case_id, ...]}`` — cases affected
        by a change to this template file.
      - ``four_tuples``: ``{project|context|action|target_type: [case_id, ...]}``
        — cases whose execution path goes through this recorded capability.

    Case resolution strategy (errs toward false positives, per spec L540):

      1. helper → ``used_by`` templates (from P7 manifest)
      2. each template_key → ``(project, context)`` (via
         :func:`parse_template_key_to_project_context`)
      3. ``(project, context)`` → cases:
           - shared / verify_engine template → ALL cases in ALL projects
           - project-specific template → ALL cases in that project
         (Note: case-level granularity — e.g. "only cases that actually call
         this helper via FastPath" — would require parsing each case's
         TestStepComplete NL text, which is not deterministic. The spec
         explicitly accepts false positives for safety.)
      4. For four_tuples: a four-tuple recorded in CapabilityLearned maps
         to all cases in the same project (any case in that project *may*
         trigger FastPath hit on this four-tuple).

    Args:
        helper_manifest: Optional pre-computed P7 manifest dict. If None,
            :func:`generate_helper_manifest` is called to compute it.

    Returns:
        Dict with keys ``generated_at``, ``template_hash``, ``helpers``,
        ``templates``, ``four_tuples``, ``_metadata``.
    """
    # Lazy import to avoid circular dependency (template_base imports this
    # module at load time).
    from ..template_base import get_current_template_hash

    # 1. Get helper → templates mapping from P7 manifest
    if helper_manifest is None:
        helper_manifest = generate_helper_manifest()

    # 2. Fetch DB data (fire-and-forget: empty list on failure, metadata
    #    flags the data source status so consumers know if map is partial)
    cap_records = fetch_capability_learned_list()
    project_records = fetch_project_list()
    testcase_records = fetch_testcase_list()

    # 3. Build ProjectName → ProjectId (string) map.
    #    ProjectEntity.Id is long, serialized as string by JsonConverter.
    project_name_to_id: Dict[str, str] = {}
    for p in project_records:
        name = p.get("Name")
        pid = p.get("Id")
        if name and pid:
            project_name_to_id[name] = str(pid)

    # 4. Build ProjectId (string) → list of TestCase TestId map.
    #    TestCaseModel.LongId = TestCaseEntity.Id (long, serialized as string).
    #    TestCaseModel.TestId = human-readable case ID (e.g. "TC-001").
    #    Prefer TestId for human readability; fall back to LongId string.
    project_id_to_case_ids: Dict[str, List[str]] = {}
    for tc in testcase_records:
        long_id = tc.get("LongId") or tc.get("Id")
        test_id = tc.get("TestId") or (str(long_id) if long_id else None)
        if not test_id:
            continue
        project_id = str(tc.get("ProjectId", ""))
        if not project_id:
            continue
        project_id_to_case_ids.setdefault(project_id, []).append(test_id)

    # Helper to look up case_ids by project_name (returns [] if unknown)
    def _cases_for_project(project_name: str) -> List[str]:
        pid = project_name_to_id.get(project_name)
        if not pid:
            return []
        return project_id_to_case_ids.get(pid, [])

    # 5. Build four_tuple → case_ids.
    #    A four_tuple (Project, Context, Action, TargetType) recorded in
    #    CapabilityLearned affects every case in that project (any case may
    #    FastPath-hit this four-tuple at execution time).
    four_tuple_to_cases: Dict[str, set] = {}

    for cap in cap_records:
        project = cap.get("Project", "") or ""
        context = cap.get("Context", "") or ""
        action = cap.get("Action", "") or ""
        target_type = cap.get("TargetType", "") or ""
        # Skip records missing any of the four-tuple components — they
        # cannot form a stable key.
        if not (project and context and action and target_type):
            continue
        four_tuple_key = f"{project}|{context}|{action}|{target_type}"

        # Always create an entry for the four_tuple key (even if the project
        # has no cases) so consumers can detect "this four_tuple was recorded
        # but no cases exist for that project" by reading the empty list.
        four_tuple_entry = four_tuple_to_cases.setdefault(four_tuple_key, set())

        # All cases in this project are potentially affected (false positive
        # risk is acceptable per spec L540).
        for cid in _cases_for_project(project):
            four_tuple_entry.add(cid)

    # 6. Build helper → affected case_ids + template → affected case_ids.
    #    helper is affected by its used_by + defined_in templates.
    #    Each template → (project, context) → cases:
    #      - shared template (project=None) → ALL cases in ALL projects
    #      - verify_engine template (project=None, context="verify_engine")
    #        → ALL cases in ALL projects (verify steps are project-agnostic)
    #      - project-specific template → cases in that project only
    helper_to_cases: Dict[str, set] = {}
    template_to_cases: Dict[str, set] = {}

    # Precompute "all case ids" set (used for shared templates)
    all_case_ids: set = set()
    for case_ids in project_id_to_case_ids.values():
        all_case_ids.update(case_ids)

    for helper_entry in helper_manifest.get("helpers", []):
        name = helper_entry["name"]
        # Union of templates that DEFINE or USE this helper
        used_by_templates = set(
            helper_entry.get("used_by", []) + helper_entry.get("defined_in", [])
        )

        helper_affected_cases: set = set()
        for template_key_str in used_by_templates:
            project, context = parse_template_key_to_project_context(template_key_str)

            if project is None:
                # Shared / verify_engine template → ALL projects' cases
                template_cases = set(all_case_ids)
            elif context is None:
                # Malformed template_key (no dot) — skip, can't resolve
                continue
            else:
                # Project-specific template → cases in that project only
                template_cases = set(_cases_for_project(project))

            template_to_cases.setdefault(template_key_str, set()).update(template_cases)
            helper_affected_cases.update(template_cases)

        helper_to_cases[name] = helper_affected_cases

    # Convert sets → sorted lists for deterministic JSON output
    helpers_out = {name: sorted(cases) for name, cases in helper_to_cases.items()}
    templates_out = {key: sorted(cases) for key, cases in template_to_cases.items()}
    four_tuples_out = {
        key: sorted(cases) for key, cases in four_tuple_to_cases.items()
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "template_hash": get_current_template_hash(),
        "helpers": helpers_out,
        "templates": templates_out,
        "four_tuples": four_tuples_out,
        "_metadata": {
            "description": (
                "Auto-generated test impact map: helper/template/four_tuple → "
                "affected TestCaseEntity.TestId strings."
            ),
            "warning": (
                "This is a regression-test selector, NOT enforcement. Run the "
                "listed cases manually or via CI when a helper changes. Map errs "
                "toward false positives (case listed but not actually affected) "
                "for safety — a missed case is unsafe, an extra case is just noise."
            ),
            "case_id_format": "TestCaseEntity.TestId (string)",
            "case_resolution_strategy": (
                "helper → used_by templates → (project, context) → all cases in "
                "that project. Project-level granularity (not case-level) because "
                "TestCaseEntity.TestStepComplete is NL text, not structured."
            ),
            "helper_count": len(helpers_out),
            "template_count": len(templates_out),
            "four_tuple_count": len(four_tuples_out),
            "project_count": len(project_name_to_id),
            "testcase_count": len(testcase_records),
            "capability_learned_count": len(cap_records),
            "data_source_status": {
                "capability_learned": "ok" if cap_records else "empty_or_failed",
                "projects": "ok" if project_records else "empty_or_failed",
                "testcases": "ok" if testcase_records else "empty_or_failed",
            },
        },
    }


def write_test_impact_map(output_path: Optional[Path] = None) -> Path:
    """Generate the test impact map and write it to a JSON file.

    Called once at MCP startup, immediately after :func:`write_helper_manifest`.
    The file is overwritten on each startup so it always reflects the current
    DB + template state. Write failures are logged but never block startup
    (the map is dev-time documentation only — runtime path is unaffected).

    Args:
        output_path: Optional path. Defaults to
            ``<repo_root>/test_impact_map.json`` (the MCP project root, three
            levels up from this module — same directory as helper_manifest.json).

    Returns:
        The path where the map was written (even on failure, for log clarity).
    """
    if output_path is None:
        # Repo root = three levels up from src/mcp_server/manifest/test_impact_map.py
        # → manifest → mcp_server → src → repo_root
        output_path = Path(__file__).parent.parent.parent.parent / "test_impact_map.json"

    try:
        impact_map = generate_test_impact_map()
        output_path.write_text(
            json.dumps(impact_map, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        meta = impact_map["_metadata"]
        logger.info(
            f"P8: test_impact_map.json written to {output_path} "
            f"({meta['helper_count']} helpers, "
            f"{meta['template_count']} templates, "
            f"{meta['four_tuple_count']} four_tuples, "
            f"{meta['testcase_count']} testcases, "
            f"{meta['capability_learned_count']} cap_records)"
        )
    except Exception as e:
        logger.warning(f"P8: failed to write test_impact_map.json: {e}")
        # Never block MCP startup on map write failure — it is dev-time
        # documentation only. Runtime path is unaffected.
    return output_path
