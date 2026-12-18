"""Ontology validator — Phase 2 Task 8.

Validates ontology consistency against runtime census data (test_points.json).
The runtime census is the ground truth of what is actually visible in the
running application; the ontology is the structural model of what *should*
exist. This module bridges the two: it walks every ontology entry and
checks that the runtime census has evidence for it.

SubTasks (per spec harness-business-driven-pipeline §8):
  8.1 — Validate every ontology entity has >=1 page in census.
        Mapping entity -> page(s) is built from cross_object_flows
        (parent_entity/child_entity -> parent_page/child_page) and
        core_flows (entity -> pages). An entity is a gap when none of
        its mapped pages appear in the census.
  8.2 — Validate every core_flow has a detectable UI element in census.
        For flows with a ui_selector, the button label is extracted from
        the selector text and matched against census test_point labels
        on the flow's pages. For legacy flows without ui_selector, the
        check degrades to "at least one test_point exists on a flow page".
  8.3 — Validate every cross_object_flow has a navigable path.
        Both parent_page and child_page must be non-empty AND appear in
        the census page set. Foreign-key detections with empty pages are
        always gaps (no UI surface to navigate).
  8.4 — Output ontology_gap_report.json on validation failure.
        Written to <output_dir>/ontology_gap_report.json. Contains the
        full OntologyValidationResult (valid flag + gaps + summary).
  8.5 — Unit tests with valid + invalid ontology cases (see
        tests/semantic_harness/test_ontology_validator.py).

Empty-census handling: when test_points.json has 0 entries (runtime_census
was skipped or login failed), the validator logs a WARNING and reports
every ontology entry as a gap with detail note "census empty". This keeps
the pipeline functional while making the gap visible to operators.

Usage (CLI):
    python -m semantic_harness._05_ontology.ontology_validator \\
        --project testing_coworker
"""
from __future__ import annotations

import argparse
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._05_ontology.ontology_manager import load_ontology

logger = logging.getLogger(__name__)


# ── Public data models ───────────────────────────────────────────────────────


@dataclass
class OntologyValidationResult:
    """Result of validating an ontology against runtime census data.

    Attributes:
        valid: True when no gaps were detected (ontology is consistent with
            the runtime census). False when one or more gaps exist.
        gaps: List of gap entries. Each entry has the shape
            ``{"type": <gap_type>, "detail": <str>, "ontology_entry": <dict>}``
            where gap_type is one of:
              - ``entity_no_page``     (SubTask 8.1)
              - ``core_flow_no_ui``    (SubTask 8.2)
              - ``cross_object_no_path`` (SubTask 8.3)
        summary: Aggregate counts for quick operator scanning. Always
            contains ``total_gaps`` plus per-type counts and census totals.
    """
    valid: bool
    gaps: List[Dict[str, Any]] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)


# Gap type constants (SubTask 8.1/8.2/8.3).
GAP_ENTITY_NO_PAGE = "entity_no_page"
GAP_CORE_FLOW_NO_UI = "core_flow_no_ui"
GAP_CROSS_OBJECT_NO_PATH = "cross_object_no_path"

# Note attached to every gap when the runtime census is empty (SubTask 8.4).
EMPTY_CENSUS_NOTE = "census empty"


# ── Census loading ───────────────────────────────────────────────────────────


def _load_census(output_dir: Path) -> Dict[str, Any]:
    """Load test_points.json from <output_dir>.

    Returns a dict with at least ``test_points`` (list) and
    ``total_test_points`` (int). Returns an empty-census dict when the
    file is missing, unreadable, or malformed. The caller decides how to
    handle an empty census (SubTask 8.4 — flag all entries as gaps).

    Args:
        output_dir: ProjectConfig.output_dir (e.g.,
            ``notes/testing_coworker/harness``).

    Returns:
        Census dict. Always has ``test_points`` (list) and
        ``total_test_points`` (int) keys.
    """
    empty: Dict[str, Any] = {
        "project": "",
        "test_points": [],
        "total_test_points": 0,
        "skipped": True,
        "skip_reason": "file_missing",
    }
    if not output_dir:
        return empty

    census_path = output_dir / "test_points.json"
    if not census_path.exists():
        logger.debug("Census file not found: %s", census_path)
        return empty

    try:
        raw = json.loads(census_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Census file unreadable at %s: %s", census_path, exc)
        return empty

    if not isinstance(raw, dict):
        logger.warning(
            "Census file %s is not a JSON object (got %s) — treating as empty",
            census_path, type(raw).__name__,
        )
        return empty

    # Normalize: ensure test_points is always a list.
    if not isinstance(raw.get("test_points"), list):
        raw["test_points"] = []
    raw.setdefault("total_test_points", len(raw["test_points"]))
    return raw


def _census_pages(census: Dict[str, Any]) -> Set[str]:
    """Return the set of distinct page names with at least one test_point."""
    pages: Set[str] = set()
    for tp in census.get("test_points", []):
        if not isinstance(tp, dict):
            continue
        page = tp.get("page")
        if isinstance(page, str) and page:
            pages.add(page)
    return pages


def _is_census_empty(census: Dict[str, Any]) -> bool:
    """True when the census has zero test_points (runtime probe did not run)."""
    return len(census.get("test_points", [])) == 0


# ── Entity -> page mapping (SubTask 8.1) ─────────────────────────────────────


def _build_entity_to_pages_mapping(ontology: Any) -> Dict[str, Set[str]]:
    """Build a mapping from entity name -> set of page names.

    Sources (in priority order):
      1. cross_object_flows: parent_entity -> parent_page, child_entity -> child_page
      2. core_flows: flow.entity -> flow.pages

    Empty/blank pages are skipped. Returns a dict where every entity
    referenced in cross_object_flows or core_flows has an entry (possibly
    an empty set when all mapped pages are blank).
    """
    mapping: Dict[str, Set[str]] = {}

    def _add(entity: Optional[str], page: Optional[str]) -> None:
        if not entity:
            return
        mapping.setdefault(entity, set())
        if isinstance(page, str) and page:
            mapping[entity].add(page)

    for flow in getattr(ontology, "cross_object_flows", []) or []:
        _add(getattr(flow, "parent_entity", None), getattr(flow, "parent_page", None))
        _add(getattr(flow, "child_entity", None), getattr(flow, "child_page", None))

    for flow in getattr(ontology, "core_flows", []) or []:
        entity = getattr(flow, "entity", None)
        if entity:
            for page in (getattr(flow, "pages", None) or []):
                _add(entity, page)

    return mapping


# ── UI selector matching (SubTask 8.2) ───────────────────────────────────────


def _extract_label_from_ui_selector(ui_selector: str) -> str:
    """Extract the human-readable button label from a ui_selector string.

    ui_selectors in the ontology come in two forms (see
    ``testing_coworker.ontology.yaml`` for examples):
      - Simple label: ``"Add Account"``, ``"+ Add Page"``, ``"Search"``
      - JSX snippet: ``"} onClick={...}>Add Account"``

    For JSX snippets, the visible button text is the substring after the
    last ``>``. For simple labels, the entire string is the label.
    """
    if not ui_selector:
        return ""
    if ">" in ui_selector:
        return ui_selector.rsplit(">", 1)[-1].strip()
    return ui_selector.strip()


def _ui_selector_matches(ui_selector: str, label: str) -> bool:
    """Check if a census test_point label matches the flow's ui_selector.

    Matching is case-insensitive and uses bidirectional substring
    containment (``label ⊂ selector_text`` OR ``selector_text ⊂ label``)
    so that:
      - ui_selector ``"+ Add Page"`` matches label ``"Add Page"``
      - ui_selector ``"} onClick={...}>Search"`` matches label ``"Search"``
      - ui_selector ``"Edit"`` matches label ``"Edit Multiplier"``
    """
    if not ui_selector or not label:
        return False
    target = _extract_label_from_ui_selector(ui_selector).lower()
    if not target:
        return False
    label_lower = label.lower()
    return target in label_lower or label_lower in target


# ── Core validation logic (pure function — testable without disk I/O) ────────


def _strip_page_suffix(name: str) -> str:
    """Normalize a page name for fuzzy page-name matching.

    P-Fix-ValFlowPageNorm (2026-09-13): ontology flow pages may omit the
    ``Page`` suffix that census route names carry ("RfpAnalyzer" vs
    "RfpAnalyzerPage"). Stripping the suffix on both sides lets tier-2 of
    ``_flow_page_matches`` compare normalized forms. Local copy — 05_ontology
    must not depend on the _99_audit layer.
    """
    if not name:
        return ""
    if name.endswith("Page") and len(name) > 4:
        return name[:-4]
    return name


def _flow_page_matches(census_page: str, flow_pages: List[str]) -> bool:
    """True when a census test_point page belongs to a core_flow's pages.

    P-Fix-ValFlowPageNorm (2026-09-13): three matching tiers, most
    specific first:

      1. Exact: ``"RfpAnalyzerPage" == "RfpAnalyzerPage"``
      2. Suffix-normalized: flow page ``"RfpAnalyzer"`` ↔ census page
         ``"RfpAnalyzerPage"`` (via ``_strip_page_suffix`` on both sides)
      3. Containment: flow page ``"Dashboard"`` ⊂ census page
         ``"PipelineDashboardPage"`` (case-insensitive, bidirectional)
    """
    if not census_page or not flow_pages:
        return False
    if census_page in flow_pages:
        return True
    census_norm = _strip_page_suffix(census_page).lower()
    if not census_norm:
        return False
    for fp in flow_pages:
        if not fp:
            continue
        if _strip_page_suffix(fp).lower() == census_norm:
            return True
        fp_lower = fp.lower()
        if fp_lower in census_norm or census_norm in fp_lower:
            return True
    return False



def _validate(
    ontology: Any,
    census: Dict[str, Any],
) -> OntologyValidationResult:
    """Pure validation logic — no disk I/O, no ProjectConfig dependency.

    Args:
        ontology: Ontology pydantic model (from ``load_ontology``).
        census: Census dict (from ``_load_census``).

    Returns:
        OntologyValidationResult with gaps + summary populated.
    """
    gaps: List[Dict[str, Any]] = []
    census_empty = _is_census_empty(census)
    census_page_set = _census_pages(census)
    census_test_points: List[Dict[str, Any]] = list(census.get("test_points", []))

    # ── SubTask 8.1: every entity has >=1 page in census ────────────────
    entity_to_pages = _build_entity_to_pages_mapping(ontology)
    for entity in getattr(ontology, "entity_hierarchy", None).entities or []:
        entity_name = entity.name
        mapped_pages = entity_to_pages.get(entity_name, set())

        # P-Fix-ValSyncedEntity: entities with NO page mapping at all are
        # auto-synced business/DTO entities (Step 1.5i) that declare no UI
        # expectation — e.g. GraphQL input/output types (CreateDealInput,
        # SaveQuoteResult) and summary/status views. Flagging them as
        # "entity_no_page" produced 79 false positives in the 2026-09-13
        # dealforce run: they never map to a page BY CONSTRUCTION, so the
        # census cannot confirm or refute them. The check keeps its value
        # for entities that DO declare pages via flows (mapped below).
        if not mapped_pages and not (getattr(entity, "pages", None) or []):
            logger.debug(
                "Entity '%s' declares no page mapping (auto-synced DTO or "
                "flow-less entity) — entity_no_page check skipped "
                "(P-Fix-ValSyncedEntity)",
                entity_name,
            )
            continue

        if census_empty:
            gaps.append({
                "type": GAP_ENTITY_NO_PAGE,
                "detail": (
                    f"Entity '{entity_name}' has no page in runtime census "
                    f"({EMPTY_CENSUS_NOTE})"
                ),
                "ontology_entry": {
                    "entity": entity_name,
                    "mapped_pages": sorted(mapped_pages),
                },
            })
            continue

        census_pages_for_entity = mapped_pages & census_page_set
        if not census_pages_for_entity:
            gaps.append({
                "type": GAP_ENTITY_NO_PAGE,
                "detail": (
                    f"Entity '{entity_name}' has no page in runtime census "
                    f"(mapped pages: {sorted(mapped_pages) or 'none'})"
                ),
                "ontology_entry": {
                    "entity": entity_name,
                    "mapped_pages": sorted(mapped_pages),
                    "census_pages": sorted(census_page_set),
                },
            })

    # ── SubTask 8.2: every core_flow has a detectable UI element ────────
    for flow in getattr(ontology, "core_flows", []) or []:
        flow_name = flow.name
        flow_pages = list(getattr(flow, "pages", None) or [])
        ui_selector = getattr(flow, "ui_selector", None)

        if census_empty:
            gaps.append({
                "type": GAP_CORE_FLOW_NO_UI,
                "detail": (
                    f"Core flow '{flow_name}' has no detectable UI element "
                    f"in census ({EMPTY_CENSUS_NOTE})"
                ),
                "ontology_entry": {
                    "name": flow_name,
                    "pages": flow_pages,
                    "ui_selector": ui_selector,
                },
            })
            continue

        # Flows with no pages (e.g., Login with pages: []) cannot be
        # validated against census — report as gap.
        if not flow_pages:
            gaps.append({
                "type": GAP_CORE_FLOW_NO_UI,
                "detail": (
                    f"Core flow '{flow_name}' has no pages — cannot detect "
                    f"UI element in census"
                ),
                "ontology_entry": {
                    "name": flow_name,
                    "pages": flow_pages,
                    "ui_selector": ui_selector,
                },
            })
            continue

        # Census test_points on this flow's pages.
        # P-Fix-ValFlowPageNorm: flow pages use entity-suffixed-free names
        # ("RfpAnalyzer", "Dashboard") while census test_points use FE route
        # names ("RfpAnalyzerPage", "PipelineDashboardPage"). Exact ``in``
        # matching missed both, producing 7 core_flow_no_ui gaps of which 2
        # had their ui_selector present in the census. Normalize with
        # _strip_page_suffix + bidirectional containment.
        flow_census_points = [
            tp for tp in census_test_points
            if isinstance(tp, dict) and _flow_page_matches(tp.get("page", ""), flow_pages)
        ]

        if ui_selector:
            # Modern flow: ui_selector text must match some test_point label.
            matched = any(
                _ui_selector_matches(ui_selector, tp.get("label", ""))
                for tp in flow_census_points
                if isinstance(tp, dict)
            )
            if not matched:
                gaps.append({
                    "type": GAP_CORE_FLOW_NO_UI,
                    "detail": (
                        f"Core flow '{flow_name}' ui_selector not found in "
                        f"census on pages {flow_pages}"
                    ),
                    "ontology_entry": {
                        "name": flow_name,
                        "pages": flow_pages,
                        "ui_selector": ui_selector,
                        "census_points_on_flow_pages": len(flow_census_points),
                    },
                })
        else:
            # Legacy flow (no ui_selector): require >=1 test_point on flow pages.
            if not flow_census_points:
                gaps.append({
                    "type": GAP_CORE_FLOW_NO_UI,
                    "detail": (
                        f"Core flow '{flow_name}' (legacy, no ui_selector) "
                        f"has no test_points in census on pages {flow_pages}"
                    ),
                    "ontology_entry": {
                        "name": flow_name,
                        "pages": flow_pages,
                        "ui_selector": ui_selector,
                    },
                })

    # ── SubTask 8.3: every cross_object_flow has a navigable path ───────
    for flow in getattr(ontology, "cross_object_flows", []) or []:
        flow_id = flow.id
        parent_page = getattr(flow, "parent_page", "") or ""
        child_page = getattr(flow, "child_page", "") or ""

        if census_empty:
            gaps.append({
                "type": GAP_CROSS_OBJECT_NO_PATH,
                "detail": (
                    f"Cross-object flow '{flow_id}' has no navigable path "
                    f"in census ({EMPTY_CENSUS_NOTE})"
                ),
                "ontology_entry": {
                    "id": flow_id,
                    "parent_entity": getattr(flow, "parent_entity", ""),
                    "child_entity": getattr(flow, "child_entity", ""),
                    "parent_page": parent_page,
                    "child_page": child_page,
                },
            })
            continue

        if not parent_page or not child_page:
            # P-Fix-ValFkNoPath: FK-derived flows carry NO page info by
            # construction — _detect_foreign_key_relationships sets
            # parent_page=child_page="" because C# FK properties reveal the
            # entity relation, not which FE page renders the child list.
            # Flagging them produced 25 perpetual cross_object_no_path gaps
            # in dealforce that no census refresh can clear. Skip them
            # (debug log) until an FK→page backfill pass exists.
            # R2 (2026-09-17): narrative_journey_confirmed flows get the
            # same skip — their page pairs are human-curated; a left-empty
            # pair is a deliberate decision (e.g. deal_view_to_scorecard_view:
            # ScorecardPage is a dead route pending re-probe, see the flow's
            # detection_detail), not a machine-detectable gap.
            src = getattr(flow, "detection_source", "")
            src_list = src if isinstance(src, list) else [src]
            if ("foreign_key" in src_list
                    or "narrative_journey_confirmed" in src_list):
                logger.debug(
                    "Cross-object flow '%s' (%s-derived) has no page info "
                    "by design — cross_object_no_path check skipped "
                    "(P-Fix-ValFkNoPath / R2 narrative exemption)",
                    flow_id, src,
                )
                continue
            gaps.append({
                "type": GAP_CROSS_OBJECT_NO_PATH,
                "detail": (
                    f"Cross-object flow '{flow_id}' has no parent_page/"
                    f"child_page — cannot navigate (detection_source="
                    f"{getattr(flow, 'detection_source', '')!r})"
                ),
                "ontology_entry": {
                    "id": flow_id,
                    "parent_entity": getattr(flow, "parent_entity", ""),
                    "child_entity": getattr(flow, "child_entity", ""),
                    "parent_page": parent_page,
                    "child_page": child_page,
                    "detection_source": getattr(flow, "detection_source", ""),
                },
            })
            continue

        if parent_page not in census_page_set or child_page not in census_page_set:
            missing = []
            if parent_page not in census_page_set:
                missing.append(f"parent_page='{parent_page}'")
            if child_page not in census_page_set:
                missing.append(f"child_page='{child_page}'")
            gaps.append({
                "type": GAP_CROSS_OBJECT_NO_PATH,
                "detail": (
                    f"Cross-object flow '{flow_id}' pages not in census: "
                    f"{', '.join(missing)}"
                ),
                "ontology_entry": {
                    "id": flow_id,
                    "parent_entity": getattr(flow, "parent_entity", ""),
                    "child_entity": getattr(flow, "child_entity", ""),
                    "parent_page": parent_page,
                    "child_page": child_page,
                    "census_pages": sorted(census_page_set),
                },
            })

    # ── Build summary ───────────────────────────────────────────────────
    summary: Dict[str, Any] = {
        "total_gaps": len(gaps),
        "entity_no_page": sum(1 for g in gaps if g["type"] == GAP_ENTITY_NO_PAGE),
        "core_flow_no_ui": sum(1 for g in gaps if g["type"] == GAP_CORE_FLOW_NO_UI),
        "cross_object_no_path": sum(
            1 for g in gaps if g["type"] == GAP_CROSS_OBJECT_NO_PATH
        ),
        "census_total_test_points": len(census_test_points),
        "census_pages_count": len(census_page_set),
        "census_empty": census_empty,
        "ontology_entity_count": len(
            getattr(ontology, "entity_hierarchy", None).entities or []
        ),
        "ontology_core_flow_count": len(getattr(ontology, "core_flows", []) or []),
        "ontology_cross_object_flow_count": len(
            getattr(ontology, "cross_object_flows", []) or []
        ),
    }

    return OntologyValidationResult(
        valid=(len(gaps) == 0),
        gaps=gaps,
        summary=summary,
    )


# ── Gap report writer (SubTask 8.4) ──────────────────────────────────────────


def _write_gap_report(
    result: OntologyValidationResult,
    output_dir: Path,
) -> Optional[Path]:
    """Write ontology_gap_report.json to <output_dir>.

    The report is only written when validation fails (i.e., gaps exist).
    On success (valid=True), no file is written and None is returned.

    Args:
        result: Validation result to serialize.
        output_dir: ProjectConfig.output_dir.

    Returns:
        Path to the written report, or None when no report was written.
    """
    if result.valid:
        logger.info(
            "[ontology_validator] Ontology valid — no gap report written"
        )
        return None

    if not output_dir:
        logger.warning(
            "[ontology_validator] No output_dir configured — "
            "cannot write ontology_gap_report.json"
        )
        return None

    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "ontology_gap_report.json"
    payload = {
        "valid": result.valid,
        "summary": result.summary,
        "gaps": result.gaps,
    }
    report_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "[ontology_validator] Gap report written to %s (%d gaps)",
        report_path, len(result.gaps),
    )
    return report_path


# ── Public API ───────────────────────────────────────────────────────────────


def validate_ontology(project: str) -> OntologyValidationResult:
    """Validate a project's ontology against its runtime census.

    Loads the ontology YAML (via ``ontology_manager.load_ontology``) and
    the runtime census (``<output_dir>/test_points.json``), runs the three
    SubTask 8.1/8.2/8.3 checks, and writes ``ontology_gap_report.json``
    to ``<output_dir>`` when validation fails.

    Args:
        project: Project name (e.g., ``"testing_coworker"``).

    Returns:
        OntologyValidationResult. When the ontology itself fails to load
        (file absent or schema invalid), a single fatal gap is returned
        with ``type="ontology_load_failure"`` — callers should treat this
        as a hard block (the pipeline cannot proceed without an ontology).
    """
    config = ProjectConfig.load(project)
    output_dir = config.output_dir if config.output_dir else Path()

    ontology = load_ontology(project)
    if ontology is None:
        # Ontology failed to load — return a fatal result. We still write
        # a gap report so operators see the failure mode.
        failure_result = OntologyValidationResult(
            valid=False,
            gaps=[{
                "type": "ontology_load_failure",
                "detail": (
                    f"Ontology YAML for project '{project}' could not be "
                    f"loaded (file absent or schema invalid)"
                ),
                "ontology_entry": {"project": project},
            }],
            summary={
                "total_gaps": 1,
                "ontology_load_failure": 1,
                "census_empty": False,
            },
        )
        _write_gap_report(failure_result, output_dir)
        return failure_result

    census = _load_census(output_dir)
    if _is_census_empty(census):
        logger.warning(
            "[ontology_validator] Runtime census is empty for project '%s' "
            "(skip_reason=%s). All ontology entries will be flagged as gaps.",
            project, census.get("skip_reason", "unknown"),
        )

    result = _validate(ontology, census)
    _write_gap_report(result, output_dir)
    return result


# ── CLI ──────────────────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m semantic_harness._05_ontology.ontology_validator",
        description=(
            "Validate a project's ontology against its runtime census "
            "(test_points.json). Writes ontology_gap_report.json on failure."
        ),
    )
    parser.add_argument(
        "--project",
        required=True,
        help="Project name (e.g., testing_coworker)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable DEBUG-level logging",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point.

    Returns process exit code: 0 when ontology is valid, 1 when gaps exist
    or the ontology failed to load.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    result = validate_ontology(args.project)

    # Print summary to stdout (per spec: print allowed in CLI main).
    print(
        f"Ontology validation for '{args.project}': "
        f"{'VALID' if result.valid else 'INVALID'} "
        f"({result.summary.get('total_gaps', 0)} gaps)"
    )
    if not result.valid:
        for gap in result.gaps[:20]:  # truncate to first 20 for readability
            print(f"  [{gap['type']}] {gap['detail']}")
        if len(result.gaps) > 20:
            print(f"  ... and {len(result.gaps) - 20} more gaps")

    return 0 if result.valid else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
