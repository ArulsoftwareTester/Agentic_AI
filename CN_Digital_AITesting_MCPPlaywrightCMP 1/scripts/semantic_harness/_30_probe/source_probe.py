"""Source probe — on-demand re-scan of page source for containers.

Used by Executability Contract Gate's A repair tier (Task 3 of the
harness-executability-contract-gate spec). When the audit finds a positional
descriptor (e.g., "first row") but semantic_snapshot lacks the corresponding
container (e.g., table.container), this module re-scans the page's source
code to find the container and update the snapshot.

Design:
  - Page source files are discovered from ``element_registry.json`` (absolute
    ``source_file`` per page) with a fallback to
    ``semantic_layer_bundle/snapshot.json`` (relative ``component_file``
    resolved against the FE src root inferred from element_registry).
  - Container detection reuses the JSX regexes already proven by fe_probe
    (``<Table\\b``, ``<Modal\\b``, ``<Tabs\\b``, ``<Form\\b``).
  - Framework-level selector computation delegates to
    ``snapshot_builder._detect_framework_from_source`` + the
    ``_detect_*_selector`` helpers (single source of truth).
  - The function never raises — it always returns a bool so the audit's
    A-repair tier can treat ``False`` as "container truly missing" and
    escalate to re-probe-queue.

Output file updated: ``notes/{project}/harness/snapshot.json`` (the
project-level framework snapshot consumed downstream by the .gen.yaml
writer and ultimately by the MCP executor's ``__SEMANTIC_SNAPSHOT_JSON__``
injection — see B12 fix).
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Delegate framework-level selector computation to snapshot_builder so we
# have a single source of truth (avoids drift between this re-scan path and
# the main pipeline's snapshot_builder.build_snapshot path).
from semantic_harness._65_dryrun.snapshot_builder import (
    FrameworkDetection,
    _detect_cell_selector,
    _detect_dialog_selector,
    _detect_framework_from_source,
    _detect_header_selector,
    _detect_input_field_selector,
    _detect_item_label_selector,
    _detect_row_selector,
    _detect_tabs_selector,
    detect_component_layout,
)

logger = logging.getLogger(__name__)

# CMP repo root: scripts/semantic_harness/_30_probe/source_probe.py
#   parents[0] = _30_probe
#   parents[1] = semantic_harness
#   parents[2] = scripts
#   parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (CMP repo root)
# Tests monkey-patch this to point at a tmp_path so the auto-detection
# logic can be exercised without touching the real repo.
_REPO_ROOT = Path(__file__).resolve().parents[3]


# container_type → (snapshot_key, jsx_regex)
#   snapshot_key: the key inside snapshot.json["snapshot"] (e.g. "dialog",
#     not "modal" — the snapshot uses framework-agnostic "dialog" for the
#     modal/dialog container, matching snapshot_builder.build_snapshot).
#   jsx_regex: regex to detect the container in page source (.tsx/.jsx).
#     Reuses the same ``\\b`` word-boundary approach as fe_probe's
#     ``_TABLE_OPEN_RE`` / ``_MODAL_OPEN_RE`` so detection stays consistent
#     with the main pipeline scan.
_CONTAINER_MAP: Dict[str, Tuple[str, "re.Pattern[str]"]] = {
    "table": ("table", re.compile(r"<Table\b")),
    "modal": ("dialog", re.compile(r"<Modal\b|<Dialog\b|<Drawer\b|<el-dialog\b|<el-drawer\b")),
    "tab_list": ("tabs", re.compile(r"<Tabs\b|<el-tabs\b|role\s*=\s*['\"]tablist['\"]")),
    "form": ("form", re.compile(r"<Form\b")),
}


def rescan_page_for_container(page: str, container_type: str) -> bool:
    """Re-scan page source for the specified container_type and update semantic_snapshot.json.

    Used by Executability Contract Gate's A repair tier — when audit finds a positional
    descriptor (e.g., "first row") but semantic_snapshot lacks the corresponding container
    (e.g., table.container), this function re-scans the page source code to find the
    container and update the snapshot.

    Args:
        page: Page name (e.g., "Account", "CapabilityInsights")
        container_type: Type of container to scan for. One of:
            - "table" — find table container (selector + container CSS class)
            - "modal" — find modal/dialog container
            - "tab_list" — find tab list container
            - "form" — find form container

    Returns:
        True if container found and semantic_snapshot.json updated.
        False if container not found in page source.

    Idempotent: re-scanning an existing container is a no-op (returns True without changes).
    """
    if container_type not in _CONTAINER_MAP:
        logger.warning(
            "rescan_page_for_container: unknown container_type '%s' "
            "(supported: %s)",
            container_type,
            sorted(_CONTAINER_MAP.keys()),
        )
        return False

    snapshot_key, jsx_re = _CONTAINER_MAP[container_type]

    # Auto-detect project + locate page source files.
    project_info = _locate_page(page)
    if project_info is None:
        logger.warning(
            "rescan_page_for_container: page '%s' not found in any project "
            "notes directory under %s",
            page,
            _REPO_ROOT / "notes",
        )
        return False

    project, notes_dir, snapshot_path, source_files = project_info

    if not source_files:
        logger.warning(
            "rescan_page_for_container: no source files found for page '%s' "
            "(project=%s)",
            page,
            project,
        )
        return False

    # Scan page source for the container JSX marker.
    if not _source_has_container(source_files, jsx_re):
        logger.info(
            "rescan_page_for_container: container '%s' NOT found in page '%s' "
            "source (project=%s, %d file(s) scanned)",
            container_type,
            page,
            project,
            len(source_files),
        )
        return False

    logger.info(
        "rescan_page_for_container: container '%s' found in page '%s' source "
        "(project=%s)",
        container_type,
        page,
        project,
    )

    # Container exists in source — ensure project snapshot has the container.
    return _ensure_snapshot_container(
        snapshot_path, snapshot_key, project, source_files
    )


# ── Page → Project + Source File Discovery ──────────────────────────────────


def _locate_page(
    page: str,
) -> Optional[Tuple[str, Path, Path, List[Path]]]:
    """Find which project a page belongs to + collect its source files.

    Scans ``notes/{project}/harness/`` for the page. Looks at:
      1. ``element_registry.json`` (page → absolute ``source_file`` entries)
      2. ``semantic_layer_bundle/snapshot.json`` (page → relative
         ``component_file`` entries, resolved against the FE src root
         inferred from element_registry)

    Returns:
        ``(project, notes_dir, snapshot_path, source_files)`` or ``None`` if
        the page is not found in any project.
    """
    notes_root = _REPO_ROOT / "notes"
    if not notes_root.exists():
        return None

    for project_dir in sorted(notes_root.iterdir()):
        if not project_dir.is_dir():
            continue
        harness_dir = project_dir / "harness"
        if not harness_dir.is_dir():
            continue

        project = project_dir.name
        snapshot_path = harness_dir / "snapshot.json"
        source_files = _collect_page_source_files(page, harness_dir)
        if source_files:
            return (project, harness_dir, snapshot_path, source_files)

    return None


def _collect_page_source_files(page: str, harness_dir: Path) -> List[Path]:
    """Collect source file paths for a page from harness artifacts.

    Lookup order:
      1. ``element_registry.json`` — entries with ``page == page`` yield
         absolute ``source_file`` paths (most reliable).
      2. ``semantic_layer_bundle/snapshot.json`` — ``component_file``
         entries (relative to FE src root) resolved against the FE src root
         inferred from element_registry's absolute paths.

    The page name may be keyed as ``"Home"`` (element_registry style) or
    ``"HomePage"`` (semantic_layer_bundle style) — both are tried.

    Returns:
        List of existing source file paths (deduplicated, absolute).
    """
    files: List[Path] = []
    seen: set = set()

    # Source 1: element_registry.json (absolute source_file per page).
    registry_path = harness_dir / "element_registry.json"
    registry: List[Dict[str, Any]] = []
    if registry_path.exists():
        try:
            data = json.loads(registry_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                registry = [e for e in data if isinstance(e, dict)]
        except (json.JSONDecodeError, OSError) as exc:
            logger.debug("Failed to read %s: %s", registry_path, exc)

    for elem in registry:
        if elem.get("page") != page:
            continue
        src = elem.get("source_file", "")
        if not src:
            continue
        candidate = Path(src)
        if not candidate.exists():
            continue
        key = str(candidate.resolve())
        if key not in seen:
            seen.add(key)
            files.append(candidate)

    if files:
        return files

    # Source 2: semantic_layer_bundle/snapshot.json (component_file per page).
    # component_file is relative to the FE src root (e.g. "pages/Home/Home.tsx").
    bundle_path = harness_dir / "semantic_layer_bundle" / "snapshot.json"
    if not bundle_path.exists():
        return files

    try:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.debug("Failed to read %s: %s", bundle_path, exc)
        return files

    if not isinstance(bundle, dict):
        return files

    # Page may be keyed as "Home" or "HomePage" — try both.
    page_entry = bundle.get(page)
    if not isinstance(page_entry, dict):
        page_entry = bundle.get(f"{page}Page")
    if not isinstance(page_entry, dict):
        return files

    # Discover FE src root from element_registry source_file paths so we can
    # resolve the relative component_file paths.
    fe_src_root = _infer_fe_src_root(registry)

    for comp in page_entry.get("components", []):
        if not isinstance(comp, dict):
            continue
        rel = comp.get("component_file", "")
        if not rel:
            continue
        resolved = _resolve_relative_component_file(rel, fe_src_root)
        if resolved is None:
            continue
        key = str(resolved.resolve())
        if key not in seen:
            seen.add(key)
            files.append(resolved)

    return files


def _infer_fe_src_root(registry: List[Dict[str, Any]]) -> Optional[Path]:
    """Infer the FE src root from element_registry source_file paths.

    Looks for the ``src`` parent directory of any source_file. Mirrors
    snapshot_builder._infer_fe_src_path but operates on the registry dicts
    already loaded by the caller.

    Returns:
        Path to the FE ``src`` directory, or ``None`` if not inferable.
    """
    for elem in registry:
        src = elem.get("source_file", "")
        if not src:
            continue
        candidate = Path(src)
        for parent in candidate.parents:
            if parent.name == "src":
                return parent
    return None


def _resolve_relative_component_file(
    rel_path: str, fe_src_root: Optional[Path]
) -> Optional[Path]:
    """Resolve a relative component_file path to an absolute file path.

    ``component_file`` in semantic_layer_bundle/snapshot.json is relative to
    the FE src root (e.g. ``"pages/Home/Home.tsx"``). This function resolves
    it against the inferred FE src root.

    Args:
        rel_path: Relative path like ``"pages/Home/Home.tsx"``.
        fe_src_root: Inferred FE src root (from ``_infer_fe_src_root``).

    Returns:
        Absolute Path to the file, or ``None`` if not resolvable / not found.
    """
    if not rel_path:
        return None
    if fe_src_root is not None:
        candidate = fe_src_root / rel_path
        if candidate.exists():
            return candidate
    # Fall back: treat as absolute (rare — only if registry was empty).
    candidate = Path(rel_path)
    if candidate.is_absolute() and candidate.exists():
        return candidate
    return None


# ── Source Scanning ─────────────────────────────────────────────────────────


def _source_has_container(source_files: List[Path], jsx_re: "re.Pattern[str]") -> bool:
    """Return True if any source file contains the container JSX marker.

    Args:
        source_files: List of source file paths to scan.
        jsx_re: Compiled regex to detect the container (e.g. ``<Table\\b``).

    Returns:
        True if the regex matches in any readable source file.
    """
    for src_path in source_files:
        try:
            content = src_path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            logger.debug("Failed to read %s: %s", src_path, exc)
            continue
        if jsx_re.search(content):
            return True
    return False


# ── Snapshot Update ─────────────────────────────────────────────────────────


def _ensure_snapshot_container(
    snapshot_path: Path,
    snapshot_key: str,
    project: str,
    source_files: List[Path],
) -> bool:
    """Ensure the project snapshot has the container for ``snapshot_key``.

    Idempotent: if the snapshot already has ``snapshot[snapshot_key]`` with a
    non-empty ``container`` selector, no write happens and ``True`` is
    returned. Otherwise the container dict is built (via snapshot_builder
    framework detection) and written.

    Args:
        snapshot_path: Path to ``notes/{project}/harness/snapshot.json``.
        snapshot_key: Key inside ``snapshot["snapshot"]`` (e.g. "table",
            "dialog", "tabs", "form").
        project: Project name (for logging).
        source_files: Source files used for framework detection.

    Returns:
        True if the container is present (pre-existing or newly added).
        False if the snapshot could not be loaded or written.
    """
    snapshot_doc = _load_snapshot(snapshot_path)
    if snapshot_doc is None:
        # No snapshot file yet — build a minimal one.
        snapshot_doc = {
            "project": project,
            "snapshot": {},
        }

    inner = snapshot_doc.setdefault("snapshot", {})
    if not isinstance(inner, dict):
        logger.warning(
            "rescan_page_for_container: snapshot['snapshot'] is not a dict "
            "in %s — cannot update",
            snapshot_path,
        )
        return False

    existing = inner.get(snapshot_key)
    if isinstance(existing, dict) and _has_real_container_selector(existing):
        # Idempotent: container already present with a real selector.
        return True

    # Build the container dict using snapshot_builder framework detection.
    container_dict = _build_container_dict(
        snapshot_key, [str(p) for p in source_files]
    )
    if container_dict is None:
        logger.warning(
            "rescan_page_for_container: no builder for snapshot_key '%s' "
            "(project=%s)",
            snapshot_key,
            project,
        )
        return False

    inner[snapshot_key] = container_dict
    snapshot_doc.setdefault("project", project)

    if not _save_snapshot(snapshot_doc, snapshot_path):
        logger.error(
            "rescan_page_for_container: failed to write snapshot to %s",
            snapshot_path,
        )
        return False

    logger.info(
        "rescan_page_for_container: updated snapshot['%s'] in %s",
        snapshot_key,
        snapshot_path,
    )
    return True


def _has_real_container_selector(container_dict: Dict[str, Any]) -> bool:
    """Check if a container dict has a non-placeholder ``container`` selector.

    A "placeholder" is a bare HTML tag (no ``.`` class prefix, no ``[``
    attribute selector) — e.g. ``"table"`` or ``"form"``. Per SOP Step -2,
    bare HTML tags indicate the harness failed to extract the framework
    selector, so they should be treated as "missing" and rebuilt.
    """
    container = container_dict.get("container", "")
    if not isinstance(container, str) or not container.strip():
        return False
    # Real selectors contain a class prefix (".ant-table") or an attribute
    # selector ("[role='dialog']"). Bare HTML tag names ("table", "form")
    # are placeholders.
    return "." in container or "[" in container


def _build_container_dict(
    snapshot_key: str, source_files: List[str]
) -> Optional[Dict[str, Any]]:
    """Build the container dict for ``snapshot_key`` via framework detection.

    Delegates to snapshot_builder's framework detection + selector builders
    so the selectors stay consistent with the main pipeline output.

    Args:
        snapshot_key: One of "table", "dialog", "tabs", "form".
        source_files: Source file paths (strings) for framework detection.

    Returns:
        Container dict (e.g. ``{"container": ".ai-testing-table", ...}``)
        or ``None`` if the snapshot_key is not supported.
    """
    framework = _detect_framework_from_source(source_files)

    if snapshot_key == "table":
        # P2-ComponentLayout (Task 12): detect antd layout quirks (scroll.y
        # split-table, virtual prop, vxe-table integration) and stamp onto
        # the table entry. verify_runtime._locate_cell reads this to
        # short-circuit the empty-headers check.
        return {
            "container": framework.table_class,
            "row": _detect_row_selector(framework),
            "cell": _detect_cell_selector(framework),
            "header": _detect_header_selector(framework),
            "component_layout": detect_component_layout(source_files, "table"),
        }
    if snapshot_key == "dialog":
        return {"container": _detect_dialog_selector(framework)}
    if snapshot_key == "tabs":
        # P2-ComponentLayout: detect wrap={false} on <Tabs> → tabs_no_wrap.
        return {
            "container": _detect_tabs_selector(framework),
            "component_layout": detect_component_layout(source_files, "tab_list"),
        }
    if snapshot_key == "form":
        return {
            "container": framework.form_class,
            "item_label": _detect_item_label_selector(framework),
            "input_field": _detect_input_field_selector(framework),
        }
    return None


def _load_snapshot(snapshot_path: Path) -> Optional[Dict[str, Any]]:
    """Load the project snapshot.json. Returns None if missing or invalid."""
    if not snapshot_path.exists():
        return None
    try:
        data = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.debug("Failed to read %s: %s", snapshot_path, exc)
        return None
    if not isinstance(data, dict):
        return None
    return data


def _save_snapshot(snapshot_doc: Dict[str, Any], snapshot_path: Path) -> bool:
    """Write the snapshot dict to snapshot_path. Returns False on failure.

    spec: harness-business-content-persist-to-db Task 9
    After writing the local snapshot.json, mirror the snapshot into
    ProjectEntity.SemanticSnapshotJson via db_persistence so the MCP
    executor sees the updated selectors on the next read (cross-machine
    visibility). Non-blocking — DB write failure does NOT prevent the
    local snapshot.json from being written. The next harness pipeline
    run will retry the DB write.
    """
    try:
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        snapshot_path.write_text(
            json.dumps(snapshot_doc, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.error("Failed to write snapshot %s: %s", snapshot_path, exc)
        return False

    # Mirror to DB (Task 9) — non-blocking. snapshot_doc shape is
    # {"project": "...", "framework": "...", "snapshot": {...}, ...}
    # (matches finalizer._finalize_snapshot output). We persist the
    # inner ``snapshot`` dict (the same shape stored in .gen.yaml's
    # ``semantic_snapshot`` field), so the executor reads the same
    # structure regardless of source (DB / yaml).
    try:
        from semantic_harness._00_common.db_persistence import (
            upsert_project_semantic_snapshot_to_db,
        )
        upsert_project_semantic_snapshot_to_db(
            snapshot_dict=snapshot_doc.get("snapshot", {}) or {},
            framework_label=snapshot_doc.get("framework", "") or "",
            project_slug=snapshot_doc.get("project", "") or "",
        )
    except Exception as db_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Task9-source_probe] DB mirror of snapshot FAILED "
            "(non-blocking) — path=%s, project=%s, error=%s. Local "
            "snapshot.json is still written; pipeline NOT blocked.",
            snapshot_path, snapshot_doc.get("project", "(unknown)"), db_exc,
        )
    return True


# ── Component Layout Stamping (P2-ComponentLayout, Task 12) ────────────────


# Map container_type → snapshot_key for layout stamping. Mirrors _CONTAINER_MAP
# but only includes container_types that have a `component_layout` field today
# (table + tabs). form/dialog have no layout quirks worth stamping yet.
_LAYOUT_CONTAINER_TYPES: Dict[str, str] = {
    "table": "table",
    "tab_list": "tabs",
}


def stamp_component_layout(page: str, container_type: str) -> bool:
    """Re-scan page source for component-layout quirks and stamp on snapshot.

    P2-ComponentLayout (Task 12): scans the page's ``.tsx``/``.jsx`` source
    files for antd layout patterns (``scroll={{ y: N }}`` on ``<Table>``,
    ``wrap={false}`` on ``<Tabs>``, ``virtual`` prop / ``VxeTable``) and
    writes the detected ``component_layout`` value onto the project's
    ``snapshot.json`` under ``snapshot[snapshot_key].component_layout``.

    Used by the harness audit pipeline (post-snapshot-build) so that
    ``verify_runtime._locate_cell`` can read ``component_layout`` and
    short-circuit to the split-table fast path BEFORE runtime DOM probing
    fails with "Cell not found: column=...".

    Args:
        page: Page name (e.g., "Account", "TestCase Editor"). Used to locate
            the page's source files via ``_locate_page``.
        container_type: One of ``"table"`` or ``"tab_list"``. Selects which
            layout patterns to detect and which snapshot_key to stamp.

    Returns:
        True if a layout was detected and stamped (or already present).
        False if no layout was detected, the page was not found, or the
        snapshot could not be written.

    Idempotency:
        - If ``component_layout`` is already set on the snapshot entry to
          a non-null value, re-scanning is a no-op (returns True without
          overwriting). This lets the audit pipeline call this function
          on every run without churn.
        - If ``component_layout`` is null/missing, the detected value is
          written. If detection returns None (no layout markers), the
          field is set to ``None`` explicitly so re-scans skip it.
    """
    if container_type not in _LAYOUT_CONTAINER_TYPES:
        logger.warning(
            "stamp_component_layout: unknown container_type '%s' "
            "(supported: %s)",
            container_type,
            sorted(_LAYOUT_CONTAINER_TYPES.keys()),
        )
        return False

    snapshot_key = _LAYOUT_CONTAINER_TYPES[container_type]

    project_info = _locate_page(page)
    if project_info is None:
        logger.info(
            "stamp_component_layout: page '%s' not found in any project "
            "notes directory — no layout stamping",
            page,
        )
        return False

    project, notes_dir, snapshot_path, source_files = project_info
    if not source_files:
        logger.info(
            "stamp_component_layout: no source files for page '%s' (project=%s)",
            page,
            project,
        )
        return False

    detected = detect_component_layout(
        [str(p) for p in source_files], container_type
    )
    logger.info(
        "stamp_component_layout: page='%s' project=%s container_type='%s' "
        "detected=%s",
        page,
        project,
        container_type,
        detected,
    )

    snapshot_doc = _load_snapshot(snapshot_path)
    if snapshot_doc is None:
        snapshot_doc = {"project": project, "snapshot": {}}

    inner = snapshot_doc.setdefault("snapshot", {})
    if not isinstance(inner, dict):
        logger.warning(
            "stamp_component_layout: snapshot['snapshot'] is not a dict in %s",
            snapshot_path,
        )
        return False

    entry = inner.get(snapshot_key)
    if not isinstance(entry, dict):
        # Snapshot entry missing — create a minimal one with just the layout.
        # The full container selectors will be filled by _ensure_snapshot_container
        # if/when the audit demands them.
        entry = {}
        inner[snapshot_key] = entry

    # Idempotency: do NOT overwrite an existing non-null component_layout.
    # Re-scanning the same source files should produce the same value, but
    # if a user manually set a different value in snapshot.json, we respect it.
    existing = entry.get("component_layout")
    if existing is not None:
        logger.info(
            "stamp_component_layout: snapshot['%s'].component_layout already "
            "set to '%s' — no-op (idempotent)",
            snapshot_key,
            existing,
        )
        return True

    entry["component_layout"] = detected
    snapshot_doc.setdefault("project", project)

    if not _save_snapshot(snapshot_doc, snapshot_path):
        logger.error(
            "stamp_component_layout: failed to write snapshot to %s",
            snapshot_path,
        )
        return False

    logger.info(
        "stamp_component_layout: stamped component_layout='%s' on "
        "snapshot['%s'] in %s",
        detected,
        snapshot_key,
        snapshot_path,
    )
    return detected is not None
