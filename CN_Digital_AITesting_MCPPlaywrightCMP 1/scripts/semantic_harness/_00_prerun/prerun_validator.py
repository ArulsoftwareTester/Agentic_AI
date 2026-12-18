"""Harness Pre-Run Checklist validator.

Auto-generates a per-project checklist from the template and validates
environment readiness before the pipeline runs. NON-BLOCKING: missing
items are WARNING, not errors. The pipeline continues regardless.

Checklist location: notes/{project}/harness_prerun_checklist.json
Template location:  scripts/semantic_harness/_00_prerun/prerun_checklist.template.json

Validation categories:
  - env_vars:   checks os.environ for each required variable
  - services:   HTTP GET health check to each service URL (2s timeout)
  - playwright: checks if the ``playwright`` package is importable
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

TEMPLATE_FILENAME = "prerun_checklist.template.json"
CHECKLIST_FILENAME = "harness_prerun_checklist.json"

# HTTP health-check timeout (seconds). Short so the pipeline doesn't stall
# on an unresponsive service.
_HEALTH_CHECK_TIMEOUT = 2


def _template_path() -> Path:
    """Resolve the template path relative to this module file."""
    return Path(__file__).parent / TEMPLATE_FILENAME


def _checklist_path(notes_dir: str, project: str) -> Path:
    """Resolve the per-project checklist path.

    Returns: ``{notes_dir}/{project}/harness_prerun_checklist.json``
    """
    return Path(notes_dir) / project / CHECKLIST_FILENAME


def _auto_generate_checklist(notes_dir: str, project: str) -> Path:
    """Auto-generate a per-project checklist from the template.

    Copies the template JSON, sets the ``project`` field to the given
    project name, and writes it to ``notes/{project}/harness_prerun_checklist.json``.
    Creates the parent directory if it does not exist.

    Returns the path to the generated checklist file.
    """
    checklist_path = _checklist_path(notes_dir, project)
    checklist_path.parent.mkdir(parents=True, exist_ok=True)

    template_path = _template_path()
    if template_path.exists():
        try:
            data = json.loads(template_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}
    else:
        data = {}

    # Stamp the project name so the operator knows which project this
    # checklist belongs to (auto-generated, not hand-edited).
    data["project"] = project

    checklist_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return checklist_path


def _check_env_var(name: str, required: bool) -> Dict[str, Any]:
    """Check if an environment variable is set in ``os.environ``.

    Does NOT read the value (some env vars are secrets — e.g. passwords,
    DB connection strings). Only reports whether it is set.
    """
    if os.environ.get(name, ""):
        return {
            "name": name,
            "category": "env_var",
            "status": "ok",
            "detail": f"set ({len(os.environ[name])} chars)",
        }
    status = "missing" if required else "ok"
    suffix = " (required)" if required else " (optional)"
    return {
        "name": name,
        "category": "env_var",
        "status": status,
        "detail": "not set" + suffix,
    }


def _check_service(
    name: str, url: str, health_check: str, required: bool
) -> Dict[str, Any]:
    """HTTP GET health check to a service URL.

    Uses urllib (stdlib only — no requests dependency). 2s timeout so
    an unresponsive service doesn't stall the pipeline. Any HTTP 2xx/3xx
    response is considered healthy; connection errors / 4xx / 5xx are
    ``unreachable``.
    """
    if not url:
        return {
            "name": name,
            "category": "service",
            "status": "missing",
            "detail": "no url configured",
        }
    full_url = url.rstrip("/") + health_check
    try:
        req = urllib.request.Request(full_url, method="GET")
        with urllib.request.urlopen(req, timeout=_HEALTH_CHECK_TIMEOUT) as resp:
            status_code = resp.getcode()
        if 200 <= status_code < 400:
            return {
                "name": name,
                "category": "service",
                "status": "ok",
                "detail": f"{full_url} -> HTTP {status_code}",
            }
        return {
            "name": name,
            "category": "service",
            "status": "unreachable",
            "detail": f"{full_url} -> HTTP {status_code}",
        }
    except Exception as exc:  # noqa: BLE001 — network errors are expected
        # Truncate long error messages (e.g. full connection retry traces)
        detail = f"{full_url} -> {type(exc).__name__}: {exc}"
        return {
            "name": name,
            "category": "service",
            "status": "unreachable",
            "detail": detail[:200],
        }


def _check_playwright() -> Dict[str, Any]:
    """Check if ``playwright`` is importable.

    Uses a lazy import inside try/except so a missing package does not
    crash the validator. This mirrors the ``PLAYWRIGHT_AVAILABLE``
    pattern used in ``_12_runtime_probe/census_probe.py``.
    """
    try:
        import playwright  # noqa: F401 — importability check only

        return {
            "name": "playwright",
            "category": "playwright",
            "status": "ok",
            "detail": "importable",
        }
    except ImportError:
        return {
            "name": "playwright",
            "category": "playwright",
            "status": "missing",
            "detail": (
                "not installed. Install with: "
                "pip install playwright && playwright install chromium"
            ),
        }


def validate_prerun_checklist(notes_dir: str, project: str) -> Dict[str, Any]:
    """Validate the pre-run checklist for a project.

    If ``notes/{project}/harness_prerun_checklist.json`` does not exist,
    it is auto-generated from the template (so the operator knows what to
    configure). Then each item is validated:

      - ``env_vars``:  each var checked against ``os.environ``
      - ``services``:  HTTP GET health check to each URL (2s timeout)
      - ``playwright``: importability check

    All errors (network, missing files, JSON parse) are handled gracefully —
    the function never raises. A missing/unreadable checklist produces a
    single ``missing`` item.

    Returns:
        ``{"items": [{"name", "category", "status", "detail"}],
           "all_ok": bool}``

        ``status`` is one of ``"ok"`` | ``"missing"`` | ``"unreachable"``.
        ``all_ok`` is True only if every item has ``status == "ok"``.
    """
    checklist_path = _checklist_path(notes_dir, project)

    # Auto-generate from template if missing
    if not checklist_path.exists():
        try:
            _auto_generate_checklist(notes_dir, project)
        except Exception:  # noqa: BLE001 — generation must not crash caller
            pass

    if not checklist_path.exists():
        return {
            "items": [
                {
                    "name": "checklist_file",
                    "category": "config",
                    "status": "missing",
                    "detail": (
                        f"Could not generate checklist at {checklist_path}"
                    ),
                }
            ],
            "all_ok": False,
        }

    # Load checklist JSON
    try:
        data = json.loads(checklist_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return {
            "items": [
                {
                    "name": "checklist_file",
                    "category": "config",
                    "status": "missing",
                    "detail": f"Failed to parse {checklist_path}: {exc}",
                }
            ],
            "all_ok": False,
        }

    items: List[Dict[str, Any]] = []

    # ── Validate env vars ────────────────────────────────────────────────
    env_vars = data.get("env_vars", {})
    if isinstance(env_vars, dict):
        for var_name, var_info in env_vars.items():
            if not isinstance(var_info, dict):
                continue
            required = bool(var_info.get("required", False))
            items.append(_check_env_var(var_name, required))

    # ── Validate services ────────────────────────────────────────────────
    services = data.get("services", {})
    if isinstance(services, dict):
        for svc_name, svc_info in services.items():
            if not isinstance(svc_info, dict):
                continue
            url = svc_info.get("url", "")
            health_check = svc_info.get("health_check", "/")
            required = bool(svc_info.get("required", False))
            items.append(_check_service(svc_name, url, health_check, required))

    # ── Validate playwright ─────────────────────────────────────────────
    playwright_cfg = data.get("playwright", {})
    if isinstance(playwright_cfg, dict) and playwright_cfg.get("required", False):
        items.append(_check_playwright())

    all_ok = all(item.get("status") == "ok" for item in items)
    return {"items": items, "all_ok": all_ok}
