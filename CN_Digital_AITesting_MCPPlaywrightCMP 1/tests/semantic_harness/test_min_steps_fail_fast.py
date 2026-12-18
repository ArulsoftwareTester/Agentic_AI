"""Min-steps fail-fast guard (2026-09-12): Stage 5 must refuse to deliver a
generated_cases_v2.json containing a case with fewer than 4 steps, except
synthetic CoverageCheck probes (``is_coverage_check=True``).

Task 1 (unify-min-steps-and-restore-e2e-case-yield) unified the three
min-steps rule variants (gate=4 / boundary exemption=3 / audit floor=3) to a
single floor of 4. ``assert_min_steps_fail_fast`` runs on the FINAL file
content at the end of Stage 5 (after the supervision gate's save and the
--regen-stale-only merge), because preserved legacy cases pass through
``merge_regen_output`` byte-identical and never re-enter ``save_cases``.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._90_pipeline.run_pipeline import (
    StageError,
    assert_min_steps_fail_fast,
)


def _steps(n: int) -> list:
    return [{"action": f"step {i}"} for i in range(1, n + 1)]


def _case(name: str, steps: int, *, is_coverage_check: bool = False,
          scenario_id: str = "S-100") -> dict:
    case = {"case_name": name, "scenario_id": scenario_id, "steps": _steps(steps)}
    if is_coverage_check:
        case["is_coverage_check"] = True
    return case


def _write_cases(path: Path, cases: list) -> None:
    """Write generated_cases_v2.json in the real save_cases payload format."""
    path.write_text(
        json.dumps(
            {"generated_at": "2026-09-12T00:00:00", "case_count": len(cases), "cases": cases},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


class TestAssertMinStepsFailFast:
    def test_3_step_non_coverage_case_raises_with_case_name(self, tmp_path: Path):
        cases_path = tmp_path / "generated_cases_v2.json"
        _write_cases(cases_path, [
            _case("OK case keeps 4 steps", 4),
            _case("Legacy 3-step bug", 3),
        ])
        with pytest.raises(StageError) as excinfo:
            assert_min_steps_fail_fast(cases_path)
        message = str(excinfo.value)
        assert "Legacy 3-step bug" in message
        assert "scenario_id=S-100" in message
        assert "steps=3" in message
        assert "1 case(s)" in message

    def test_3_step_coverage_check_probe_is_exempt(self, tmp_path: Path):
        cases_path = tmp_path / "generated_cases_v2.json"
        _write_cases(cases_path, [_case("CoverageCheck probe", 3, is_coverage_check=True)])
        assert_min_steps_fail_fast(cases_path)  # must not raise

    def test_3_step_p71_guard_is_exempt(self, tmp_path: Path):
        # The guard-assert is 3 steps by design (MIN_STEPS["P71-Guard"]=3);
        # rejecting it dropped the guarded pages from page coverage.
        cases_path = tmp_path / "generated_cases_v2.json"
        _write_cases(cases_path, [
            _case("Dictionary - Guard Screen Assert (P71-Guard)", 3,
                  scenario_id="P71-Guard"),
        ])
        assert_min_steps_fail_fast(cases_path)  # must not raise

    def test_2_step_p71_guard_still_raises(self, tmp_path: Path):
        # The exemption honors the 3-step design floor, not a free pass.
        cases_path = tmp_path / "generated_cases_v2.json"
        _write_cases(cases_path, [
            _case("Broken guard assert", 2, scenario_id="P71-Guard"),
        ])
        with pytest.raises(StageError):
            assert_min_steps_fail_fast(cases_path)

    def test_all_cases_at_or_above_floor_pass(self, tmp_path: Path):
        cases_path = tmp_path / "generated_cases_v2.json"
        _write_cases(cases_path, [
            _case("Four steps", 4),
            _case("Five steps", 5),
        ])
        assert_min_steps_fail_fast(cases_path)  # must not raise

    def test_missing_file_raises(self, tmp_path: Path):
        with pytest.raises(StageError):
            assert_min_steps_fail_fast(tmp_path / "generated_cases_v2.json")

    def test_violation_list_capped_at_20(self, tmp_path: Path):
        cases_path = tmp_path / "generated_cases_v2.json"
        cases = [_case(f"Bug case {i}", 3) for i in range(25)]
        _write_cases(cases_path, cases)
        with pytest.raises(StageError) as excinfo:
            assert_min_steps_fail_fast(cases_path)
        assert "25 case(s)" in str(excinfo.value)
        assert "... and 5 more" in str(excinfo.value)

    def test_unreadable_json_raises(self, tmp_path: Path):
        cases_path = tmp_path / "generated_cases_v2.json"
        cases_path.write_text("{not json", encoding="utf-8")
        with pytest.raises(StageError):
            assert_min_steps_fail_fast(cases_path)
