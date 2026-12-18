"""Feedback loop reader — closes L2 rupture A (runtime -> harness feedback).

Reads ``failure_classification_report.json`` produced by the backend
``OrchestratorResultService.WriteFailureClassificationReport`` and exposes
failure patterns to the harness case-generation pipeline, so the next
pipeline run avoids repeated failure modes.

Spec: consistency-e2e-closure v1.2 Phase 6.5 (Task 5 SubTasks 5.1-5.3)

Report file location:
    ``notes/<project>/harness/failure_classification_report.json``

Backend write-side schema (per ``OrchestratorResultService.cs`` — JSON
array, one entry per failed case)::

    [{
        "case_id": "1001",
        "run_guid": "abc-123",
        "failure_category": "EXEC",      # EXEC / ENV / TEST_DATA / HARNESS
        "root_cause": "Step 3 failed: ...",
        "failed_step": 3,
        "error_message": "TimeoutError: ...",
        "run_batch_guid": "batch-xyz",
        "recorded_at": "2026-08-17T..."
    }]

Spec-defined aggregated schema (future producer — also tolerated)::

    [{
        "context": "Library/TestCase form",
        "action": "click Submit button",
        "failure_rate": 0.8
    }]

This reader tolerates both shapes so it stays useful as the producer
side evolves. For backend-shape entries (no ``failure_rate`` field but
has ``failure_category``), we treat each entry as a real failure
(``failure_rate=1.0``) so ``get_high_failure_patterns`` surfaces them.
Field mapping for the avoid warnings:
    - ``context`` falls back to ``failure_category`` then ``<unknown>``
    - ``action`` falls back to ``root_cause`` then ``<unknown>``

Logging contract (spec §5.2):
    All log lines use the ``[harness][feedback-loop]`` prefix so the
    console / log grepper can correlate them. Three log shapes:
      1. ``[harness][feedback-loop] no failure_classification_report.json
         found for project=<name> (first run or all-pass)``
      2. ``[harness][feedback-loop] read failure_classification_report.json:
         path=<path> failure_patterns_count=<N>``
      3. ``[harness][feedback-loop] avoiding pattern: <context>/<action>``

Non-blocking contract (mirrors quarantine_manager / source_probe):
    Missing file, unreadable file, or invalid JSON returns ``[]`` —
    pipeline MUST NOT crash on feedback-loop reader failure. The worst
    case is "no feedback this run" which is identical to the pre-feature
    behavior.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

FEEDBACK_LOOP_LOG_PREFIX = "[harness][feedback-loop]"

# CMP repo root: scripts/semantic_harness/_00_common/feedback_loop_reader.py
#   parents[0] = _00_common
#   parents[1] = semantic_harness
#   parents[2] = scripts
#   parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (CMP repo root)
# Tests monkey-patch this to point at a tmp_path so the auto-detection
# logic can be exercised without touching the real repo (same pattern as
# _30_probe/source_probe.py).
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Default failure_rate threshold for ``get_high_failure_patterns``. A
# pattern is "high failure" if its failure_rate strictly exceeds this
# value. Set to 0.5 so:
#   - Spec test scenario 2 (no rate > 0.5) → no warnings
#   - Spec test scenario 3 (rate = 0.8) → emits warnings
#   - Real backend entries (rate = 1.0 by fallback) → emits warnings
DEFAULT_FAILURE_RATE_THRESHOLD = 0.5


def find_failure_classification_report(
    project: str,
    notes_root: Optional[Path] = None,
) -> Optional[Path]:
    """Locate ``failure_classification_report.json`` for a project.

    Search order:
      1. ``notes/<project>/harness/failure_classification_report.json``
         (canonical — matches WriteFailureClassificationReport path)
      2. ``notes/<project>/failure_classification_report.json``
         (legacy / accidental placement)
      3. (fallback) any ``failure_classification_report.json`` under
         ``notes/<project>/`` (limited depth — first match wins)

    Args:
        project: Project slug (e.g. "testing_coworker").
        notes_root: Optional override for the ``notes/`` directory root.
            Defaults to ``_REPO_ROOT / "notes"``. Tests pass a tmp_path
            to avoid touching the real repo.

    Returns:
        Path to the report file, or ``None`` if not found.
    """
    root = notes_root if notes_root is not None else _REPO_ROOT / "notes"
    if not root.exists():
        return None

    candidates = [
        root / project / "harness" / "failure_classification_report.json",
        root / project / "failure_classification_report.json",
    ]
    for c in candidates:
        if c.exists():
            return c

    # Fallback: recursive search under notes/<project>/
    project_root = root / project
    if project_root.exists():
        for p in project_root.rglob("failure_classification_report.json"):
            return p
    return None


def load_failure_patterns(
    project: str,
    notes_root: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Load failure patterns from ``failure_classification_report.json``.

    Returns a list of failure pattern dicts. Empty list if the file is
    missing or invalid (non-blocking — caller MUST NOT crash on missing
    feedback).

    Tolerates both shapes:
      - JSON array of entries (backend / spec shape)
      - dict with ``patterns`` / ``failure_patterns`` / ``items`` key
        (alternative aggregated shape)
    """
    path = find_failure_classification_report(project, notes_root=notes_root)
    if path is None:
        logger.info(
            "%s no failure_classification_report.json found for project=%s "
            "(first run or all-pass)",
            FEEDBACK_LOOP_LOG_PREFIX,
            project,
        )
        return []

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "%s failed to read %s: %s",
            FEEDBACK_LOOP_LOG_PREFIX,
            path,
            exc,
        )
        return []

    patterns: List[Dict[str, Any]] = []
    if isinstance(data, list):
        patterns = [e for e in data if isinstance(e, dict)]
    elif isinstance(data, dict):
        raw = (
            data.get("patterns")
            or data.get("failure_patterns")
            or data.get("items")
            or []
        )
        if isinstance(raw, list):
            patterns = [e for e in raw if isinstance(e, dict)]

    logger.info(
        "%s read failure_classification_report.json: path=%s "
        "failure_patterns_count=%d",
        FEEDBACK_LOOP_LOG_PREFIX,
        path,
        len(patterns),
    )
    return patterns


def get_high_failure_patterns(
    patterns: List[Dict[str, Any]],
    failure_rate_threshold: float = DEFAULT_FAILURE_RATE_THRESHOLD,
) -> List[Dict[str, Any]]:
    """Filter patterns where the (context, action) failure rate is high.

    A pattern is "high failure" if its failure_rate strictly exceeds
    ``failure_rate_threshold``.

    Failure-rate resolution per pattern (handles both spec & backend shapes):
      1. Explicit ``failure_rate`` / ``rate`` field (numeric) — spec shape.
      2. Backend shape: no explicit rate, but has ``failure_category``.
         Treat each entry as a real failure (rate=1.0) so the avoid
         warning surfaces the failure mode.
      3. Otherwise: rate=0 (won't trigger warnings).

    Args:
        patterns: List of failure pattern dicts from ``load_failure_patterns``.
        failure_rate_threshold: Strictly-greater-than threshold. Defaults
            to 0.5.

    Returns:
        Sub-list of patterns whose failure rate exceeds the threshold.
    """
    high: List[Dict[str, Any]] = []
    for p in patterns:
        rate: float = 0.0
        explicit = p.get("failure_rate")
        if explicit is None:
            explicit = p.get("rate")
        if explicit is not None:
            try:
                rate = float(explicit)
            except (TypeError, ValueError):
                rate = 0.0
        elif p.get("failure_category"):
            # Backend-shape entry: this IS a failure record (rate=1.0)
            # so the avoid warning surfaces the failure mode.
            rate = 1.0
        if rate > failure_rate_threshold:
            high.append(p)
    return high


def emit_avoid_warnings(
    high_failure_patterns: List[Dict[str, Any]],
) -> None:
    """Emit ``[harness][feedback-loop] avoiding pattern`` warnings.

    Each pattern contributes one warning line. Field resolution for the
    warning text (handles both spec & backend shapes):
      - ``context`` ← ``context`` | ``Context`` | ``failure_category`` |
        ``<unknown>``
      - ``action``  ← ``action``  | ``Action``  | ``root_cause`` |
        ``<unknown>``

    Args:
        high_failure_patterns: Output of ``get_high_failure_patterns``.
    """
    for p in high_failure_patterns:
        ctx = (
            p.get("context")
            or p.get("Context")
            or p.get("failure_category")
            or "<unknown>"
        )
        act = (
            p.get("action")
            or p.get("Action")
            or p.get("root_cause")
            or "<unknown>"
        )
        logger.warning(
            "%s avoiding pattern: %s/%s",
            FEEDBACK_LOOP_LOG_PREFIX,
            ctx,
            act,
        )
