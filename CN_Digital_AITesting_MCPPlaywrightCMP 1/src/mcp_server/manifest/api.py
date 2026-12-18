"""Shared API builder for the P9 Helper Manifest Visualization endpoint.

Returns a merged payload of:
  - P7 helper_manifest.json (template helper definitions/uses)
  - P8 test_impact_map.json (helper → affected case_ids)

This module is intentionally framework-agnostic — it returns a plain dict
that can be served by:
  - FastAPI (``src.fast_api.playwright_api.py``) on port 8000
  - Starlette (``main.py``) on port 8002 (alongside MCP mounts)

Both endpoints return identical JSON so the frontend can target either.
The frontend currently targets port 8002 via the Starlette route registered
in ``main.py`` (see ``_register_helper_manifest_route``).

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P9 (L558-674)
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _repo_root() -> Path:
    """Return the CMP repo root (where helper_manifest.json lives).

    Computed from this file's location:
      src/mcp_server/manifest/api.py
        → parent = manifest/
        → parent.parent = mcp_server/
        → parent.parent.parent = src/
        → parent.parent.parent.parent = repo root
    """
    return Path(__file__).parent.parent.parent.parent


def _read_json_file(path: Path, errors: List[str], label: str) -> Optional[dict]:
    """Read a JSON file, appending to ``errors`` on failure. Returns None on failure."""
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        errors.append(f"{label} not found at {path}")
    except Exception as e:
        errors.append(f"{label} read failed: {e}")
    return None


def _compute_stats(manifest_data: Optional[dict]) -> Dict[str, int]:
    """Compute aggregate stats from the P7 manifest for quick frontend display.

    Avoids the frontend having to iterate all helpers to count
    shared/orphan/overridden — the backend does it once.

    Note: the P7 manifest does not have a top-level ``templates`` list. Template
    keys are derived from the helpers' ``defined_in`` and ``used_by`` fields,
    which are lists of template_key strings (e.g. ``"oneforma.form"``). We
    collect unique template keys from both fields to compute ``total_templates``.
    """
    stats = {
        "total_helpers": 0,
        "shared_helpers": 0,
        "overridden_helpers": 0,
        "orphan_helpers": 0,
        "total_templates": 0,
        "total_duplicates": 0,
        "total_dead_code": 0,
    }
    if not manifest_data or not isinstance(manifest_data, dict):
        return stats

    helpers = manifest_data.get("helpers", []) or []
    stats["total_helpers"] = len(helpers)
    all_templates: set = set()
    for h in helpers:
        defined_in = h.get("defined_in", []) or []
        used_by = h.get("used_by", []) or []
        # defined_in entries may be strings ("shared_ui_helpers.py.tpl")
        # or dicts ({"file": "...", "line": N}). Normalize for inspection.
        defined_files = [
            d if isinstance(d, str) else d.get("file", "")
            for d in defined_in
        ]
        # Collect template keys for the total_templates count.
        for entry in defined_in:
            tk = entry if isinstance(entry, str) else entry.get("file", "")
            if tk:
                all_templates.add(tk)
        for entry in used_by:
            tk = entry if isinstance(entry, str) else entry.get("file", "")
            if tk:
                all_templates.add(tk)
        is_shared = any("shared_ui_helpers" in f for f in defined_files)
        is_overridden = is_shared and len(defined_files) > 1
        is_orphan = len(used_by) == 0
        if is_shared:
            stats["shared_helpers"] += 1
        if is_overridden:
            stats["overridden_helpers"] += 1
        if is_orphan:
            stats["orphan_helpers"] += 1
    stats["total_templates"] = len(all_templates)
    stats["total_duplicates"] = len(manifest_data.get("duplicates", []) or [])
    stats["total_dead_code"] = len(manifest_data.get("dead_code", []) or [])
    return stats


def build_helper_manifest_response() -> Dict[str, Any]:
    """Build the merged P7+P8 response payload for the HelperManifest page.

    Returns a dict with the following shape::

        {
            "status": "ok" | "partial",
            "manifest": { ... P7 helper_manifest.json content ... },
            "impact_map": { ... P8 test_impact_map.json content ... },
            "stats": {
                "total_helpers": N,
                "shared_helpers": N,
                "overridden_helpers": N,
                "orphan_helpers": N,
                "total_templates": N,
                "total_duplicates": N,
                "total_dead_code": N
            },
            "generated_at": "ISO timestamp",
            "errors": [...]  # populated when status="partial"
        }

    If either file is missing or invalid, returns ``status="partial"`` with
    the available data and an ``errors`` list describing what failed.
    """
    repo_root = _repo_root()
    manifest_path = repo_root / "helper_manifest.json"
    impact_path = repo_root / "test_impact_map.json"

    errors: List[str] = []
    manifest_data = _read_json_file(manifest_path, errors, "helper_manifest.json")
    impact_data = _read_json_file(impact_path, errors, "test_impact_map.json")
    stats = _compute_stats(manifest_data)

    return {
        "status": "ok" if not errors else "partial",
        "manifest": manifest_data or {},
        "impact_map": impact_data or {},
        "stats": stats,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "errors": errors,
    }
