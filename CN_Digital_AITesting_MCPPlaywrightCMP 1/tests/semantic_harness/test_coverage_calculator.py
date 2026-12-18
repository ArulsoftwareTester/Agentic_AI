"""Unit tests for coverage_calculator.py (Phase V — spec §8.1, §8.2).

Covers check_coverage, project_coverage, check_phase_thresholds,
CriticalRulesUncoveredError, and critical_rules_uncovered.json emission.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._30_ast_rules.rule_schemas import BusinessRule, RuleCoverage
from semantic_harness._70_supervision.coverage_calculator import (
    PHASE_THRESHOLDS,
    CriticalRulesUncoveredError,
    check_coverage,
    check_phase_thresholds,
    emit_critical_rules_uncovered,
    project_coverage,
)


# ── Test fixtures ────────────────────────────────────────────────────────────

def _rule(
    rule_id: str = "R-001",
    severity: str = "critical",
    source_file: str = "src/Test.tsx",
    rule_type: str = "validation",
) -> BusinessRule:
    """Build a minimal BusinessRule for tests."""
    return BusinessRule(
        id=rule_id,
        source="ast",
        source_file=source_file,
        condition="x === ''",
        action="setError('error')",
        type=rule_type,
        severity=severity,
        dependencies=["x"],
        coverage=RuleCoverage(triggered_by="fill empty", verified_by="check error"),
    )


def _step(
    step_no: int,
    action: str,
    covers_rules: list | None = None,
) -> dict:
    """Build a step dict."""
    return {
        "step_no": step_no,
        "action": action,
        "expected": "",
        "scenario_id": "P1",
        "scenario_name": "Test",
        "covers_rules": list(covers_rules) if covers_rules else [],
    }


def _case(
    covers_rules: list | None = None,
    verify_rule_ids: list | None = None,
) -> dict:
    """Build a case dict.

    Args:
        covers_rules: Rule IDs the case triggers (case-level covers_rules).
        verify_rule_ids: Rule IDs that have a verify step covering them.
            (Each will produce a verify step with covers_rules=[rule_id].)
    """
    covers_rules = covers_rules or []
    verify_rule_ids = verify_rule_ids or []

    steps = [
        _step(1, "Click header menu 'Home'"),
        _step(2, "Click 'Add' button"),
    ]
    # Add verify steps for each verified rule
    for i, rid in enumerate(verify_rule_ids, start=3):
        steps.append(_step(i, f"Verify the error message for {rid} is displayed",
                           covers_rules=[rid]))

    return {
        "case_name": "Test Case",
        "scenario_id": "P1",
        "scenario_name": "Test",
        "steps": steps,
        "page": "TestPage",
        "covers_rules": covers_rules,
        "module": "",
    }


# ── check_coverage tests ─────────────────────────────────────────────────────

class TestCheckCoverage:
    def test_returns_covered_when_case_triggers_and_verifies_rule(self):
        """Case BOTH triggers rule (in covers_rules) AND verifies it (verify step)."""
        rule = _rule(rule_id="R-001")
        # Case triggers R-001 (in case covers_rules) AND verifies it (verify step)
        case = _case(covers_rules=["R-001"], verify_rule_ids=["R-001"])
        result = check_coverage(case, rule)
        assert result == "covered"

    def test_returns_uncovered_when_case_does_not_cover_rule(self):
        """Case neither triggers nor verifies the rule."""
        rule = _rule(rule_id="R-001")
        case = _case(covers_rules=["R-002"], verify_rule_ids=["R-002"])
        result = check_coverage(case, rule)
        assert result == "uncovered"

    def test_returns_partially_when_case_triggers_but_does_not_verify(self):
        """Case triggers rule (in covers_rules) but no verify step covers it."""
        rule = _rule(rule_id="R-001")
        case = _case(covers_rules=["R-001"], verify_rule_ids=[])  # No verify for R-001
        result = check_coverage(case, rule)
        assert result == "partially"

    def test_returns_uncovered_for_empty_rule_id(self):
        """Rule with empty ID → uncovered (can't match)."""
        rule = _rule(rule_id="")  # Empty ID
        case = _case(covers_rules=["R-001"])
        result = check_coverage(case, rule)
        assert result == "uncovered"


# ── project_coverage tests ───────────────────────────────────────────────────

class TestProjectCoverage:
    def test_counts_by_severity(self):
        """project_coverage correctly stratifies by severity."""
        rules = [
            _rule(rule_id="R-CRIT-1", severity="critical"),
            _rule(rule_id="R-CRIT-2", severity="critical"),
            _rule(rule_id="R-MAJ-1", severity="major"),
            _rule(rule_id="R-MIN-1", severity="minor"),
        ]
        # Case covers R-CRIT-1 (trigger + verify), R-MAJ-1 (trigger only = partial)
        case = _case(
            covers_rules=["R-CRIT-1", "R-MAJ-1"],
            verify_rule_ids=["R-CRIT-1"],
        )
        result = project_coverage([case], rules)

        assert result["total"] == 4
        assert result["covered"] == 1  # R-CRIT-1
        assert result["partially"] == 1  # R-MAJ-1
        assert result["uncovered"] == 2  # R-CRIT-2, R-MIN-1

        # By severity
        assert result["by_severity"]["critical"]["total"] == 2
        assert result["by_severity"]["critical"]["covered"] == 1
        assert result["by_severity"]["critical"]["uncovered"] == 1
        assert result["by_severity"]["critical"]["rate"] == 0.5

        assert result["by_severity"]["major"]["total"] == 1
        assert result["by_severity"]["major"]["partially"] == 1
        assert result["by_severity"]["major"]["covered"] == 0
        assert result["by_severity"]["major"]["rate"] == 0.0

        assert result["by_severity"]["minor"]["total"] == 1
        assert result["by_severity"]["minor"]["uncovered"] == 1
        assert result["by_severity"]["minor"]["rate"] == 0.0

    def test_overall_rate_calculation(self):
        """Overall rate = covered / total."""
        rules = [
            _rule(rule_id="R-1", severity="critical"),
            _rule(rule_id="R-2", severity="critical"),
        ]
        case = _case(covers_rules=["R-1"], verify_rule_ids=["R-1"])
        result = project_coverage([case], rules)
        assert result["total"] == 2
        assert result["covered"] == 1
        assert result["rate"] == 0.5

    def test_empty_rules_returns_zero_totals(self):
        """No rules → all counts are 0, rate is 0.0."""
        result = project_coverage([_case()], [])
        assert result["total"] == 0
        assert result["covered"] == 0
        assert result["rate"] == 0.0
        assert result["by_severity"]["critical"]["total"] == 0

    def test_uncovered_rules_listed(self):
        """Uncovered rules appear in the uncovered_rules list with details."""
        rules = [
            _rule(rule_id="R-1", severity="critical", source_file="src/A.tsx"),
            _rule(rule_id="R-2", severity="major", source_file="src/B.tsx"),
        ]
        case = _case(covers_rules=[], verify_rule_ids=[])  # Covers nothing
        result = project_coverage([case], rules)
        assert len(result["uncovered_rules"]) == 2
        ids = [r["id"] for r in result["uncovered_rules"]]
        assert "R-1" in ids
        assert "R-2" in ids
        # Each entry should have id, severity, source_file, status
        for r in result["uncovered_rules"]:
            assert "id" in r
            assert "severity" in r
            assert "source_file" in r
            assert "status" in r


# ── check_phase_thresholds tests ─────────────────────────────────────────────

class TestCheckPhaseThresholds:
    def test_phase_1_critical_100_percent_required(self):
        """Phase 1 requires critical coverage >= 100%."""
        coverage = {
            "by_severity": {
                "critical": {"total": 2, "covered": 1, "rate": 0.5},  # 50% < 100%
                "major": {"total": 4, "covered": 2, "rate": 0.5},
                "minor": {"total": 4, "covered": 0, "rate": 0.0},
            }
        }
        result = check_phase_thresholds(coverage, phase=1)
        assert not result.passed
        assert result.phase == 1
        assert result.critical_rate == 0.5
        assert result.required["critical"] == 1.0

    def test_phase_1_passes_when_critical_100_percent(self):
        """Phase 1 passes when critical 100%, major >= 30%, minor >= 0%."""
        coverage = {
            "by_severity": {
                "critical": {"total": 2, "covered": 2, "rate": 1.0},  # 100%
                "major": {"total": 10, "covered": 3, "rate": 0.3},  # 30%
                "minor": {"total": 5, "covered": 0, "rate": 0.0},  # 0%
            }
        }
        result = check_phase_thresholds(coverage, phase=1)
        assert result.passed

    def test_phase_2_thresholds(self):
        """Phase 2 requires critical 100%, major >= 60%, minor >= 30%."""
        coverage = {
            "by_severity": {
                "critical": {"total": 2, "covered": 2, "rate": 1.0},
                "major": {"total": 10, "covered": 5, "rate": 0.5},  # 50% < 60%
                "minor": {"total": 10, "covered": 5, "rate": 0.5},
            }
        }
        result = check_phase_thresholds(coverage, phase=2)
        assert not result.passed  # major 50% < 60%

    def test_phase_3_thresholds(self):
        """Phase 3 requires critical 100%, major >= 90%, minor >= 70%."""
        coverage = {
            "by_severity": {
                "critical": {"total": 2, "covered": 2, "rate": 1.0},
                "major": {"total": 10, "covered": 9, "rate": 0.9},  # 90%
                "minor": {"total": 10, "covered": 7, "rate": 0.7},  # 70%
            }
        }
        result = check_phase_thresholds(coverage, phase=3)
        assert result.passed

    def test_phase_thresholds_constants(self):
        """PHASE_THRESHOLDS has correct values for all 3 phases."""
        assert PHASE_THRESHOLDS[1] == {"critical": 1.0, "major": 0.30, "minor": 0.0}
        assert PHASE_THRESHOLDS[2] == {"critical": 1.0, "major": 0.60, "minor": 0.30}
        assert PHASE_THRESHOLDS[3] == {"critical": 1.0, "major": 0.90, "minor": 0.70}


# ── emit_critical_rules_uncovered + CriticalRulesUncoveredError tests ─────────

class TestEmitCriticalRulesUncovered:
    def test_raises_error_when_critical_coverage_below_100_percent(self):
        """Critical coverage < 100% → CriticalRulesUncoveredError raised."""
        coverage = {
            "by_severity": {
                "critical": {"total": 2, "covered": 1, "rate": 0.5},
                "major": {"total": 0, "covered": 0, "rate": 0.0},
                "minor": {"total": 0, "covered": 0, "rate": 0.0},
            },
            "uncovered_rules": [
                {"id": "R-CRIT-1", "severity": "critical",
                 "source_file": "src/A.tsx", "status": "uncovered"},
                {"id": "R-MAJ-1", "severity": "major",
                 "source_file": "src/B.tsx", "status": "uncovered"},
            ],
        }
        with pytest.raises(CriticalRulesUncoveredError) as exc_info:
            emit_critical_rules_uncovered(coverage)
        # Error should list only critical uncovered rules
        error = exc_info.value
        assert len(error.uncovered_rules) == 1
        assert error.uncovered_rules[0]["id"] == "R-CRIT-1"
        assert error.coverage is coverage

    def test_no_error_when_all_critical_rules_covered(self):
        """Critical coverage = 100% → no error, returns empty list."""
        coverage = {
            "by_severity": {
                "critical": {"total": 2, "covered": 2, "rate": 1.0},
                "major": {"total": 0, "covered": 0, "rate": 0.0},
                "minor": {"total": 0, "covered": 0, "rate": 0.0},
            },
            "uncovered_rules": [],  # All covered
        }
        result = emit_critical_rules_uncovered(coverage)
        assert result == []

    def test_writes_critical_rules_uncovered_json(self, tmp_path: Path):
        """critical_rules_uncovered.json is written with correct content."""
        output_file = tmp_path / "critical_rules_uncovered.json"
        coverage = {
            "by_severity": {
                "critical": {"total": 2, "covered": 0, "rate": 0.0},
                "major": {"total": 0, "covered": 0, "rate": 0.0},
                "minor": {"total": 0, "covered": 0, "rate": 0.0},
            },
            "uncovered_rules": [
                {"id": "R-CRIT-1", "severity": "critical",
                 "source_file": "src/A.tsx", "status": "uncovered"},
                {"id": "R-CRIT-2", "severity": "critical",
                 "source_file": "src/B.tsx", "status": "partially"},
            ],
        }
        with pytest.raises(CriticalRulesUncoveredError):
            emit_critical_rules_uncovered(coverage, output_path=output_file)

        # Verify the JSON file was written
        assert output_file.exists()
        data = json.loads(output_file.read_text(encoding="utf-8"))
        assert "uncovered_critical_rules" in data
        assert len(data["uncovered_critical_rules"]) == 2
        ids = [r["id"] for r in data["uncovered_critical_rules"]]
        assert "R-CRIT-1" in ids
        assert "R-CRIT-2" in ids
        assert data["total_critical"] == 2
        assert data["covered_critical"] == 0
        assert data["critical_coverage_rate"] == 0.0

    def test_error_message_contains_rule_ids(self):
        """CriticalRulesUncoveredError message contains the uncovered rule IDs."""
        coverage = {
            "by_severity": {
                "critical": {"total": 1, "covered": 0, "rate": 0.0},
                "major": {"total": 0, "covered": 0, "rate": 0.0},
                "minor": {"total": 0, "covered": 0, "rate": 0.0},
            },
            "uncovered_rules": [
                {"id": "R-CRIT-1", "severity": "critical",
                 "source_file": "src/A.tsx", "status": "uncovered"},
            ],
        }
        with pytest.raises(CriticalRulesUncoveredError) as exc_info:
            emit_critical_rules_uncovered(coverage)
        assert "R-CRIT-1" in str(exc_info.value)
        assert "1 uncovered" in str(exc_info.value)


# ── Integration: project_coverage + check_phase_thresholds ───────────────────

class TestIntegration:
    def test_full_pipeline_critical_uncovered(self):
        """Integration: project_coverage → check_phase_thresholds → error raised."""
        rules = [
            _rule(rule_id="R-CRIT-1", severity="critical"),
            _rule(rule_id="R-CRIT-2", severity="critical"),
        ]
        # Case covers only R-CRIT-1 → R-CRIT-2 is uncovered
        case = _case(covers_rules=["R-CRIT-1"], verify_rule_ids=["R-CRIT-1"])
        coverage = project_coverage([case], rules)

        # Phase 1 thresholds should fail (critical 50% < 100%)
        threshold_result = check_phase_thresholds(coverage, phase=1)
        assert not threshold_result.passed

        # Emitting should raise the error
        with pytest.raises(CriticalRulesUncoveredError) as exc_info:
            emit_critical_rules_uncovered(coverage)
        assert len(exc_info.value.uncovered_rules) == 1
        assert exc_info.value.uncovered_rules[0]["id"] == "R-CRIT-2"

    def test_full_pipeline_all_critical_covered(self):
        """Integration: all critical rules covered → no error, threshold passes."""
        rules = [
            _rule(rule_id="R-CRIT-1", severity="critical"),
            _rule(rule_id="R-CRIT-2", severity="critical"),
        ]
        # Case covers both critical rules
        case = _case(
            covers_rules=["R-CRIT-1", "R-CRIT-2"],
            verify_rule_ids=["R-CRIT-1", "R-CRIT-2"],
        )
        coverage = project_coverage([case], rules)

        # Phase 1 thresholds should pass (critical 100%)
        threshold_result = check_phase_thresholds(coverage, phase=1)
        assert threshold_result.passed

        # Emitting should NOT raise
        result = emit_critical_rules_uncovered(coverage)
        assert result == []
