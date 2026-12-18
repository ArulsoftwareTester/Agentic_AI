"""Dry run engine — Phase 4 Stage 9 (simplified per Phase 3 Task 10).

Pure mock runner that consumes pre-compiled scripts from Stage 7.5
(``dna_handshake``) and records pass/fail. Per spec Phase 3 Task 10:
IntentHint compilation + script_builder invocation have been MOVED to
Stage 7.5 (``dna_handshake.py``). This module no longer compiles intents
or builds scripts — it only:

  1. Reads pre-compiled scripts from ``dna_handshake_report.json`` (Stage 7.5)
  2. Mock-executes each case against a virtual DOM (4C)
  3. Records pass/fail in ``dry_run_report.json`` (same structure as before)

Pre-Phase-3 behavior (compile + build inline) is preserved as a fallback
when ``handshake_report_path`` is empty/missing — in that case the engine
calls :func:`dna_handshake.handshake` inline to produce the report. This
keeps backward compatibility for callers that have not yet wired Stage 7.5
into their pipeline (e.g., ``--from-stage dry_run_engine`` resuming an
older run).

Output format (``dry_run_report.json``) is UNCHANGED from pre-Phase-3 so
downstream stages (case_importer, pre_sediment) are not affected:
  - ``case_results[].case_name`` — case name
  - ``case_results[].passed`` — mock run pass/fail
  - ``case_results[].intent_hints`` — copied from handshake report
  - ``case_results[].script_results`` — copied from handshake report
  - ``case_results[].mock_run_result`` — from mock_runner (4C)
  - ``case_results[].failed_stage`` / ``failed_step`` / ``root_cause``

Performance target: < 10ms per case (mock run only — no intent lookup or
action_codegen call, which now happens at Stage 7.5).

What dry run catches that static Check cannot:
    - Field type mismatch (fill on select field)
    - Precondition not satisfied in execution flow (guard clause early return)
    - Step sequence breaks execution (fill before navigate)
    - Data flow断裂 (cross-page case missing param from previous page)
    - Constraint conflict (fill empty value on required field)

What dry run does NOT catch (runtime-only):
    - Timing issues (animation, async loading)
    - Real DOM visibility (CSS transform false positives)
    - Frontend validation rejection (server-side reject)
    - SPA navigation race conditions
    - Template capability gap (caught at Stage 7.5 handshake)
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._65_dryrun.mock_runner import MockRunResult, run_case, build_virtual_dom
from semantic_harness._65_dryrun.snapshot_builder import (
    SnapshotBuildResult,
    build_snapshot,
)
# dna_handshake is the new Stage 7.5 — provides the fallback handshake
# (compile + build) when no pre-built handshake report is supplied.
from semantic_harness._65_dryrun.dna_handshake import (
    DnaHandshakeReport,
    handshake as run_handshake,
    load_handshake_report,
    save_handshake_report,
)

logger = logging.getLogger(__name__)


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class CaseDryRunResult:
    """Per-case dry run result.

    Structure preserved from pre-Phase-3 so downstream stages (case_importer,
    pre_sediment) are not affected. ``intent_hints`` and ``script_results``
    are copied from the Stage 7.5 handshake report; ``mock_run_result`` is
    populated by the mock runner (4C).
    """
    case_name: str
    passed: bool = False
    failed_stage: str = ""        # "intent_compile" | "script_build" | "mock_run" | "template_gap"
    failed_step: Optional[int] = None
    root_cause: str = ""
    intent_hints: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    script_results: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    mock_run_result: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, include_details: bool = True) -> Dict[str, Any]:
        """Convert to dict.

        When ``include_details=False``, only summary fields (case_name + passed)
        are emitted. This keeps the persisted ``dry_run_report.json`` small for
        passed cases (the common path), while still preserving full diagnostic
        detail for failed cases.
        """
        if not include_details:
            return {
                "case_name": self.case_name,
                "passed": self.passed,
            }
        return asdict(self)


@dataclass
class DryRunReport:
    """Aggregate dry run report for all cases.

    Structure preserved from pre-Phase-3 so downstream stages are not
    affected. ``template_gaps`` is still populated (carried over from the
    Stage 7.5 handshake report) so case_importer + reporting see the same
    gap list as before.
    """
    total_cases: int = 0
    passed: int = 0
    failed: int = 0
    rejected_by_template_gap: int = 0
    rejected_by_mock_run: int = 0
    failures: List[Dict[str, Any]] = field(default_factory=list)
    template_gaps: List[Dict[str, Any]] = field(default_factory=list)
    snapshot_path: str = ""
    snapshot_framework: str = ""
    duration_sec: float = 0.0
    case_results: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_cases": self.total_cases,
            "passed": self.passed,
            "failed": self.failed,
            "rejected_by_template_gap": self.rejected_by_template_gap,
            "rejected_by_mock_run": self.rejected_by_mock_run,
            "failures": self.failures,
            "template_gaps": self.template_gaps,
            "snapshot_path": self.snapshot_path,
            "snapshot_framework": self.snapshot_framework,
            "duration_sec": self.duration_sec,
            # Only include full details for failed cases; passed cases get
            # summary-only output to keep dry_run_report.json small.
            # Backward compatible: dict entries (legacy) pass through unchanged.
            "case_results": [
                cr.to_dict(include_details=not cr.passed)
                if isinstance(cr, CaseDryRunResult)
                else cr
                for cr in self.case_results
            ],
        }


# ── Engine ──────────────────────────────────────────────────────────────────

def _load_element_registry(output_dir: Path) -> List[Dict[str, Any]]:
    """Load element_registry.json from output_dir (produced by Phase 2A)."""
    path = output_dir / "element_registry.json"
    if not path.exists():
        logger.warning("element_registry.json not found at %s — dry run will be limited", path)
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "elements" in data:
            return data["elements"]
        if isinstance(data, list):
            return data
        return []
    except Exception as e:
        logger.warning("Failed to load element_registry: %s", e)
        return []


def _load_handler_logic(output_dir: Path) -> List[Dict[str, Any]]:
    """Load handler_logic.json from output_dir (produced by Phase 1C)."""
    path = output_dir / "handler_logic.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and "handlers" in data:
            return data["handlers"]
        return []
    except Exception as e:
        logger.debug("Failed to load handler_logic.json: %s", e)
        return []


def _load_intent_hints(output_dir: Path) -> Dict[str, List[Dict[str, Any]]]:
    """Load intent_hints.json from output_dir/semantic_layer_bundle/ (Phase 4A)."""
    path = output_dir / "semantic_layer_bundle" / "intent_hints.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("Failed to load intent_hints.json: %s", e)
        return {}


def _build_case_result_from_handshake(
    case_handshake: Dict[str, Any],
) -> CaseDryRunResult:
    """Build a CaseDryRunResult from a Stage 7.5 handshake case entry.

    Carries over intent_hints + script_results + any handshake-stage failure
    (template_gap / script_build) so downstream stages see the same fields as
    pre-Phase-3. Does NOT mock-execute — that's :func:`_mock_run_case`'s job.

    Args:
        case_handshake: One entry from ``dna_handshake_report.case_results``.

    Returns:
        CaseDryRunResult with handshake fields populated. ``passed`` is False
        if the handshake already failed (template_gap / script_build); True
        is left for the mock runner to confirm.
    """
    result = CaseDryRunResult(
        case_name=case_handshake.get("case_name", ""),
        intent_hints={
            int(k): v for k, v in case_handshake.get("intent_hints", {}).items()
        },
        script_results={
            int(k): v for k, v in case_handshake.get("script_results", {}).items()
        },
        failed_stage=case_handshake.get("failed_stage", ""),
        failed_step=case_handshake.get("failed_step"),
        root_cause=case_handshake.get("root_cause", ""),
    )
    # If handshake already rejected the case, mark it not-passed.
    if result.failed_stage in ("template_gap", "script_build"):
        result.passed = False
    return result


def _mock_run_case(
    case_handshake: Dict[str, Any],
    element_registry: List[Dict[str, Any]],
) -> CaseDryRunResult:
    """Mock-execute a single case using pre-compiled handshake data.

    Reconstructs a minimal ``case`` dict for mock_runner using the
    post-precondition-injection ``steps`` from the handshake report (so
    mock_runner iterates the SAME step sequence the scripts were built for).

    Args:
        case_handshake: One entry from ``dna_handshake_report.case_results``.
        element_registry: Element registry list (Phase 2A).

    Returns:
        CaseDryRunResult with mock_run_result + pass/fail populated. If the
        handshake already rejected the case (template_gap / script_build),
        the mock run is SKIPPED and the handshake failure is carried over.
    """
    result = _build_case_result_from_handshake(case_handshake)

    # If handshake already rejected, skip mock run.
    if result.failed_stage in ("template_gap", "script_build"):
        return result

    # Reconstruct a minimal case dict for mock_runner. mock_runner only
    # reads case_name + steps + page (verified by grep on mock_runner.py),
    # so this minimal shape is sufficient.
    case_for_mock = {
        "case_name": case_handshake.get("case_name", ""),
        "page": case_handshake.get("page", ""),
        "steps": case_handshake.get("steps", []),
    }
    mock_result = run_case(case_for_mock, element_registry)
    result.mock_run_result = mock_result.to_dict()

    if not mock_result.passed:
        result.passed = False
        result.failed_stage = "mock_run"
        result.failed_step = mock_result.failed_step
        result.root_cause = mock_result.root_cause
        return result

    # All stages passed
    result.passed = True
    return result


def dry_run_case(
    case: Dict[str, Any],
    intent_hints_by_page: Dict[str, List[Dict[str, Any]]],
    element_registry: List[Dict[str, Any]],
    semantic_snapshot: Dict[str, Any],
    handler_logic_entries: List[Dict[str, Any]],
    context: str = "page",
    project: str = "testing_coworker",
    template_path: str = "",
) -> CaseDryRunResult:
    """Run dry run on a single case (backward-compat entry point).

    .. deprecated:: Phase 3 Task 10 (2026-08-02)
        This signature is preserved for backward compatibility with callers
        that have not migrated to the Stage 7.5 → Stage 9 split. It runs
        the handshake inline (compile + build) then mock-executes. New
        callers should use :func:`dry_run_cases` with ``handshake_report_path``
        to consume a pre-built Stage 7.5 report instead.

    Args:
        case: Case dict with steps.
        intent_hints_by_page: Intent hints grouped by page.
        element_registry: Element registry list.
        semantic_snapshot: Snapshot dict (already built by 4G).
        handler_logic_entries: Handler logic entries for precondition analysis.
        context: Execution context (page | form | table | modal).
        project: Project name.
        template_path: Path to template file (for gap reporting template_name).

    Returns:
        CaseDryRunResult with pass/fail + intent_hints + script_results.
    """
    # Run handshake inline (compile + build) for this single case.
    handshake_report = run_handshake(
        cases=[case],
        intent_hints=intent_hints_by_page,
        templates=template_path,
        snapshot=semantic_snapshot,
        element_registry=element_registry,
        handler_logic_entries=handler_logic_entries,
        context=context,
        project=project,
    )
    if not handshake_report.case_results:
        return CaseDryRunResult(case_name=case.get("case_name", ""), passed=False,
                                failed_stage="intent_compile",
                                root_cause="handshake returned no case result")
    # Mock-execute using the handshake output.
    return _mock_run_case(handshake_report.case_results[0], element_registry)


def dry_run_cases(
    cases: List[Dict[str, Any]],
    element_registry: List[Dict[str, Any]],
    intent_hints_by_page: Dict[str, List[Dict[str, Any]]],
    handler_logic_entries: List[Dict[str, Any]],
    project: str = "testing_coworker",
    context: str = "page",
    template_path: str = "",
    snapshot_path: str = "",
    handshake_report_path: str = "",
    route_inventory: Optional[List[Dict[str, Any]]] = None,
) -> DryRunReport:
    """Run dry run on a batch of cases (Phase 4 Stage 9 — simplified per Task 10).

    Per Phase 3 Task 10: this function no longer compiles IntentHints or
    builds scripts. It reads pre-compiled handshake data from
    ``dna_handshake_report.json`` (produced by Stage 7.5) and mock-executes
    each case against a virtual DOM. The output ``dry_run_report.json``
    structure is UNCHANGED so downstream stages (case_importer,
    pre_sediment) are not affected.

    Backward compat: when ``handshake_report_path`` is empty or missing,
    this function falls back to running :func:`handshake` inline (compile +
    build) using the supplied ``cases`` + ``intent_hints_by_page``. This
    preserves the pre-Phase-3 behavior for callers that have not yet wired
    Stage 7.5 into their pipeline.

    Args:
        cases: List of case dicts. Used for fallback handshake when no
            pre-built report is supplied; also used to look up failed-step
            action text for the failures list.
        element_registry: Element registry list (Phase 2A).
        intent_hints_by_page: Intent hints grouped by page (Phase 4A). Used
            only for fallback handshake.
        handler_logic_entries: Handler logic entries (Phase 1C). Used only
            for fallback handshake.
        project: Project name.
        context: Execution context (page | form | table | modal).
        template_path: Path to template file (for fallback handshake gap reporting).
        snapshot_path: Path to pre-built ``snapshot.json`` (from Stage 6.5).
            Used for fallback handshake + recorded in the report.
        handshake_report_path: Path to pre-built ``dna_handshake_report.json``
            (from Stage 7.5). When provided + exists, the engine consumes
            pre-compiled intents/scripts and only mock-executes.

    Returns:
        DryRunReport with pass/fail counts + per-case results (same structure
        as pre-Phase-3).
    """
    t0 = time.time()
    # NOTE: total_cases is finalized after we obtain handshake data (the
    # mock run iterates handshake_cases, not the input `cases` list).
    report = DryRunReport()

    # ── Read pre-built Snapshot (Stage 6.5) ────────────────────────────────
    # Used for fallback handshake + recorded in the report. Falls back to
    # in-memory build_snapshot() for backward compat (e.g., when Stage 6.5
    # was skipped via --from-stage dry_run_engine).
    snapshot_dict: Dict[str, Any] = {}
    if snapshot_path and Path(snapshot_path).exists():
        try:
            snapshot_data = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
            # snapshot.json payload: {project, framework, snapshot, ...}
            snapshot_dict = snapshot_data.get("snapshot", snapshot_data)
            report.snapshot_framework = snapshot_data.get("framework", "")
            report.snapshot_path = snapshot_path
            logger.info(
                "Loaded pre-built snapshot from %s (framework=%s)",
                snapshot_path, report.snapshot_framework,
            )
        except (json.JSONDecodeError, OSError) as e:
            logger.warning(
                "Failed to read pre-built snapshot %s: %s — falling back to build_snapshot",
                snapshot_path, e,
            )
            snapshot_dict = {}

    if not snapshot_dict:
        # Backward-compat fallback: build in-memory (no YAML write)
        snapshot_result = build_snapshot(element_registry, project)
        snapshot_dict = snapshot_result.snapshot
        report.snapshot_framework = snapshot_result.framework.label
        logger.info(
            "Built snapshot in-memory (fallback): framework=%s",
            report.snapshot_framework,
        )

    # ── Obtain handshake data (Stage 7.5 pre-built OR fallback inline) ─────
    # Per Phase 3 Task 10: prefer the pre-built dna_handshake_report.json
    # (Stage 7.5). Fall back to inline handshake() when the report is
    # missing — preserves backward compat for --from-stage dry_run_engine.
    handshake_cases: List[Dict[str, Any]] = []
    handshake_report_dict: Dict[str, Any] = {}

    if handshake_report_path and Path(handshake_report_path).exists():
        handshake_report_dict = load_handshake_report(Path(handshake_report_path))
        handshake_cases = handshake_report_dict.get("case_results", [])
        logger.info(
            "Loaded pre-built handshake report from %s (%d cases)",
            handshake_report_path, len(handshake_cases),
        )
        # Carry over template_gaps from the handshake report so downstream
        # case_importer + reporting see the same gap list as before.
        report.template_gaps = list(handshake_report_dict.get("template_gaps", []))
        report.rejected_by_template_gap = int(
            handshake_report_dict.get("rejected_by_template_gap", 0)
        )

    if not handshake_cases:
        # Fallback: run handshake inline (compile + build). This produces
        # the same per-case intent_hints + script_results that Stage 7.5
        # would have produced, then we mock-execute below.
        logger.info(
            "No pre-built handshake report — running handshake inline (fallback). "
            "Wire Stage 7.5 (dna_handshake) into the pipeline for the explicit "
            "phase separation."
        )
        handshake_report_obj = run_handshake(
            cases=cases,
            intent_hints=intent_hints_by_page,
            templates=template_path,
            snapshot=snapshot_dict,
            element_registry=element_registry,
            handler_logic_entries=handler_logic_entries,
            context=context,
            project=project,
        )
        handshake_report_dict = handshake_report_obj.to_dict()
        handshake_cases = handshake_report_dict.get("case_results", [])
        # Carry over template_gaps from the inline handshake.
        report.template_gaps = list(handshake_report_dict.get("template_gaps", []))
        report.rejected_by_template_gap = int(
            handshake_report_dict.get("rejected_by_template_gap", 0)
        )

    # Build a case_name → case lookup for failed-step action text lookup
    # (preserves the pre-Phase-3 failures[] action field).
    cases_by_name: Dict[str, Dict[str, Any]] = {
        c.get("case_name", ""): c for c in cases
    }

    # ── P-Fix-RootLayer5: Pre-validation via case_quality_gate ────────────
    # The ORIGINAL root cause of "dry run didn't catch it" was that dry run
    # only mock-executes scripts against a virtual DOM — it doesn't validate
    # case structure (navigation steps, menu paths, etc.). Cases with fake
    # "Click header menu 'Intent'" steps PASSED dry run because the virtual
    # DOM doesn't model the nav menu structure.
    #
    # Fix: run case_quality_gate validation BEFORE mock execution. Cases that
    # fail quality gate are marked as "rejected_by_quality_gate" and SKIPPED
    # (not mock-executed). This catches invalid menu paths, missing navigate
    # steps, invalid pages, etc. at dry run time, preventing false-pass
    # results.
    #
    # This is defense-in-depth: Layer 1 (case_generator) fixes the source,
    # Layer 3 (case_semantic_auditor) catches at semantic audit, and Layer 5
    # (dry_run) catches here as the LAST gate before import.
    rejected_by_quality_gate: Dict[str, str] = {}  # case_name → reason
    if route_inventory and cases:
        try:
            from semantic_harness._99_audit.case_quality_gate import (
                validate_cases_inline as _qg_validate,
            )
            qg_result = _qg_validate(cases, route_inventory, project)
            for rc in qg_result.rejected_cases:
                cname = rc.get("case_name", "") or rc.get("case_id", "")
                if cname:
                    reasons = rc.get("reasons", [])
                    rejected_by_quality_gate[cname] = (
                        "; ".join(reasons) if reasons else "quality_gate_rejected"
                    )
            if rejected_by_quality_gate:
                logger.warning(
                    "[dry_run] case_quality_gate pre-validation rejected "
                    "%d/%d cases — they will be marked as failed (P-Fix-RootLayer5)",
                    len(rejected_by_quality_gate), len(cases),
                )
        except ImportError:
            logger.debug(
                "[dry_run] case_quality_gate not available — "
                "pre-validation skipped (P-Fix-RootLayer5)"
            )
        except Exception as e:
            logger.warning(
                "[dry_run] case_quality_gate pre-validation failed: %s "
                "(non-blocking, continuing to mock run)", e,
            )

    # total_cases reflects the number of cases we actually mock-run (from
    # handshake data). This is accurate even when cases=[] with a pre-built
    # handshake report, or when fallback handshake produced a different count.
    report.total_cases = len(handshake_cases)

    # ── Mock run per case (4C) ─────────────────────────────────────────────
    for case_handshake in handshake_cases:
        case_name = case_handshake.get("case_name", "")

        # P-Fix-RootLayer5: Skip cases rejected by quality gate pre-validation.
        # These cases have structural issues (invalid menu paths, missing
        # navigate steps, etc.) that would cause false-pass in mock run
        # because the virtual DOM doesn't model nav menu structure.
        if case_name in rejected_by_quality_gate:
            reject_reason = rejected_by_quality_gate[case_name]
            case_result = CaseDryRunResult(
                case_name=case_name,
                passed=False,
                failed_stage="quality_gate",
                root_cause=f"Rejected by case_quality_gate: {reject_reason}",
            )
            report.case_results.append(case_result)
            report.rejected_by_mock_run += 1
            report.failures.append({
                "case_name": case_name,
                "failed_stage": "quality_gate",
                "failed_step": None,
                "root_cause": f"Rejected by case_quality_gate: {reject_reason}",
            })
            continue

        case_result = _mock_run_case(case_handshake, element_registry)
        report.case_results.append(case_result)

        if case_result.passed:
            report.passed += 1
        elif case_result.failed_stage == "template_gap":
            # template_gap count already populated from handshake report;
            # only add to failures list here.
            report.failures.append({
                "case_name": case_result.case_name,
                "failed_stage": case_result.failed_stage,
                "failed_step": case_result.failed_step,
                "root_cause": case_result.root_cause,
            })
        elif case_result.failed_stage == "script_build":
            # script_build failures come from handshake; count as mock_run
            # failure for the report (no separate counter pre-Phase-3).
            report.rejected_by_mock_run += 1
            report.failures.append({
                "case_name": case_result.case_name,
                "failed_stage": case_result.failed_stage,
                "failed_step": case_result.failed_step,
                "root_cause": case_result.root_cause,
            })
        else:
            report.rejected_by_mock_run += 1
            # Look up the failed-step action text from the original case dict
            # (preserves the pre-Phase-3 failures[] action field).
            original_case = cases_by_name.get(case_result.case_name, {})
            report.failures.append({
                "case_name": case_result.case_name,
                "failed_stage": case_result.failed_stage,
                "failed_step": case_result.failed_step,
                "action": next(
                    (s.get("action", "") for s in original_case.get("steps", [])
                     if s.get("step_no") == case_result.failed_step),
                    "",
                ),
                "root_cause": case_result.root_cause,
            })

    report.failed = report.total_cases - report.passed
    report.duration_sec = time.time() - t0

    avg_ms = (report.duration_sec * 1000 / max(1, report.total_cases))
    logger.info(
        "Dry run complete: %d/%d passed, %d template gaps, %d mock failures "
        "(%.1fs, %.2fms/case)",
        report.passed, report.total_cases,
        report.rejected_by_template_gap, report.rejected_by_mock_run,
        report.duration_sec, avg_ms,
    )
    return report


def save_dry_run_report(report: DryRunReport, output_path: Path) -> None:
    """Save dry run report to JSON file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report.to_dict(), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    logger.info("Dry run report saved to %s", output_path)
