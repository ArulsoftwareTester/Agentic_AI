"""Project overview read-only API — Phase P5.

Served by main.py (Starlette, port 8002) at::

    GET /api2/project-overview?project={slug}&project_id={numeric}

Loads the packaged ``notes/{project}/harness/project_overview.json``
(produced by ``scripts/semantic_harness/_95_project_overview/packager.py``)
and returns it verbatim. Missing package → ``report_found: false`` with an
empty overview — the endpoint NEVER fabricates or computes on the fly.

Framework-agnostic (plain dict) like ``verdict_annotations.api``, so it can
also be mounted from the FastAPI app if ever needed.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

OVERVIEW_FILE_NAME = "project_overview.json"
_SLUG_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def _repo_root() -> Path:
    """CMP repo root (src/mcp_server/project_overview/api.py → parents[3])."""
    return Path(__file__).resolve().parents[3]


def _read_project_configs() -> List[Tuple[str, int]]:
    """(slug, project_id) pairs parsed from _00_config/projects/*/config.yaml.

    Lightweight regex parse (module load must not require PyYAML) — same
    approach as ``verdict_annotations.api``.
    """
    root = _repo_root()
    configs_dir = root / "scripts" / "semantic_harness" / "_00_config" / "projects"
    out: List[Tuple[str, int]] = []
    if not configs_dir.is_dir():
        return out
    id_re = re.compile(r"^project_id:\s*(\d+)\s*$", re.MULTILINE)
    for cfg in sorted(configs_dir.glob("*/config.yaml")):
        try:
            m = id_re.search(cfg.read_text(encoding="utf-8"))
        except OSError:
            continue
        if m:
            out.append((cfg.parent.name, int(m.group(1))))
    return out


def _resolve_project(
    project: Optional[str],
    project_id: Optional[int],
    errors: List[str],
) -> Tuple[Optional[str], Optional[int]]:
    """Normalize (slug, numeric id) — fill the missing side from the
    _00_config project registry."""
    slug = project.strip() if project else ""
    if slug and not _SLUG_RE.match(slug):
        errors.append(f"invalid project slug: {slug!r}")
        return None, None

    if slug and project_id:
        return slug, int(project_id)
    if slug:
        for s, pid in _read_project_configs():
            if s == slug:
                return slug, pid
        errors.append(
            f"no project config found for slug {slug!r} "
            f"(scripts/semantic_harness/_00_config/projects/{slug}/config.yaml)"
        )
        return slug, None
    if project_id:
        for s, pid in _read_project_configs():
            if pid == int(project_id):
                return s, int(project_id)
        errors.append(f"no project config found for project_id={project_id}")
        return None, int(project_id)
    return None, None


def _load_overview(
    slug: Optional[str], errors: List[str]
) -> Tuple[Optional[Path], Optional[dict]]:
    """Load notes/{slug}/harness/project_overview.json. Returns
    (path, payload); (path, None) when missing/unparseable — the caller
    reports ``report_found: false`` and never fabricates."""
    if not slug:
        return None, None
    overview_path = _repo_root() / "notes" / slug / "harness" / OVERVIEW_FILE_NAME
    if not overview_path.exists():
        errors.append(f"overview package not found: {overview_path}")
        return overview_path, None
    try:
        return overview_path, json.loads(
            overview_path.read_text(encoding="utf-8")
        )
    except Exception as e:  # noqa: BLE001 — malformed package = empty state
        errors.append(f"overview package unreadable ({overview_path}): {e}")
        return overview_path, None


def build_project_overview_response(
    project: Optional[str] = None,
    project_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Build the /api2/project-overview payload for one project.

    Response shape::

        {
          "status": "ok" | "partial",
          "project": "dealforce",
          "project_id": 1013446403617202176,
          "report_found": true,
          "report_path": "notes/dealforce/harness/project_overview.json",
          "overview": { ...five overview blocks... },
          "generated_at": "<UTC ISO>",
          "errors": []
        }
    """
    errors: List[str] = []
    slug, resolved_pid = _resolve_project(project, project_id, errors)
    if not slug and not resolved_pid:
        return {
            "status": "error",
            "project": project,
            "project_id": project_id,
            "report_found": False,
            "report_path": None,
            "overview": None,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "errors": errors or ["query parameter 'project' (slug) or "
                                 "'project_id' (numeric) is required"],
        }

    overview_path, overview = _load_overview(slug, errors)
    report_found = overview is not None
    status = "ok" if report_found and not errors else "partial"
    return {
        "status": status,
        "project": slug,
        "project_id": resolved_pid,
        "report_found": report_found,
        "report_path": (
            f"notes/{slug}/harness/{OVERVIEW_FILE_NAME}" if slug else None
        ),
        "overview": overview,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "errors": errors,
    }
