"""Pipeline funnel tracker — observability for case flow through pipeline stages.

Records input/output counts and dropped items at each pipeline stage and
sub-stage where cases (or upstream artifacts) are filtered. Persists the
funnel to ``stage_funnel.json`` for post-run audit (spec
``arch-debt-paydown-from-phase4-audit`` Wave 2 Task 4).

Design:
  - :class:`FunnelTracker` is a list of :class:`FunnelStage` entries
    (name + input + output + dropped).
  - Stages are recorded via ``tracker.record(name, input, output, dropped)``
    at the natural funnel points inside ``run_pipeline.py``. The set of
    recorded stages is NOT hardcoded — the tracker records whatever the
    pipeline emits, so adding/removing stages does not require tracker changes.
  - :meth:`FunnelTracker.save` writes a JSON envelope with
    ``total_input`` / ``total_output`` / ``total_dropped`` + per-stage
    breakdown + ``generated_at`` timestamp.
  - The tracker is NON-BLOCKING: failures inside ``record()`` / ``save()``
    log a warning but never raise (per spec §13.8 — observability must not
    crash the pipeline).

Funnel points (per real pipeline flow, NOT hardcoded count):
  Top-level stages (7-stage model per spec §A5):
    - source_probe       → output: element count
    - runtime_census     → output: pages probed
    - semantic_builder   → output: intent count
    - semantic_finalize  → output: pages complete
    - case_generator     → output: case count (after dna_handshake)
    - validation         → output: case count (after audit + dry_run)
    - import_postprocess → output: imported count

  Sub-stage funnel points (where cases are actually dropped):
    - case_generator_v2      → output: initial cases
    - case_matrix_generators → output: cases after domain case merge
    - dna_handshake          → dropped: template_gap + script_build
    - dry_run_audit          → dropped: cases failed semantic audit
    - convergence_audit      → dropped: cases rejected by convergence
    - dry_run_engine         → dropped: cases failed mock run
    - case_quality_gate      → dropped: cases rejected by quality gate
    - case_importer          → dropped: cases dropped pre-import

Dropped entry contract (spec Wave 2 Task 4):
  Each entry in ``dropped`` is a dict with at least ``case_id`` and
  ``reason``. ``case_id`` prefers the case's ``case_id`` field, falling
  back to ``case_name`` then to a synthetic index (mirrors
  :func:`semantic_harness._99_audit.case_quality_gate._case_id`).
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Dropped entry helpers ───────────────────────────────────────────────────

def case_identifier(case: Dict[str, Any], fallback_index: int = 0) -> str:
    """Return a stable identifier for a case dict.

    Mirrors :func:`semantic_harness._99_audit.case_quality_gate._case_id`:
    prefers ``case_id``, falls back to ``case_name``, then to a synthetic
    ``case_<N>``. Used by the funnel tracker so dropped entries always
    carry a non-empty ``case_id`` field regardless of producer.
    """
    cid = case.get("case_id") or ""
    if cid:
        return str(cid)
    cname = case.get("case_name") or ""
    if cname:
        return str(cname)
    return f"case_{fallback_index + 1}"


def dropped_entry(case: Any, reason: str, fallback_index: int = 0) -> Dict[str, str]:
    """Build a ``{"case_id": ..., "reason": ...}`` entry from a case object/dict.

    Accepts either a case dict (the common shape in the pipeline) or a
    case result object exposing ``case_name`` / ``case_id`` attributes
    (e.g. ``CaseHandshakeResult`` / ``CaseDryRunResult``).
    """
    if isinstance(case, dict):
        cid = case_identifier(case, fallback_index)
    else:
        cid = str(
            getattr(case, "case_id", "")
            or getattr(case, "case_name", "")
            or f"case_{fallback_index + 1}"
        )
    return {"case_id": cid, "reason": str(reason) if reason else "(unknown)"}


# ── Dataclasses ─────────────────────────────────────────────────────────────

@dataclass
class FunnelStage:
    """One pipeline stage's funnel measurement.

    Attributes:
        name: Stage or sub-stage name (e.g. ``"case_generator"``,
            ``"dna_handshake"``, ``"case_importer"``).
        input_count: Items entering the stage (cases, elements, pages —
            whatever is meaningful for this stage). 0 for sources.
        output_count: Items leaving the stage successfully.
        dropped: List of ``{"case_id": ..., "reason": ...}`` entries for
            items filtered/dropped at this stage. Empty for stages that
            don't filter.
    """
    name: str
    input_count: int
    output_count: int
    dropped: List[Dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── FunnelTracker ───────────────────────────────────────────────────────────

class FunnelTracker:
    """Collects :class:`FunnelStage` entries across a pipeline run.

    Usage inside ``run_pipeline.py``::

        tracker = FunnelTracker()
        # ... run source_probe ...
        tracker.record("source_probe", input_count=0, output_count=len(elements), dropped=[])
        # ... run case_generator ...
        tracker.record("case_generator_v2", input_count=0, output_count=len(cases), dropped=[])
        tracker.record("dna_handshake", input_count=len(cases),
                       output_count=report.cases_with_scripts,
                       dropped=[dropped_entry(c, "template_gap") for c in ...])
        # ... at end of pipeline ...
        tracker.save(output_dir / "stage_funnel.json")

    The tracker is NON-BLOCKING: ``record()`` and ``save()`` catch all
    exceptions and log a warning so observability never crashes the pipeline.
    """

    def __init__(self) -> None:
        self.stages: List[FunnelStage] = []

    def record(
        self,
        name: str,
        input_count: int,
        output_count: int,
        dropped: Optional[List[Dict[str, str]]] = None,
    ) -> None:
        """Append a funnel measurement. Non-raising.

        Args:
            name: Stage or sub-stage name.
            input_count: Items entering the stage.
            output_count: Items leaving the stage successfully.
            dropped: Optional list of ``{"case_id", "reason"}`` dicts.
        """
        try:
            stage = FunnelStage(
                name=str(name) if name else "(unnamed)",
                input_count=int(input_count or 0),
                output_count=int(output_count or 0),
                dropped=list(dropped or []),
            )
            self.stages.append(stage)
        except Exception as exc:  # noqa: BLE001 — observability must not raise
            logger.warning(
                "FunnelTracker.record('%s') failed: %s — funnel entry skipped",
                name, exc,
            )

    def save(self, path: Path) -> None:
        """Write the funnel JSON to ``path``. Non-raising.

        Writes a stable envelope:
          {
            "total_input":  <first stage input>,
            "total_output": <last stage output>,
            "total_dropped": <sum of dropped lengths>,
            "stages": [ {name, input, output, dropped}, ... ],
            "generated_at": "<iso timestamp>"
          }

        Creates parent directories as needed. Failures log a warning and
        return without raising.
        """
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            total_input = self.stages[0].input_count if self.stages else 0
            total_output = self.stages[-1].output_count if self.stages else 0
            total_dropped = sum(len(s.dropped) for s in self.stages)
            data = {
                "total_input": total_input,
                "total_output": total_output,
                "total_dropped": total_dropped,
                "stages": [s.to_dict() for s in self.stages],
                "generated_at": datetime.now().isoformat(),
            }
            path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            logger.info(
                "FunnelTracker saved %d stage(s) to %s "
                "(input=%d, output=%d, dropped=%d)",
                len(self.stages), path, total_input, total_output, total_dropped,
            )
        except Exception as exc:  # noqa: BLE001 — observability must not raise
            logger.warning(
                "FunnelTracker.save('%s') failed: %s — stage_funnel.json not written",
                path, exc,
            )

    # ── Convenience accessors (used by tests) ───────────────────────────

    def stage_names(self) -> List[str]:
        """Return the list of recorded stage names (in record order)."""
        return [s.name for s in self.stages]

    def find(self, name: str) -> Optional[FunnelStage]:
        """Return the first recorded stage with ``name``, or None."""
        for stage in self.stages:
            if stage.name == name:
                return stage
        return None


__all__ = [
    "FunnelStage",
    "FunnelTracker",
    "case_identifier",
    "dropped_entry",
]
