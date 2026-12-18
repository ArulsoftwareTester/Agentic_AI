"""Integration test: Check 12 warnings flow from auditor → pipeline_run_report.json.

Validates that:
1. case_semantic_auditor emits Check 12 warnings (12_standardize_ambiguity)
2. PipelineRunReport.record_standardize_ambiguity aggregates them
3. PipelineRunReport.finalize writes the section to pipeline_run_report.json
4. JSON schema includes by_conflict_type and sample_warnings

Evidence-driven: uses the real bug from runGuid=ca31cc97 Step 1.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._99_audit.case_semantic_auditor import audit_case
from semantic_harness._90_pipeline.pipeline_run_report import PipelineRunReport


# Real action text that triggered the bug (runGuid=ca31cc97 Step 1, 2026-08-10)
_BUGGY_ACTION = "Select 'Testing Coworker' in project navigator"
_LEGIT_ACTION = "Click 'Save' button"


def _make_case_with_steps(steps: list) -> dict:
    return {
        "case_name": "test_case_ambiguity",
        "page_name": "Home",
        "template_type": "page",
        "steps": steps,
    }


def test_check12_warning_in_audit_result():
    """audit_case must emit a Check 12 warning for the buggy action."""
    case = _make_case_with_steps([
        {"step_no": 1, "action": _BUGGY_ACTION},
        {"step_no": 2, "action": _LEGIT_ACTION},
    ])
    audit = audit_case(case, intent_hints={}, route_inventory=[])
    # Find step 1 audit
    step1 = next(s for s in audit.step_audits if s.step_no == 1)
    step2 = next(s for s in audit.step_audits if s.step_no == 2)
    # Step 1 must have a Check 12 warning
    ambig_warnings_1 = [w for w in step1.warnings if "12_standardize_ambiguity" in w]
    assert ambig_warnings_1, (
        f"Step 1 should have a Check 12 warning for action: {_BUGGY_ACTION!r}. "
        f"Got warnings: {step1.warnings}"
    )
    assert "AMBIG-1" in ambig_warnings_1[0]
    # Step 2 must NOT have any Check 12 warning
    ambig_warnings_2 = [w for w in step2.warnings if "12_standardize_ambiguity" in w]
    assert not ambig_warnings_2, (
        f"Step 2 should NOT have a Check 12 warning. Got: {ambig_warnings_2}"
    )


def test_record_standardize_ambiguity_aggregation(tmp_path):
    """PipelineRunReport.record_standardize_ambiguity aggregates correctly."""
    # Build a fake case_semantic_audit.json
    audit_data = {
        "case_audits": [
            {
                "case_name": "case_select_project",
                "steps": [
                    {
                        "step_no": 1,
                        "action": _BUGGY_ACTION,
                        "warnings": [
                            "12_standardize_ambiguity: [AMBIG-1] Action 'Select 'Testing Coworker' in project navigator' matches BOTH form rule and menu rule. Predicted WRONG: label='project navigator'. CORRECT: label='Testing Coworker', action=navigate."
                        ],
                    },
                    {
                        "step_no": 2,
                        "action": _LEGIT_ACTION,
                        "warnings": [],
                    },
                ],
            },
            {
                "case_name": "case_toggle_settings",
                "steps": [
                    {
                        "step_no": 1,
                        "action": "Toggle 'Auto-refresh' in [Settings]",
                        "warnings": [
                            "12_standardize_ambiguity: [AMBIG-4] Action has Toggle + '[Settings]' but no container_type keyword."
                        ],
                    },
                ],
            },
            {
                "case_name": "case_clean",
                "steps": [
                    {"step_no": 1, "action": _LEGIT_ACTION, "warnings": []},
                ],
            },
        ]
    }
    audit_path = tmp_path / "case_semantic_audit.json"
    audit_path.write_text(json.dumps(audit_data), encoding="utf-8")

    report = PipelineRunReport()
    report.record_standardize_ambiguity(audit_path=str(audit_path))

    summary = report._standardize_ambiguity
    assert summary["total_warnings"] == 2, f"Expected 2 warnings, got {summary['total_warnings']}"
    assert summary["total_cases_affected"] == 2, f"Expected 2 cases, got {summary['total_cases_affected']}"
    assert summary["by_conflict_type"]["AMBIG-1"] == 1
    assert summary["by_conflict_type"]["AMBIG-4"] == 1
    assert summary["by_conflict_type"]["AMBIG-2"] == 0
    assert len(summary["sample_warnings"]) == 2
    # Sample 1 should be the AMBIG-1 case
    s1 = summary["sample_warnings"][0]
    assert s1["conflict_id"] == "AMBIG-1"
    assert "Testing Coworker" in s1["action"]


def test_finalize_writes_standardize_ambiguity_to_json(tmp_path):
    """finalize() must include standardize_ambiguity in the JSON payload."""
    report = PipelineRunReport()
    report.record_stage(
        stage_name="test_stage",
        status="success",
        input_count=1,
        output_count=1,
        dropped=[],
        duration_ms=10,
        skipped_reason=None,
        impact=None,
        errors=[],
    )
    # No ambiguity → empty summary in JSON (but key may be absent)
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-10 20:00:00",
    )
    json_path = tmp_path / "pipeline_run_report.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    # When empty, standardize_ambiguity is {} (per finalize code)
    assert "standardize_ambiguity" in payload


def test_reset_clears_standardize_ambiguity():
    """reset() must clear the standardize_ambiguity state."""
    report = PipelineRunReport()
    report._standardize_ambiguity = {"total_warnings": 5}
    report.reset()
    assert report._standardize_ambiguity == {}


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v"]))
