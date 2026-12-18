"""Shared API builder for the Routing Coverage Visualization endpoint.

Returns a merged payload of:
  - routing_coverage_matrix.json (supported context/action/target_type tuples)
  - routing_coverage_gaps.json   (tuples in cases but missing from templates)

This module is intentionally framework-agnostic — it returns a plain dict
that can be served by:
  - FastAPI (``src.fast_api.playwright_api.py``) on port 8000
  - Starlette (``main.py``) on port 8002 (alongside MCP mounts)

Both endpoints return identical JSON so the frontend can target either.

Spec: harness-alignment-with-script-externalization-and-routing
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _repo_root() -> Path:
    """Return the CMP repo root.

    Computed from this file's location:
      src/mcp_server/routing_coverage/api.py
        -> parent = routing_coverage/
        -> parent.parent = mcp_server/
        -> parent.parent.parent = src/
        -> parent.parent.parent.parent = repo root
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


def _compute_stats(
    matrix: Optional[dict],
    gaps: Optional[list],
) -> Dict[str, Any]:
    """Compute aggregate stats from the routing matrix and gaps list.

    Avoids the frontend having to iterate all entries — the backend does
    it once.

    Stats:
      - total_contexts: number of contexts in matrix (page/modal/table/form)
      - total_actions: total action entries across all contexts
      - total_target_types: total target_type entries across all actions
      - total_gaps: number of gaps
      - error_gaps: gaps with severity="error" (Layer 1/2 — blocking)
      - warn_gaps: gaps with severity="warn" (Layer 3 — non-blocking)
      - coverage_percentage: (1 - error_gaps / total_tuples) * 100
    """
    stats: Dict[str, Any] = {
        "total_contexts": 0,
        "total_actions": 0,
        "total_target_types": 0,
        "total_gaps": 0,
        "error_gaps": 0,
        "warn_gaps": 0,
        "coverage_percentage": 100.0,
    }

    # ── Matrix stats ──────────────────────────────────────────────────
    if matrix and isinstance(matrix, dict):
        stats["total_contexts"] = len(matrix)
        logger.info(
            f"[RoutingCoverageStats] matrix loaded: "
            f"contexts={len(matrix)} ({list(matrix.keys())})"
        )
        for ctx, actions in matrix.items():
            if not isinstance(actions, dict):
                logger.warning(
                    f"[RoutingCoverageStats] context '{ctx}' has non-dict actions: "
                    f"type={type(actions).__name__}, skipping"
                )
                continue
            stats["total_actions"] += len(actions)
            logger.info(
                f"[RoutingCoverageStats]   context='{ctx}': "
                f"actions={len(actions)} ({list(actions.keys())})"
            )
            for act, target_types in actions.items():
                if isinstance(target_types, list):
                    stats["total_target_types"] += len(target_types)
                    logger.info(
                        f"[RoutingCoverageStats]     action='{act}': "
                        f"target_types={len(target_types)} ({target_types})"
                    )
                else:
                    logger.warning(
                        f"[RoutingCoverageStats]     action='{act}': "
                        f"non-list target_types (type={type(target_types).__name__}), skipping"
                    )
        logger.info(
            f"[RoutingCoverageStats] matrix summary: "
            f"total_contexts={stats['total_contexts']}, "
            f"total_actions={stats['total_actions']}, "
            f"total_target_types={stats['total_target_types']}"
        )
    elif matrix is None:
        logger.info("[RoutingCoverageStats] matrix is None, skipping matrix stats")
    elif not isinstance(matrix, dict):
        logger.warning(
            f"[RoutingCoverageStats] matrix is non-dict (type={type(matrix).__name__}), "
            f"skipping matrix stats"
        )
    else:
        logger.info("[RoutingCoverageStats] matrix is empty dict, no matrix stats")

    # ── Gaps stats ────────────────────────────────────────────────────
    gap_list = gaps if (gaps and isinstance(gaps, list)) else []
    if gaps is None:
        logger.info("[RoutingCoverageStats] gaps is None, treating as empty list")
    elif not isinstance(gaps, list):
        logger.warning(
            f"[RoutingCoverageStats] gaps is non-list (type={type(gaps).__name__}), "
            f"treating as empty list"
        )

    stats["total_gaps"] = len(gap_list)
    error_count = sum(1 for g in gap_list if isinstance(g, dict) and g.get("severity") == "error")
    warn_count = sum(1 for g in gap_list if isinstance(g, dict) and g.get("severity") == "warn")
    no_severity_count = len(gap_list) - error_count - warn_count
    stats["error_gaps"] = error_count
    stats["warn_gaps"] = warn_count

    logger.info(
        f"[RoutingCoverageStats] gaps summary: "
        f"total_gaps={len(gap_list)}, "
        f"error_gaps={error_count} (Layer 1/2 blocking), "
        f"warn_gaps={warn_count} (Layer 3 non-blocking), "
        f"no_severity={no_severity_count}"
    )

    # ── Coverage percentage ──────────────────────────────────────────
    # Coverage = (1 - error_gaps / total_tuples) * 100
    # total_tuples = total target_types in matrix (each is a supported tuple)
    # error_gaps are unsupported tuples found in cases
    if stats["total_target_types"] > 0:
        raw_coverage = (1.0 - error_count / stats["total_target_types"]) * 100.0
        stats["coverage_percentage"] = round(max(0.0, raw_coverage), 1)
        logger.info(
            f"[RoutingCoverageStats] coverage computed: "
            f"error_gaps={error_count} / total_target_types={stats['total_target_types']} "
            f"→ raw={raw_coverage:.2f}% → clamped+rounded={stats['coverage_percentage']}%"
        )
    else:
        logger.info(
            f"[RoutingCoverageStats] coverage stays at default 100.0% "
            f"(total_target_types=0, no supported tuples to divide by)"
        )

    logger.info(
        f"[RoutingCoverageStats] final stats: {stats}"
    )
    return stats


def _discover_projects(notes_dir: Path) -> List[str]:
    """Discover all projects that have a harness/ directory with routing files.

    A project is included if it has at least one of:
      - routing_coverage_matrix.json
      - routing_coverage_gaps.json
    """
    projects: List[str] = []
    if not notes_dir.exists():
        return projects
    for proj_dir in sorted(notes_dir.iterdir()):
        if not proj_dir.is_dir():
            continue
        harness_dir = proj_dir / "harness"
        if not harness_dir.is_dir():
            continue
        has_matrix = (harness_dir / "routing_coverage_matrix.json").exists()
        has_gaps = (harness_dir / "routing_coverage_gaps.json").exists()
        if has_matrix or has_gaps:
            projects.append(proj_dir.name)
    return projects


def build_routing_coverage_response(
    project: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the routing coverage response payload for the frontend.

    Args:
        project: Optional project name. If specified, returns data for that
                 project only. If None, scans all projects under notes/ and
                 returns a dict keyed by project name.

    Returns a dict with the following shape::

        {
            "status": "ok" | "partial",
            "project": "testing_coworker" | None,
            "matrix": { ... routing_coverage_matrix.json ... },
            "gaps": [ ... routing_coverage_gaps.json ... ],
            "stats": {
                "total_contexts": N,
                "total_actions": N,
                "total_target_types": N,
                "total_gaps": N,
                "error_gaps": N,
                "warn_gaps": N,
                "coverage_percentage": N.N
            },
            "generated_at": "ISO timestamp",
            "errors": [...]
        }

    When ``project`` is None, returns::

        {
            "status": "ok" | "partial",
            "project": None,
            "projects": {
                "testing_coworker": { ...same shape as above... },
                "oneforma": { ... },
            },
            "generated_at": "ISO timestamp",
            "errors": [...]
        }

    If files are missing or invalid, returns ``status="partial"`` with
    the available data and an ``errors`` list describing what failed.
    """
    repo_root = _repo_root()
    notes_dir = repo_root / "notes"

    _t_start = time.perf_counter()
    logger.info(
        f"[RoutingCoverageAPI] build_routing_coverage_response called: "
        f"project={project!r}, notes_dir={notes_dir}"
    )

    if project is not None:
        logger.info(f"[RoutingCoverageAPI] single-project mode: '{project}'")
        result = _build_single_project_response(notes_dir, project)
        _t_end = time.perf_counter()
        logger.info(
            f"[RoutingCoverageAPI] single-project response built in "
            f"{(_t_end - _t_start) * 1000:.1f}ms (project='{project}')"
        )
        return result

    # Multi-project mode: scan all projects
    logger.info("[RoutingCoverageAPI] multi-project mode: scanning notes/ for routing data")
    _t_discover_start = time.perf_counter()
    discovered = _discover_projects(notes_dir)
    _t_discover_end = time.perf_counter()
    logger.info(
        f"[RoutingCoverageAPI] project discovery took "
        f"{(_t_discover_end - _t_discover_start) * 1000:.1f}ms, "
        f"found {len(discovered)} project(s)"
    )

    errors: List[str] = []
    if not discovered:
        errors.append(
            f"No projects with routing coverage data found under {notes_dir}. "
            "Run the harness pipeline to generate routing_coverage_matrix.json."
        )
        logger.warning(
            f"[RoutingCoverageAPI] no projects with routing coverage data found "
            f"under {notes_dir}"
        )
    else:
        logger.info(
            f"[RoutingCoverageAPI] discovered {len(discovered)} project(s): {discovered}"
        )

    projects_data: Dict[str, Any] = {}
    has_any_errors = False
    for proj in discovered:
        logger.info(f"[RoutingCoverageAPI] processing project '{proj}'...")
        _t_proj_start = time.perf_counter()
        resp = _build_single_project_response(notes_dir, proj)
        _t_proj_end = time.perf_counter()
        if resp["status"] == "partial":
            has_any_errors = True
            logger.warning(
                f"[RoutingCoverageAPI] project '{proj}' returned partial status in "
                f"{(_t_proj_end - _t_proj_start) * 1000:.1f}ms: "
                f"errors={resp.get('errors', [])}"
            )
        else:
            logger.info(
                f"[RoutingCoverageAPI] project '{proj}' OK in "
                f"{(_t_proj_end - _t_proj_start) * 1000:.1f}ms: "
                f"contexts={resp['stats']['total_contexts']}, "
                f"gaps={resp['stats']['total_gaps']}, "
                f"coverage={resp['stats']['coverage_percentage']}%"
            )
        projects_data[proj] = resp
        errors.extend(resp.get("errors", []))

    overall_status = "ok" if not has_any_errors and discovered else "partial"
    _t_end = time.perf_counter()
    logger.info(
        f"[RoutingCoverageAPI] multi-project complete in "
        f"{(_t_end - _t_start) * 1000:.1f}ms: "
        f"status={overall_status}, projects_processed={len(projects_data)}, "
        f"total_errors={len(errors)}"
    )

    return {
        "status": overall_status,
        "project": None,
        "projects": projects_data,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "errors": errors,
    }


def _build_single_project_response(
    notes_dir: Path,
    project: str,
) -> Dict[str, Any]:
    """Build response for a single project.

    Reads routing_coverage_matrix.json and routing_coverage_gaps.json
    from notes/{project}/harness/.
    """
    harness_dir = notes_dir / project / "harness"
    matrix_path = harness_dir / "routing_coverage_matrix.json"
    gaps_path = harness_dir / "routing_coverage_gaps.json"

    _t_start = time.perf_counter()
    logger.info(
        f"[RoutingCoverageAPI] building response for project='{project}': "
        f"harness_dir={harness_dir}"
    )

    errors: List[str] = []

    _t_matrix_start = time.perf_counter()
    matrix_data = _read_json_file(matrix_path, errors, "routing_coverage_matrix.json")
    _t_matrix_end = time.perf_counter()
    if matrix_data is not None:
        logger.info(
            f"[RoutingCoverageAPI] matrix loaded for '{project}' in "
            f"{(_t_matrix_end - _t_matrix_start) * 1000:.1f}ms: "
            f"file_size={matrix_path.stat().st_size} bytes"
        )
    else:
        logger.warning(
            f"[RoutingCoverageAPI] matrix FAILED to load for '{project}' in "
            f"{(_t_matrix_end - _t_matrix_start) * 1000:.1f}ms: "
            f"path={matrix_path}"
        )

    _t_gaps_start = time.perf_counter()
    gaps_data = _read_json_file(gaps_path, errors, "routing_coverage_gaps.json")
    _t_gaps_end = time.perf_counter()
    if gaps_data is not None:
        logger.info(
            f"[RoutingCoverageAPI] gaps loaded for '{project}' in "
            f"{(_t_gaps_end - _t_gaps_start) * 1000:.1f}ms: "
            f"file_size={gaps_path.stat().st_size} bytes, gap_count={len(gaps_data)}"
        )
    else:
        logger.warning(
            f"[RoutingCoverageAPI] gaps FAILED to load for '{project}' in "
            f"{(_t_gaps_end - _t_gaps_start) * 1000:.1f}ms: "
            f"path={gaps_path}"
        )

    _t_stats_start = time.perf_counter()
    stats = _compute_stats(matrix_data, gaps_data)
    _t_stats_end = time.perf_counter()
    logger.info(
        f"[RoutingCoverageAPI] stats computed for '{project}' in "
        f"{(_t_stats_end - _t_stats_start) * 1000:.1f}ms"
    )

    status = "ok" if not errors else "partial"
    _t_end = time.perf_counter()
    logger.info(
        f"[RoutingCoverageAPI] response complete for '{project}' in "
        f"{(_t_end - _t_start) * 1000:.1f}ms: "
        f"status={status}, errors={len(errors)}"
    )

    return {
        "status": status,
        "project": project,
        "matrix": matrix_data or {},
        "gaps": gaps_data or [],
        "stats": stats,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "errors": errors,
    }
