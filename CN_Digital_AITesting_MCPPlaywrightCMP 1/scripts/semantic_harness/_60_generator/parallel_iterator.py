"""Parallel per-module case generation — spec §13.21.

Landable, non-blocking parallel iterator using only Python stdlib
(``concurrent.futures``). The unit of parallelism is **per-module** (spec
§13.21.2): 5-20 modules per project, each producing 15-25 cases. Per-case
is too fine-grained; per-page is too coarse.

Design principles (spec §13.21.1, non-negotiable):
  1. Never block the main pipeline — a single module failure MUST NOT
     block other modules.
  2. Bounded resources — memory and DB connections are bounded; no
     unbounded queues.
  3. Deterministic output ordering — parallel generation, deterministic
     import order (sequential merge by (module, page, case_name)).
  4. Observable progress — every module completion emits a progress event.
  5. Landable — uses only Python stdlib; no asyncio rewrite required.

Public API (per spec §13.21.3 + §13.21.7 + §13.21.8):
    - ``Module``                       : dataclass for module definition
    - ``ParallelResult``               : dataclass for generation result
    - ``LLM_LOCK``                     : module-level lock for shared LLM client
    - ``run_parallel_generation(...)``
    - ``generate_module_cases_safely(...)``
    - ``merge_per_module_cases(...)``
    - ``retry_failed_sequential(...)``
"""
from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import (
    FIRST_COMPLETED,
    ThreadPoolExecutor,
    wait as futures_wait,
)
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)


# ── Module-level lock (spec §13.21.3 + §13.21.4) ───────────────────────────
# Serializes LLM calls so the LLM client is effectively single-threaded
# (avoids rate-limit issues). AST/probe work remains parallel.
LLM_LOCK = threading.Lock()


# ── Configuration defaults (spec §13.21.10) ────────────────────────────────

_DEFAULT_MAX_WORKERS = 4
_DEFAULT_MODULE_TIMEOUT_SEC = 300   # 5 min per module
_DEFAULT_MIN_SUCCESS_RATE = 0.8     # exit 1 if below


# ── Data models ────────────────────────────────────────────────────────────

@dataclass
class Module:
    """A module definition (spec §13.21.2).

    A module is a logical grouping of 1+ pages that together form a CRUD
    or feature unit (e.g., "UserManagement" with pages [UserList,
    UserDetail, UserForm]).

    Attributes:
        name: module name (e.g., "UserManagement"). Used as the per-module
            output filename stem and in progress events.
        pages: list of page names in this module. Each page is looked up
            in the intent_hints dict.
    """
    name: str
    pages: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "pages": list(self.pages)}


@dataclass
class ProgressEvent:
    """One progress event (spec §13.21.7) — appended to parallel_progress.jsonl."""
    timestamp: str               # ISO-8601 UTC
    module: str
    status: str                  # "success" | "failed"
    case_count: int = 0
    duration_sec: float = 0.0
    error: str = ""
    error_type: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ts": self.timestamp,
            "module": self.module,
            "status": self.status,
            "case_count": self.case_count,
            "duration_sec": round(self.duration_sec, 3),
            "error": self.error,
            "error_type": self.error_type,
        }


@dataclass
class ModuleFailure:
    """A single module failure record (spec §13.21.8)."""
    module: str
    error: str
    error_type: str
    duration_sec: float = 0.0
    retried: bool = False        # True if retried sequentially after parallel phase
    retry_succeeded: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "module": self.module,
            "error": self.error,
            "error_type": self.error_type,
            "duration_sec": round(self.duration_sec, 3),
            "retried": self.retried,
            "retry_succeeded": self.retry_succeeded,
        }


@dataclass
class ParallelResult:
    """Result of ``run_parallel_generation`` (spec §13.21.3 + §13.21.8)."""
    cases: List[Dict[str, Any]] = field(default_factory=list)
    failures: List[ModuleFailure] = field(default_factory=list)
    progress_events: List[ProgressEvent] = field(default_factory=list)
    total_modules: int = 0
    successful_modules: int = 0
    total_duration_sec: float = 0.0
    success_rate: float = 0.0

    @property
    def meets_success_threshold(self, threshold: float = _DEFAULT_MIN_SUCCESS_RATE) -> bool:
        """True if success_rate >= threshold (spec §13.21.8)."""
        return self.success_rate >= threshold


# ── Per-module worker (spec §13.21.3 + §13.21.4) ───────────────────────────

def generate_module_cases_safely(
    module: Module,
    *,
    intents: Dict[str, List[Dict[str, Any]]],
    snapshot: Dict[str, Any],
    rules: List[Any],
    locators: Optional[Dict[str, Any]] = None,
    roles_config: Any = None,
    use_role_aware: bool = False,
    module_suite_generator: Optional[Callable[..., List[Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    """Generate cases for a single module with full error isolation.

    This is the per-module worker submitted to ``ThreadPoolExecutor``. It:
      1. Calls ``generate_module_suite(module, ...)`` (default) or the
         provided ``module_suite_generator`` callable.
      2. If ``use_role_aware=True``, wraps the suite generator with
         ``generate_role_aware_cases`` (spec §13.19) for each page in the
         module.
      3. Returns the list of cases (possibly empty).

    All exceptions are caught by the caller (``run_parallel_generation``),
    NOT here — this function lets exceptions propagate so the caller can
    record them as failures (spec §13.21.4: "One module raises exception →
    Caught in try/except, appended to failures, NOT re-raised").

    Args:
        module: the Module to generate cases for.
        intents: dict mapping page_name → list of intent dicts.
        snapshot: Layer 2 snapshot.
        rules: Layer 0 BusinessRule list.
        locators: optional Layer 2.5 locator assignments.
        roles_config: optional roles_config for role-aware generation.
        use_role_aware: if True, use role-aware generator instead of the
            plain per-module suite.
        module_suite_generator: optional override for the suite generator
            (defaults to ``per_module_suite.generate_module_suite``).

    Returns:
        List of case dicts (each with ``case_name``, ``scenario_id``,
        ``steps``, ``page``, ``covers_rules``).
    """
    # Late import to avoid circular dependency at module load time
    if module_suite_generator is None:
        from semantic_harness._50_scenarios.per_module_suite import (
            generate_module_suite,
        )
        module_suite_generator = generate_module_suite

    module_dict = module.to_dict()

    if use_role_aware:
        # Role-aware path: for each page in the module, run role-aware
        # generation. This is slower (per-role per-pattern) but produces
        # role-tagged cases.
        from semantic_harness._50_scenarios.pattern_selector import (
            preselect_patterns,
            select_scenarios_with_llm_fallback,
        )
        from semantic_harness._60_generator.role_aware_generator import (
            generate_role_aware_cases,
        )

        all_cases: List[Dict[str, Any]] = []
        for page_name in module.pages:
            page_intents = list(intents.get(page_name, []) or [])
            page_locators = locators.get(page_name) if isinstance(locators, dict) else None
            semantic_layer = {
                "page": page_name,
                "intents": page_intents,
                "snapshot": snapshot,
                "rules": rules,
            }
            candidates = preselect_patterns(semantic_layer)
            if not candidates:
                continue
            selected = select_scenarios_with_llm_fallback(semantic_layer, candidates=candidates)
            if not selected:
                continue
            role_cases = generate_role_aware_cases(
                page_name, roles_config, selected,
                page_intents, rules, page_locators,
            )
            for c in role_cases:
                c["module"] = module.name
            all_cases.extend(role_cases)
        return all_cases

    # Default path: per-module suite (spec §13.13)
    return module_suite_generator(
        module_dict, intents, snapshot, rules, locators,
    )


# ── Main parallel entry point (spec §13.21.3) ──────────────────────────────

def _now_iso() -> str:
    """Current UTC timestamp in ISO-8601 (spec §13.21.7 format)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_parallel_generation(
    modules: Sequence[Module],
    *,
    intents: Dict[str, List[Dict[str, Any]]],
    snapshot: Dict[str, Any],
    rules: List[Any],
    locators: Optional[Dict[str, Any]] = None,
    roles_config: Any = None,
    use_role_aware: bool = False,
    max_workers: Optional[int] = None,
    module_timeout_sec: int = _DEFAULT_MODULE_TIMEOUT_SEC,
    retry_failed: bool = True,
    progress_path: Optional[Path] = None,
    failures_path: Optional[Path] = None,
    module_suite_generator: Optional[Callable[..., List[Dict[str, Any]]]] = None,
) -> ParallelResult:
    """Non-blocking parallel generator (spec §13.21.3).

    Submits each module to ``ThreadPoolExecutor`` and collects results as
    they finish (``as_completed``). A single module failure does NOT block
    other modules — failures are recorded and (optionally) retried
    sequentially after the parallel phase.

    Args:
        modules: list of ``Module`` instances to generate cases for.
        intents: dict mapping page_name → list of intent dicts (Layer 1).
        snapshot: Layer 2 page-structure snapshot.
        rules: Layer 0 BusinessRule list.
        locators: optional Layer 2.5 locator assignments.
        roles_config: optional roles_config for role-aware generation.
        use_role_aware: if True, use role-aware generator.
        max_workers: thread pool size. Default ``min(4, len(modules))``
            (spec §13.21.3 — bounded, never more than module count).
        module_timeout_sec: per-module timeout (default 300 = 5 min,
            spec §13.21.4).
        retry_failed: if True, retry failed modules sequentially after
            parallel phase (spec §13.21.8).
        progress_path: if provided, write progress events to this JSONL
            file (spec §13.21.7).
        failures_path: if provided, write failures to this JSON file
            (spec §13.21.8).
        module_suite_generator: optional override for the suite generator.

    Returns:
        ``ParallelResult`` with cases, failures, progress events, and
        success metrics.
    """
    if not modules:
        return ParallelResult()

    # Bounded max_workers (spec §13.21.3)
    if max_workers is None:
        max_workers = min(_DEFAULT_MAX_WORKERS, len(modules))
    max_workers = max(1, min(max_workers, len(modules)))

    start_time = time.monotonic()
    result = ParallelResult(total_modules=len(modules))
    progress_events: List[ProgressEvent] = []
    failures: List[ModuleFailure] = []
    # Parallel list of original Module objects (with pages) for retry
    failed_modules: List[Module] = []
    cases_by_module: Dict[str, List[Dict[str, Any]]] = {}

    # Common kwargs for the per-module worker
    worker_kwargs: Dict[str, Any] = dict(
        intents=intents,
        snapshot=snapshot,
        rules=rules,
        locators=locators,
        roles_config=roles_config,
        use_role_aware=use_role_aware,
        module_suite_generator=module_suite_generator,
    )

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all module tasks
        future_to_module: Dict[Any, Module] = {
            executor.submit(
                generate_module_cases_safely, module, **worker_kwargs,
            ): module
            for module in modules
        }

        # Spec §13.21.4: enforce per-module timeout using futures_wait with
        # FIRST_COMPLETED + per-iteration timeout. This is the proper way to
        # enforce per-module timeout: futures_wait returns completed futures
        # (and a remaining pending set after the timeout). Pending futures
        # after the timeout are marked as timed-out failures.
        # (Using as_completed alone wouldn't enforce per-module timeout
        # because it only yields already-completed futures.)
        pending: set = set(future_to_module.keys())
        while pending:
            done, pending = futures_wait(
                pending, timeout=module_timeout_sec,
                return_when=FIRST_COMPLETED,
            )
            # Process all completed futures (done is non-empty if any
            # future completed before the timeout).
            for future in done:
                module = future_to_module[future]
                t0 = time.monotonic()
                try:
                    module_cases = future.result()  # already complete — no block
                    duration = time.monotonic() - t0
                    cases_by_module[module.name] = list(module_cases or [])
                    result.successful_modules += 1
                    evt = ProgressEvent(
                        timestamp=_now_iso(),
                        module=module.name,
                        status="success",
                        case_count=len(module_cases or []),
                        duration_sec=duration,
                    )
                    progress_events.append(evt)
                    logger.info(
                        "[Parallel] module %r succeeded: %d cases in %.1fs",
                        module.name, len(module_cases or []), duration,
                    )
                except Exception as exc:
                    duration = time.monotonic() - t0
                    err_type = type(exc).__name__
                    err_msg = str(exc)
                    failures.append(ModuleFailure(
                        module=module.name,
                        error=err_msg,
                        error_type=err_type,
                        duration_sec=duration,
                    ))
                    failed_modules.append(module)
                    evt = ProgressEvent(
                        timestamp=_now_iso(),
                        module=module.name,
                        status="failed",
                        duration_sec=duration,
                        error=err_msg,
                        error_type=err_type,
                    )
                    progress_events.append(evt)
                    # CRITICAL (spec §13.21.4): do NOT re-raise — continue
                    logger.warning(
                        "[Parallel] module %r FAILED: %s: %s (after %.1fs) — "
                        "continuing with other modules",
                        module.name, err_type, err_msg, duration,
                    )

            # Spec §13.21.4: if the timeout expired WITHOUT any future
            # completing (done is empty), mark all remaining pending futures
            # as timed-out failures. We attempt to cancel them (best effort —
            # running threads can't be interrupted in Python).
            if not done and pending:
                for future in pending:
                    module = future_to_module[future]
                    future.cancel()  # best-effort; running threads continue
                    err_msg = f"timed out after {module_timeout_sec}s"
                    failures.append(ModuleFailure(
                        module=module.name,
                        error=err_msg,
                        error_type="TimeoutError",
                        duration_sec=float(module_timeout_sec),
                    ))
                    failed_modules.append(module)
                    evt = ProgressEvent(
                        timestamp=_now_iso(),
                        module=module.name,
                        status="failed",
                        duration_sec=float(module_timeout_sec),
                        error=err_msg,
                        error_type="TimeoutError",
                    )
                    progress_events.append(evt)
                    logger.warning(
                        "[Parallel] module %r TIMED OUT after %ds — "
                        "continuing with other modules",
                        module.name, module_timeout_sec,
                    )
                # Clear pending to exit the loop (all futures accounted for)
                pending = set()

    # Spec §13.21.8: retry failed modules sequentially (not parallel)
    if retry_failed and failures:
        logger.info(
            "[Parallel] retrying %d failed module(s) sequentially "
            "(spec §13.21.8)", len(failures),
        )
        retry_cases = retry_failed_sequential(
            failures=failed_modules,
            intents=intents, snapshot=snapshot, rules=rules,
            locators=locators, roles_config=roles_config,
            use_role_aware=use_role_aware,
            module_suite_generator=module_suite_generator,
            module_failure_records=failures,  # mutate in place
        )
        # retry_failed_sequential mutates the failures list in place:
        # - marks retried=True
        # - sets retry_succeeded=True for those that succeeded
        # - returns cases from successful retries
        for fc, fc_failure in zip(retry_cases, failures):
            if fc:  # retry succeeded
                cases_by_module[fc_failure.module] = fc
                result.successful_modules += 1

    # Spec §13.21.5: sequential merge phase — sort by (module, page, case_name)
    # for deterministic import order.
    merged_cases = merge_per_module_cases(cases_by_module)

    # Compute success rate (counting retried successes)
    successful_total = result.successful_modules
    result.success_rate = (
        successful_total / result.total_modules if result.total_modules else 0.0
    )

    # Populate result
    result.cases = merged_cases
    result.failures = [f for f in failures if not f.retry_succeeded]
    result.progress_events = progress_events
    result.total_duration_sec = time.monotonic() - start_time

    # Spec §13.21.7: write progress events to JSONL file
    if progress_path is not None:
        _write_progress_jsonl(progress_path, progress_events)

    # Spec §13.21.8: write failures to JSON file
    if failures_path is not None and result.failures:
        _write_failures_json(failures_path, result.failures)

    logger.info(
        "[Parallel] done: %d/%d modules succeeded (%.0f%%), %d cases, "
        "%d failures, %.1fs total",
        successful_total, result.total_modules,
        result.success_rate * 100, len(merged_cases),
        len(result.failures), result.total_duration_sec,
    )

    return result


# ── Sequential retry (spec §13.21.8) ───────────────────────────────────────

def retry_failed_sequential(
    failures: List[Module],
    *,
    intents: Dict[str, List[Dict[str, Any]]],
    snapshot: Dict[str, Any],
    rules: List[Any],
    locators: Optional[Dict[str, Any]] = None,
    roles_config: Any = None,
    use_role_aware: bool = False,
    module_suite_generator: Optional[Callable[..., List[Dict[str, Any]]]] = None,
    module_failure_records: Optional[List[ModuleFailure]] = None,
) -> List[List[Dict[str, Any]]]:
    """Retry failed modules sequentially (spec §13.21.8).

    Sometimes parallel LLM load caused the failure — retrying sequentially
    (no concurrency) may succeed. This function:
      1. Runs ``generate_module_cases_safely`` for each module sequentially.
      2. Returns a list of case-lists (one per module; empty if retry failed).
      3. If ``module_failure_records`` is provided, mutates each
         ``ModuleFailure`` in place to set ``retried=True`` and
         ``retry_succeeded`` appropriately.

    Args:
        failures: list of ``Module`` instances to retry.
        intents, snapshot, rules, locators, roles_config, use_role_aware,
            module_suite_generator: same as ``run_parallel_generation``.
        module_failure_records: optional parallel list of ``ModuleFailure``
            objects to mutate. Must be same length as ``failures``.

    Returns:
        List of case-lists, one per retried module. Empty list inside
        means the retry failed (or produced no cases).
    """
    results: List[List[Dict[str, Any]]] = []
    for idx, module in enumerate(failures):
        try:
            cases = generate_module_cases_safely(
                module,
                intents=intents, snapshot=snapshot, rules=rules,
                locators=locators, roles_config=roles_config,
                use_role_aware=use_role_aware,
                module_suite_generator=module_suite_generator,
            )
            results.append(list(cases or []))
            if module_failure_records is not None and idx < len(module_failure_records):
                module_failure_records[idx].retried = True
                module_failure_records[idx].retry_succeeded = True
            logger.info(
                "[Parallel-retry] module %r succeeded on retry: %d cases",
                module.name, len(cases or []),
            )
        except Exception as exc:
            results.append([])
            if module_failure_records is not None and idx < len(module_failure_records):
                module_failure_records[idx].retried = True
                module_failure_records[idx].retry_succeeded = False
                module_failure_records[idx].error = (
                    f"retry failed: {type(exc).__name__}: {exc}"
                )
            logger.warning(
                "[Parallel-retry] module %r retry FAILED: %s: %s",
                module.name, type(exc).__name__, exc,
            )
    return results


# ── Sequential merge (spec §13.21.5) ───────────────────────────────────────

def merge_per_module_cases(
    cases_by_module: Dict[str, List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """Merge per-module cases into a single sorted list (spec §13.21.5).

    Sort order: ``(module, page, case_name)`` — ensures deterministic DB
    import order so running the pipeline twice produces identical case IDs
    (Snowflake IDs are deterministic given same worker_id + timestamp
    window; sort ensures same order).

    Args:
        cases_by_module: dict mapping module_name → list of case dicts.

    Returns:
        Flat list of cases sorted by (module, page, case_name).
    """
    flat: List[Dict[str, Any]] = []
    for module_name, module_cases in cases_by_module.items():
        for c in module_cases:
            if not isinstance(c, dict):
                continue
            # Ensure module field is set on each case
            if not c.get("module"):
                c["module"] = module_name
            flat.append(c)

    # Sort by (module, page, case_name) — deterministic order
    flat.sort(key=lambda c: (
        str(c.get("module", "")),
        str(c.get("page", "")),
        str(c.get("case_name", "")),
    ))
    return flat


# ── Progress + failure writers (spec §13.21.7 + §13.21.8) ──────────────────

def _write_progress_jsonl(path: Path, events: List[ProgressEvent]) -> None:
    """Write progress events to a JSONL file (spec §13.21.7).

    One JSON object per line (JSON Lines format). The file is overwritten
    on each call (not appended) so callers can re-run safely.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(evt.to_dict(), ensure_ascii=False) for evt in events]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    logger.debug("[Parallel] wrote %d progress events to %s", len(events), path)


def _write_failures_json(path: Path, failures: List[ModuleFailure]) -> None:
    """Write failures to a JSON file (spec §13.21.8)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "total_failures": len(failures),
        "failures": [f.to_dict() for f in failures],
    }
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    logger.debug("[Parallel] wrote %d failures to %s", len(failures), path)


__all__ = [
    "Module",
    "ParallelResult",
    "ProgressEvent",
    "ModuleFailure",
    "LLM_LOCK",
    "run_parallel_generation",
    "generate_module_cases_safely",
    "merge_per_module_cases",
    "retry_failed_sequential",
]
