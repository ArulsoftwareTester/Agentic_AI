"""Route-to-menu extractor — auto-generate ROUTE_TO_MENU from frontend source.

Per Task 3.5 (ROUTE_TO_MENU auto-generation, M6 fix):
Replaces the hard-coded ``ROUTE_TO_MENU`` dict in ``nav_menu_config.py`` with
a source-driven approach that combines route paths from ``routes.config.tsx``
with menu labels from ``Layout.tsx``.

The extractor REUSES the existing parsing functions from ``fe_probe``:
  - ``fe_probe.parse_routes_config()`` — extracts route paths + page names
  - ``fe_probe.parse_layout_menu()`` — extracts nav menu labels + hierarchy

Output: ``notes/{project}/harness/route_to_menu.json``
  A list of entries, each with:
    - ``route_path``: URL path from routes.config.tsx (e.g. "/library")
    - ``menu_label``: visible nav menu label from Layout.tsx (e.g. "Test Case Library")
    - ``url``: same as route_path (the URL the browser navigates to)
    - ``page_name``: PascalCase component name from routes.config.tsx (e.g. "Library")

The downstream ``nav_menu_config.load_route_to_menu()`` reads this JSON and
builds a ``{page_name: menu_label}`` dict, falling back to the hard-coded
``ROUTE_TO_MENU`` for entries the extractor could not resolve (e.g. routes
with block comments that the regex parser skips).

Usage (CLI):
    python -m semantic_harness._30_probe.route_menu_extractor \\
        --project testing_coworker

    # Explicit frontend root (overrides project config):
    python -m semantic_harness._30_probe.route_menu_extractor \\
        --project testing_coworker \\
        --frontend-root /path/to/CN_Digital_AITesting_MCPPlaywrightWeb
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# REUSE existing parsing functions — do NOT duplicate route parsing logic.
from semantic_harness._10_source_probe.fe_probe import (
    parse_layout_menu,
    parse_routes_config,
)

logger = logging.getLogger(__name__)

# CMP repo root: scripts/semantic_harness/_30_probe/route_menu_extractor.py
#   parents[0] = _30_probe
#   parents[1] = semantic_harness
#   parents[2] = scripts
#   parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (CMP repo root)
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Default relative paths within a frontend project.
_DEFAULT_ROUTES_REL = Path("src") / "routes" / "routes.config.tsx"
_DEFAULT_LAYOUT_REL = Path("src") / "components" / "Layout" / "Layout.tsx"


def extract_route_to_menu(
    routes_config_path: Path,
    layout_path: Path,
) -> List[Dict[str, str]]:
    """Extract route-to-menu mapping from frontend source files.

    Combines route paths (from ``routes.config.tsx``) with menu labels (from
    ``Layout.tsx``) by matching the menu item ``key`` to the route path
    segment (``route.path.lstrip("/")``). This matching mirrors the logic in
    ``fe_probe.mark_routes_in_menu``.

    Dropdown parent entries (e.g. "Docs") are excluded — they are hover
    triggers, not navigable pages, so they have no route and no page name.

    Args:
        routes_config_path: Path to ``routes.config.tsx``.
        layout_path: Path to ``Layout.tsx``.

    Returns:
        List of dicts, each with keys ``route_path``, ``menu_label``,
        ``url``, ``page_name``. Entries where the route was not found by the
        parser (e.g. block comments before ``path:``) have ``page_name``
        set to an empty string — consumers should treat empty page_name as
        "unresolved" and fall back to the hard-coded ROUTE_TO_MENU.
    """
    # 1. Parse routes — REUSE fe_probe.parse_routes_config()
    routes, _component_imports = parse_routes_config(routes_config_path)
    logger.info(
        "Parsed %d routes from %s", len(routes), routes_config_path.name
    )

    # 2. Parse menu items — REUSE fe_probe.parse_layout_menu()
    menu_items = parse_layout_menu(layout_path)
    logger.info(
        "Parsed %d menu items from %s", len(menu_items), layout_path.name
    )

    # 3. Build route lookup: path_key (path without leading "/") -> RouteEntry
    #    The index route has path "/" → path_key "" (won't match any menu key).
    #    The "/home" route → path_key "home" → matches menu key "home".
    route_by_key: Dict[str, Any] = {}
    for route in routes:
        path_key = route.path.lstrip("/")
        # First match wins — index "/" maps to "" which no menu key uses,
        # so "/home" is the effective match for the "home" menu key.
        if path_key and path_key not in route_by_key:
            route_by_key[path_key] = route

    # 4. Identify dropdown parent keys — these are hover triggers, not pages.
    #    A key is a dropdown parent if another menu item references it as
    #    parent_key.
    parent_keys = {
        mi["parent_key"] for mi in menu_items if mi.get("parent_key")
    }

    # 5. Build entries: one per leaf menu item, matched to its route.
    entries: List[Dict[str, str]] = []
    for mi in menu_items:
        key = mi.get("key", "")
        label = mi.get("label", "")

        # Skip dropdown parent entries (e.g. "Docs") — not navigable pages.
        if key in parent_keys:
            continue

        route = route_by_key.get(key)
        if route is not None:
            route_path = route.path
            page_name = route.page_name
        else:
            # Route not found by parser (e.g. block comments before path:).
            # Infer route_path from the menu key; page_name stays empty so
            # the consumer falls back to the hard-coded ROUTE_TO_MENU.
            route_path = f"/{key}" if key else "/"
            page_name = ""

        entries.append({
            "route_path": route_path,
            "menu_label": label,
            "url": route_path,
            "page_name": page_name,
        })

    return entries


def write_route_to_menu(
    entries: List[Dict[str, str]],
    output_path: Path,
    project: str,
    routes_config_path: Path,
    layout_path: Path,
) -> None:
    """Write the route-to-menu list to JSON.

    Wraps the entries in a document with metadata (project, source files,
    timestamp) for traceability.

    Args:
        entries: List of entry dicts from ``extract_route_to_menu``.
        output_path: Destination JSON file path. Parent dirs are created.
        project: Project name (for metadata).
        routes_config_path: Source routes file (for metadata).
        layout_path: Source layout file (for metadata).
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "project": project,
        "routes_config": str(routes_config_path),
        "layout_file": str(layout_path),
        "entries": entries,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    output_path.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info("Route-to-menu mapping written to %s", output_path)


def _resolve_source_paths(
    frontend_root: Optional[Path],
    project: str,
) -> tuple[Path, Path]:
    """Resolve routes.config.tsx and Layout.tsx paths.

    If ``frontend_root`` is given, paths are derived from it using the
    default relative layout. Otherwise, the project's ``config.yaml`` is
    loaded via ``ProjectConfig`` to get the configured paths.

    Args:
        frontend_root: Optional frontend repo root (containing src/).
        project: Project name for ProjectConfig fallback.

    Returns:
        (routes_config_path, layout_path) as absolute Paths.
    """
    if frontend_root is not None:
        routes_path = frontend_root / _DEFAULT_ROUTES_REL
        layout_path = frontend_root / _DEFAULT_LAYOUT_REL
        return routes_path, layout_path

    # Fallback: load project config for paths.
    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(project)
    routes_path = config.routes_config_path or (
        config.fe_src_path.parent / _DEFAULT_ROUTES_REL
        if config.fe_src_path else _REPO_ROOT / _DEFAULT_ROUTES_REL
    )
    layout_path = config.layout_path or (
        config.fe_src_path.parent / _DEFAULT_LAYOUT_REL
        if config.fe_src_path else _REPO_ROOT / _DEFAULT_LAYOUT_REL
    )
    return routes_path, layout_path


def _resolve_output_path(project: str) -> Path:
    """Resolve the output JSON path: notes/{project}/harness/route_to_menu.json.

    Uses ProjectConfig.output_dir if available, otherwise falls back to
    ``{repo_root}/notes/{project}/harness/``.
    """
    try:
        from semantic_harness._00_config.project_config import ProjectConfig

        config = ProjectConfig.load(project)
        if config.output_dir:
            return config.output_dir / "route_to_menu.json"
    except (FileNotFoundError, ImportError) as exc:
        logger.debug("ProjectConfig load failed, using default output path: %s", exc)

    return _REPO_ROOT / "notes" / project / "harness" / "route_to_menu.json"


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

def main() -> None:
    """CLI entry point: extract route-to-menu mapping and write JSON."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Auto-generate ROUTE_TO_MENU from routes.config.tsx + Layout.tsx"
    )
    parser.add_argument(
        "--project",
        default="testing_coworker",
        help="Project name (default: testing_coworker)",
    )
    parser.add_argument(
        "--frontend-root",
        default=None,
        help="Frontend repo root (containing src/) to locate routes.config.tsx "
             "and Layout.tsx. If omitted, paths are loaded from project config.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output JSON path (default: notes/{project}/harness/route_to_menu.json)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    frontend_root = Path(args.frontend_root) if args.frontend_root else None
    routes_config_path, layout_path = _resolve_source_paths(
        frontend_root, args.project
    )

    if not routes_config_path.exists():
        logger.error("routes.config.tsx not found at %s", routes_config_path)
        raise SystemExit(1)
    if not layout_path.exists():
        logger.error("Layout.tsx not found at %s", layout_path)
        raise SystemExit(1)

    entries = extract_route_to_menu(routes_config_path, layout_path)

    if args.output:
        output_path = Path(args.output)
    else:
        output_path = _resolve_output_path(args.project)

    write_route_to_menu(
        entries, output_path, args.project, routes_config_path, layout_path
    )

    # Print summary
    resolved = sum(1 for e in entries if e["page_name"])
    unresolved = len(entries) - resolved
    print(f"\n=== Route-to-Menu Extraction Summary for {args.project} ===")
    print(f"  Routes config: {routes_config_path}")
    print(f"  Layout:        {layout_path}")
    print(f"  Total entries: {len(entries)}")
    print(f"  Resolved:      {resolved} (page_name known)")
    print(f"  Unresolved:     {unresolved} (page_name empty — fallback to hardcoded)")
    print(f"  Output:        {output_path}")


if __name__ == "__main__":
    main()
