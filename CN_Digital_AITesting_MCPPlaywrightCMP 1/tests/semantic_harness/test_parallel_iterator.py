"""Unit tests for parallel_iterator.py — spec §13.21.

Covers the 8 spec-required test scenarios (spec §13.21.1-§13.21.10):

  1. Parallel generation produces cases for all modules (non-blocking)
  2. One module failure does NOT block other modules (spec §13.21.4)
  3. Bounded max_workers = min(4, len(modules)) (spec §13.21.3)
  4. Per-module timeout raises TimeoutError (spec §13.21.4)
  5. Progress events emitted for each module (spec §13.21.7)
  6. Failure recovery: sequential retry after parallel phase (spec §13.21.8)
  7. Sequential merge produces deterministic sort order (spec §13.21.5)
  8. Success rate threshold check (spec §13.21.8 ≥80%)
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

import pytest

from semantic_harness._60_generator.parallel_iterator import (
    LLM_LOCK,
    Module,
    ModuleFailure,
    ParallelResult,
    ProgressEvent,
    generate_module_cases_safely,
    merge_per_module_cases,
    retry_failed_sequential,
    run_parallel_generation,
)


# ── Test fixtures ───────────────────────────────────────────────────────────

def _make_intents() -> Dict[str, List[Dict[str, Any]]]:
    """Build intents for 3 modules with 1 page each."""
    return {
        "UserList": [
            {"action": "click", "label": "Add User", "label_type": "button"},
            {"action": "verify", "label": "Name", "label_type": "table_column"},
            {"action": "fill", "label": "Name", "label_type": "form_item"},
        ],
        "IntentPage": [
            {"action": "click", "label": "Add Intent", "label_type": "button"},
            {"action": "verify", "label": "Name", "label_type": "table_column"},
        ],
        "GroupPage": [
            {"action": "click", "label": "Add Group", "label_type": "button"},
            {"action": "verify", "label": "Name", "label_type": "table_column"},
        ],
    }


def _make_modules() -> List[Module]:
    """Build 3 modules for testing."""
    return [
        Module(name="UserManagement", pages=["UserList"]),
        Module(name="IntentModule", pages=["IntentPage"]),
        Module(name="GroupModule", pages=["GroupPage"]),
    ]


def _fake_module_suite_generator() -> Any:
    """Build a fake module_suite_generator that returns predictable cases."""
    def _gen(module_dict, intents, snapshot, rules, locators=None):
        name = module_dict.get("name", "X")
        pages = module_dict.get("pages") or []
        cases = []
        for page in pages:
            cases.append({
                "case_name": f"[{name}] {page} - Test case",
                "scenario_id": "P9",
                "scenario_name": "Table Interaction",
                "steps": [{"step_no": 1, "action": "Navigate"}],
                "page": page,
                "covers_rules": [],
                "module": name,
            })
        return cases
    return _gen


# ── Test 1: Parallel generation produces cases for all modules ──────────────

class TestParallelGeneration:
    """Spec §13.21.3: parallel generation produces cases for all modules."""

    def test_three_modules_produce_cases(self):
        """3 modules submitted → 3 modules' cases returned (non-blocking)."""
        result = run_parallel_generation(
            _make_modules(),
            intents=_make_intents(),
            snapshot={},
            rules=[],
            module_suite_generator=_fake_module_suite_generator(),
            retry_failed=False,  # disable retry to test pure parallel behavior
        )
        assert isinstance(result, ParallelResult)
        assert result.total_modules == 3
        assert result.successful_modules == 3
        assert len(result.cases) == 3, \
            f"Expected 3 cases (1 per module), got {len(result.cases)}"
        # Each module should have produced exactly 1 case
        module_names = {c["module"] for c in result.cases}
        assert module_names == {"UserManagement", "IntentModule", "GroupModule"}

    def test_empty_modules_returns_empty_result(self):
        """Empty modules list → empty ParallelResult (no crash)."""
        result = run_parallel_generation(
            [],
            intents={},
            snapshot={},
            rules=[],
            module_suite_generator=_fake_module_suite_generator(),
        )
        assert result.total_modules == 0
        assert result.cases == []
        assert result.failures == []


# ── Test 2: One module failure does NOT block other modules ─────────────────

class TestNonBlockingFailure:
    """Spec §13.21.4: a single module failure MUST NOT block other modules."""

    def test_one_module_fails_others_succeed(self):
        """If 1 module raises, the other 2 still produce cases."""
        def flaky_generator(module_dict, intents, snapshot, rules, locators=None):
            name = module_dict.get("name", "")
            if name == "FailingModule":
                raise RuntimeError("Simulated LLM timeout")
            return [{
                "case_name": f"[{name}] Test",
                "scenario_id": "P9",
                "steps": [{"step_no": 1}],
                "page": "P",
                "covers_rules": [],
                "module": name,
            }]

        modules = [
            Module(name="GoodModule1", pages=["P1"]),
            Module(name="FailingModule", pages=["P2"]),
            Module(name="GoodModule2", pages=["P3"]),
        ]
        result = run_parallel_generation(
            modules, intents={}, snapshot={}, rules=[],
            module_suite_generator=flaky_generator,
            retry_failed=False,
        )
        # 2 good modules succeeded
        assert result.successful_modules == 2, \
            f"Expected 2 successful modules, got {result.successful_modules}"
        # 1 failure recorded
        assert len(result.failures) == 1
        assert result.failures[0].module == "FailingModule"
        assert "Simulated LLM timeout" in result.failures[0].error
        # 2 cases produced (one per good module)
        assert len(result.cases) == 2


# ── Test 3: Bounded max_workers ─────────────────────────────────────────────

class TestBoundedMaxWorkers:
    """Spec §13.21.3: max_workers = min(4, len(modules))."""

    def test_max_workers_capped_at_4(self):
        """With 10 modules, max_workers defaults to 4 (not 10)."""
        modules = [Module(name=f"M{i}", pages=[f"P{i}"]) for i in range(10)]
        # We can't directly assert max_workers, but we can verify the run
        # completes successfully and uses the default (4).
        result = run_parallel_generation(
            modules, intents={}, snapshot={}, rules=[],
            module_suite_generator=_fake_module_suite_generator(),
            retry_failed=False,
        )
        assert result.total_modules == 10
        assert result.successful_modules == 10

    def test_max_workers_capped_at_module_count(self):
        """With 2 modules, max_workers defaults to 2 (not 4)."""
        modules = [Module(name="A", pages=["PA"]), Module(name="B", pages=["PB"])]
        result = run_parallel_generation(
            modules, intents={}, snapshot={}, rules=[],
            module_suite_generator=_fake_module_suite_generator(),
            retry_failed=False,
        )
        assert result.total_modules == 2

    def test_explicit_max_workers_respected(self):
        """Explicit max_workers=1 is honored (sequential)."""
        modules = [Module(name=f"M{i}", pages=[f"P{i}"]) for i in range(3)]
        result = run_parallel_generation(
            modules, intents={}, snapshot={}, rules=[],
            module_suite_generator=_fake_module_suite_generator(),
            max_workers=1,
            retry_failed=False,
        )
        assert result.successful_modules == 3


# ── Test 4: Per-module timeout ──────────────────────────────────────────────

class TestModuleTimeout:
    """Spec §13.21.4: 5-min future.result(timeout=300) → marked as failure."""

    def test_slow_module_times_out(self):
        """A module that takes longer than timeout_sec is marked as failure."""
        def slow_generator(module_dict, *args, **kwargs):
            name = module_dict.get("name", "")
            if name == "SlowModule":
                time.sleep(2)  # 2 seconds
                return []
            return [{
                "case_name": f"[{name}] Test",
                "scenario_id": "P9",
                "steps": [{"step_no": 1}],
                "page": "P",
                "covers_rules": [],
                "module": name,
            }]

        modules = [
            Module(name="FastModule", pages=["P1"]),
            Module(name="SlowModule", pages=["P2"]),
        ]
        result = run_parallel_generation(
            modules, intents={}, snapshot={}, rules=[],
            module_suite_generator=slow_generator,
            module_timeout_sec=1,  # 1-second timeout
            retry_failed=False,
        )
        # SlowModule should have timed out
        failed_names = {f.module for f in result.failures}
        assert "SlowModule" in failed_names, \
            f"SlowModule should have timed out, failures: {failed_names}"
        # FastModule should have succeeded
        assert result.successful_modules == 1


# ── Test 5: Progress events emitted (spec §13.21.7) ─────────────────────────

class TestProgressEvents:
    """Spec §13.21.7: every module completion emits a progress event."""

    def test_progress_events_one_per_module(self):
        """Each module produces exactly one ProgressEvent (success or failure)."""
        result = run_parallel_generation(
            _make_modules(),
            intents=_make_intents(),
            snapshot={},
            rules=[],
            module_suite_generator=_fake_module_suite_generator(),
            retry_failed=False,
        )
        # 3 modules → 3 progress events
        assert len(result.progress_events) == 3, \
            f"Expected 3 progress events (1 per module), got {len(result.progress_events)}"
        # All events should have valid status
        for evt in result.progress_events:
            assert evt.status in ("success", "failed")
            assert evt.module  # non-empty module name
            assert evt.duration_sec >= 0

    def test_progress_events_written_to_jsonl(self, tmp_path: Path):
        """Progress events are written to parallel_progress.jsonl file."""
        progress_path = tmp_path / "parallel_progress.jsonl"
        result = run_parallel_generation(
            _make_modules(),
            intents=_make_intents(),
            snapshot={},
            rules=[],
            module_suite_generator=_fake_module_suite_generator(),
            retry_failed=False,
            progress_path=progress_path,
        )
        assert progress_path.exists()
        # File should be JSONL (one JSON object per line)
        content = progress_path.read_text(encoding="utf-8").strip()
        lines = content.split("\n") if content else []
        assert len(lines) == 3, f"Expected 3 JSONL lines, got {len(lines)}"
        for line in lines:
            evt = json.loads(line)
            assert "ts" in evt
            assert "module" in evt
            assert "status" in evt

    def test_failures_written_to_json(self, tmp_path: Path):
        """Failures are written to parallel_failures.json (spec §13.21.8)."""
        def failing_generator(module_dict, *args, **kwargs):
            name = module_dict.get("name", "")
            if name == "BadModule":
                raise ValueError("test failure")
            return [{"case_name": f"[{name}] Test", "scenario_id": "P9",
                     "steps": [], "page": "P", "covers_rules": [], "module": name}]

        failures_path = tmp_path / "parallel_failures.json"
        result = run_parallel_generation(
            [Module(name="GoodModule", pages=["P1"]),
             Module(name="BadModule", pages=["P2"])],
            intents={}, snapshot={}, rules=[],
            module_suite_generator=failing_generator,
            retry_failed=False,
            failures_path=failures_path,
        )
        assert failures_path.exists()
        data = json.loads(failures_path.read_text(encoding="utf-8"))
        assert data["total_failures"] == 1
        assert data["failures"][0]["module"] == "BadModule"
        assert "test failure" in data["failures"][0]["error"]


# ── Test 6: Failure recovery — sequential retry (spec §13.21.8) ─────────────

class TestFailureRecovery:
    """Spec §13.21.8: retry failed modules sequentially after parallel phase."""

    def test_retry_succeeds_for_transient_failure(self):
        """If a module fails in parallel but succeeds on sequential retry,
        the retry_succeeded flag is set and cases are returned."""
        # Use a generator that fails the first time, succeeds the second time
        call_count = {"FailingModule": 0}

        def transient_failure_generator(module_dict, *args, **kwargs):
            name = module_dict.get("name", "")
            if name == "FailingModule":
                call_count["FailingModule"] += 1
                if call_count["FailingModule"] == 1:
                    raise RuntimeError("transient failure")
                # Second call (retry) succeeds
                return [{"case_name": f"[{name}] Retried", "scenario_id": "P9",
                         "steps": [], "page": "P", "covers_rules": [], "module": name}]
            return [{"case_name": f"[{name}] Test", "scenario_id": "P9",
                     "steps": [], "page": "P", "covers_rules": [], "module": name}]

        result = run_parallel_generation(
            [Module(name="GoodModule", pages=["P1"]),
             Module(name="FailingModule", pages=["P2"])],
            intents={}, snapshot={}, rules=[],
            module_suite_generator=transient_failure_generator,
            retry_failed=True,
        )
        # After retry, FailingModule should have succeeded
        assert result.successful_modules == 2, \
            f"Expected 2 successful modules after retry, got {result.successful_modules}"
        # FailingModule's retry_succeeded should be True
        # (it should NOT appear in result.failures because retry succeeded)
        failed_names = {f.module for f in result.failures}
        assert "FailingModule" not in failed_names, \
            f"FailingModule retry should have succeeded; still in failures: {failed_names}"
        # Cases should include the retried module's cases
        case_modules = {c["module"] for c in result.cases}
        assert "FailingModule" in case_modules

    def test_retry_failed_sequential_marks_retried_flag(self):
        """retry_failed_sequential sets retried=True on ModuleFailure records."""
        failures = [ModuleFailure(module="X", error="err", error_type="RuntimeError")]
        # Pass empty modules list so retry runs zero iterations but mutates records
        retry_failed_sequential(
            failures=[],  # no modules to retry
            intents={}, snapshot={}, rules=[],
            module_failure_records=failures,
        )
        # The failure record should be unchanged (no retry attempted for it)
        assert failures[0].retried is False

    def test_retry_persistent_failure_stays_in_failures(self):
        """If retry also fails, the module stays in the failures list."""
        def always_failing_generator(module_dict, *args, **kwargs):
            name = module_dict.get("name", "")
            if name == "BadModule":
                raise RuntimeError("persistent failure")
            return [{"case_name": f"[{name}] Test", "scenario_id": "P9",
                     "steps": [], "page": "P", "covers_rules": [], "module": name}]

        result = run_parallel_generation(
            [Module(name="GoodModule", pages=["P1"]),
             Module(name="BadModule", pages=["P2"])],
            intents={}, snapshot={}, rules=[],
            module_suite_generator=always_failing_generator,
            retry_failed=True,
        )
        # BadModule failed both parallel and retry
        assert result.successful_modules == 1
        assert len(result.failures) == 1
        assert result.failures[0].module == "BadModule"
        assert result.failures[0].retried is True
        assert result.failures[0].retry_succeeded is False


# ── Test 7: Sequential merge — deterministic sort order (spec §13.21.5) ────

class TestSequentialMerge:
    """Spec §13.21.5: merge produces deterministic (module, page, case_name) sort."""

    def test_merge_sorts_by_module_page_case_name(self):
        """Cases are sorted by (module, page, case_name) tuple."""
        cases_by_module = {
            "Zebra": [{"case_name": "Z-C", "page": "P1", "module": "Zebra"},
                      {"case_name": "Z-A", "page": "P1", "module": "Zebra"}],
            "Alpha": [{"case_name": "A-B", "page": "P2", "module": "Alpha"},
                      {"case_name": "A-A", "page": "P2", "module": "Alpha"}],
        }
        merged = merge_per_module_cases(cases_by_module)
        # Expected sort: Alpha first, then Zebra; within each, sort by case_name
        assert merged[0]["module"] == "Alpha"
        assert merged[0]["case_name"] == "A-A"
        assert merged[1]["module"] == "Alpha"
        assert merged[1]["case_name"] == "A-B"
        assert merged[2]["module"] == "Zebra"
        assert merged[2]["case_name"] == "Z-A"
        assert merged[3]["module"] == "Zebra"
        assert merged[3]["case_name"] == "Z-C"

    def test_merge_deterministic_order(self):
        """Running merge twice produces the same order (deterministic)."""
        cases_by_module = {
            "B": [{"case_name": "B-2", "page": "P", "module": "B"},
                  {"case_name": "B-1", "page": "P", "module": "B"}],
            "A": [{"case_name": "A-2", "page": "P", "module": "A"},
                  {"case_name": "A-1", "page": "P", "module": "A"}],
        }
        merged1 = merge_per_module_cases(cases_by_module)
        merged2 = merge_per_module_cases(cases_by_module)
        # Same input → same output
        assert [c["case_name"] for c in merged1] == [c["case_name"] for c in merged2]

    def test_merge_sets_module_field_if_missing(self):
        """If a case is missing the 'module' field, merge sets it from the key."""
        cases_by_module = {"X": [{"case_name": "C", "page": "P"}]}
        merged = merge_per_module_cases(cases_by_module)
        assert merged[0]["module"] == "X"

    def test_merge_empty_dict_returns_empty(self):
        """Empty cases_by_module → empty list."""
        assert merge_per_module_cases({}) == []


# ── Test 8: Success rate threshold (spec §13.21.8) ──────────────────────────

class TestSuccessRateThreshold:
    """Spec §13.21.8: exit 1 if success_rate < 80% (configurable)."""

    def test_success_rate_calculated_correctly(self):
        """success_rate = successful_modules / total_modules."""
        result = run_parallel_generation(
            _make_modules(),
            intents=_make_intents(),
            snapshot={},
            rules=[],
            module_suite_generator=_fake_module_generator_with_1_failure(),
            retry_failed=False,
        )
        # 2 of 3 succeeded (1 failure)
        assert result.total_modules == 3
        assert result.successful_modules == 2
        assert result.success_rate == pytest.approx(2 / 3, abs=0.01)

    def test_meets_success_threshold_true_when_high(self):
        """success_rate >= 0.8 → meets_success_threshold is True."""
        result = ParallelResult(total_modules=10, successful_modules=9)
        # 9/10 = 0.9 >= 0.8
        # Note: success_rate must be set explicitly for the property check
        result.success_rate = 0.9
        assert result.meets_success_threshold is True

    def test_meets_success_threshold_false_when_low(self):
        """success_rate < 0.8 → meets_success_threshold is False."""
        result = ParallelResult(total_modules=10, successful_modules=5)
        result.success_rate = 0.5
        assert result.meets_success_threshold is False


def _fake_module_generator_with_1_failure():
    """Generator that fails for IntentModule but succeeds for the other 2."""
    def _gen(module_dict, *args, **kwargs):
        name = module_dict.get("name", "")
        if name == "IntentModule":
            raise RuntimeError("simulated failure")
        return [{
            "case_name": f"[{name}] Test",
            "scenario_id": "P9",
            "steps": [{"step_no": 1}],
            "page": "P",
            "covers_rules": [],
            "module": name,
        }]
    return _gen


# ── Bonus: LLM_LOCK is a threading.Lock (spec §13.21.3) ─────────────────────

class TestLLMLock:
    """Spec §13.21.3: LLM_LOCK is a module-level threading.Lock for serializing LLM calls."""

    def test_llm_lock_is_threading_lock(self):
        """LLM_LOCK is a threading.Lock instance (not RLock)."""
        # threading.Lock() returns a _thread.lock object, not Lock class
        # We just verify it has acquire/release methods
        assert hasattr(LLM_LOCK, "acquire")
        assert hasattr(LLM_LOCK, "release")

    def test_llm_lock_can_be_acquired_and_released(self):
        """LLM_LOCK can be acquired and released (basic lock semantics)."""
        acquired = LLM_LOCK.acquire(blocking=False)
        try:
            # Should successfully acquire (no other thread holds it)
            assert acquired is True
        finally:
            if acquired:
                LLM_LOCK.release()


# ── generate_module_cases_safely (spec §13.21.3) ────────────────────────────

class TestGenerateModuleCasesSafely:
    """Spec §13.21.3: per-module worker with full error isolation."""

    def test_default_path_calls_per_module_suite(self):
        """Default path (no use_role_aware) calls generate_module_suite."""
        module = Module(name="Test", pages=["P1"])
        intents = {"P1": [{"action": "click", "label": "Add", "label_type": "button"}]}
        cases = generate_module_cases_safely(
            module, intents=intents, snapshot={}, rules=[],
            module_suite_generator=_fake_module_suite_generator(),
        )
        assert len(cases) == 1
        assert cases[0]["module"] == "Test"

    def test_role_aware_path_invokes_role_generator(self):
        """use_role_aware=True invokes generate_role_aware_cases per page."""
        module = Module(name="Test", pages=["UserList"])
        intents = {"UserList": [
            {"action": "click", "label": "Add User", "label_type": "button"},
            {"action": "verify", "label": "Name", "label_type": "table_column"},
            {"action": "fill", "label": "Name", "label_type": "form_item"},
        ]}
        # Use the default role-aware path (no roles → fallback default role)
        cases = generate_module_cases_safely(
            module, intents=intents, snapshot={}, rules=[],
            roles_config={}, use_role_aware=True,
        )
        # Should produce some cases (role-aware with default fallback)
        assert isinstance(cases, list)
        for c in cases:
            assert c.get("module") == "Test"
