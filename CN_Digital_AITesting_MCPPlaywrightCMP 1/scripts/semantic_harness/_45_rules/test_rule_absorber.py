"""Unit tests for the rule absorber (Task 10).

Covers:
- :func:`absorb_rules_from_failures`:
  * failure-pattern detection with the >= 3 threshold (2 -> skip, 3 -> suggest).
  * ``rule_candidates.json`` generation (correct shape + file written next to
    ``batch_run_result.json``).
  * existing rule-covered patterns are NOT suggested again (variable_not_defined
    covered by EC_002_shared_vars_defined; label_mismatch by DM_002; etc.).
  * graceful handling of empty / malformed input and missing output dir.
- :func:`should_trigger_next_round`: failure rate > 5 % AND round < 3.
- :func:`get_convergence_status`: converged when failure rate <= 5 %, or no new
  rules absorbed, or the 3-round cap is reached.
- Internal helpers: ``_is_pattern_covered``, ``_parse_failure_class_key``,
  ``_next_rule_number``, ``_resolve_output_dir``.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_45_rules/test_rule_absorber.py -v

Or standalone::

    python scripts/semantic_harness/_45_rules/test_rule_absorber.py
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m pytest` from the CMP repo root.
# parents: [test_rule_absorber.py, _45_rules, semantic_harness, scripts]
#          → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._45_rules import rule_absorber as ra  # noqa: E402

# NOTE: Access everything through the ``ra`` module object. Do NOT bind a
# module-level variable holding a rule instance — the registry's fallback
# attribute scan would otherwise load this test file as a rule. A module
# object exposes neither rule_id nor check(), so it is safely skipped.


# ── Fixture builders ──────────────────────────────────────────────────────────


def _make_failed_case(
    case_id: str,
    step_no: int,
    error_type: str,
    message: str = "",
) -> dict:
    """Build a failed_case dict in the batch_run_result.json shape."""
    return {
        "case_id": case_id,
        "step_no": step_no,
        "error_type": error_type,
        "error_message": message or f"Step{step_no}: {error_type}",
    }


def _make_batch_result(
    failed_cases=None,
    failure_classes=None,
    total=None,
    passed=None,
    failed=None,
    result_path=None,
    project="testing_coworker",
):
    """Build a minimal batch_run_result dict.

    ``failure_classes`` is included only when provided (so tests can exercise
    both the "use provided classes" path and the "rebuild from failed_cases"
    path).
    """
    n_failed = len(failed_cases) if failed_cases else 0
    total = total if total is not None else n_failed
    passed = passed if passed is not None else max(0, total - n_failed)
    failed = failed if failed is not None else n_failed
    payload = {
        "project": project,
        "round": 1,
        "total": total,
        "passed": passed,
        "failed": failed,
        "failed_cases": failed_cases or [],
    }
    if failure_classes is not None:
        payload["failure_classes"] = failure_classes
    if result_path is not None:
        payload["result_path"] = result_path
    return payload


def _cases(n: int, prefix: str = "c") -> list:
    """Build ``n`` minimal failed-case dicts (case_id only)."""
    return [{"case_id": f"{prefix}{i}"} for i in range(n)]


# ── Internal helper tests ────────────────────────────────────────────────────


class TestIsPatternCovered(unittest.TestCase):
    """_is_pattern_covered maps error_type -> existing rule_id keywords."""

    def test_covered_variable_not_defined(self):
        self.assertTrue(ra._is_pattern_covered(
            "variable_not_defined", ["EC_002_shared_vars_defined"],
        ))

    def test_covered_resolved_url(self):
        self.assertTrue(ra._is_pattern_covered(
            "resolved_url", ["EC_001_menu_resolved_url_priority"],
        ))

    def test_covered_label_mismatch(self):
        self.assertTrue(ra._is_pattern_covered(
            "label_mismatch", ["DM_002_form_label_matches_frontend"],
        ))

    def test_covered_via_nav_menu_to_url(self):
        # DM_001_nav_menu_to_url also covers resolved_url failures.
        self.assertTrue(ra._is_pattern_covered(
            "resolved_url", ["DM_001_nav_menu_to_url"],
        ))

    def test_timeout_covered_by_menu_rule(self):
        self.assertTrue(ra._is_pattern_covered(
            "timeout", ["EC_001_menu_resolved_url_priority"],
        ))

    def test_not_covered_when_no_matching_keyword(self):
        # not_found has no covering keywords -> never covered.
        self.assertFalse(ra._is_pattern_covered(
            "not_found", ["EC_001_menu_resolved_url_priority"],
        ))

    def test_not_covered_other_and_unknown(self):
        self.assertFalse(ra._is_pattern_covered("other", []))
        self.assertFalse(ra._is_pattern_covered("unknown", ["EC_002_x"]))

    def test_empty_rule_ids(self):
        self.assertFalse(
            ra._is_pattern_covered("variable_not_defined", []),
        )


class TestParseFailureClassKey(unittest.TestCase):
    """_parse_failure_class_key parses '<step_no>:<error_type>' keys."""

    def test_normal_key(self):
        self.assertEqual(
            ra._parse_failure_class_key("6:not_found"), (6, "not_found"),
        )

    def test_unknown_step_marker(self):
        self.assertEqual(
            ra._parse_failure_class_key("?:other"), (None, "other"),
        )

    def test_no_separator(self):
        self.assertEqual(
            ra._parse_failure_class_key("notfound"), (None, "notfound"),
        )


class TestNextRuleNumber(unittest.TestCase):
    """_next_rule_number computes the next 1-based slot for a prefix."""

    def test_empty_returns_one(self):
        self.assertEqual(ra._next_rule_number("EC_", []), 1)

    def test_increments_past_max(self):
        ids = [
            "EC_001_menu_resolved_url_priority",
            "EC_002_shared_vars_defined",
        ]
        self.assertEqual(ra._next_rule_number("EC_", ids), 3)

    def test_ignores_other_prefixes(self):
        ids = ["EC_001_x", "DM_002_y", "EC_005_z", "IS_003_w"]
        self.assertEqual(ra._next_rule_number("EC_", ids), 6)

    def test_handles_non_numeric_tail(self):
        ids = ["EC_001_x", "EC_abc_y"]
        self.assertEqual(ra._next_rule_number("EC_", ids), 2)


# ── absorb_rules_from_failures: threshold + coverage ─────────────────────────


class TestAbsorbThreshold(unittest.TestCase):
    """Patterns below the >= 3 threshold are not suggested."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="ra_thresh_")
        self._dir = Path(self._tmp)
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)

    def test_two_occurrences_not_suggested(self):
        batch = _make_batch_result(
            failure_classes={"6:not_found": _cases(2)},
            total=10, failed=2,
        )
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]), \
             patch.object(ra, "_resolve_output_dir", return_value=self._dir):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(candidates, [])
        # rule_candidates.json is still written (empty list) — best-effort.
        self.assertTrue((self._dir / ra.RULE_CANDIDATES_FILENAME).exists())

    def test_three_occurrences_suggested(self):
        batch = _make_batch_result(
            failure_classes={"6:not_found": _cases(3)},
            total=10, failed=3,
        )
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]), \
             patch.object(ra, "_resolve_output_dir", return_value=self._dir):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["evidence"]["occurrence_count"], 3)

    def test_five_occurrences_suggested(self):
        batch = _make_batch_result(
            failure_classes={"6:not_found": _cases(5)},
            total=10, failed=5,
        )
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]), \
             patch.object(ra, "_resolve_output_dir", return_value=self._dir):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["evidence"]["occurrence_count"], 5)


class TestAbsorbCoverage(unittest.TestCase):
    """Existing rule-covered patterns are NOT suggested again."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="ra_cov_")
        self._dir = Path(self._tmp)
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)

    def test_variable_not_defined_covered_by_ec002(self):
        batch = _make_batch_result(
            failure_classes={"4:variable_not_defined": _cases(5, "v")},
            total=10, failed=5,
        )
        with patch.object(
            ra, "_get_loaded_rule_ids",
            return_value=["EC_002_shared_vars_defined"],
        ), patch.object(
            ra, "_resolve_output_dir", return_value=self._dir,
        ):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(candidates, [])

    def test_label_mismatch_covered_by_dm002(self):
        batch = _make_batch_result(
            failure_classes={"4:label_mismatch": _cases(4, "l")},
            total=10, failed=4,
        )
        with patch.object(
            ra, "_get_loaded_rule_ids",
            return_value=["DM_002_form_label_matches_frontend"],
        ), patch.object(
            ra, "_resolve_output_dir", return_value=self._dir,
        ):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(candidates, [])

    def test_resolved_url_covered_by_ec001(self):
        batch = _make_batch_result(
            failure_classes={"2:resolved_url": _cases(3, "r")},
            total=10, failed=3,
        )
        with patch.object(
            ra, "_get_loaded_rule_ids",
            return_value=["EC_001_menu_resolved_url_priority"],
        ), patch.object(
            ra, "_resolve_output_dir", return_value=self._dir,
        ):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(candidates, [])

    def test_uncovered_pattern_still_suggested(self):
        # not_found is NOT covered by EC_002 -> becomes a candidate.
        batch = _make_batch_result(
            failure_classes={"6:not_found": _cases(5, "n")},
            total=10, failed=5,
        )
        with patch.object(
            ra, "_get_loaded_rule_ids",
            return_value=["EC_002_shared_vars_defined"],
        ), patch.object(
            ra, "_resolve_output_dir", return_value=self._dir,
        ):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["evidence"]["error_type"], "not_found")

    def test_mixed_covered_and_uncovered(self):
        batch = _make_batch_result(
            failure_classes={
                # covered by EC_002 -> skip
                "4:variable_not_defined": _cases(5, "v"),
                # uncovered -> candidate
                "6:not_found": _cases(4, "n"),
                # covered by DM_002 -> skip
                "4:label_mismatch": _cases(3, "l"),
            },
            total=20, failed=12,
        )
        with patch.object(
            ra, "_get_loaded_rule_ids",
            return_value=[
                "EC_002_shared_vars_defined",
                "DM_002_form_label_matches_frontend",
            ],
        ), patch.object(
            ra, "_resolve_output_dir", return_value=self._dir,
        ):
            candidates = ra.absorb_rules_from_failures(batch)
        # Only the not_found pattern survives.
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["evidence"]["error_type"], "not_found")


# ── absorb_rules_from_failures: candidate shape + file generation ────────────


class TestAbsorbCandidateShape(unittest.TestCase):
    """rule_candidates.json is written with the documented shape."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="ra_shape_")
        self._dir = Path(self._tmp)
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)

    def test_candidate_structure_and_file_written(self):
        batch = _make_batch_result(
            failure_classes={"6:not_found": _cases(4, "c")},
            total=10, failed=4,
            result_path=str(self._dir / "batch_run_result.json"),
        )
        # Note: NOT patching _resolve_output_dir — exercise the real
        # result_path -> parent resolution path.
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]):
            candidates = ra.absorb_rules_from_failures(batch)

        # File written next to batch_run_result.json.
        path = self._dir / ra.RULE_CANDIDATES_FILENAME
        self.assertTrue(path.exists())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(data), 1)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(data, candidates)

        cand = data[0]
        # Required top-level keys (spec: suggested_rule_id / layer / evidence /
        # suggested_fix_hint).
        for key in ("suggested_rule_id", "layer", "evidence", "suggested_fix_hint"):
            self.assertIn(key, cand)
        # Suggested id reflects empty registry -> EC_001, step 6.
        self.assertEqual(cand["suggested_rule_id"], "EC_001_not_found_step_6")
        self.assertEqual(cand["layer"], "executor_capability_rules")
        # Evidence shape (spec: failed_cases / error_pattern / step_no).
        ev = cand["evidence"]
        self.assertEqual(ev["failed_cases"], ["c0", "c1", "c2", "c3"])
        self.assertEqual(ev["error_pattern"], "6:not_found")
        self.assertEqual(ev["step_no"], 6)
        self.assertEqual(ev["error_type"], "not_found")
        self.assertEqual(ev["occurrence_count"], 4)
        # Fix hint references the pattern.
        self.assertIn("not_found", cand["suggested_fix_hint"])
        self.assertIn("Step 6", cand["suggested_fix_hint"])

    def test_suggested_id_increments_past_existing(self):
        batch = _make_batch_result(
            failure_classes={"6:not_found": _cases(3, "c")},
            total=10, failed=3,
        )
        with patch.object(
            ra, "_get_loaded_rule_ids",
            return_value=[
                "EC_001_menu_resolved_url_priority",
                "EC_002_shared_vars_defined",
            ],
        ), patch.object(
            ra, "_resolve_output_dir", return_value=self._dir,
        ):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(
            candidates[0]["suggested_rule_id"], "EC_003_not_found_step_6",
        )

    def test_unknown_step_step_suffix_omitted(self):
        batch = _make_batch_result(
            failure_classes={"?:other": _cases(3, "x")},
            total=10, failed=3,
        )
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]), \
             patch.object(ra, "_resolve_output_dir", return_value=self._dir):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(len(candidates), 1)
        self.assertIsNone(candidates[0]["evidence"]["step_no"])
        # No _step_<n> suffix when step_no is None.
        self.assertNotIn("_step_", candidates[0]["suggested_rule_id"])

    def test_candidates_sorted_by_count_desc(self):
        batch = _make_batch_result(
            failure_classes={
                "6:not_found": _cases(3, "n"),   # 3
                "4:other": _cases(5, "o"),       # 5
            },
            total=10, failed=8,
        )
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]), \
             patch.object(ra, "_resolve_output_dir", return_value=self._dir):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(len(candidates), 2)
        # Highest count first.
        self.assertEqual(candidates[0]["evidence"]["occurrence_count"], 5)
        self.assertEqual(candidates[0]["evidence"]["error_type"], "other")
        self.assertEqual(candidates[1]["evidence"]["occurrence_count"], 3)
        self.assertEqual(candidates[1]["evidence"]["error_type"], "not_found")


# ── absorb_rules_from_failures: rebuild + resilience ─────────────────────────


class TestAbsorbRebuildAndResilience(unittest.TestCase):
    """_extract_failure_patterns rebuilds from failed_cases; input is robust."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="ra_rebuild_")
        self._dir = Path(self._tmp)
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)

    def test_rebuilds_failure_classes_from_failed_cases(self):
        # No failure_classes key -> rebuild via batch_run_verifier._classify_failures.
        failed_cases = [
            _make_failed_case("c1", 6, "not_found"),
            _make_failed_case("c2", 6, "not_found"),
            _make_failed_case("c3", 6, "not_found"),
        ]
        batch = _make_batch_result(
            failed_cases=failed_cases, total=10, failed=3,
        )
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]), \
             patch.object(ra, "_resolve_output_dir", return_value=self._dir):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["evidence"]["error_type"], "not_found")
        self.assertEqual(candidates[0]["evidence"]["step_no"], 6)
        self.assertEqual(candidates[0]["evidence"]["occurrence_count"], 3)

    def test_empty_dict_returns_empty(self):
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]):
            self.assertEqual(ra.absorb_rules_from_failures({}), [])

    def test_non_dict_input_returns_empty(self):
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]):
            self.assertEqual(ra.absorb_rules_from_failures(None), [])  # type: ignore[arg-type]
            self.assertEqual(ra.absorb_rules_from_failures("not a dict"), [])  # type: ignore[arg-type]

    def test_no_failures_returns_empty(self):
        batch = _make_batch_result(
            failure_classes={}, total=10, failed=0,
        )
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]), \
             patch.object(ra, "_resolve_output_dir", return_value=self._dir):
            candidates = ra.absorb_rules_from_failures(batch)
        self.assertEqual(candidates, [])

    def test_missing_output_dir_skips_write_but_returns_candidates(self):
        batch = _make_batch_result(
            failure_classes={"6:not_found": _cases(3, "c")},
            total=10, failed=3,
            # Neither result_path nor project -> _resolve_output_dir returns None.
            result_path=None, project=None,
        )
        with patch.object(ra, "_get_loaded_rule_ids", return_value=[]), \
             patch.object(ra, "_resolve_output_dir", return_value=None):
            candidates = ra.absorb_rules_from_failures(batch)
        # In-memory candidates still returned; no file written.
        self.assertEqual(len(candidates), 1)
        self.assertFalse((self._dir / ra.RULE_CANDIDATES_FILENAME).exists())


# ── should_trigger_next_round ────────────────────────────────────────────────


class TestShouldTriggerNextRound(unittest.TestCase):
    """Trigger iff failure rate > 5 % AND current_round < 3."""

    def test_high_failure_rate_below_cap_triggers(self):
        # 5/50 = 10 % > 5 %, round 1 < 3.
        self.assertTrue(ra.should_trigger_next_round(
            {"total": 50, "failed": 5}, 1,
        ))

    def test_low_failure_rate_does_not_trigger(self):
        # 2/50 = 4 % <= 5 %.
        self.assertFalse(ra.should_trigger_next_round(
            {"total": 50, "failed": 2}, 1,
        ))

    def test_exactly_five_percent_does_not_trigger(self):
        # 5/100 = 5 % — NOT strictly greater than 5 %.
        self.assertFalse(ra.should_trigger_next_round(
            {"total": 100, "failed": 5}, 1,
        ))

    def test_at_round_cap_does_not_trigger(self):
        # 10 % > 5 % but current_round == 3 (not < 3).
        self.assertFalse(ra.should_trigger_next_round(
            {"total": 50, "failed": 10}, 3,
        ))

    def test_round_two_still_triggers(self):
        # 10 % > 5 % and round 2 < 3.
        self.assertTrue(ra.should_trigger_next_round(
            {"total": 100, "failed": 10}, 2,
        ))

    def test_zero_total_does_not_trigger(self):
        self.assertFalse(ra.should_trigger_next_round(
            {"total": 0, "failed": 0}, 1,
        ))

    def test_missing_fields_does_not_trigger(self):
        # Missing total -> failure rate 0.0 -> no trigger.
        self.assertFalse(ra.should_trigger_next_round({}, 1))


# ── get_convergence_status ───────────────────────────────────────────────────


class TestGetConvergenceStatus(unittest.TestCase):
    """Convergence: failure rate <= 5 % OR no new rules OR 3-round cap."""

    def test_empty_history_not_converged(self):
        status = ra.get_convergence_status([])
        self.assertFalse(status["converged"])
        self.assertEqual(status["failure_rate"], 0.0)
        self.assertEqual(status["rounds_completed"], 0)
        self.assertEqual(status["total_rules_absorbed"], 0)

    def test_converged_low_failure_rate(self):
        history = [
            {"round": 1, "total": 100, "failed": 50, "new_rules_absorbed": 0},
            {"round": 2, "total": 100, "failed": 3, "new_rules_absorbed": 47},
        ]
        status = ra.get_convergence_status(history)
        self.assertTrue(status["converged"])  # 3 % <= 5 %
        self.assertAlmostEqual(status["failure_rate"], 0.03)
        self.assertEqual(status["rounds_completed"], 2)
        self.assertEqual(status["total_rules_absorbed"], 47)

    def test_converged_no_new_rules_absorbed(self):
        # 10 % failing but last round absorbed 0 -> converged (新增 rule <= 0).
        history = [
            {"round": 1, "total": 100, "failed": 10, "new_rules_absorbed": 0},
        ]
        status = ra.get_convergence_status(history)
        self.assertTrue(status["converged"])
        self.assertEqual(status["total_rules_absorbed"], 0)

    def test_converged_round_cap_reached(self):
        # 3 rounds done, still 20 % failing, but cap forces convergence.
        history = [
            {"round": i, "total": 100, "failed": 20, "new_rules_absorbed": 5}
            for i in range(1, 4)
        ]
        status = ra.get_convergence_status(history)
        self.assertTrue(status["converged"])  # rounds >= 3
        self.assertEqual(status["rounds_completed"], 3)
        self.assertEqual(status["total_rules_absorbed"], 15)
        self.assertAlmostEqual(status["failure_rate"], 0.2)

    def test_not_converged_still_improving(self):
        # 10 % failing, absorbed 5 last round, only 2 rounds -> keep going.
        history = [
            {"round": 1, "total": 100, "failed": 15, "new_rules_absorbed": 0},
            {"round": 2, "total": 100, "failed": 10, "new_rules_absorbed": 5},
        ]
        status = ra.get_convergence_status(history)
        self.assertFalse(status["converged"])
        self.assertAlmostEqual(status["failure_rate"], 0.1)
        self.assertEqual(status["rounds_completed"], 2)
        self.assertEqual(status["total_rules_absorbed"], 5)

    def test_returns_required_keys(self):
        status = ra.get_convergence_status([])
        for key in ("converged", "failure_rate", "rounds_completed",
                    "total_rules_absorbed"):
            self.assertIn(key, status)

    def test_handles_missing_fields_in_last_round(self):
        # A malformed last entry degrades gracefully: missing total/failed ->
        # failure_rate 0.0 (treated as "no failures"); missing
        # new_rules_absorbed -> 0. Both default-safe convergence criteria are
        # met, so the loop stops rather than iterating on garbage.
        history = [{}]
        status = ra.get_convergence_status(history)
        self.assertTrue(status["converged"])
        self.assertEqual(status["failure_rate"], 0.0)
        self.assertEqual(status["rounds_completed"], 1)
        self.assertEqual(status["total_rules_absorbed"], 0)


# ── _resolve_output_dir ──────────────────────────────────────────────────────


class TestResolveOutputDir(unittest.TestCase):
    """_resolve_output_dir prefers result_path.parent, falls back to project."""

    def test_uses_result_path_parent(self):
        tmp = tempfile.mkdtemp(prefix="ra_outdir_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        result = ra._resolve_output_dir({
            "result_path": str(Path(tmp) / "batch_run_result.json"),
        })
        self.assertEqual(result, Path(tmp).resolve())

    def test_falls_back_to_project_when_no_result_path(self):
        with patch(
            "semantic_harness._90_pipeline.batch_run_verifier._resolve_output_dir",
            return_value=Path("/some/fallback"),
        ):
            result = ra._resolve_output_dir({"project": "testing_coworker"})
        self.assertEqual(result, Path("/some/fallback"))

    def test_returns_none_when_nothing_available(self):
        self.assertIsNone(ra._resolve_output_dir({}))


if __name__ == "__main__":
    unittest.main()
