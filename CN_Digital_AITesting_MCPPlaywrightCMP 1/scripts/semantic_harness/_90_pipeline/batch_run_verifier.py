"""Batch run verification loop — closes the "改完必须验证" (fix-then-verify) loop.

Spec: harness-rule-system-for-executor-governance, Requirement: Batch Run 验证闭环
(代码改完 → 跑 batch run → 检查 → 吸收 rule).

This module implements Task 9 of the harness rule system for executor
governance. After an executor template modification (Task 6 / Task 7 class
fixes), :func:`run_batch_verification` runs the full pipeline as a subprocess
and produces two artifacts in the project's harness output directory:

- ``batch_run_result.json`` — current round's pass/fail breakdown with
  per-failure details (case_id, step_no, error_type, error_message).
- ``batch_run_history.jsonl`` — append-only ledger of every round, used to
  compare before/after failure counts and track rule absorption convergence
  (spec: "最多迭代 3 轮", "收敛标准：失败率 ≤ 5% 或新增 rule ≤ 0").

The verifier also invokes the existing ``_analyze_all_failures.py`` script as
a subprocess to classify failures by ``(step_no, error_type)`` — that script
reads the DB-backed ``TestCaseRunHistoryEntity`` PostResult column using the
regex ``Step\\s*(\\d+)\\s*:\\s*(.+?)(?=Step\\s*\\d+\\s*:|$)``. The same
classification is applied locally to the dry-run failures so the result file
is self-contained even when the DB is unreachable.

Usage::

    python -m semantic_harness._90_pipeline.batch_run_verifier --project testing_coworker

Or programmatically::

    from semantic_harness._90_pipeline.batch_run_verifier import run_batch_verification
    result = run_batch_verification(project="testing_coworker", timeout_per_case=120)
"""
from __future__ import annotations

import gc
import json
import logging
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m`.
# parents: [_90_pipeline, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

logger = logging.getLogger(__name__)

# ── Constants ───────────────────────────────────────────────────────────────

# Output file names (written into ProjectConfig.output_dir).
BATCH_RESULT_FILENAME = "batch_run_result.json"
BATCH_HISTORY_FILENAME = "batch_run_history.jsonl"

# Pipeline + failure-analyzer module invocations.
PIPELINE_MODULE = "semantic_harness._90_pipeline.run_pipeline"
ANALYZE_FAILURES_MODULE = "semantic_harness._90_pipeline._analyze_all_failures"

# Default per-case timeout (spec: "每个 case 的 batch run 超时设为 2 分钟").
DEFAULT_TIMEOUT_PER_CASE_SEC = 120

# Safety-net overall subprocess timeout. The pipeline runs many cases; we cap
# the wall-clock at this value so a stuck pipeline never blocks the verifier
# forever. 60 min is generous for the 100-case batch referenced in the spec.
_PIPELINE_OVERALL_TIMEOUT_SEC = 3600

# Regex mirroring _analyze_all_failures.py: extracts "Step2: ..." / "Step 2: ..."
# pairs from a PostResult / error_message string. Used to classify failures
# by (step_no, error_type).
_STEP_REASON_RE = re.compile(
    r"Step\s*(\d+)\s*:\s*(.+?)(?=Step\s*\d+\s*:|$)",
    re.IGNORECASE | re.DOTALL,
)

# ── Performance safeguard defaults (SubTask 5.2 / 5.3 / 5.4) ──────────────
#
# Per spec Phase 5 "Performance safeguard for 2000+ cases": the in-process
# batch executor MUST bound memory (RSS), concurrency, and per-case wall
# time so 2000+ cases don't re-trigger the Trae CN memory leaks / process
# hangs that plagued earlier phases.
#
# All three safeguards are env-configurable so operators can tune them
# without code changes. Defaults are the spec's recommended values:
#   - memory limit: 1 GB (1024 MB) — spec: "if RSS exceeds 1GB"
#   - concurrency: 4 workers — spec: "max 4 parallel"
#   - per-case timeout: 120s (2 min) — spec: "each case 2-minute timeout"
DEFAULT_MEMORY_LIMIT_MB = 1024
DEFAULT_CONCURRENCY = 4
DEFAULT_CASE_TIMEOUT_S = 120

# Tracks whether we've already warned that RSS monitoring is unavailable
# (psutil missing AND resource.getrusage missing). Logged once per process
# so the log doesn't get spammed per-case.
_RSS_UNAVAILABLE_WARNED = False


# ── Performance safeguards (SubTask 5.2 / 5.3 / 5.4) ───────────────────────
#
# These functions implement the spec Phase 5 "Performance safeguard for
# 2000+ cases" requirements for the IN-PROCESS batch case executor
# (``execute_cases_with_safeguards``). The existing subprocess-based
# ``run_batch_verification`` is unchanged — operators who run the full
# pipeline as a subprocess still get the existing overall timeout. The
# new in-process executor is for scale testing (2000+ cases) where
# spawning one subprocess per case is too slow.
#
# The three safeguards:
#   1. Memory monitor (SubTask 5.2): check RSS before each case; if
#      over threshold, pause + gc + resume.
#   2. Bounded concurrency (SubTask 5.3): ThreadPoolExecutor(max_workers
#      =N) so at most N cases run in parallel.
#   3. Per-case timeout (SubTask 5.4): wrap each case with a timeout;
#      on timeout, kill + log + record as failed + continue.


def _get_rss_mb() -> Optional[int]:
    """Return the current process RSS in MB, or None if unavailable.

    Cross-platform: prefers ``psutil`` (cross-platform, accurate) and
    falls back to ``resource.getrusage(RUSAGE_SELF).ru_maxrss`` (Unix
    only). Returns None when neither is available (Windows without
    psutil) — callers log a one-time WARNING and skip the monitor.

    ``ru_maxrss`` is in KB on Linux, bytes on macOS — we normalise to
    MB by dividing by 1024 (Linux convention; on macOS this slightly
    underestimates but is close enough for a threshold check).
    """
    try:
        import psutil  # type: ignore
        return int(psutil.Process().memory_info().rss // (1024 * 1024))
    except ImportError:
        pass
    try:
        import resource  # type: ignore
        # ru_maxrss: KB on Linux, bytes on macOS. We treat it as KB
        # (Linux convention — the most common deployment).
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
    except (ImportError, AttributeError, OSError):
        return None


def _check_memory_threshold(limit_mb: Optional[int] = None) -> bool:
    """Check RSS; if over threshold, pause + gc + resume.

    Returns True when a pause+flush was triggered (RSS over threshold),
    False when RSS is fine. When RSS monitoring is unavailable (no
    psutil AND no resource module), logs a one-time WARNING and returns
    False so the executor continues without monitoring (never blocks).

    Per spec: "if RSS exceeds 1GB, pause + flush + resume" — the pause
    is ``gc.collect()`` + a 500ms sleep to let GC reclaim memory before
    the next case starts.
    """
    global _RSS_UNAVAILABLE_WARNED
    if limit_mb is None:
        limit_mb = int(os.environ.get(
            "BATCH_RUN_MEMORY_LIMIT_MB", DEFAULT_MEMORY_LIMIT_MB,
        ))
    rss = _get_rss_mb()
    if rss is None:
        if not _RSS_UNAVAILABLE_WARNED:
            logger.warning(
                "[batch_run] RSS monitoring unavailable (psutil + "
                "resource both missing) — memory safeguard disabled",
            )
            _RSS_UNAVAILABLE_WARNED = True
        return False
    if rss > limit_mb:
        logger.warning(
            "[batch_run] Memory threshold exceeded (%d MB > %d MB), "
            "pausing + flushing",
            rss, limit_mb,
        )
        gc.collect()
        time.sleep(0.5)  # 500ms — let GC reclaim
        return True
    return False


def _resolve_concurrency(concurrency: Optional[int] = None) -> int:
    """Resolve the effective concurrency (env-configurable).

    Reads ``BATCH_RUN_CONCURRENCY`` (default 4) when ``concurrency`` is
    None. Logs the resolved value once per call so operators can verify
    the bound.
    """
    if concurrency is None:
        concurrency = int(os.environ.get(
            "BATCH_RUN_CONCURRENCY", DEFAULT_CONCURRENCY,
        ))
    if concurrency < 1:
        concurrency = 1
    logger.info("[batch_run] Batch run concurrency bounded to %d workers", concurrency)
    return concurrency


def _resolve_case_timeout(timeout_s: Optional[int] = None) -> int:
    """Resolve the effective per-case timeout (env-configurable).

    Reads ``BATCH_RUN_CASE_TIMEOUT_S`` (default 120s = 2 min per spec)
    when ``timeout_s`` is None.
    """
    if timeout_s is None:
        timeout_s = int(os.environ.get(
            "BATCH_RUN_CASE_TIMEOUT_S", DEFAULT_CASE_TIMEOUT_S,
        ))
    if timeout_s < 1:
        timeout_s = 1
    return timeout_s


def execute_cases_with_safeguards(
    cases: List[Dict[str, Any]],
    case_runner: Callable[[Dict[str, Any]], Dict[str, Any]],
    *,
    concurrency: Optional[int] = None,
    case_timeout_s: Optional[int] = None,
    memory_limit_mb: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Execute cases in-process with memory + concurrency + timeout safeguards.

    Per spec Phase 5 "Performance safeguard for 2000+ cases": the
    in-process executor bounds:
      1. Memory: RSS checked before each case dispatch; if over
         threshold, pause + gc + resume (SubTask 5.2).
      2. Concurrency: ThreadPoolExecutor(max_workers=concurrency) so at
         most N cases run in parallel (SubTask 5.3). Default 4 (env:
         ``BATCH_RUN_CONCURRENCY``).
      3. Per-case timeout: each case's future is awaited with
         ``case_timeout_s`` (default 120s = 2 min per spec; env:
         ``BATCH_RUN_CASE_TIMEOUT_S``). On timeout, the case is
         recorded as failed and the executor continues to the next
         case (SubTask 5.4).

    This is the in-process equivalent of ``run_batch_verification``'s
    subprocess path. The subprocess path runs the FULL pipeline; this
    function runs a single ``case_runner`` callable per case (useful
    for scale testing where the per-case work is in-process — e.g.,
    mock_runner.run_case).

    Args:
        cases: list of case dicts (each passed to ``case_runner``).
            The original ``case_id`` field (or ``"case_<index>"`` when
            absent) is used in result dicts + log messages.
        case_runner: callable taking one case dict and returning a
            result dict. The result dict SHOULD have a ``passed`` field
            (bool); when absent, ``passed`` is inferred from the
            absence of an ``error`` field.
        concurrency: max parallel workers (default: env
            ``BATCH_RUN_CONCURRENCY`` or 4).
        case_timeout_s: per-case timeout in seconds (default: env
            ``BATCH_RUN_CASE_TIMEOUT_S`` or 120).
        memory_limit_mb: RSS threshold in MB (default: env
            ``BATCH_RUN_MEMORY_LIMIT_MB`` or 1024).

    Returns:
        List of result dicts (one per case, in input order). Each
        result has: ``case_id``, ``passed`` (bool), ``timed_out``
        (bool), ``error`` (str|None), and any keys the runner returned.
    """
    n_workers = _resolve_concurrency(concurrency)
    timeout_s = _resolve_case_timeout(case_timeout_s)

    results: List[Dict[str, Any]] = []
    # Sequential submission with bounded pool: submit up to n_workers,
    # drain in submission order with per-case timeout. This bounds
    # parallelism AND ensures no case hangs the batch.
    with ThreadPoolExecutor(max_workers=n_workers) as pool:
        # In-flight futures keyed by index, in submission order.
        in_flight: Dict[int, Any] = {}
        case_iter = enumerate(cases)
        # Track which case dict each future corresponds to (for log
        # messages + result-shape defaults).
        case_by_idx: Dict[int, Dict[str, Any]] = {}

        def _submit_next() -> bool:
            """Submit the next case to the pool. Returns False when no more."""
            try:
                idx, case = next(case_iter)
            except StopIteration:
                return False
            # Memory monitor (SubTask 5.2): check RSS before dispatch.
            # Pauses + flushes if over threshold; never blocks the
            # executor (returns False when monitoring is unavailable).
            _check_memory_threshold(memory_limit_mb)
            case_id = str(case.get("case_id") or f"case_{idx}")
            case_by_idx[idx] = case
            fut = pool.submit(case_runner, case)
            in_flight[idx] = fut
            return True

        # Prime the pool with up to n_workers cases.
        for _ in range(n_workers):
            if not _submit_next():
                break

        # Drain in submission order so results preserve input order.
        next_to_drain = 0
        total = len(cases)
        while in_flight:
            # Find the lowest-indexed in-flight future (FIFO drain so
            # results are appended in input order).
            idx = min(in_flight)
            fut = in_flight.pop(idx)
            case = case_by_idx.get(idx, {})
            case_id = str(case.get("case_id") or f"case_{idx}")
            timed_out = False
            runner_result: Dict[str, Any] = {}
            try:
                runner_result = fut.result(timeout=timeout_s)
            except FuturesTimeoutError:
                timed_out = True
                logger.warning(
                    "[batch_run] Case %s timed out after %ds, "
                    "killing + continuing",
                    case_id, timeout_s,
                )
                # The thread keeps running (Python can't kill threads),
                # but we abandon it + record the case as failed. The
                # ThreadPoolExecutor's atexit handler will reap the
                # thread when the pool shuts down.
                runner_result = {
                    "case_id": case_id,
                    "passed": False,
                    "timed_out": True,
                    "error": f"timeout after {timeout_s}s",
                }
            except Exception as exc:
                # Runner raised — record as failed, continue.
                logger.warning(
                    "[batch_run] Case %s raised: %s", case_id, exc,
                )
                runner_result = {
                    "case_id": case_id,
                    "passed": False,
                    "error": str(exc),
                }
            # Normalise the result shape so callers always see the same
            # keys regardless of what the runner returned.
            result: Dict[str, Any] = {
                "case_id": case_id,
                "passed": bool(runner_result.get("passed", False))
                          if not timed_out else False,
                "timed_out": timed_out,
                "error": runner_result.get("error"),
            }
            # Merge any extra fields the runner returned.
            for k, v in runner_result.items():
                if k not in result:
                    result[k] = v
            results.append(result)
            next_to_drain += 1
            if next_to_drain % 100 == 0:
                logger.info(
                    "[batch_run] progress %d/%d cases drained", next_to_drain, total,
                )
            # Refill the pool with the next case (keeps it saturated).
            _submit_next()
    return results


# ── Public API ──────────────────────────────────────────────────────────────


def run_batch_verification(
    project: str,
    affected_case_ids: Optional[List[str]] = None,
    timeout_per_case: int = DEFAULT_TIMEOUT_PER_CASE_SEC,
) -> Dict[str, Any]:
    """Run one batch verification round for ``project``.

    Executes the pipeline as a subprocess, parses its dry-run results,
    classifies failures by ``(step_no, error_type)``, and writes both
    ``batch_run_result.json`` (this round) and an appended entry to
    ``batch_run_history.jsonl`` (convergence ledger).

    Args:
        project: Project name (e.g. ``"testing_coworker"``).
        affected_case_ids: Optional list of case IDs that were affected by
            the executor fix (used as the "before" failure count baseline
            when no prior history exists). When provided, the pipeline is
            invoked with ``--batch`` to scope the run.
        timeout_per_case: Per-case timeout in seconds (default 120 = 2 min,
            per spec). Forwarded to the pipeline as ``--max-wait-sec`` and
            also bounds the overall subprocess.

    Returns:
        Dict with the round's result. Shape (stable contract)::

            {
                "project": str,
                "round": int,
                "total": int,
                "passed": int,
                "failed": int,
                "failed_cases": [
                    {"case_id": str, "step_no": int|None,
                     "error_type": str, "error_message": str}
                ],
                "failure_classes": {  # grouped by (step_no, error_type)
                    "<step_no>:<error_type>": [{"case_id": str, ...}, ...]
                },
                "analyze_all_failures_output": str,  # stdout from DB script
                "new_rules_absorbed": int,  # failures eliminated vs prev round
                "result_path": str,
                "history_path": str,
                "error": str|None,  # populated if subprocess/parse failed
            }
    """
    output_dir = _resolve_output_dir(project)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Run the pipeline as a subprocess.
    cmd = _build_pipeline_command(
        project=project,
        affected_case_ids=affected_case_ids,
        timeout_per_case=timeout_per_case,
    )
    proc_result = _run_pipeline_subprocess(cmd)

    # 2. Parse the pipeline output (dry_run_report.json + stdout).
    parsed = _parse_pipeline_results(output_dir, proc_result)

    # 3. Classify failures by (step_no, error_type).
    failed_cases = parsed["failed_cases"]
    failure_classes = _classify_failures(failed_cases)

    # 4. Invoke _analyze_all_failures.py for the DB-backed classification view.
    analyze_output = _invoke_analyze_all_failures(project)

    # 5. Compare before/after failure counts against the previous round.
    history = _load_history(output_dir)
    prev_failed = _previous_failed_baseline(history, affected_case_ids)
    new_rules_absorbed = _compute_new_rules_absorbed(prev_failed, parsed["failed"])

    # 6. Write batch_run_result.json.
    round_no = (len(history) + 1) if history else _next_round_from_history(history)
    result_payload: Dict[str, Any] = {
        "project": project,
        "round": round_no,
        "timestamp": _now_iso(),
        "total": parsed["total"],
        "passed": parsed["passed"],
        "failed": parsed["failed"],
        "failed_cases": failed_cases,
        "failure_classes": failure_classes,
        "analyze_all_failures_output": analyze_output,
        "new_rules_absorbed": new_rules_absorbed,
        "pipeline_exit_code": parsed["exit_code"],
    }
    if parsed.get("error"):
        result_payload["error"] = parsed["error"]
    result_path = _write_batch_result(output_dir, result_payload)

    # 7. Append to batch_run_history.jsonl.
    history_entry = {
        "round": round_no,
        "timestamp": result_payload["timestamp"],
        "total": result_payload["total"],
        "passed": result_payload["passed"],
        "failed": result_payload["failed"],
        "new_rules_absorbed": new_rules_absorbed,
    }
    history_path = _append_history(output_dir, history_entry)

    result_payload["result_path"] = str(result_path)
    result_payload["history_path"] = str(history_path)
    logger.info(
        "[batch_run_verifier] round=%s total=%s passed=%s failed=%s "
        "new_rules_absorbed=%s → %s",
        round_no, result_payload["total"], result_payload["passed"],
        result_payload["failed"], new_rules_absorbed, result_path,
    )
    return result_payload


# ── Subprocess construction & execution ──────────────────────────────────────


def _build_pipeline_command(
    project: str,
    affected_case_ids: Optional[List[str]],
    timeout_per_case: int,
) -> List[str]:
    """Build the pipeline invocation command list.

    Maps ``timeout_per_case`` to ``--max-wait-sec`` (the pipeline's per-case
    wait) and scopes the run to ``affected_case_ids`` via ``--batch`` when
    provided. ``--allow-executor-fix`` is always passed so the pipeline may
    apply template fixes in AI-tool context (the env var gate is enforced
    inside the pipeline via :func:`rule_registry.detect_run_context`).
    """
    cmd = [
        sys.executable, "-m", PIPELINE_MODULE,
        "--project", project,
        "--max-wait-sec", str(timeout_per_case),
        "--allow-executor-fix",
    ]
    if affected_case_ids:
        cmd.extend(["--batch", ",".join(affected_case_ids)])
    return cmd


def _run_pipeline_subprocess(
    cmd: List[str],
) -> subprocess.CompletedProcess:
    """Run the pipeline subprocess with a safety-net timeout.

    The per-case timeout is enforced inside the pipeline via ``--max-wait-sec``;
    this overall timeout only guards against a stuck pipeline (e.g. Playwright
    hang). On timeout, a :class:`subprocess.TimeoutExpired` is converted to a
    CompletedProcess with ``returncode=-1`` and the timeout recorded in
    ``stderr`` so callers can distinguish timeouts from normal exits.
    """
    logger.info("[batch_run_verifier] running: %s", " ".join(cmd))
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=_PIPELINE_OVERALL_TIMEOUT_SEC,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.error(
            "[batch_run_verifier] pipeline subprocess timed out after %ss: %s",
            _PIPELINE_OVERALL_TIMEOUT_SEC, exc,
        )
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=-1,
            stdout=exc.stdout.decode("utf-8", "replace") if exc.stdout else "",
            stderr=(exc.stderr.decode("utf-8", "replace") if exc.stderr else "")
                    + f"\n[batch_run_verifier] TIMEOUT after {_PIPELINE_OVERALL_TIMEOUT_SEC}s",
        )


def _invoke_analyze_all_failures(project: str) -> str:
    """Run ``_analyze_all_failures.py`` as a subprocess and return its stdout.

    That script reads ``TestCaseRunHistoryEntity`` from the DB and prints a
    human-readable failure-mode breakdown. We capture its stdout verbatim so
    the verifier's result file carries the DB-backed view alongside the
    dry-run view. Failures (missing DB, missing config, etc.) are logged and
    return an empty string — the verifier continues with the dry-run view.
    """
    cmd = [sys.executable, "-m", ANALYZE_FAILURES_MODULE]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=300, check=False,
        )
        if proc.returncode != 0:
            logger.warning(
                "[batch_run_verifier] _analyze_all_failures exited %s: %s",
                proc.returncode, proc.stderr.strip()[:500],
            )
        return proc.stdout
    except subprocess.TimeoutExpired:
        logger.warning("[batch_run_verifier] _analyze_all_failures timed out")
        return ""
    except FileNotFoundError as exc:
        logger.warning(
            "[batch_run_verifier] _analyze_all_failures not runnable: %s", exc,
        )
        return ""


# ── Result parsing ──────────────────────────────────────────────────────────


def _parse_pipeline_results(
    output_dir: Path,
    proc: subprocess.CompletedProcess,
) -> Dict[str, Any]:
    """Parse ``dry_run_report.json`` (preferred) or pipeline stdout fallback.

    Returns a dict with ``total``, ``passed``, ``failed``, ``failed_cases``,
    ``exit_code``, and optional ``error``.
    """
    exit_code = getattr(proc, "returncode", -1)
    stdout = getattr(proc, "stdout", "") or ""
    stderr = getattr(proc, "stderr", "") or ""

    # Preferred path: read the structured dry_run_report.json produced by
    # Stage 6 validation (see dry_run_engine.DryRunReport.to_dict).
    dry_run_path = output_dir / "dry_run_report.json"
    if dry_run_path.exists():
        try:
            report = json.loads(dry_run_path.read_text(encoding="utf-8"))
            failed_cases = _extract_failed_cases_from_dry_run(report)
            total = int(report.get("total_cases", len(report.get("case_results", []))))
            passed = int(report.get("passed", total - len(failed_cases)))
            failed = int(report.get("failed", len(failed_cases)))
            return {
                "total": total,
                "passed": passed,
                "failed": failed,
                "failed_cases": failed_cases,
                "exit_code": exit_code,
                "error": None,
            }
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            logger.warning(
                "[batch_run_verifier] dry_run_report.json parse failed (%s) "
                "— falling back to stdout parsing", exc,
            )

    # Fallback: parse the pipeline stdout for pass/fail counts.
    return _parse_pipeline_stdout(stdout, stderr, exit_code)


def _extract_failed_cases_from_dry_run(
    report: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Extract failed_cases from a ``dry_run_report.json`` dict.

    ``dry_run_report.case_results`` entries have: ``case_name``, ``passed``,
    ``failed_stage``, ``failed_step``, ``root_cause``. We normalize them to the
    ``batch_run_result.json`` shape: ``{case_id, step_no, error_type,
    error_message}``.
    """
    failed_cases: List[Dict[str, Any]] = []
    for cr in report.get("case_results", []):
        if cr.get("passed", True):
            continue
        case_id = str(cr.get("case_name") or cr.get("case_id") or "unknown")
        error_message = (
            cr.get("root_cause") or cr.get("failed_stage") or ""
        )
        step_no = cr.get("failed_step")
        # Derive (step_no, error_type) from the message when possible — the
        # spec's error_type is the classified bucket (timeout / not_found /
        # variable_not_defined / label_mismatch), NOT the pipeline stage.
        msg_step_no, msg_error_type = _classify_failure_by_step_error(error_message)
        if step_no is None:
            step_no = msg_step_no
        # Prefer the message-derived bucket; fall back to failed_stage only
        # when the message yields no usable signal.
        if msg_error_type and msg_error_type != "unknown":
            error_type = msg_error_type
        else:
            error_type = cr.get("failed_stage") or "unknown"
        failed_cases.append({
            "case_id": case_id,
            "step_no": step_no,
            "error_type": error_type,
            "error_message": error_message,
        })
    # Also pull structured failures[] if present (richer error details).
    for fail in report.get("failures", []):
        case_id = str(fail.get("case_name") or fail.get("case_id") or "unknown")
        error_message = fail.get("root_cause") or fail.get("error") or fail.get("reason") or ""
        step_no = fail.get("failed_step") or fail.get("step_no")
        if step_no is None:
            step_no, _ = _classify_failure_by_step_error(error_message)
        # Deduplicate against case_results-derived entries (by case_id).
        if not any(fc["case_id"] == case_id for fc in failed_cases):
            failed_cases.append({
                "case_id": case_id,
                "step_no": step_no,
                "error_type": fail.get("failed_stage") or "unknown",
                "error_message": error_message,
            })
    return failed_cases


def _parse_pipeline_stdout(
    stdout: str, stderr: str, exit_code: int,
) -> Dict[str, Any]:
    """Fallback parser: scrape pass/fail counts from pipeline stdout.

    The pipeline logs lines like ``[Stage 6] validation — passed=N failed=M``.
    When the structured report is unavailable, we extract the last such pair.
    """
    total = passed = failed = 0
    # Match "passed=N" / "failed=N" / "total=N" anywhere in stdout.
    passed_m = re.search(r"passed[=: ]+(\d+)", stdout, re.IGNORECASE)
    failed_m = re.search(r"failed[=: ]+(\d+)", stdout, re.IGNORECASE)
    total_m = re.search(r"total[=: ]+(\d+)", stdout, re.IGNORECASE)
    if passed_m:
        passed = int(passed_m.group(1))
    if failed_m:
        failed = int(failed_m.group(1))
    if total_m:
        total = int(total_m.group(1))
    if not total:
        total = passed + failed
    error = None
    if exit_code not in (0, None):
        error = f"pipeline exited {exit_code}: {stderr.strip()[:500]}"
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "failed_cases": [],
        "exit_code": exit_code,
        "error": error,
    }


# ── Failure classification (mirrors _analyze_all_failures.py) ───────────────


def _classify_failure_by_step_error(
    error_message: str,
) -> Tuple[Optional[int], str]:
    """Extract ``(step_no, error_type)`` from a failure message.

    Uses the same regex as ``_analyze_all_failures.py``:
    ``Step\\s*(\\d+)\\s*:\\s*(.+?)(?=Step\\s*\\d+\\s*:|$)``. The first match
    wins (most cases only have one failing step). If no step marker is found,
    ``step_no`` is ``None`` and ``error_type`` is a coarse bucket derived from
    keywords (timeout / not_found / variable / other).
    """
    if not error_message:
        return None, "unknown"
    m = _STEP_REASON_RE.search(error_message)
    if m:
        step_no = int(m.group(1))
        reason = m.group(2).strip()
        error_type = _coarse_error_type(reason)
        return step_no, error_type
    # No "StepN:" marker — bucket by keyword.
    return None, _coarse_error_type(error_message)


def _coarse_error_type(reason: str) -> str:
    """Bucket a free-text reason into a coarse error_type label.

    Mirrors the keyword checks in ``_analyze_all_failures.py`` (timeout /
    not found). Adds a few more buckets relevant to the spec's failure
    distribution (variable_not_defined, label_mismatch). An empty reason
    yields ``"unknown"`` so callers can distinguish "no info" from "unmatched".
    """
    lower = (reason or "").lower()
    if not lower:
        return "unknown"
    if "timeout" in lower or "timed out" in lower:
        return "timeout"
    if "not found" in lower:
        return "not_found"
    if "not defined" in lower or "nameerror" in lower or "unboundlocal" in lower:
        return "variable_not_defined"
    if "label" in lower and ("mismatch" in lower or "not match" in lower):
        return "label_mismatch"
    if "resolved_url" in lower:
        return "resolved_url"
    return "other"


def _classify_failures(
    failed_cases: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Group ``failed_cases`` by ``(step_no, error_type)``.

    Returns a dict keyed by ``"<step_no>:<error_type>"`` (``step_no`` is
    ``"?"`` when ``None``). Each value is the list of failed case dicts in
    that bucket. This is the in-memory equivalent of the
    ``_analyze_all_failures.py`` printed summary.
    """
    classes: Dict[str, List[Dict[str, Any]]] = {}
    for fc in failed_cases:
        step_no = fc.get("step_no")
        # If step_no missing, try to recover from error_message.
        if step_no is None:
            step_no, err_type = _classify_failure_by_step_error(
                fc.get("error_message", ""),
            )
        else:
            err_type = fc.get("error_type") or "unknown"
            # Refine error_type via the message when the recorded type is generic.
            if err_type in ("", "unknown", None):
                _, err_type = _classify_failure_by_step_error(
                    fc.get("error_message", ""),
                )
        key = f"{step_no if step_no is not None else '?'}:{err_type or 'unknown'}"
        classes.setdefault(key, []).append(fc)
    return classes


# ── Before/after comparison + history ───────────────────────────────────────


def _load_history(output_dir: Path) -> List[Dict[str, Any]]:
    """Load all prior rounds from ``batch_run_history.jsonl``.

    Returns an empty list when the file is missing or corrupt (a corrupt
    line is skipped with a warning so the verifier always proceeds).
    """
    path = output_dir / BATCH_HISTORY_FILENAME
    if not path.exists():
        return []
    history: List[Dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                history.append(json.loads(line))
            except json.JSONDecodeError:
                logger.warning(
                    "[batch_run_verifier] skipping corrupt history line: %s",
                    line[:120],
                )
    except OSError as exc:
        logger.warning("[batch_run_verifier] failed to read history: %s", exc)
    return history


def _next_round_from_history(history: List[Dict[str, Any]]) -> int:
    """Compute the next round number (1-based) from prior history."""
    if not history:
        return 1
    return int(history[-1].get("round", len(history))) + 1


def _previous_failed_baseline(
    history: List[Dict[str, Any]],
    affected_case_ids: Optional[List[str]],
) -> int:
    """Determine the "before" failed count for before/after comparison.

    Priority:
    1. The ``failed`` field of the most recent history round.
    2. If no history exists but ``affected_case_ids`` is provided, use its
       length (the affected cases were the known-failing set before the fix).
    3. Otherwise 0 (first run, no baseline).
    """
    if history:
        return int(history[-1].get("failed", 0))
    if affected_case_ids:
        return len(affected_case_ids)
    return 0


def _compute_new_rules_absorbed(prev_failed: int, curr_failed: int) -> int:
    """Compute how many failures were "absorbed" (eliminated) this round.

    Spec field ``new_rules_absorbed`` reflects convergence: a positive
    value means the executor fix / new rules reduced the failure count. A
    zero or negative value means no improvement (or regression). We clamp at
    0 so the field is never negative (regressions are visible via
    ``failed`` going up).
    """
    return max(0, prev_failed - curr_failed)


def _write_batch_result(
    output_dir: Path, payload: Dict[str, Any],
) -> Path:
    """Write ``batch_run_result.json`` (overwrite — current round only)."""
    path = output_dir / BATCH_RESULT_FILENAME
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def _append_history(
    output_dir: Path, entry: Dict[str, Any],
) -> Path:
    """Append one round entry to ``batch_run_history.jsonl`` (one JSON per line)."""
    path = output_dir / BATCH_HISTORY_FILENAME
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return path


# ── Helpers ─────────────────────────────────────────────────────────────────


def _resolve_output_dir(project: str) -> Path:
    """Resolve the project's harness output directory via ProjectConfig.

    Falls back to ``notes/<project>/harness/`` relative to the CMP repo root
    when ProjectConfig cannot be loaded (e.g. missing yaml) so the verifier
    still produces artifacts in a predictable location.
    """
    try:
        from semantic_harness._00_config.project_config import ProjectConfig
        config = ProjectConfig.load(project)
        if config.output_dir:
            return config.output_dir
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.warning(
            "[batch_run_verifier] ProjectConfig.load(%s) failed (%s) — "
            "falling back to notes/<project>/harness/", project, exc,
        )
    # Fallback: CMP repo root / notes / <project> / harness
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "notes" / project / "harness"


def _now_iso() -> str:
    """ISO-8601 UTC timestamp (Z suffix) for history entries."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z",
    )


# ── CLI entry point ─────────────────────────────────────────────────────────


def main() -> None:
    """CLI entry point for ``python -m semantic_harness._90_pipeline.batch_run_verifier``."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Batch run verification loop (Task 9 — harness rule system).",
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. testing_coworker).",
    )
    parser.add_argument(
        "--affected-case-ids", default=None,
        help="Comma-separated case IDs affected by the executor fix "
             "(scopes the run via --batch and seeds the before-baseline).",
    )
    parser.add_argument(
        "--timeout-per-case", type=int,
        default=DEFAULT_TIMEOUT_PER_CASE_SEC,
        help=f"Per-case timeout in seconds (default {DEFAULT_TIMEOUT_PER_CASE_SEC}).",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    affected: Optional[List[str]] = None
    if args.affected_case_ids:
        affected = [
            cid.strip() for cid in args.affected_case_ids.split(",") if cid.strip()
        ]

    result = run_batch_verification(
        project=args.project,
        affected_case_ids=affected,
        timeout_per_case=args.timeout_per_case,
    )
    # Print a concise summary to stdout for CLI users.
    print(json.dumps({
        "round": result["round"],
        "total": result["total"],
        "passed": result["passed"],
        "failed": result["failed"],
        "new_rules_absorbed": result["new_rules_absorbed"],
        "result_path": result["result_path"],
        "history_path": result["history_path"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
