"""merge_to_yaml.py — LMSL P4: Optional export tool (was Merge Job).

LMSL Status:
    With Live Memory Semantic Layer (P1-P3), AuditDomRecordEntity rows are
    read DIRECTLY by SemanticMemory at runtime — no Merge Job needed.

    This script is kept as an OPTIONAL export utility for offline workflows:
        - Export DB rows → {project}.gen.yaml (for git checkin / inspection)
        - Used when DB is not available (offline packaging)
        - Used to version-control semantic snapshots

Usage:
    # Export all rows for "flow" project to flow.gen.yaml
    python scripts/probes/merge_to_yaml.py --project flow

    # Choose source: "db" (default, LMSL) or "yaml" (legacy merge)
    python scripts/probes/merge_to_yaml.py --project flow --source db

    # Export to specific path
    python scripts/probes/merge_to_yaml.py --project flow --output config/scan_profiles/flow.gen.yaml

Reviewed by: Architecture Team · LMSL P4
"""
import argparse
import json
import os
import sys
from pathlib import Path
from src.config.app_config import AppConfig

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:
    _HAS_REQUESTS = False

try:
    import yaml
    _HAS_YAML = True
except ImportError:
    _HAS_YAML = False



def fetch_db_rows(project: str) -> list:
    """Fetch all latest rows per (PageKey, Category) for a project from DB.

    Calls GET /api/auditdom/records?project={project}&latest=true which
    returns deduped rows (one per PageKey+Category, newest by CapturedAt).
    """
    if not _HAS_REQUESTS:
        print("[merge] requests not installed — DB fetch aborted")
        return []
    try:
        resp = requests.get(
            f"{AppConfig.UPLOAD_SERVER_URL}/api/auditdom/records",
            params={"project": project, "latest": "true"},
            timeout=10.0,
        )
        if resp.status_code != 200:
            print(f"[merge] HTTP {resp.status_code} from backend")
            return []
        payload = resp.json()
        # API returns {Tag: 1, Data: [...]} per project convention
        if isinstance(payload, dict) and payload.get("Tag") == 1:
            return payload.get("Data", []) or []
        return payload if isinstance(payload, list) else []
    except Exception as e:
        print(f"[merge] DB fetch error: {e}")
        return []


def rows_to_yaml(rows: list) -> str:
    """Convert DB rows to {project}.gen.yaml format.

    Output structure:
        semantic_snapshot:
          task_edit:        # PageKey
            page: {...}
            table: {...}
            form: {...}
          document_list:
            page: {...}
            table: {...}
    """
    snapshot = {}
    for row in rows:
        page_key = row.get("PageKey") or row.get("page_key")
        category = row.get("Category") or row.get("category")
        snapshot_json = row.get("SnapshotJson") or row.get("snapshot_json") or "{}"
        if not page_key or not category:
            continue
        try:
            payload = json.loads(snapshot_json)
        except Exception:
            continue
        if page_key not in snapshot:
            snapshot[page_key] = {}
        snapshot[page_key][category] = payload

    if not _HAS_YAML:
        # Fallback: emit as JSON (yaml-compatible)
        return json.dumps({"semantic_snapshot": snapshot}, indent=2, ensure_ascii=False)

    return yaml.dump(
        {"semantic_snapshot": snapshot},
        default_flow_style=False,
        sort_keys=True,
        allow_unicode=True,
    )


def export_project(project: str, output_path: str = None) -> str:
    """Export all DB rows for a project to .gen.yaml file.

    Args:
        project: project name (e.g., "flow", "wcx")
        output_path: target file path. Default: config/scan_profiles/{project}.gen.yaml

    Returns:
        Path to written file.
    """
    rows = fetch_db_rows(project)
    print(f"[merge] Fetched {len(rows)} rows for project '{project}'")

    if not rows:
        print(f"[merge] No DB rows found — .gen.yaml not written")
        return None

    yaml_content = rows_to_yaml(rows)

    if output_path is None:
        # Default: config/scan_profiles/{project}.gen.yaml
        repo_root = Path(__file__).resolve().parents[2]
        output_path = repo_root / "config" / "scan_profiles" / f"{project}.gen.yaml"
    else:
        output_path = Path(output_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(yaml_content, encoding="utf-8")
    print(f"[merge] Written: {output_path}")
    return str(output_path)


def main():
    parser = argparse.ArgumentParser(
        description="LMSL P4 — Optional export: DB rows → .gen.yaml"
    )
    parser.add_argument("--project", required=True,
                        help="Project name (e.g., flow, wcx, oneforma)")
    parser.add_argument("--source", choices=["db", "yaml"], default="db",
                        help="Source: 'db' (LMSL, default) or 'yaml' (legacy)")
    parser.add_argument("--output", default=None,
                        help="Output file path (default: config/scan_profiles/{project}.gen.yaml)")
    args = parser.parse_args()

    if args.source == "yaml":
        print("[merge] --source yaml: legacy merge path (probe → yaml) — no DB read needed")
        print("[merge] In LMSL mode, this is a no-op. Use --source db to export from DB.")
        return 0

    path = export_project(args.project, args.output)
    return 0 if path else 1


if __name__ == "__main__":
    sys.exit(main())
