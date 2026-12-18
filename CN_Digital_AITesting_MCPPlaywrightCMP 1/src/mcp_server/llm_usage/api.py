"""Shared API builder for the LLM Usage Status endpoint.

Returns a per-call-site LLM usage status payload consumed by the
frontend "LLM Usage" tab (HarnessShowcase.tsx lines 895-1718).

This module is intentionally framework-agnostic — it returns a plain
dict that can be served by:
  - FastAPI (``src.fast_api.playwright_api.py``) on port 8000
  - Starlette (``main.py``) on port 8002 (alongside MCP mounts)

Both endpoints return identical JSON so the frontend can target either.

Spec: integrate-llm-augmentation-into-pipeline Phase 1
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict

from src.mcp_server.llm_usage.tracker import get_tracker

logger = logging.getLogger(__name__)


def build_llm_usage_status_response() -> Dict[str, Any]:
    """Build the LLM usage status response payload for the frontend.

    Reads the current state from the singleton ``LlmUsageTracker`` and
    returns a dict with shape::

        {
            "llm_augmented": false,
            "llm_diagnose": false,
            "pipeline_running": false,
            "call_sites": [ ... ],
            "generated_at": "2026-08-26T..."
        }

    The ``call_sites`` array contains 15 entries (matching the frontend
    LLM_CATEGORIES). Each entry has: id, category, name, status,
    call_count, last_called, cost_estimate, file, purpose.

    The ``generated_at`` field is added here (not in the tracker) because
    the timestamp is a property of the API response, not the tracker
    state — each request gets a fresh timestamp so the frontend can
    show "last refresh" time.
    """
    _t_start = time.perf_counter()
    tracker = get_tracker()
    payload = tracker.get_status()
    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    _t_end = time.perf_counter()
    logger.info(
        "[LlmUsageAPI] build_llm_usage_status_response: "
        "%d call_sites, llm_augmented=%s, llm_diagnose=%s, "
        "pipeline_running=%s, took %.2fms",
        len(payload["call_sites"]),
        payload["llm_augmented"],
        payload["llm_diagnose"],
        payload["pipeline_running"],
        (_t_end - _t_start) * 1000,
    )
    return payload
