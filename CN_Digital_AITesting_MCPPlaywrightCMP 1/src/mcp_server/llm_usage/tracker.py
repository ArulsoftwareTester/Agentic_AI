"""Thread-safe singleton tracker for per-call-site LLM usage status.

Per spec Phase 1 (integrate-llm-augmentation-into-pipeline):
  - Singleton (one instance per process)
  - Thread-safe (pipeline runs in background thread)
  - Tracks per-call-site: status, call_count, last_called, cost_estimate
  - Tracks pipeline-level flags: llm_augmented, llm_diagnose
  - When no pipeline is running OR --llm-augmented is off, all sites
    show "disabled"

The tracker is consumed by:
  - API endpoint ``/api/harness/llm-usage-status`` (api.py builder)
  - Future: pipeline run_pipeline.py records calls as LLM modules execute

This module is intentionally framework-agnostic and has no dependency on
Starlette/FastAPI — it is plain Python.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Call site catalog ──────────────────────────────────────────────────────
# Mirrors the frontend LLM_CATEGORIES list (HarnessShowcase.tsx lines
# 925-1220) and the spec's call_sites list. Each entry is a static
# contract (id, category, name, file, purpose); the runtime telemetry
# (status, call_count, last_called, cost_estimate) is filled in by
# record_call() / reset_pipeline_state() at runtime.
#
# Keep this list in sync with the frontend LLM_CATEGORIES array and the
# spec call_sites list. The "id" prefix (L1..L12) is the Layer number
# from the spec ontology-llm-augmentation-and-scale.
CALL_SITES: List[Dict[str, str]] = [
    {
        "id": "L1-doc-rules",
        "category": "entity_classification",
        "name": "Doc Rules (Entity Classification)",
        "file": "semantic_harness/_20_doc_probe/doc_rule_extractor.py",
        "purpose": "Document text → business rules + entity classification",
    },
    {
        "id": "L2-ontology-filler",
        "category": "ontology",
        "name": "Ontology LLM Filler",
        "file": "semantic_harness/_05_ontology/ontology_llm_filler.py",
        "purpose": "Infer entity_properties/scenarios from source AST",
    },
    {
        "id": "L3-case-augmentation",
        "category": "case_generation",
        "name": "Case Generation (L3 Augmentation)",
        "file": "semantic_harness/_60_generator/case_generator_v2.py",
        "purpose": "Ontology + rules → augmented test cases",
    },
    {
        "id": "L4-business-flow",
        "category": "business_flow",
        "name": "Business Flow Probe",
        "file": "semantic_harness/_30_runtime_probe/business_flow_probe.py",
        "purpose": "PRD/DOM → cross-object + core business flows",
    },
    {
        "id": "L5-static-probe",
        "category": "static_probe",
        "name": "Static Probe (Selector Enhancement)",
        "file": "semantic_harness/_10_static_probe/llm_static_probe.py",
        "purpose": "Source code → robust selector suggestion",
    },
    {
        "id": "L5-cq-reference",
        "category": "cq_generation",
        "name": "CQ Generation (Reference)",
        "file": "semantic_harness/_30_probe/cq_llm_augment.py",
        "purpose": "PRD text → CQ candidate pool (R1-R8 gate)",
    },
    {
        "id": "L5b-cq-review",
        "category": "cq_generation",
        "name": "CQ Generation (Review)",
        "file": "semantic_harness/_30_probe/cq_llm_augment.py",
        "purpose": "LLM reviews existing CQs for quality/ambiguity (Phase 2)",
    },
    {
        "id": "L5c-cq-feedback",
        "category": "cq_generation",
        "name": "CQ Generation (Feedback)",
        "file": "semantic_harness/_80_feedback/cq_feedback_runner.py",
        "purpose": "LLM analyzes failed CQ executions → improvements (Phase 2)",
    },
    {
        "id": "L6-case-matrix",
        "category": "case_generation",
        "name": "Case Matrix Generator",
        "file": "semantic_harness/_05_ontology/case_matrix_generator.py",
        "purpose": "LLM-enhanced case matrix source",
    },
    {
        "id": "L7-batch-standardization",
        "category": "batch_standardization",
        "name": "Batch Standardization (Dry-Run NL Polish)",
        "file": "semantic_harness/_65_dryrun/batch_standardizer.py",
        "purpose": "Batch of up to 10 NL steps → standardized wording",
    },
    {
        "id": "L8-failure-analysis",
        "category": "failure_analysis",
        "name": "Failure Analysis (Closed-Loop Fix)",
        "file": "semantic_harness/_70_closed_loop/fix_suggester.py",
        "purpose": "Failure context → actionable fix suggestion",
    },
    {
        "id": "L9-runtime-routing",
        "category": "runtime_llm_routing",
        "name": "Runtime LLM Routing (C# Orchestrator)",
        "file": "Orchestrator/OrchestratorStepExecutor.cs",
        "purpose": "FastPath miss → LLM resolves intent → Playwright script",
    },
    {
        "id": "L10-failure-diagnosis",
        "category": "failure_diagnosis",
        "name": "Failure Diagnosis (C# LLM Fallback)",
        "file": "FailureAnalysisBLL.cs",
        "purpose": "Rule-based empty → LLM fallback diagnosis",
    },
    {
        "id": "L11-breaking-change",
        "category": "breaking_change",
        "name": "Breaking Change Analysis (Hybrid C# + LLM)",
        "file": "BreakingChangeBLL.cs",
        "purpose": "Hybrid C# pre-filter + LLM precision judgment",
    },
    {
        "id": "L12-recording-nl",
        "category": "recording_nl",
        "name": "Recording → NL Conversion (Planned)",
        "file": "Recording/RecordingCoordinator.cs",
        "purpose": "MCP recorded actions → NL step descriptions",
    },
]

# Valid status values per spec
VALID_STATUSES = (
    "disabled",   # not enabled (no flag, no pipeline)
    "enabled",    # enabled but not yet called
    "running",    # currently executing
    "succeeded",  # completed successfully
    "failed",     # completed with error
    "fallback",   # attempted, fell back to rule-based
)


def _now_iso() -> str:
    """Return current UTC time as ISO 8601 string."""
    return datetime.now(timezone.utc).isoformat()


class LlmUsageTracker:
    """Thread-safe singleton tracking per-call-site LLM usage status.

    Singleton semantics: instantiating this class multiple times returns
    the same instance. Use ``LlmUsageTracker()`` anywhere in the process
    to access the same shared state.

    Thread safety: all public methods acquire a re-entrant lock so they
    can be called from the pipeline background thread and the API
    request handler thread concurrently without races.

    Public API:
      - record_call(site_id, status, cost=0.0)
      - get_status() -> dict
      - set_pipeline_flags(llm_augmented, llm_diagnose)
      - reset_pipeline_state()  # called by run_pipeline at start
      - reset()  # full reset (used by tests)
    """

    _instance: Optional["LlmUsageTracker"] = None
    _instance_lock = threading.Lock()

    def __new__(cls) -> "LlmUsageTracker":
        """Singleton: returns the same instance per process."""
        # Double-checked locking pattern for thread-safe singleton
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False  # type: ignore[attr-defined]
        return cls._instance

    def __init__(self) -> None:
        """Initialize state once. Subsequent calls are no-ops (singleton).

        The ``_initialized`` flag guards against re-initialization when
        ``__init__`` is called on the singleton instance multiple times.
        """
        if getattr(self, "_initialized", False):
            return
        self._lock = threading.RLock()
        # Per-call-site runtime telemetry. Keyed by site_id.
        # Each value is a dict with: status, call_count, last_called,
        # cost_estimate, file, purpose (static fields merged in
        # get_status()).
        self._sites: Dict[str, Dict[str, Any]] = {
            site["id"]: {
                "status": "disabled",
                "call_count": 0,
                "last_called": None,
                "cost_estimate": 0.0,
            }
            for site in CALL_SITES
        }
        # Pipeline-level flags (set by run_pipeline at start)
        self._llm_augmented = False
        self._llm_diagnose = False
        self._pipeline_running = False
        self._initialized = True

    # ── Public methods (all thread-safe) ────────────────────────────────

    def set_pipeline_flags(
        self,
        llm_augmented: bool,
        llm_diagnose: bool,
        running: bool = True,
    ) -> None:
        """Set pipeline-level flags. Called by run_pipeline at start.

        When ``running`` is True and ``llm_augmented`` is True, all sites
        (except L10/L11/L12 which are C#/planned) move to "enabled"
        status. When ``llm_augmented`` is False, all sites stay "disabled".

        Args:
            llm_augmented: state of --llm-augmented flag
            llm_diagnose: state of --llm-diagnose flag (Phase 4)
            running: whether a pipeline run is in progress
        """
        with self._lock:
            self._llm_augmented = bool(llm_augmented)
            self._llm_diagnose = bool(llm_diagnose)
            self._pipeline_running = bool(running)
            # Recompute per-site status based on flags
            for site_id in self._sites:
                self._sites[site_id]["status"] = self._compute_default_status(site_id)
            logger.info(
                "[LlmUsageTracker] set_pipeline_flags: "
                "llm_augmented=%s, llm_diagnose=%s, running=%s",
                self._llm_augmented, self._llm_diagnose, self._pipeline_running,
            )

    def _compute_default_status(self, site_id: str) -> str:
        """Compute default status for a site given current pipeline flags.

        - L10 (failure_diagnosis) and L11 (breaking_change) are gated by
          ``--llm-diagnose`` (per spec Phase 4 wiring)
        - All other sites are gated by ``--llm-augmented``
        - L12 (recording_nl) is "Planned" — always disabled for now
        - When pipeline is not running OR flag is off → "disabled"
        """
        if not self._pipeline_running:
            return "disabled"
        # L12 is planned, not yet implemented
        if site_id == "L12-recording-nl":
            return "disabled"
        # L10/L11 are diagnose-gated
        if site_id in ("L10-failure-diagnosis", "L11-breaking-change"):
            return "enabled" if self._llm_diagnose else "disabled"
        # All other sites are augmented-gated
        return "enabled" if self._llm_augmented else "disabled"

    def record_call(
        self,
        site_id: str,
        status: str,
        cost: float = 0.0,
    ) -> None:
        """Record an LLM call result for a call site.

        Increments call_count, updates last_called to now, accumulates
        cost_estimate, and sets the per-site status.

        Args:
            site_id: One of CALL_SITES ids (e.g., "L2-ontology-filler").
            status: One of VALID_STATUSES ("running", "succeeded",
                "failed", "fallback"). "enabled"/"disabled" should be
                set via set_pipeline_flags, not here.
            cost: Estimated USD cost for this call (added to running
                total).

        If site_id is unknown, logs a warning and does nothing (defensive
        — pipeline should never call unknown site ids, but a typo would
        not crash the pipeline).
        """
        if status not in VALID_STATUSES:
            logger.warning(
                "[LlmUsageTracker] record_call: invalid status=%r "
                "(valid: %s) — ignoring",
                status, VALID_STATUSES,
            )
            return
        with self._lock:
            if site_id not in self._sites:
                logger.warning(
                    "[LlmUsageTracker] record_call: unknown site_id=%r — "
                    "ignoring (valid: %s)",
                    site_id, [s["id"] for s in CALL_SITES],
                )
                return
            site = self._sites[site_id]
            # Only count as a "call" if status is running/succeeded/failed/
            # fallback. Calling record_call with "enabled"/"disabled" is a
            # no-op flag refresh (use set_pipeline_flags for that).
            if status in ("running", "succeeded", "failed", "fallback"):
                site["call_count"] = site["call_count"] + 1
                site["cost_estimate"] = round(
                    float(site["cost_estimate"]) + float(cost), 6
                )
                site["last_called"] = _now_iso()
            site["status"] = status

    def mark_pipeline_finished(self) -> None:
        """Mark the pipeline as no longer running.

        Sites that were "running"/"enabled" move to "disabled" (since no
        pipeline is active). Sites that were "succeeded"/"failed"/
        "fallback" keep their terminal status (so the UI shows the last
        pipeline's result) — they will be reset to "disabled" on the
        next set_pipeline_flags call.
        """
        with self._lock:
            self._pipeline_running = False
            for site_id, site in self._sites.items():
                if site["status"] in ("running", "enabled"):
                    site["status"] = "disabled"

    def get_status(self) -> Dict[str, Any]:
        """Build the full status payload for the API endpoint.

        Returns a dict with shape::

            {
                "llm_augmented": bool,
                "llm_diagnose": bool,
                "pipeline_running": bool,
                "call_sites": [
                    {
                        "id": "L2-ontology-filler",
                        "category": "ontology",
                        "name": "Ontology LLM Filler",
                        "status": "disabled",
                        "call_count": 0,
                        "last_called": null,
                        "cost_estimate": 0.0,
                        "file": "semantic_harness/_05_ontology/ontology_llm_filler.py",
                        "purpose": "Infer entity_properties/scenarios from source AST"
                    },
                    ...
                ]
            }

        The ``call_sites`` list is in the same order as CALL_SITES so
        the frontend renders deterministically.
        """
        with self._lock:
            call_sites: List[Dict[str, Any]] = []
            for site_def in CALL_SITES:
                site_id = site_def["id"]
                runtime = self._sites.get(site_id, {})
                call_sites.append({
                    "id": site_id,
                    "category": site_def["category"],
                    "name": site_def["name"],
                    "status": runtime.get("status", "disabled"),
                    "call_count": runtime.get("call_count", 0),
                    "last_called": runtime.get("last_called"),
                    "cost_estimate": round(
                        float(runtime.get("cost_estimate", 0.0)), 6
                    ),
                    "file": site_def["file"],
                    "purpose": site_def["purpose"],
                })
            return {
                "llm_augmented": self._llm_augmented,
                "llm_diagnose": self._llm_diagnose,
                "pipeline_running": self._pipeline_running,
                "call_sites": call_sites,
            }

    def reset(self) -> None:
        """Full reset to initial state. Used by tests.

        Clears all per-site telemetry and resets pipeline flags to False.
        """
        with self._lock:
            for site_id in self._sites:
                self._sites[site_id] = {
                    "status": "disabled",
                    "call_count": 0,
                    "last_called": None,
                    "cost_estimate": 0.0,
                }
            self._llm_augmented = False
            self._llm_diagnose = False
            self._pipeline_running = False


def get_tracker() -> LlmUsageTracker:
    """Module-level accessor for the singleton tracker instance.

    Convenience function for callers that prefer a function call over
    instantiation. Returns the same instance as ``LlmUsageTracker()``.
    """
    return LlmUsageTracker()
