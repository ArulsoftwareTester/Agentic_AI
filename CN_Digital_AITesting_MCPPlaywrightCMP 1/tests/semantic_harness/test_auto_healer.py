"""Unit tests for _80_heal/auto_healer.py (Phase 3 Task 13, SubTasks 13.9-13.10).

Covers:
    SubTask 13.9 — test_auto_healer_class_a_through_e:
        1. test_heal_class_a_case_desc          — Class A healed (case_desc_patch)
        2. test_heal_class_b_semantic           — Class B healed (semantic_extender)
        3. test_heal_class_c_locator            — Class C healed (locator_extender)
        4. test_heal_class_d_env_timeout        — Class D healed (retry_2x_timeout)
        5. test_heal_class_e_unknown_to_review_queue — Class E NOT healed → review queue
        6. test_max_one_cycle_per_case          — duplicate case_name skipped
    SubTask 13.10 — test_auto_heal_effectiveness_tracking:
        7. test_effectiveness_tracking_low_success_flagged — <20% class flagged
        8. test_effectiveness_tracking_high_success_not_flagged
        9. test_auto_heal_report_json_written   — auto_heal_report.json output
       10. test_review_queue_json_written       — review_queue.json output
       11. test_missing_failure_report_returns_empty
       12. test_per_class_success_rate_calculation
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from semantic_harness._80_heal.auto_healer import (
    AutoHealReport,
    HealResult,
    _heal_class_a,
    _heal_class_b,
    _heal_class_c,
    _heal_class_d,
    _heal_class_e,
    auto_heal,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


def _classification(letter: str, *, name: str = "", evidence: str = "") -> Dict[str, Any]:
    """Build a single classification dict matching feedback_classifier schema."""
    return {
        "classification_id": {"A": 3, "B": 2, "C": 1, "D": 7, "E": 4}.get(letter, 4),
        "classification_letter": letter,
        "classification_name": name or f"class_{letter.lower()}",
        "fix_target": "stub",
        "fix_layer": "stub",
        "evidence": evidence or f"evidence for class {letter}",
        "suggested_action": "stub action",
    }


def _case(
    case_name: str,
    letter: str,
    *,
    evidence: str = "",
    page: str = "TestPage",
) -> Dict[str, Any]:
    """Build a minimal failed-case dict for the failure_classification_report."""
    return {
        "case_name": case_name,
        "page": page,
        "classifications": [_classification(letter, evidence=evidence)],
    }


def _write_failure_report(tmp_path: Path, cases: List[Dict[str, Any]]) -> Path:
    """Write a sample failure_classification_report.json to tmp_path.

    Returns the path to the written file. Schema matches what auto_healer
    reads: top-level ``cases`` list, each case has ``case_name`` and
    ``classifications`` (list with ``classification_letter``).
    """
    report_path = tmp_path / "failure_classification_report.json"
    payload = {
        "project": "testing_coworker",
        "total_cases": len(cases),
        "failed": len(cases),
        "cases": cases,
    }
    report_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return report_path


# ── SubTask 13.9: test_auto_healer_class_a_through_e ──────────────────────


class TestHealClassA:
    """Test 1: Class A (case_desc) → healed, action='case_desc_patch'."""

    def test_heal_class_a_case_desc(self):
        """Class A case is healed with case_desc_patch action (stub)."""
        case = _case("Case A (P1)", "A", evidence="step count < 4")
        result = _heal_class_a(case)
        assert isinstance(result, HealResult)
        assert result.case_name == "Case A (P1)"
        assert result.classification == "A"
        assert result.healed is True
        assert result.action_taken == "case_desc_patch"
        assert "case_generator" in result.detail

    def test_heal_class_a_via_auto_heal(self, tmp_path):
        """End-to-end: Class A case in report → healed in auto_heal output."""
        report_path = _write_failure_report(
            tmp_path, [_case("Case A (P1)", "A")]
        )
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.total_cases == 1
        assert report.healed == 1
        assert report.per_class["A"]["healed"] == 1
        assert report.per_class["A"]["success_rate"] == 1.0


class TestHealClassB:
    """Test 2: Class B (semantic) → healed, action='semantic_extender'."""

    def test_heal_class_b_semantic(self):
        """Class B case is healed with semantic_extender action (stub)."""
        case = _case("Case B (P2)", "B", evidence="validation not triggered")
        result = _heal_class_b(case)
        assert isinstance(result, HealResult)
        assert result.classification == "B"
        assert result.healed is True
        assert result.action_taken == "semantic_extender"
        assert "semantic_extender" in result.detail

    def test_heal_class_b_via_auto_heal(self, tmp_path):
        """End-to-end: Class B case → healed in auto_heal output."""
        report_path = _write_failure_report(
            tmp_path, [_case("Case B (P2)", "B")]
        )
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.per_class["B"]["healed"] == 1
        assert report.per_class["B"]["success_rate"] == 1.0


class TestHealClassC:
    """Test 3: Class C (locator) → healed, action='locator_extender'."""

    def test_heal_class_c_locator(self):
        """Class C case is healed with locator_extender action (stub)."""
        case = _case("Case C (P3)", "C", evidence="button not found")
        result = _heal_class_c(case)
        assert isinstance(result, HealResult)
        assert result.classification == "C"
        assert result.healed is True
        assert result.action_taken == "locator_extender"
        assert "locator_extender" in result.detail

    def test_heal_class_c_via_auto_heal(self, tmp_path):
        """End-to-end: 13 Class C cases (matches real data) → all healed."""
        cases = [_case(f"Case C {i} (P3)", "C") for i in range(13)]
        report_path = _write_failure_report(tmp_path, cases)
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.total_cases == 13
        assert report.healed == 13
        assert report.per_class["C"]["total"] == 13
        assert report.per_class["C"]["healed"] == 13
        assert report.per_class["C"]["success_rate"] == 1.0


class TestHealClassD:
    """Test 4: Class D (env/timeout) → healed, action='retry_2x_timeout'."""

    def test_heal_class_d_env_timeout(self):
        """Class D case is healed with retry_2x_timeout action (stub)."""
        case = _case("Case D (P4)", "D", evidence="timeout waiting for selector")
        result = _heal_class_d(case)
        assert isinstance(result, HealResult)
        assert result.classification == "D"
        assert result.healed is True
        assert result.action_taken == "retry_2x_timeout"
        assert "2x timeout" in result.detail

    def test_heal_class_d_via_auto_heal(self, tmp_path):
        """End-to-end: Class D case → healed in auto_heal output."""
        report_path = _write_failure_report(
            tmp_path, [_case("Case D (P4)", "D")]
        )
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.per_class["D"]["healed"] == 1


class TestHealClassE:
    """Test 5: Class E (unknown) → NOT healed, written to review_queue.json."""

    def test_heal_class_e_unknown_to_review_queue(self):
        """Class E case is NOT healed and action='review_queue'."""
        case = _case("Case E (P5)", "E", evidence="page didn't load (404)")
        result = _heal_class_e(case)
        assert isinstance(result, HealResult)
        assert result.classification == "E"
        assert result.healed is False
        assert result.action_taken == "review_queue"
        assert "manual review" in result.detail

    def test_heal_class_e_via_auto_heal(self, tmp_path):
        """End-to-end: Class E case → not healed, appears in review_queue.json."""
        report_path = _write_failure_report(
            tmp_path, [_case("Case E (P5)", "E", evidence="page didn't load")]
        )
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.healed == 0
        assert report.failed == 1
        assert report.per_class["E"]["healed"] == 0
        assert report.per_class["E"]["failed"] == 1
        assert report.per_class["E"]["success_rate"] == 0.0

        # Verify the case was written to review_queue.json
        review_path = tmp_path / "review_queue.json"
        assert review_path.exists()
        review_data = json.loads(review_path.read_text(encoding="utf-8"))
        assert review_data["total_pending_review"] == 1
        assert review_data["cases"][0]["case_name"] == "Case E (P5)"
        assert review_data["cases"][0]["classification"] == "E"
        assert "page didn't load" in review_data["cases"][0]["evidence"]


# ── SubTask 13.6: max 1 cycle per case ─────────────────────────────────────


class TestMaxOneCyclePerCase:
    """Test 6: same case_name is not healed twice (prevent infinite loop)."""

    def test_max_one_cycle_per_case(self, tmp_path):
        """Duplicate case_name in report → second occurrence skipped."""
        case = _case("Duplicate Case (P1)", "A")
        # Same case_name appears twice in the report
        report_path = _write_failure_report(tmp_path, [case, case])
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        # Only 1 unique case counted
        assert report.total_cases == 1
        assert report.healed == 1
        # Per-class reflects 1 case, not 2
        assert report.per_class["A"]["total"] == 1
        assert report.per_class["A"]["healed"] == 1

        # Verify the auto_heal_report.json contains a skipped entry for the duplicate
        report_json = json.loads(
            (tmp_path / "auto_heal_report.json").read_text(encoding="utf-8")
        )
        heal_results = report_json["heal_results"]
        assert len(heal_results) == 2
        skipped = [r for r in heal_results if r["action_taken"] == "skipped_already_attempted"]
        assert len(skipped) == 1
        assert skipped[0]["case_name"] == "Duplicate Case (P1)"
        assert skipped[0]["healed"] is False

    def test_max_cycles_default_is_one(self, tmp_path):
        """Default max_cycles=1 should be the default."""
        import inspect
        sig = inspect.signature(auto_heal)
        assert sig.parameters["max_cycles"].default == 1


# ── SubTask 13.10: test_auto_heal_effectiveness_tracking ──────────────────


class TestEffectivenessTracking:
    """Test 7: classes with <20% success rate are flagged."""

    def test_effectiveness_tracking_low_success_flagged(self, tmp_path):
        """Class E (0% success) should be flagged as needing manual improvement.

        Also includes Class A (100% success) which should NOT be flagged,
        verifying the flag is per-class, not global.
        """
        cases = [
            _case("Case A (P1)", "A"),
            _case("Case E1 (P5)", "E"),
            _case("Case E2 (P5)", "E"),
            _case("Case E3 (P5)", "E"),
            _case("Case E4 (P5)", "E"),
        ]
        report_path = _write_failure_report(tmp_path, cases)
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        # Class A: 100% success — not flagged
        assert report.per_class["A"]["success_rate"] == 1.0
        # Class E: 0% success — flagged
        assert report.per_class["E"]["success_rate"] == 0.0
        assert len(report.effectiveness_flags) >= 1
        e_flag = next(
            (f for f in report.effectiveness_flags if "Class E" in f),
            None,
        )
        assert e_flag is not None
        assert "20%" in e_flag
        assert "needs manual auto_healer logic improvement" in e_flag
        # Class A should NOT be in any flag
        a_flag = next(
            (f for f in report.effectiveness_flags if "Class A" in f),
            None,
        )
        assert a_flag is None

    def test_effectiveness_tracking_high_success_not_flagged(self, tmp_path):
        """All classes >= 20% success → no effectiveness flags."""
        cases = [
            _case("Case A (P1)", "A"),
            _case("Case B (P2)", "B"),
            _case("Case C (P3)", "C"),
            _case("Case D (P4)", "D"),
        ]
        report_path = _write_failure_report(tmp_path, cases)
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.healed == 4
        assert report.effectiveness_flags == []

    def test_effectiveness_tracking_mixed_classes(self, tmp_path):
        """5 Class E + 1 Class A → only Class E flagged.

        Class E success rate = 0/5 = 0% < 20% → flagged.
        Class A success rate = 1/1 = 100% → not flagged.
        """
        cases = [_case("Case A (P1)", "A")] + [
            _case(f"Case E{i} (P5)", "E") for i in range(5)
        ]
        report_path = _write_failure_report(tmp_path, cases)
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert len(report.effectiveness_flags) == 1
        assert "Class E" in report.effectiveness_flags[0]
        assert "Class A" not in report.effectiveness_flags[0]


# ── SubTask 13.7: auto_heal_report.json output ─────────────────────────────


class TestAutoHealReportJson:
    """Test 8: auto_heal_report.json is written with correct schema."""

    def test_auto_heal_report_json_written(self, tmp_path):
        """auto_heal_report.json should be written with required fields."""
        cases = [
            _case("Case A (P1)", "A"),
            _case("Case C (P3)", "C"),
            _case("Case E (P5)", "E"),
        ]
        report_path = _write_failure_report(tmp_path, cases)
        auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )

        report_json_path = tmp_path / "auto_heal_report.json"
        assert report_json_path.exists()
        data = json.loads(report_json_path.read_text(encoding="utf-8"))

        # Required fields per AutoHealReport dataclass
        assert "total_cases" in data
        assert "healed" in data
        assert "failed" in data
        assert "per_class" in data
        assert "effectiveness_flags" in data
        # Audit-trail field
        assert "heal_results" in data
        assert data["total_cases"] == 3
        assert data["healed"] == 2  # A + C
        assert data["failed"] == 1  # E
        assert data["project"] == "testing_coworker"
        assert len(data["heal_results"]) == 3

    def test_auto_heal_report_per_class_schema(self, tmp_path):
        """Each per_class entry should have total/healed/failed/success_rate."""
        cases = [_case("Case C (P3)", "C")]
        report_path = _write_failure_report(tmp_path, cases)
        auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        data = json.loads(
            (tmp_path / "auto_heal_report.json").read_text(encoding="utf-8")
        )
        stats = data["per_class"]["C"]
        assert set(stats.keys()) == {"total", "healed", "failed", "success_rate"}
        assert stats["total"] == 1
        assert stats["healed"] == 1
        assert stats["failed"] == 0
        assert stats["success_rate"] == 1.0


# ── SubTask 13.5: review_queue.json output ─────────────────────────────────


class TestReviewQueueJson:
    """Test 9: review_queue.json contains Class E cases only."""

    def test_review_queue_json_written(self, tmp_path):
        """review_queue.json should contain only Class E cases."""
        cases = [
            _case("Case A (P1)", "A"),
            _case("Case E1 (P5)", "E", evidence="page didn't load"),
            _case("Case E2 (P5)", "E", evidence="project mismatch"),
        ]
        report_path = _write_failure_report(tmp_path, cases)
        auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )

        review_path = tmp_path / "review_queue.json"
        assert review_path.exists()
        data = json.loads(review_path.read_text(encoding="utf-8"))
        assert data["project"] == "testing_coworker"
        assert data["total_pending_review"] == 2
        case_names = [c["case_name"] for c in data["cases"]]
        assert "Case E1 (P5)" in case_names
        assert "Case E2 (P5)" in case_names
        assert "Case A (P1)" not in case_names  # Class A not in review queue
        # Each review case has required fields
        for entry in data["cases"]:
            assert "case_name" in entry
            assert "classification" in entry
            assert entry["classification"] == "E"
            assert "evidence" in entry
            assert "reason" in entry

    def test_review_queue_empty_when_no_class_e(self, tmp_path):
        """review_queue.json should have 0 cases when no Class E failures."""
        cases = [_case("Case A (P1)", "A"), _case("Case C (P3)", "C")]
        report_path = _write_failure_report(tmp_path, cases)
        auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        data = json.loads(
            (tmp_path / "review_queue.json").read_text(encoding="utf-8")
        )
        assert data["total_pending_review"] == 0
        assert data["cases"] == []


# ── Edge cases ─────────────────────────────────────────────────────────────


class TestEdgeCases:
    """Edge cases: missing report, empty report, per-class rate calc."""

    def test_missing_failure_report_returns_empty(self, tmp_path):
        """Missing failure_classification_report.json → empty AutoHealReport.

        The feedback classifier may not have run yet. auto_healer should
        not crash — it should return an empty report and write empty
        output files.
        """
        missing_path = tmp_path / "does_not_exist.json"
        report = auto_heal(
            project="testing_coworker",
            report_path=missing_path,
            output_dir=tmp_path,
        )
        assert isinstance(report, AutoHealReport)
        assert report.total_cases == 0
        assert report.healed == 0
        assert report.failed == 0
        assert report.per_class == {}
        assert report.effectiveness_flags == []
        # Output files still written (empty)
        assert (tmp_path / "auto_heal_report.json").exists()
        assert (tmp_path / "review_queue.json").exists()

    def test_empty_cases_list_returns_empty(self, tmp_path):
        """Report with empty cases list → empty report."""
        report_path = _write_failure_report(tmp_path, [])
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.total_cases == 0
        assert report.healed == 0
        assert report.failed == 0

    def test_per_class_success_rate_calculation(self, tmp_path):
        """Verify success_rate = healed / total for each class."""
        # 2 Class A (both healed) + 1 Class C (healed) + 4 Class E (none healed)
        cases = [
            _case("A1", "A"),
            _case("A2", "A"),
            _case("C1", "C"),
            _case("E1", "E"),
            _case("E2", "E"),
            _case("E3", "E"),
            _case("E4", "E"),
        ]
        report_path = _write_failure_report(tmp_path, cases)
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.per_class["A"]["success_rate"] == 1.0  # 2/2
        assert report.per_class["C"]["success_rate"] == 1.0  # 1/1
        assert report.per_class["E"]["success_rate"] == 0.0  # 0/4
        assert report.total_cases == 7
        assert report.healed == 3  # 2 A + 1 C
        assert report.failed == 4  # 4 E

    def test_all_five_classes_in_one_run(self, tmp_path):
        """Smoke test: all 5 classes (A-E) in a single auto_heal run."""
        cases = [
            _case("Case A (P1)", "A"),
            _case("Case B (P2)", "B"),
            _case("Case C (P3)", "C"),
            _case("Case D (P4)", "D"),
            _case("Case E (P5)", "E"),
        ]
        report_path = _write_failure_report(tmp_path, cases)
        report = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )
        assert report.total_cases == 5
        assert report.healed == 4  # A, B, C, D
        assert report.failed == 1  # E
        # All 5 classes present in per_class
        assert set(report.per_class.keys()) == {"A", "B", "C", "D", "E"}
        # Only Class E flagged
        assert len(report.effectiveness_flags) == 1
        assert "Class E" in report.effectiveness_flags[0]
