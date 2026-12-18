"""P5 Ontology rebuild — rebuild entity->page mapping from routes.config.tsx.

Tasks 24-27 (P5 Ontology rebuild). The current ontology has 7 entities for 35
routes; this script rebuilds the entity->page mapping by joining:

  1. routes.config.tsx (parsed via ``parse_routes_config`` from fe_probe) ->
     the canonical list of FE routes (path + page_name = component name).
  2. business_flows_raw.json (output of business_flow_probe) -> the 10+ domains
     with their declared entities and pages.

For each domain it then:
  - Maps the domain's declared ``pages`` to actual route pages by matching the
    page name against route ``page_name`` (the React component name, e.g.
    "Library", "Preprocessing").
  - Splits the declared pages into ``valid_pages`` (found in routes) and
    ``missing_pages`` (not found in routes — the "假映射" / fake mappings).
  - Maps each entity in the domain to the domain's ``valid_pages`` (the real
    route pages it lives on).
  - Flags an entity as FAKE when its domain references a page that does not
    exist in routes (reason ``"page_not_found"``) or when the domain declares
    no pages at all (reason ``"no_pages_declared"``).

Output: ``notes/{project}/harness/ontology_rebuilt.json`` with the rebuilt
mapping, unmapped routes (routes no domain claims), fake mappings, and a
summary block.

Usage:
    python -m semantic_harness._30_probe.ontology_rebuilder --project testing_coworker
    # Or run the file directly:
    python CN_Digital_AITesting_MCPPlaywrightCMP/scripts/semantic_harness/_30_probe/ontology_rebuilder.py
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Add scripts/ to sys.path so ``import semantic_harness...`` works whether the
# script is run as a module (``python -m ...``) or as a file.
# File location: <repo>/scripts/semantic_harness/_30_probe/ontology_rebuilder.py
#   parents[0] = _30_probe
#   parents[1] = semantic_harness
#   parents[2] = scripts   <- need this on sys.path
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._10_source_probe.fe_probe import parse_routes_config
from semantic_harness._05_ontology.ontology_manager import load_ontology, save_ontology
from semantic_harness._05_ontology.ontology_schema import RebuilderProjection

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("ontology_rebuilder")


# ── Comment stripping for routes.config.tsx ─────────────────────────────────
# parse_routes_config's route regex requires ``path:`` to appear immediately
# after ``{`` + whitespace. routes.config.tsx has route objects with ``//``
# line comments between ``{`` and ``path:`` (e.g. HelperManifest, OntologyBrowser,
# ProjectHostDetail). Those routes are silently dropped by the regex. Stripping
# comments first lets us reuse parse_routes_config verbatim while recovering
# ALL routes. Safe for this file: its string literals (paths like 'wizard/ontology'
# and import paths like '../pages/Home/Home') contain no ``//`` or ``/*``.
_COMMENT_BLOCK_RE = re.compile(r"/\*[\s\S]*?\*/")
_COMMENT_LINE_RE = re.compile(r"//[^\n]*")


def _strip_comments(content: str) -> str:
    """Strip JS/TS line (``//``) and block (``/* */``) comments."""
    content = _COMMENT_BLOCK_RE.sub("", content)
    content = _COMMENT_LINE_RE.sub("", content)
    return content


def parse_routes_robust(routes_config_path: Path) -> Tuple[List[Any], Dict[str, str]]:
    """Parse routes.config.tsx, stripping comments first.

    Delegates to ``parse_routes_config`` on the comment-stripped content (via a
    temporary file, since that function reads from a Path) so route objects that
    carry inline comments are no longer dropped.
    """
    content = routes_config_path.read_text(encoding="utf-8")
    stripped = _strip_comments(content)
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".tsx", encoding="utf-8", delete=False
    )
    try:
        tmp.write(stripped)
        tmp.close()
        return parse_routes_config(Path(tmp.name))
    finally:
        try:
            Path(tmp.name).unlink()
        except OSError:
            pass


def _load_business_flows(flows_path: Path) -> List[Dict[str, Any]]:
    """Load business_flows_raw.json and return its ``business_flows`` list.

    Args:
        flows_path: path to business_flows_raw.json.

    Returns:
        List of domain dicts (each with domain_id, domain_name, entities,
        pages, ...). Returns an empty list when the file is missing or invalid
        (callers fail-open with a clear error).
    """
    if not flows_path.exists():
        logger.error("business_flows_raw.json not found at %s", flows_path)
        return []
    try:
        data = json.loads(flows_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        logger.error("business_flows_raw.json is not valid JSON: %s", exc)
        return []
    if isinstance(data, dict):
        flows = data.get("business_flows", [])
    elif isinstance(data, list):
        flows = data
    else:
        flows = []
    if not isinstance(flows, list):
        logger.error("business_flows field is not a list in %s", flows_path)
        return []
    return flows


def _build_route_index(routes) -> Dict[str, List[str]]:
    """Build a page_name -> list of route paths index from parsed routes.

    A single page_name (component) may back multiple routes (e.g. "Home" backs
    both "/" and "/home"), so the value is a list.
    """
    index: Dict[str, List[str]] = {}
    for route in routes:
        page_name = getattr(route, "page_name", "") or ""
        path = getattr(route, "path", "") or ""
        if not page_name:
            continue
        index.setdefault(page_name, [])
        if path and path not in index[page_name]:
            index[page_name].append(path)
    return index


def rebuild_ontology(
    routes: List[Any],
    domains: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Rebuild the entity->page mapping and detect fake mappings.

    Args:
        routes: list of RouteEntry (from parse_routes_config) with .path and
            .page_name.
        domains: list of domain dicts from business_flows_raw.json.

    Returns:
        The rebuilt ontology dict (domains, unmapped_routes, fake_mappings,
        summary).
    """
    route_path_by_page = _build_route_index(routes)
    route_page_names: Set[str] = set(route_path_by_page.keys())

    # All page names referenced by any domain (union). A route whose
    # page_name is NOT in this set is "unmapped" (no domain claims it).
    referenced_page_names: Set[str] = set()

    rebuilt_domains: List[Dict[str, Any]] = []
    fake_mappings: List[Dict[str, Any]] = []

    total_entities = 0
    valid_entities = 0
    fake_entities = 0

    for domain in domains:
        domain_id = domain.get("domain_id", "") or ""
        domain_name = domain.get("domain_name", "") or ""
        pages: List[str] = list(domain.get("pages", []) or [])
        entity_names: List[str] = list(domain.get("entities", []) or [])

        referenced_page_names.update(pages)

        valid_pages = [p for p in pages if p in route_page_names]
        missing_pages = [p for p in pages if p not in route_page_names]

        # Route paths for this domain = paths of every route whose page_name
        # is one of this domain's declared pages (the actual route URLs the
        # domain's entities live on).
        route_paths: List[str] = []
        for page in valid_pages:
            for p in route_path_by_page.get(page, []):
                if p and p not in route_paths:
                    route_paths.append(p)
        route_paths.sort()

        # A domain is valid when it declares >=1 page AND every declared page
        # exists in routes. Otherwise it has a broken entity->page mapping.
        domain_valid = (len(pages) > 0) and (len(missing_pages) == 0)

        # Build entity->page mapping for this domain.
        entity_entries: List[Dict[str, Any]] = []
        for entity_name in entity_names:
            total_entities += 1
            entry: Dict[str, Any] = {
                "name": entity_name,
                "mapped_pages": list(valid_pages),
            }
            if domain_valid:
                entry["valid"] = True
                valid_entities += 1
            else:
                entry["valid"] = False
                fake_entities += 1
                if missing_pages:
                    reason = "page_not_found"
                else:
                    reason = "no_pages_declared"
                entry["fake_reason"] = reason
                entry["missing_pages"] = list(missing_pages)
                fake_mappings.append({
                    "domain_id": domain_id,
                    "entity": entity_name,
                    "reason": reason,
                    "missing_pages": list(missing_pages),
                })
            entity_entries.append(entry)

        rebuilt_domains.append({
            "domain_id": domain_id,
            "domain_name": domain_name,
            "entities": entity_entries,
            "pages": list(pages),
            "valid_pages": list(valid_pages),
            "missing_pages": list(missing_pages),
            "route_paths": route_paths,
            "valid": domain_valid,
        })

    # Unmapped routes = routes whose page_name no domain references.
    unmapped_route_paths: List[str] = []
    mapped_route_count = 0
    for route in routes:
        page_name = getattr(route, "page_name", "") or ""
        path = getattr(route, "path", "") or ""
        if page_name in referenced_page_names:
            mapped_route_count += 1
        else:
            if path and path not in unmapped_route_paths:
                unmapped_route_paths.append(path)

    total_routes = len(routes)
    summary = {
        "total_routes": total_routes,
        "mapped_routes": mapped_route_count,
        "unmapped_routes": len(unmapped_route_paths),
        "total_entities": total_entities,
        "valid_entities": valid_entities,
        "fake_entities": fake_entities,
        "total_domains": len(domains),
        "valid_domains": sum(1 for d in rebuilt_domains if d.get("valid")),
    }

    return {
        "domains": rebuilt_domains,
        "unmapped_routes": unmapped_route_paths,
        "fake_mappings": fake_mappings,
        "summary": summary,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rebuild the entity->page ontology mapping from routes.config.tsx."
    )
    parser.add_argument(
        "--project",
        default="testing_coworker",
        help="Project name (default: testing_coworker). Loads routes_config_path "
             "and output_dir from the project's config.yaml.",
    )
    parser.add_argument(
        "--routes-config",
        default=None,
        help="Override path to routes.config.tsx (defaults to ProjectConfig).",
    )
    parser.add_argument(
        "--flows",
        default=None,
        help="Override path to business_flows_raw.json (defaults to "
             "<output_dir>/business_flows_raw.json).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Override output path (defaults to <output_dir>/ontology_rebuilt.json).",
    )
    args = parser.parse_args(argv)

    # Resolve paths from ProjectConfig (allows overrides for standalone use).
    config = ProjectConfig.load(args.project)

    routes_config_path = Path(args.routes_config) if args.routes_config else config.routes_config_path
    if not routes_config_path.exists():
        logger.error("routes.config.tsx not found at %s", routes_config_path)
        return 1

    output_dir = config.output_dir
    flows_path = Path(args.flows) if args.flows else (output_dir / "business_flows_raw.json")
    output_path = Path(args.output) if args.output else (output_dir / "ontology_rebuilt.json")

    # 1. Parse routes.config.tsx -> routes (path + page_name).
    # Use the comment-stripping wrapper so routes with inline comments are
    # not dropped by parse_routes_config's regex.
    routes, _component_imports = parse_routes_robust(routes_config_path)
    logger.info("Parsed %d routes from %s", len(routes), routes_config_path.name)
    if not routes:
        logger.error("No routes parsed from %s — aborting", routes_config_path)
        return 1

    # 2. Load business_flows_raw.json -> domains (entities + pages).
    domains = _load_business_flows(flows_path)
    logger.info("Loaded %d domains from %s", len(domains), flows_path.name)
    if not domains:
        return 1

    # 3. Rebuild entity->page mapping + detect fake mappings.
    rebuilt = rebuild_ontology(routes, domains)

    # 4. Write output.
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(rebuilt, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("Wrote rebuilt ontology to %s", output_path)

    # B4: Project diagnostic fields into ontology.yaml's rebuilder_projection
    # section so consumers read a single source (ontology.yaml) instead of two
    # (ontology.yaml + ontology_rebuilt.json). The JSON file remains debug-only.
    try:
        _ont = load_ontology(args.project, config_dir=str(config.config_dir))
        if _ont is not None:
            _ont.rebuilder_projection = RebuilderProjection(
                fake_mappings=rebuilt.get("fake_mappings", []),
                unmapped_routes=rebuilt.get("unmapped_routes", []),
                domain_route_coverage=rebuilt.get("domain_route_coverage", {}),
                summary=rebuilt.get("summary", {}),
                domains=rebuilt.get("domains", []),
            )
            save_ontology(_ont, config_dir=str(config.config_dir))
            logger.info(
                "[B4] Projected rebuilder diagnostics into ontology.yaml "
                "(fake_mappings=%d, unmapped_routes=%d)",
                len(_ont.rebuilder_projection.fake_mappings),
                len(_ont.rebuilder_projection.unmapped_routes),
            )
        else:
            logger.warning(
                "[B4] ontology.yaml not found for project '%s' — skipping "
                "projection (ontology_rebuilt.json remains the only source)",
                args.project,
            )
    except Exception as exc:
        # Projection failure must NOT block the pipeline — the JSON output is
        # already written. Log and continue so the rebuilder remains usable
        # standalone even when ontology.yaml is missing or corrupt.
        logger.warning("[B4] Failed to project into ontology.yaml: %s", exc)

    # 5. Print summary.
    s = rebuilt["summary"]
    print()
    print("=" * 70)
    print("P5 ONTOLOGY REBUILD SUMMARY")
    print("=" * 70)
    print(f"Total routes:        {s['total_routes']}")
    print(f"Mapped routes:       {s['mapped_routes']}")
    print(f"Unmapped routes:     {s['unmapped_routes']}")
    print(f"Total domains:       {s['total_domains']}")
    print(f"Valid domains:       {s['valid_domains']}")
    print(f"Total entities:      {s['total_entities']}")
    print(f"Valid entities:      {s['valid_entities']}")
    print(f"Fake entities:       {s['fake_entities']}")
    print()
    if rebuilt["unmapped_routes"]:
        print(f"Unmapped route paths ({len(rebuilt['unmapped_routes'])}):")
        for p in rebuilt["unmapped_routes"]:
            print(f"  {p}")
    if rebuilt["fake_mappings"]:
        print()
        print(f"Fake mappings ({len(rebuilt['fake_mappings'])}):")
        for fm in rebuilt["fake_mappings"]:
            missing = fm.get("missing_pages") or []
            print(
                f"  domain={fm['domain_id']} entity={fm['entity']} "
                f"reason={fm['reason']} missing={missing}"
            )
    print()
    print(f"Output: {output_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
