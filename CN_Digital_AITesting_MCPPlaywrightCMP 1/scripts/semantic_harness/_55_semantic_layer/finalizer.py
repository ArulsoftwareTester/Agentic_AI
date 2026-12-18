"""Semantic layer finalizer — Stage 6.5 (Phase 2 Task 4).

Finalizes the semantic layer as a FINITE SET before case generation. Per spec
Phase 2: intent_hints + snapshot + templates must be finalized BEFORE case
generation so downstream stages consume a stable pre-built set rather than
building artifacts reactively during case execution.

This stage consolidates two pieces of logic that previously ran AFTER case
generation:
  - snapshot_builder.build_snapshot() — moved from dry_run_engine (Stage 9).
    Previously snapshot was built inline during dry_run; now it is built once
    here and written to ``snapshot.json``. dry_run_engine reads the pre-built
    file (Task 6).
  - template extension logic — moved from template_extender (Stage 9.5).
    Previously template extensions were generated reactively from dry_run
    gaps; now they are generated proactively for every supported pattern that
    has a matching source handler, finalizing ``template_extensions/`` as a
    finite set.

Completeness validation (BLOCKING per spec SubTask 4.4): every page in
``element_registry`` must have intent_hints + snapshot + template. The
page set is sourced from ``element_registry`` (route names) — the SAME
source as the manifest — so gap-check names always match
``intent_hints.json`` keys. On failure, raises
:class:`SemanticLayerIncompleteError` and writes
``semantic_layer_gap_report.json`` with structured per-page details.

Outputs (written to ``output_dir``):
  - ``snapshot.json`` — project-level semantic snapshot (framework + selectors)
  - ``template_extensions/`` — proactive per-action builder blocks + manifest
  - ``semantic_layer_manifest.json`` — per-page index of the finite set
  - ``semantic_layer_gap_report.json`` — written only on validation failure
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._65_dryrun.snapshot_builder import (
    SnapshotBuildResult,
    build_and_write_snapshot,
    build_snapshot,
)
from semantic_harness._65_dryrun.template_auto_extender import (
    generate_action_block,
    list_supported_patterns,
)

logger = logging.getLogger(__name__)


# ── Errors ─────────────────────────────────────────────────────────────────

class SemanticLayerIncompleteError(Exception):
    """Raised when the semantic layer is incomplete (BLOCKING per spec §4.4).

    Attributes:
        gap_report_path: Absolute path to the written ``semantic_layer_gap_report.json``.
        total_pages: Total number of pages validated.
        incomplete_pages: Number of pages missing at least one required artifact.
    """

    def __init__(
        self,
        message: str,
        gap_report_path: str,
        total_pages: int,
        incomplete_pages: int,
    ) -> None:
        super().__init__(message)
        self.gap_report_path = gap_report_path
        self.total_pages = total_pages
        self.incomplete_pages = incomplete_pages


# ── Result Models ──────────────────────────────────────────────────────────

@dataclass
class FinalizeResult:
    """Result of :func:`finalize`."""
    project: str
    snapshot_path: str = ""
    snapshot_framework: str = ""
    template_extensions_dir: str = ""
    manifest_path: str = ""
    total_pages: int = 0
    complete_pages: int = 0
    incomplete_pages: int = 0
    template_extensions_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── Snapshot Finalization ──────────────────────────────────────────────────

def _finalize_snapshot(
    element_registry: List[Dict[str, Any]],
    project: str,
    output_dir: Path,
) -> SnapshotBuildResult:
    """Build snapshot once and write to ``snapshot.json`` (moved from dry_run_engine).

    Also writes the legacy ``config/scan_profiles/{project}.gen.yaml`` for MCP
    backward compatibility (MCP's page_template reads the YAML at runtime).

    Args:
        element_registry: Element registry list (Phase 2A).
        project: Project name.
        output_dir: Pipeline output directory.

    Returns:
        SnapshotBuildResult with framework + snapshot dict + output_path set.
    """
    # Build snapshot once (logic relocated from dry_run_engine L491-503)
    result = build_and_write_snapshot(element_registry, project)
    # result.output_path points to the .gen.yaml; also persist snapshot.json
    snapshot_json_path = output_dir / "snapshot.json"
    snapshot_json_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_payload = {
        "project": project,
        "framework": result.framework.label,
        "snapshot": result.snapshot,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "semantic_layer_finalize (Stage 6.5)",
    }
    snapshot_json_path.write_text(
        json.dumps(snapshot_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "Snapshot finalized: framework=%s, elements_scanned=%d, wrote %s (+ %s)",
        result.framework.label, result.elements_used, snapshot_json_path, result.output_path,
    )
    # Attach the snapshot.json path so callers can reference it
    result.output_path = str(snapshot_json_path)
    return result


# ── Template Extension Finalization ────────────────────────────────────────

@dataclass
class TemplateExtensionEntry:
    """One entry in the finalized template_extensions/ directory."""
    action: str
    handler_name: str
    block_file: str
    block_generated: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _finalize_template_extensions(
    handler_logic_entries: List[Dict[str, Any]],
    project: str,
    output_dir: Path,
) -> tuple:
    """Proactively finalize ``template_extensions/`` as a finite set.

    Unlike the deprecated Stage 9.5 ``template_extender`` (which reacted to
    gaps reported by dry_run_engine), this runs BEFORE case generation and
    generates a builder block for every supported pattern that has a matching
    source handler. This makes ``template_extensions/`` a finite, stable set
    that downstream stages (dry_run_engine) consume read-only.

    Args:
        handler_logic_entries: Handler logic entries (Phase 1C) for pattern matching.
        project: Project name.
        output_dir: Pipeline output directory.

    Returns:
        Tuple of (extensions_dir: Path, entries: List[TemplateExtensionEntry]).
    """
    ext_dir = output_dir / "template_extensions"
    ext_dir.mkdir(parents=True, exist_ok=True)

    patterns = list_supported_patterns()
    entries: List[TemplateExtensionEntry] = []
    for pattern in patterns:
        action_name = pattern["action_name"]
        # generate_action_block returns ExtensionResult; we only need the block_code
        gen_result = generate_action_block(action_name, handler_logic_entries)
        if not gen_result.block_generated:
            logger.debug(
                "Template extension skipped for '%s': %s",
                action_name, gen_result.error or "no matching handler",
            )
            continue
        block_file = ext_dir / f"{action_name}_block.py"
        block_file.write_text(gen_result.block_code, encoding="utf-8")
        entries.append(TemplateExtensionEntry(
            action=action_name,
            handler_name=gen_result.handler_name,
            block_file=str(block_file),
            block_generated=True,
        ))

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": project,
        "extensions_count": len(entries),
        "supported_patterns_count": len(patterns),
        "extensions": [e.to_dict() for e in entries],
    }
    (ext_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "Template extensions finalized: %d/%d patterns generated blocks → %s",
        len(entries), len(patterns), ext_dir,
    )
    return ext_dir, entries


# ── Completeness Validation ────────────────────────────────────────────────

def _collect_pages_to_validate(
    element_registry: List[Dict[str, Any]],
    nav_menu_inventory: Dict[str, Any],
    intent_hints: Dict[str, List[Dict[str, Any]]],
) -> List[str]:
    """Collect the page set to validate.

    Source of truth: distinct ``page`` field from ``element_registry``
    (Phase 2A) — the SAME source as the manifest page list (see
    :func:`_build_manifest`). This keeps the gap-check page set
    consistent with the manifest, avoiding the name-mismatch bug where
    ``nav_menu_inventory.dropdown_children`` keys were nav-menu display
    labels (e.g. ``"New Project Online"``) that did not match
    ``intent_hints.json`` keys (route names like ``"NewProjectOnline"``),
    causing pages to be falsely reported as missing intent_hints and
    blocking the pipeline.

    Fallback: if ``element_registry`` has no pages (e.g. Phase 2A
    extraction was skipped or produced no pages), fall back to
    ``intent_hints`` keys so validation still meaningfully checks
    snapshot + template coverage.

    Args:
        element_registry: Element registry list (Phase 2A) — primary
            source of page names (route names).
        nav_menu_inventory: nav_menu_inventory.json dict (reserved for
            backward-compatible signature; no longer used for page
            extraction after the name-mismatch fix).
        intent_hints: intent_hints.json dict (page -> [intents]) —
            fallback when element_registry is empty.

    Returns:
        Sorted list of page names (route names) to validate.
    """
    pages = set(_collect_pages_from_element_registry(element_registry))
    if not pages:
        # Fall back to intent_hints keys when element registry is empty
        # (e.g. Phase 2A extraction was skipped or produced no pages).
        pages = set(intent_hints.keys())
    return sorted(pages)


def _validate_page(
    page: str,
    intent_hints: Dict[str, List[Dict[str, Any]]],
    snapshot_available: bool,
    template_available: bool,
) -> List[str]:
    """Validate one page; return the list of missing artifacts.

    Args:
        page: Page name.
        intent_hints: intent_hints dict.
        snapshot_available: Whether snapshot.json was built (project-level).
        template_available: Whether the template file exists (project-level).

    Returns:
        List of missing artifact names (subset of
        ``{"intent_hints", "snapshot", "template"}``).
    """
    missing: List[str] = []
    page_intents = intent_hints.get(page, [])
    if not page_intents:
        missing.append("intent_hints")
    if not snapshot_available:
        missing.append("snapshot")
    if not template_available:
        missing.append("template")
    return missing


def _suggested_action(missing: List[str]) -> str:
    """Build a human-readable suggested_action for a page's missing artifacts."""
    hints = {
        "intent_hints": "run intent_extractor stage to extract intents for this page",
        "snapshot": "ensure element_registry.json exists so snapshot_builder can run",
        "template": "ensure src/mcp_server/projects/{project}/templates/page_template.py.tpl exists",
    }
    parts = [hints[m] for m in missing if m in hints]
    if not parts:
        return ""
    return "Action needed: " + "; ".join(parts)


def _build_gap_report(
    project: str,
    missing_intent_hints: List[str],
    missing_snapshot: List[str],
    missing_template: List[str],
    incomplete_details: List[Dict[str, Any]],
    total_pages: int,
    complete_pages: int,
) -> Dict[str, Any]:
    """Build the structured gap report dict (spec SubTask 4.4)."""
    incomplete_pages = total_pages - complete_pages
    return {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "missing_intent_hints": missing_intent_hints,
        "missing_snapshot": missing_snapshot,
        "missing_template": missing_template,
        "total_pages": total_pages,
        "complete_pages": complete_pages,
        "incomplete_pages": incomplete_pages,
        "incomplete_details": incomplete_details,
    }


def _write_gap_report(report: Dict[str, Any], output_dir: Path) -> str:
    """Write the gap report to ``semantic_layer_gap_report.json``."""
    path = output_dir / "semantic_layer_gap_report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.error("Semantic layer gap report written to %s", path)
    return str(path)


# ── Manifest ───────────────────────────────────────────────────────────────

def _collect_pages_from_element_registry(
    element_registry: List[Dict[str, Any]],
) -> List[str]:
    """Collect distinct page names from ``element_registry`` entries.

    Source of truth for the manifest page list: distinct values of the
    ``page`` field across all element_registry entries (Phase 2A). This
    reflects the actual pages discovered during element extraction — which
    is more accurate than ``nav_menu_inventory.dropdown_children`` (the
    latter only covers pages reachable from Layout.tsx nav menu and misses
    modal pages, sub-routes, and pages reached via in-app navigation).

    Args:
        element_registry: Element registry list (Phase 2A).

    Returns:
        Sorted list of distinct page names (empty entries skipped).
    """
    pages = {
        entry.get("page", "")
        for entry in element_registry
        if isinstance(entry, dict) and entry.get("page")
    }
    return sorted(pages)


def _build_manifest(
    project: str,
    element_registry: List[Dict[str, Any]],
    intent_hints: Dict[str, List[Dict[str, Any]]],
    snapshot_framework: str,
    snapshot_path: str,
    template_extensions_dir: str,
    template_name: str,
) -> Dict[str, Any]:
    """Build the semantic_layer_manifest.json dict (spec SubTask 4.5).

    Page list source of truth: distinct ``page`` field from
    ``element_registry`` (Phase 2A), NOT ``nav_menu_inventory``. This
    ensures the manifest reflects actual discovered pages (including
    modals, sub-routes, in-app destinations) rather than only
    nav-menu-reachable doc pages.

    Value sources (Phase 2 Task 4 consistency fix):
      - ``total_pages``     ← len(distinct pages in element_registry)
      - ``pages[*].page``   ← distinct page from element_registry
      - ``pages[*].intent_hints_count`` ← len(intent_hints[page]) —
        real statistics from intent_hints.json, NOT zero-filled
      - ``generated_at``    ← current time (UTC ISO), refreshed every
        pipeline run — never cached from a previous run
    """
    pages = _collect_pages_from_element_registry(element_registry)
    page_entries: List[Dict[str, Any]] = []
    for page in pages:
        page_entries.append({
            "page": page,
            "intent_hints_count": len(intent_hints.get(page, [])),
            "snapshot_framework": snapshot_framework,
            "template_name": template_name,
        })
    return {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_path": snapshot_path,
        "snapshot_framework": snapshot_framework,
        "template_extensions_dir": template_extensions_dir,
        "total_pages": len(pages),
        "pages": page_entries,
    }


def _write_manifest(manifest: Dict[str, Any], output_dir: Path) -> str:
    """Write the manifest to ``semantic_layer_manifest.json``."""
    path = output_dir / "semantic_layer_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Semantic layer manifest written to %s", path)
    return str(path)


# ── Top-level Entry ────────────────────────────────────────────────────────

def finalize(
    project: str,
    semantic_layers: Dict[str, Any],
    *,
    require_template: bool = True,
) -> FinalizeResult:
    """Finalize the semantic layer as a finite set before case generation.

    Per spec Phase 2 Task 4: builds snapshot, finalizes template extensions,
    validates per-page completeness, and writes the manifest.

    Args:
        project: Project name (e.g., ``"testing_coworker"``).
        semantic_layers: Dict with the following keys:
            - ``output_dir`` (str | Path): Pipeline output directory.
            - ``nav_menu_inventory`` (dict): nav_menu_inventory.json contents.
            - ``intent_hints`` (dict): page -> [intent] mapping.
            - ``element_registry`` (list): Element registry (Phase 2A).
            - ``handler_logic`` (list): Handler logic entries (Phase 1C).
            - ``template_path`` (str): Path to page_template.py.tpl (for
              existence check + template_name in manifest).
            - ``context`` (str, optional): Execution context. Defaults to "page".
        require_template: Whether the per-page ``page_template.py.tpl``
            artifact is REQUIRED for completeness (spec §4.4 BLOCKING gate).
            App projects have no Playwright template concept (spec
            adapt-appium-to-harness Task 3 / G9): run_pipeline passes False
            for them, which bypasses ONLY the template check — intent_hints
            and snapshot remain BLOCKING. Web callers keep the default True
            (zero behavior change).

    Returns:
        FinalizeResult with paths + page counts.

    Raises:
        SemanticLayerIncompleteError: If any page is missing intent_hints,
            snapshot, or (when require_template=True) template. The gap
            report is written before raising.
    """
    output_dir = Path(semantic_layers["output_dir"])
    nav_menu_inventory = semantic_layers.get("nav_menu_inventory", {}) or {}
    intent_hints = semantic_layers.get("intent_hints", {}) or {}
    element_registry = semantic_layers.get("element_registry", []) or []
    handler_logic_entries = semantic_layers.get("handler_logic", []) or []
    template_path = semantic_layers.get("template_path", "") or ""
    context = semantic_layers.get("context", "page")

    # ── Step 1: Finalize snapshot (moved from dry_run_engine) ───────────────
    snapshot_result = _finalize_snapshot(element_registry, project, output_dir)
    snapshot_available = bool(snapshot_result.snapshot)
    snapshot_framework = snapshot_result.framework.label
    snapshot_path = snapshot_result.output_path

    # ── Step 2: Finalize template extensions (moved from Stage 9.5) ─────────
    ext_dir, ext_entries = _finalize_template_extensions(
        handler_logic_entries, project, output_dir,
    )

    # ── Step 3: Completeness validation (BLOCKING) ──────────────────────────
    template_available = bool(template_path) and Path(template_path).exists()
    # Spec adapt-appium-to-harness Task 3 (G9): app projects have no
    # page_template.py.tpl — when the caller lifts the template requirement,
    # a missing template is EXPECTED (not a gap) and only that check is
    # waived. intent_hints + snapshot checks are untouched.
    if not require_template and not template_available:
        logger.info(
            "mobile page 无模板（预期）— template gate bypassed for project "
            "'%s' (require_template=False); intent_hints + snapshot gates "
            "stay BLOCKING",
            project,
        )
        template_available = True
    template_name = Path(template_path).name if template_path else f"{context}_template.py.tpl"

    pages = _collect_pages_to_validate(element_registry, nav_menu_inventory, intent_hints)

    missing_intent_hints: List[str] = []
    missing_snapshot: List[str] = []
    missing_template: List[str] = []
    incomplete_details: List[Dict[str, Any]] = []
    complete_pages = 0

    for page in pages:
        missing = _validate_page(
            page, intent_hints, snapshot_available, template_available,
        )
        if not missing:
            complete_pages += 1
            continue
        if "intent_hints" in missing:
            missing_intent_hints.append(page)
        if "snapshot" in missing:
            missing_snapshot.append(page)
        if "template" in missing:
            missing_template.append(page)
        incomplete_details.append({
            "page": page,
            "missing": missing,
            "suggested_action": _suggested_action(missing),
        })

    total_pages = len(pages)
    incomplete_pages = total_pages - complete_pages

    # ── Step 4: Write manifest (always — even on failure, for inspection) ───
    # Both the validation `pages` set and the manifest page list are sourced
    # from element_registry (Phase 2A) — they are now consistent by design
    # (name-mismatch fix). See _collect_pages_to_validate + _build_manifest.
    manifest = _build_manifest(
        project=project,
        element_registry=element_registry,
        intent_hints=intent_hints,
        snapshot_framework=snapshot_framework,
        snapshot_path=snapshot_path,
        template_extensions_dir=str(ext_dir),
        template_name=template_name,
    )
    manifest_path = _write_manifest(manifest, output_dir)

    result = FinalizeResult(
        project=project,
        snapshot_path=snapshot_path,
        snapshot_framework=snapshot_framework,
        template_extensions_dir=str(ext_dir),
        manifest_path=manifest_path,
        total_pages=total_pages,
        complete_pages=complete_pages,
        incomplete_pages=incomplete_pages,
        template_extensions_count=len(ext_entries),
    )

    # ── Step 5: Raise on incomplete (BLOCKING per spec §4.4) ────────────────
    if incomplete_pages > 0:
        gap_report = _build_gap_report(
            project=project,
            missing_intent_hints=missing_intent_hints,
            missing_snapshot=missing_snapshot,
            missing_template=missing_template,
            incomplete_details=incomplete_details,
            total_pages=total_pages,
            complete_pages=complete_pages,
        )
        gap_report_path = _write_gap_report(gap_report, output_dir)
        message = (
            f"Semantic layer incomplete for project '{project}': "
            f"{incomplete_pages}/{total_pages} page(s) missing artifacts "
            f"(intent_hints={len(missing_intent_hints)}, "
            f"snapshot={len(missing_snapshot)}, "
            f"template={len(missing_template)}). "
            f"Gap report: {gap_report_path}"
        )
        logger.error(message)
        raise SemanticLayerIncompleteError(
            message,
            gap_report_path=gap_report_path,
            total_pages=total_pages,
            incomplete_pages=incomplete_pages,
        )

    logger.info(
        "Semantic layer finalized for project '%s': %d/%d pages complete, "
        "framework=%s, %d template extensions",
        project, complete_pages, total_pages, snapshot_framework, len(ext_entries),
    )
    return result
