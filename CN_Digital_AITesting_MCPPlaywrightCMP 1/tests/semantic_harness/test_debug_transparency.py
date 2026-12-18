"""Unit tests for debug_transparency.py — Phase 3 Task 16 (SubTasks 16.1-16.4).

Covers:
  - 16.1 parse failed cases from failure_classification_report.json
  - 16.2 group by failure_phase x error_type
  - 16.3 batch_failure_summary.json output (phase_distribution,
        top_error_patterns, suggested_fixes)
  - 16.4 graceful handling of missing report
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

import pytest

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._80_heal.debug_transparency import (
    BatchFailureSummary,
    CANONICAL_PHASES,
    DEFAULT_FIX,
    PHASE_FIX,
    TOP_PATTERNS_LIMIT,
    UNKNOWN_ERROR,
    UNKNOWN_PHASE,
    _load_report,
    build_suggested_fixes,
    compute_phase_distribution,
    compute_top_error_patterns,
    extract_error_type,
    extract_failure_phase,
    generate_failure_summary,
    group_failures,
)


# ── Fixtures ───────────────────────────────────────────────────────────────


def _case(
    case_id: str,
    evidence: str,
    suggested_action: str = "",
    **extra: Any,
) -> Dict[str, Any]:
    """Build a minimal failed-case dict."""
    base: Dict[str, Any] = {
        "case_id": case_id,
        "run_guid": f"guid-{case_id}",
        "evidence": evidence,
        "suggested_action": suggested_action,
        "fix_target": "locator",
        "fix_layer": "template",
    }
    base.update(extra)
    return base


# 7 cases spanning all 6 canonical phases. C1 + C5 share TimeoutError, and
# C1 + C7 share the Execute phase, so phase_distribution and
# top_error_patterns are non-uniform.
FAILED_CASES: List[Dict[str, Any]] = [
    _case(
        "C1",
        "Step 3 failed with TimeoutError during Execute phase",
        "Check locator",
    ),
    _case(
        "C2",
        "Standardize phase error: ValueError in step parsing",
        "Review standardization logic",
    ),
    _case(
        "C3",
        "GenPhase script generation failed: RuntimeError in template",
        "Review script generation templates",
    ),
    _case(
        "C4",
        "PreFlight check failed: ConnectionError to MCP server",
        "Check DB/MCP/LLM connectivity",
    ),
    _case(
        "C5",
        "Verify step failed: TimeoutError waiting for result",
        "Review verify step logic",
    ),
    _case(
        "C6",
        "ClosedLoop recording failed: RuntimeError in coordinator",
        "Check recording/closed-loop wiring",
    ),
    _case(
        "C7",
        "Execute phase: strict mode violation on button locator",
        "Check locator/EAD/timeout",
    ),
]


def _write_report(output_dir: Path, cases: List[Dict[str, Any]]) -> Path:
    """Write a failure_classification_report.json wrapping ``cases``."""
    report_path = output_dir / "failure_classification_report.json"
    report_path.write_text(
        json.dumps({"cases": cases}, indent=2), encoding="utf-8",
    )
    return report_path


def _mock_config(output_dir: Path) -> ProjectConfig:
    """Build a ProjectConfig whose output_dir points at ``output_dir``."""
    cfg = ProjectConfig(project_name="test")
    cfg.output_dir = output_dir
    return cfg


# ── Phase / error-type extractors ──────────────────────────────────────────


class TestExtractors:
    """Tests for the phase and error-type extraction helpers."""

    def test_extract_failure_phase_all_canonical(self):
        """Each canonical phase keyword is detected from evidence."""
        pairs = [
            ("PreFlight connectivity lost", "PreFlight"),
            ("Standardize step failed", "Standardize"),
            ("GenPhase generation error", "GenPhase"),
            ("Execute step crashed", "Execute"),
            ("Verify assertion failed", "Verify"),
            ("ClosedLoop wiring broken", "ClosedLoop"),
        ]
        for evidence, expected in pairs:
            assert extract_failure_phase(evidence) == expected, (
                f"Expected {expected} for evidence: {evidence}"
            )

    def test_extract_failure_phase_suggested_action_used(self):
        """Phase is detected from suggested_action when evidence lacks it."""
        assert extract_failure_phase("no keyword", "ClosedLoop fix") == "ClosedLoop"

    def test_extract_failure_phase_unknown_when_no_keyword(self):
        assert extract_failure_phase("something broke") == UNKNOWN_PHASE

    def test_extract_failure_phase_first_match_in_pipeline_order(self):
        """When multiple phase keywords appear, the earliest pipeline phase wins."""
        # PreFlight is checked before Execute.
        assert (
            extract_failure_phase("failed in Execute then PreFlight retry")
            == "PreFlight"
        )

    def test_extract_error_type_exception_class(self):
        """CamelCase exception names are extracted."""
        for exc in ["TimeoutError", "ValueError", "RuntimeError",
                    "ElementNotFoundError"]:
            assert extract_error_type(f"raised {exc} here") == exc

    def test_extract_error_type_pattern_fallback(self):
        """Lowercase patterns map to canonical labels."""
        assert extract_error_type("operation timeout exceeded") == "Timeout"
        assert extract_error_type("strict mode violation") == "StrictModeViolation"
        assert extract_error_type("element not found in DOM") == "ElementNotFound"

    def test_extract_error_type_unknown_fallback(self):
        assert extract_error_type("nothing recognizable") == UNKNOWN_ERROR


# ── SubTask 16.1: parse failed cases ───────────────────────────────────────


class TestParseFailedCases:
    """SubTask 16.1: _load_report parses failed cases from the report file."""

    def test_parse_failed_cases(self, tmp_path: Path):
        """_load_report returns 3 case dicts from a report with 3 cases."""
        cases = FAILED_CASES[:3]
        _write_report(tmp_path, cases)
        parsed = _load_report(tmp_path)

        assert len(parsed) == 3
        assert parsed[0]["case_id"] == "C1"
        assert parsed[1]["case_id"] == "C2"
        assert parsed[2]["case_id"] == "C3"

    def test_parse_accepts_top_level_list(self, tmp_path: Path):
        """_load_report accepts a top-level list (not wrapped in 'cases')."""
        report_path = tmp_path / "failure_classification_report.json"
        report_path.write_text(json.dumps(FAILED_CASES[:2]), encoding="utf-8")

        parsed = _load_report(tmp_path)
        assert len(parsed) == 2

    def test_parse_skips_non_dict_entries(self, tmp_path: Path):
        """Non-dict entries in the report list are skipped."""
        report_path = tmp_path / "failure_classification_report.json"
        report_path.write_text(
            json.dumps([FAILED_CASES[0], "not-a-dict", None, FAILED_CASES[1]]),
            encoding="utf-8",
        )

        parsed = _load_report(tmp_path)
        assert len(parsed) == 2

    def test_parse_accepts_failures_key(self, tmp_path: Path):
        """_load_report accepts a dict wrapping the list under 'failures'."""
        report_path = tmp_path / "failure_classification_report.json"
        report_path.write_text(
            json.dumps({"failures": FAILED_CASES[:2]}), encoding="utf-8",
        )

        parsed = _load_report(tmp_path)
        assert len(parsed) == 2


# ── SubTask 16.2: group by failure_phase x error_type ──────────────────────


class TestGroupByPhase:
    """SubTask 16.2: cases are grouped by (failure_phase, error_type)."""

    def test_group_by_phase(self):
        """group_failures returns (phase, error_type) keys with counts."""
        groups = group_failures(FAILED_CASES)

        # Each key is a (phase, error_type) tuple.
        for (phase, error_type), count in groups.items():
            assert isinstance(phase, str)
            assert isinstance(error_type, str)
            assert count >= 1

        # C1 -> (Execute, TimeoutError), C7 -> (Execute, StrictModeViolation)
        assert groups[("Execute", "TimeoutError")] == 1
        assert groups[("Execute", "StrictModeViolation")] == 1
        # C2 -> (Standardize, ValueError)
        assert groups[("Standardize", "ValueError")] == 1
        # C5 -> (Verify, TimeoutError)
        assert groups[("Verify", "TimeoutError")] == 1
        # C6 -> (ClosedLoop, RuntimeError)
        assert groups[("ClosedLoop", "RuntimeError")] == 1

    def test_group_counts_total_equal_to_case_count(self):
        """Sum of all group counts equals the number of input cases."""
        groups = group_failures(FAILED_CASES)
        assert sum(groups.values()) == len(FAILED_CASES)

    def test_group_merges_duplicate_phase_error_combos(self):
        """Two cases with the same (phase, error_type) merge into one group."""
        dup = [
            _case("D1", "Execute phase TimeoutError", ""),
            _case("D2", "Execute phase TimeoutError again", ""),
        ]
        groups = group_failures(dup)
        assert groups[("Execute", "TimeoutError")] == 2


# ── SubTask 16.3: phase_distribution ───────────────────────────────────────


class TestPhaseDistribution:
    """SubTask 16.3: phase_distribution has correct counts per phase."""

    def test_phase_distribution(self):
        """compute_phase_distribution returns correct counts per phase.

        FAILED_CASES distribution:
          PreFlight=1, Standardize=1, GenPhase=1, Execute=2, Verify=1, ClosedLoop=1
        """
        groups = group_failures(FAILED_CASES)
        dist = compute_phase_distribution(groups)

        # All 6 canonical phases are always present (even when 0).
        for phase in CANONICAL_PHASES:
            assert phase in dist, f"Missing phase {phase}"

        assert dist["PreFlight"] == 1
        assert dist["Standardize"] == 1
        assert dist["GenPhase"] == 1
        assert dist["Execute"] == 2  # C1 + C7
        assert dist["Verify"] == 1
        assert dist["ClosedLoop"] == 1

    def test_phase_distribution_includes_zero_phases(self):
        """Phases with no failures appear with count 0."""
        groups = {("Execute", "TimeoutError"): 3}
        dist = compute_phase_distribution(groups)

        assert dist["Execute"] == 3
        for phase in CANONICAL_PHASES:
            if phase != "Execute":
                assert dist[phase] == 0

    def test_phase_distribution_sums_to_total(self):
        """Sum of phase_distribution equals total failures."""
        groups = group_failures(FAILED_CASES)
        dist = compute_phase_distribution(groups)
        assert sum(dist.values()) == len(FAILED_CASES)


# ── SubTask 16.3: top_error_patterns ───────────────────────────────────────


class TestTopErrorPatterns:
    """SubTask 16.3: top_error_patterns sorted by count, capped at 10."""

    def test_top_error_patterns(self):
        """Patterns are sorted by count (desc); TimeoutError leads with 2.

        FAILED_CASES error types:
          TimeoutError=2 (C1+C5), ValueError=1, RuntimeError=2 (C3+C6),
          ConnectionError=1, StrictModeViolation=1
        """
        groups = group_failures(FAILED_CASES)
        patterns = compute_top_error_patterns(groups)

        # Sorted by count desc, then alphabetically.
        assert all(
            patterns[i]["count"] >= patterns[i + 1]["count"]
            for i in range(len(patterns) - 1)
        )
        # TimeoutError and RuntimeError both have count 2; alphabetical
        # tie-break puts RuntimeError before TimeoutError.
        assert patterns[0]["count"] == 2
        assert patterns[1]["count"] == 2
        assert patterns[0]["pattern"] == "RuntimeError"
        assert patterns[1]["pattern"] == "TimeoutError"
        # Total distinct patterns = 5
        assert len(patterns) == 5

    def test_top_error_patterns_aggregates_across_phases(self):
        """The same error type in two phases contributes to one entry."""
        groups = {
            ("Execute", "TimeoutError"): 1,
            ("Verify", "TimeoutError"): 1,
            ("Standardize", "ValueError"): 3,
        }
        patterns = compute_top_error_patterns(groups)

        assert patterns[0] == {"pattern": "ValueError", "count": 3}
        assert patterns[1] == {"pattern": "TimeoutError", "count": 2}

    def test_top_error_patterns_capped_at_10(self):
        """When >10 distinct patterns, only the top 10 are returned."""
        # 12 distinct patterns with descending counts 12..1.
        groups = {("Execute", f"Error{i}"): (12 - i) for i in range(12)}
        patterns = compute_top_error_patterns(groups)

        assert len(patterns) == TOP_PATTERNS_LIMIT
        # Highest count first; 11th and 12th are dropped.
        assert patterns[0]["count"] == 12
        assert patterns[-1]["count"] == 3

    def test_top_error_patterns_alphabetical_tie_break(self):
        """Equal counts are broken alphabetically by pattern."""
        groups = {
            ("Execute", "ZetaError"): 1,
            ("Execute", "AlphaError"): 1,
            ("Execute", "MidError"): 1,
        }
        patterns = compute_top_error_patterns(groups)

        names = [p["pattern"] for p in patterns]
        assert names == ["AlphaError", "MidError", "ZetaError"]


# ── SubTask 16.3: suggested_fixes ──────────────────────────────────────────


class TestSuggestedFixes:
    """SubTask 16.3: each phase has the correct suggested fix."""

    def test_suggested_fixes_one_entry_per_phase_error_combo(self):
        """Each unique (phase, error_type) produces exactly one fix entry."""
        groups = {
            ("Execute", "TimeoutError"): 5,
            ("Execute", "ValueError"): 2,
            ("Verify", "TimeoutError"): 1,
        }
        fixes = build_suggested_fixes(groups)

        assert len(fixes) == 3
        combos = {(f["phase"], f["pattern"]) for f in fixes}
        assert combos == {
            ("Execute", "TimeoutError"),
            ("Execute", "ValueError"),
            ("Verify", "TimeoutError"),
        }

    def test_suggested_fixes_unknown_phase_uses_default_fix(self):
        """An unknown phase gets DEFAULT_FIX."""
        groups = {("Unknown", "WeirdError"): 1}
        fixes = build_suggested_fixes(groups)

        assert len(fixes) == 1
        assert fixes[0]["phase"] == "Unknown"
        assert fixes[0]["fix"] == DEFAULT_FIX

    def test_suggested_fixes_sorted_canonical_then_unknown(self):
        """Fixes are sorted by canonical phase order, Unknown last."""
        groups = {
            ("ClosedLoop", "RuntimeError"): 1,
            ("PreFlight", "ConnectionError"): 1,
            ("Unknown", "WeirdError"): 1,
        }
        fixes = build_suggested_fixes(groups)

        phases = [f["phase"] for f in fixes]
        assert phases == ["PreFlight", "ClosedLoop", "Unknown"]


# ── SubTask 16.3 + 16.4: generate_failure_summary end-to-end ───────────────


class TestGenerateFailureSummary:
    """End-to-end tests for generate_failure_summary + JSON output."""

    def test_batch_failure_summary_json_written(self, tmp_path: Path):
        """generate_failure_summary writes batch_failure_summary.json with
        the expected structure and returns a matching BatchFailureSummary.
        """
        _write_report(tmp_path, FAILED_CASES)
        fake_config = _mock_config(tmp_path)

        with patch(
            "semantic_harness._80_heal.debug_transparency.ProjectConfig.load",
            return_value=fake_config,
        ):
            summary = generate_failure_summary("test")

        # Returned dataclass is correct.
        assert isinstance(summary, BatchFailureSummary)
        assert summary.total_failures == len(FAILED_CASES)
        assert summary.phase_distribution["Execute"] == 2
        assert summary.phase_distribution["PreFlight"] == 1
        assert len(summary.top_error_patterns) == 5
        assert summary.top_error_patterns[0]["count"] == 2
        # Every canonical phase has a suggested fix entry.
        fix_phases = {f["phase"] for f in summary.suggested_fixes}
        for phase in CANONICAL_PHASES:
            assert phase in fix_phases

        # JSON file is written with the same content.
        summary_path = tmp_path / "batch_failure_summary.json"
        assert summary_path.exists(), "batch_failure_summary.json must be written"
        data = json.loads(summary_path.read_text(encoding="utf-8"))

        assert data["total_failures"] == len(FAILED_CASES)
        assert set(data["phase_distribution"].keys()) >= set(CANONICAL_PHASES)
        assert data["phase_distribution"]["Execute"] == 2
        assert isinstance(data["top_error_patterns"], list)
        assert isinstance(data["suggested_fixes"], list)
        # Each suggested_fix entry has the required keys.
        for fix in data["suggested_fixes"]:
            assert {"phase", "pattern", "fix"} <= set(fix.keys())

    def test_summary_written_even_when_all_cases_one_phase(self, tmp_path: Path):
        """A batch where all failures share one phase still produces valid
        output with the other phases at 0."""
        single_phase = [
            _case("S1", "Execute TimeoutError", ""),
            _case("S2", "Execute ValueError", ""),
        ]
        _write_report(tmp_path, single_phase)
        fake_config = _mock_config(tmp_path)

        with patch(
            "semantic_harness._80_heal.debug_transparency.ProjectConfig.load",
            return_value=fake_config,
        ):
            summary = generate_failure_summary("test")

        assert summary.total_failures == 2
        assert summary.phase_distribution["Execute"] == 2
        for phase in CANONICAL_PHASES:
            if phase != "Execute":
                assert summary.phase_distribution[phase] == 0
        # Two distinct error types -> two fix entries, both Execute.
        execute_fixes = [f for f in summary.suggested_fixes if f["phase"] == "Execute"]
        assert len(execute_fixes) == 2


# ── SubTask 16.4: missing report handled gracefully ────────────────────────


class TestMissingReport:
    """SubTask 16.4: missing failure_classification_report.json -> empty summary."""

    def test_missing_report_handled_gracefully(self, tmp_path: Path):
        """When the report is absent, an empty summary is returned and
        batch_failure_summary.json is still written with empty contents.
        No exception is raised.
        """
        # tmp_path has NO failure_classification_report.json.
        fake_config = _mock_config(tmp_path)

        with patch(
            "semantic_harness._80_heal.debug_transparency.ProjectConfig.load",
            return_value=fake_config,
        ):
            summary = generate_failure_summary("test")

        assert isinstance(summary, BatchFailureSummary)
        assert summary.total_failures == 0
        for phase in CANONICAL_PHASES:
            assert summary.phase_distribution.get(phase, 0) == 0
        assert summary.top_error_patterns == []
        assert summary.suggested_fixes == []

        # The empty summary is still written to disk.
        summary_path = tmp_path / "batch_failure_summary.json"
        assert summary_path.exists()
        data = json.loads(summary_path.read_text(encoding="utf-8"))
        assert data["total_failures"] == 0
        assert data["top_error_patterns"] == []
        assert data["suggested_fixes"] == []

    def test_malformed_report_handled_gracefully(self, tmp_path: Path):
        """A malformed (invalid JSON) report also yields an empty summary."""
        report_path = tmp_path / "failure_classification_report.json"
        report_path.write_text("{not valid json", encoding="utf-8")
        fake_config = _mock_config(tmp_path)

        with patch(
            "semantic_harness._80_heal.debug_transparency.ProjectConfig.load",
            return_value=fake_config,
        ):
            summary = generate_failure_summary("test")

        assert summary.total_failures == 0
        assert summary.suggested_fixes == []

    def test_empty_report_list_yields_empty_summary(self, tmp_path: Path):
        """A report with an empty cases list yields an empty summary."""
        _write_report(tmp_path, [])
        fake_config = _mock_config(tmp_path)

        with patch(
            "semantic_harness._80_heal.debug_transparency.ProjectConfig.load",
            return_value=fake_config,
        ):
            summary = generate_failure_summary("test")

        assert summary.total_failures == 0
        assert summary.top_error_patterns == []
        assert summary.suggested_fixes == []
