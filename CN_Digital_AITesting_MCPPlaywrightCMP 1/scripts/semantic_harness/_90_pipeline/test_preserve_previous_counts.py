"""Unit tests for PipelineRunReport._preserve_previous_counts.

Covers the Harness Console bug where skip/reused stages showed 0 counts:
on the SECOND consecutive incremental run (--from-stage / --case-id /
cases-driven mode), the previous report's stages are already
skipped/reused — even though their counts were preserved by the run
before — so the old guard
``prev.get("status") not in ("success", "partial"): continue``
refused to copy and the counts reset to zero.

Fix under test: a skipped/reused prev stage with output_count > 0 is a
preserved-count carrier and MUST be copied from.

Scenario walkthrough (test_consecutive_incremental_runs):
  1. Full run        — source_probe success 562/561 → report on disk.
  2. Incremental #1  — source_probe reused 0/0 → preserved 562/561,
                       report written with status=reused + 562/561.
  3. Incremental #2  — source_probe reused 0/0 again → must STILL
                       preserve 562/561 (regression: was 0/0).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._90_pipeline.test_preserve_previous_counts
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._90_pipeline.pipeline_run_report import PipelineRunReport


def _write_prev_report(output_dir: Path, stages: list) -> None:
    """Write a minimal pipeline_run_report.json with the given stages."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "pipeline_run_report.json").write_text(
        json.dumps({"project": "t", "stages": stages}), encoding="utf-8"
    )


def _new_report_with_stage(
    status: str, input_count: int = 0, output_count: int = 0
) -> PipelineRunReport:
    report = PipelineRunReport()
    report.record_stage(
        "source_probe", status, input_count, output_count, [], 0, None, None, []
    )
    return report


def test_consecutive_incremental_runs() -> None:
    """Two incremental runs in a row must both keep the full-run counts."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)

        # Run 1: full run — stage actually executed.
        full = _new_report_with_stage("success", 562, 561)
        _write_prev_report(
            out,
            [
                {
                    "stage_name": "source_probe",
                    "status": "success",
                    "input_count": 562,
                    "output_count": 561,
                    "dropped": [{"case_id": "x", "reason": "r"}],
                    "duration_ms": 12300,
                }
            ],
        )

        # Run 2: first incremental run — stage reused with 0/0.
        inc1 = _new_report_with_stage("reused")
        inc1._preserve_previous_counts(str(out))
        assert inc1.stages[0]["input_count"] == 562, inc1.stages[0]
        assert inc1.stages[0]["output_count"] == 561, inc1.stages[0]
        assert inc1.stages[0]["duration_ms"] == 12300, inc1.stages[0]
        assert len(inc1.stages[0]["dropped"]) == 1, inc1.stages[0]
        # Status stays reused — only counts are preserved.
        assert inc1.stages[0]["status"] == "reused"

        # Run 2 finalized → its (preserved) report becomes the prev file.
        _write_prev_report(out, inc1.stages)

        # Run 3: SECOND consecutive incremental run — regression case.
        inc2 = _new_report_with_stage("reused")
        inc2._preserve_previous_counts(str(out))
        assert inc2.stages[0]["input_count"] == 562, (
            f"second incremental run lost counts: {inc2.stages[0]}"
        )
        assert inc2.stages[0]["output_count"] == 561, inc2.stages[0]


def test_preserved_skipped_prev_stage_is_copyable() -> None:
    """Prev stage skipped WITH preserved counts (output>0) → copy allowed."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        _write_prev_report(
            out,
            [
                {
                    "stage_name": "gen_cases",
                    "status": "skipped",
                    "input_count": 561,
                    "output_count": 490,
                    "dropped": [],
                    "duration_ms": 45000,
                }
            ],
        )
        report = _new_report_with_stage("skipped")
        report.stages[0]["stage_name"] = "gen_cases"
        report._preserve_previous_counts(str(out))
        assert report.stages[0]["input_count"] == 561, report.stages[0]
        assert report.stages[0]["output_count"] == 490, report.stages[0]


def test_zero_count_prev_stage_is_not_copied() -> None:
    """Prev skipped stage with 0/0 (never preserved) → no stale-zero copy."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        _write_prev_report(
            out,
            [
                {
                    "stage_name": "source_probe",
                    "status": "skipped",
                    "input_count": 0,
                    "output_count": 0,
                    "dropped": [],
                    "duration_ms": 0,
                }
            ],
        )
        report = _new_report_with_stage("reused")
        report._preserve_previous_counts(str(out))
        assert report.stages[0]["input_count"] == 0, report.stages[0]
        assert report.stages[0]["output_count"] == 0, report.stages[0]


def test_failed_prev_stage_is_not_copied() -> None:
    """Prev stage failed → not a real-run count source → no copy."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        _write_prev_report(
            out,
            [
                {
                    "stage_name": "source_probe",
                    "status": "failed",
                    "input_count": 562,
                    "output_count": 100,
                    "dropped": [],
                    "duration_ms": 999,
                }
            ],
        )
        report = _new_report_with_stage("reused")
        report._preserve_previous_counts(str(out))
        assert report.stages[0]["output_count"] == 0, report.stages[0]


def test_ran_stage_keeps_own_counts() -> None:
    """Current stage ran (output>0) → keeps its own counts, no overwrite."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        _write_prev_report(
            out,
            [
                {
                    "stage_name": "source_probe",
                    "status": "success",
                    "input_count": 562,
                    "output_count": 561,
                    "dropped": [],
                    "duration_ms": 12300,
                }
            ],
        )
        report = _new_report_with_stage("reused", 10, 8)
        report._preserve_previous_counts(str(out))
        assert report.stages[0]["input_count"] == 10, report.stages[0]
        assert report.stages[0]["output_count"] == 8, report.stages[0]


def test_no_prev_report_is_noop() -> None:
    """Missing previous report file → silently no-op."""
    with tempfile.TemporaryDirectory() as tmp:
        report = _new_report_with_stage("skipped")
        report._preserve_previous_counts(str(Path(tmp) / "nonexistent"))
        assert report.stages[0]["output_count"] == 0, report.stages[0]


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
