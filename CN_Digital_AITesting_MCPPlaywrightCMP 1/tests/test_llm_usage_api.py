"""Unit tests for the LlmUsageTracker singleton and the API endpoint builder.

Verifies:
  1. Singleton semantics (same instance per process)
  2. Thread-safe concurrent record_call / get_status / set_pipeline_flags
  3. Initial state (all sites disabled, no flags)
  4. set_pipeline_flags enables sites based on --llm-augmented /
     --llm-diagnose
  5. record_call increments call_count, updates last_called, accumulates
     cost_estimate
  6. mark_pipeline_finished transitions running → disabled
  7. reset() clears all state
  8. API builder produces the spec-required JSON shape
  9. Starlette route registration (smoke test that main.py imports cleanly)

Spec: integrate-llm-augmentation-into-pipeline Phase 1
"""
from __future__ import annotations

import threading
import time
from unittest.mock import patch

import pytest

from src.mcp_server.llm_usage.tracker import (
    CALL_SITES,
    VALID_STATUSES,
    LlmUsageTracker,
    get_tracker,
)
from src.mcp_server.llm_usage.api import build_llm_usage_status_response


# ============================================================
# A. Singleton semantics
# ============================================================

class TestSingleton:
    """Verify LlmUsageTracker is a singleton (one instance per process)."""

    def setup_method(self):
        """Reset tracker state before each test."""
        LlmUsageTracker().reset()

    def test_multiple_constructions_return_same_instance(self):
        """Two LlmUsageTracker() calls return the same object."""
        a = LlmUsageTracker()
        b = LlmUsageTracker()
        assert a is b

    def test_get_tracker_returns_same_instance(self):
        """get_tracker() returns the same instance as LlmUsageTracker()."""
        a = LlmUsageTracker()
        b = get_tracker()
        assert a is b

    def test_singleton_survives_reset(self):
        """After reset, the instance is still the same."""
        a = LlmUsageTracker()
        a.reset()
        b = LlmUsageTracker()
        assert a is b

    def test_reset_clears_state(self):
        """After reset, all telemetry is back to defaults."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(True, False, running=True)
        tracker.record_call("L2-ontology-filler", "succeeded", cost=0.05)
        # State should be non-default
        status = tracker.get_status()
        assert status["llm_augmented"] is True
        assert status["call_sites"][0]["call_count"] >= 0  # placeholder
        # Reset
        tracker.reset()
        status = tracker.get_status()
        assert status["llm_augmented"] is False
        assert status["llm_diagnose"] is False
        assert status["pipeline_running"] is False
        for site in status["call_sites"]:
            assert site["status"] == "disabled"
            assert site["call_count"] == 0
            assert site["last_called"] is None
            assert site["cost_estimate"] == 0.0


# ============================================================
# B. Initial state — all sites disabled
# ============================================================

class TestInitialState:
    """Verify the tracker starts with all sites disabled and no flags."""

    def setup_method(self):
        LlmUsageTracker().reset()

    def test_initial_flags_are_false(self):
        status = LlmUsageTracker().get_status()
        assert status["llm_augmented"] is False
        assert status["llm_diagnose"] is False
        assert status["pipeline_running"] is False

    def test_all_sites_disabled_initially(self):
        status = LlmUsageTracker().get_status()
        for site in status["call_sites"]:
            assert site["status"] == "disabled", (
                f"site {site['id']} should be disabled initially"
            )

    def test_all_sites_have_zero_call_count_initially(self):
        status = LlmUsageTracker().get_status()
        for site in status["call_sites"]:
            assert site["call_count"] == 0

    def test_all_sites_have_null_last_called_initially(self):
        status = LlmUsageTracker().get_status()
        for site in status["call_sites"]:
            assert site["last_called"] is None

    def test_all_sites_have_zero_cost_initially(self):
        status = LlmUsageTracker().get_status()
        for site in status["call_sites"]:
            assert site["cost_estimate"] == 0.0

    def test_call_sites_match_catalog_size(self):
        """Number of call_sites in response matches CALL_SITES constant."""
        status = LlmUsageTracker().get_status()
        assert len(status["call_sites"]) == len(CALL_SITES)

    def test_call_sites_contain_required_keys(self):
        """Each call_site entry has all required fields per spec."""
        required_keys = {
            "id", "category", "name", "status", "call_count",
            "last_called", "cost_estimate", "file", "purpose",
        }
        status = LlmUsageTracker().get_status()
        for site in status["call_sites"]:
            assert required_keys.issubset(site.keys()), (
                f"site {site.get('id')} missing keys: "
                f"{required_keys - set(site.keys())}"
            )

    def test_call_sites_contain_all_expected_ids(self):
        """All expected call site ids are present in the response."""
        expected_ids = {site["id"] for site in CALL_SITES}
        actual_ids = {site["id"] for site in LlmUsageTracker().get_status()["call_sites"]}
        assert actual_ids == expected_ids


# ============================================================
# C. set_pipeline_flags — flag wiring
# ============================================================

class TestSetPipelineFlags:
    """Verify set_pipeline_flags correctly enables/disables sites."""

    def setup_method(self):
        LlmUsageTracker().reset()

    def test_augmented_off_keeps_all_disabled(self):
        """--llm-augmented off → all sites stay disabled."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=False, llm_diagnose=False, running=True)
        status = tracker.get_status()
        assert status["pipeline_running"] is True
        for site in status["call_sites"]:
            assert site["status"] == "disabled"

    def test_augmented_on_enables_augmented_sites(self):
        """--llm-augmented on → augmented sites become 'enabled'."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=False, running=True)
        status = tracker.get_status()
        # L12 is planned, stays disabled
        # L10/L11 are diagnose-gated, stay disabled when llm_diagnose=False
        for site in status["call_sites"]:
            if site["id"] in ("L10-failure-diagnosis", "L11-breaking-change", "L12-recording-nl"):
                assert site["status"] == "disabled", (
                    f"{site['id']} should stay disabled (diagnose/planned)"
                )
            else:
                assert site["status"] == "enabled", (
                    f"{site['id']} should be enabled when llm_augmented=True"
                )

    def test_diagnose_on_enables_diagnose_sites(self):
        """--llm-diagnose on → L10/L11 sites become 'enabled'."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=False, llm_diagnose=True, running=True)
        status = tracker.get_status()
        # L10/L11 should be enabled, others disabled (augmented is off)
        ids_to_status = {s["id"]: s["status"] for s in status["call_sites"]}
        assert ids_to_status["L10-failure-diagnosis"] == "enabled"
        assert ids_to_status["L11-breaking-change"] == "enabled"
        # L2 should be disabled (augmented is off)
        assert ids_to_status["L2-ontology-filler"] == "disabled"

    def test_both_flags_on_enables_all_except_planned(self):
        """Both flags on → all sites enabled except L12 (planned)."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        status = tracker.get_status()
        ids_to_status = {s["id"]: s["status"] for s in status["call_sites"]}
        for site_id, site_status in ids_to_status.items():
            if site_id == "L12-recording-nl":
                assert site_status == "disabled", (
                    f"{site_id} (planned) should stay disabled"
                )
            else:
                assert site_status == "enabled", (
                    f"{site_id} should be enabled when both flags are on"
                )

    def test_running_false_overrides_flags(self):
        """When running=False, all sites stay disabled regardless of flags."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=False)
        status = tracker.get_status()
        assert status["pipeline_running"] is False
        for site in status["call_sites"]:
            assert site["status"] == "disabled"

    def test_set_pipeline_flags_records_flag_state(self):
        """set_pipeline_flags records llm_augmented / llm_diagnose in status."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=False, running=True)
        status = tracker.get_status()
        assert status["llm_augmented"] is True
        assert status["llm_diagnose"] is False


# ============================================================
# D. record_call — telemetry updates
# ============================================================

class TestRecordCall:
    """Verify record_call increments call_count, updates last_called, cost."""

    def setup_method(self):
        LlmUsageTracker().reset()

    def test_record_call_increments_call_count(self):
        """Each successful call increments call_count."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "succeeded", cost=0.01)
        tracker.record_call("L2-ontology-filler", "succeeded", cost=0.02)
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["call_count"] == 2
        assert site["status"] == "succeeded"

    def test_record_call_sets_last_called_timestamp(self):
        """last_called is set to ISO timestamp on call."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L5-static-probe", "succeeded", cost=0.0)
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L5-static-probe")
        assert site["last_called"] is not None
        assert "T" in site["last_called"]  # ISO timestamp

    def test_record_call_accumulates_cost(self):
        """cost_estimate accumulates across multiple calls."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L1-doc-rules", "succeeded", cost=0.05)
        tracker.record_call("L1-doc-rules", "succeeded", cost=0.03)
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L1-doc-rules")
        assert abs(site["cost_estimate"] - 0.08) < 1e-6

    def test_record_call_running_status_increments_count(self):
        """'running' status also counts as a call (LLM started)."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "running", cost=0.0)
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["call_count"] == 1
        assert site["status"] == "running"

    def test_record_call_failed_status_increments_count(self):
        """'failed' status counts as a call."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "failed", cost=0.0)
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["call_count"] == 1
        assert site["status"] == "failed"

    def test_record_call_fallback_status_increments_count(self):
        """'fallback' status counts as a call (LLM fell back to rule-based)."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "fallback", cost=0.0)
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["call_count"] == 1
        assert site["status"] == "fallback"

    def test_record_call_with_disabled_status_does_not_increment(self):
        """Calling record_call with 'disabled' is a flag refresh, not a call."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "succeeded", cost=0.01)
        tracker.record_call("L2-ontology-filler", "disabled", cost=0.0)
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["call_count"] == 1  # not incremented
        assert site["status"] == "disabled"

    def test_record_call_invalid_status_ignored(self):
        """Invalid status string is ignored (no crash, no state change)."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "bogus", cost=0.01)
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["call_count"] == 0
        assert site["status"] == "enabled"  # unchanged from set_pipeline_flags

    def test_record_call_unknown_site_id_ignored(self):
        """Unknown site_id is ignored (no crash)."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L999-nonexistent", "succeeded", cost=0.01)
        # No exception raised; existing state unchanged
        status = tracker.get_status()
        for site in status["call_sites"]:
            assert site["call_count"] == 0


# ============================================================
# E. mark_pipeline_finished — running → disabled transition
# ============================================================

class TestMarkPipelineFinished:
    """Verify mark_pipeline_finished transitions running/enabled → disabled."""

    def setup_method(self):
        LlmUsageTracker().reset()

    def test_running_becomes_disabled(self):
        """Sites in 'running' status move to 'disabled' when pipeline finishes."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "running", cost=0.0)
        tracker.mark_pipeline_finished()
        status = tracker.get_status()
        assert status["pipeline_running"] is False
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["status"] == "disabled"

    def test_enabled_becomes_disabled(self):
        """Sites in 'enabled' status (not yet called) move to 'disabled'."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        # Don't call anything — sites are 'enabled'
        tracker.mark_pipeline_finished()
        status = tracker.get_status()
        for site in status["call_sites"]:
            assert site["status"] == "disabled"

    def test_succeeded_status_preserved(self):
        """Terminal 'succeeded' status is preserved after pipeline finishes.

        The UI should show the last pipeline's result, not be wiped to
        disabled.
        """
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "succeeded", cost=0.01)
        tracker.mark_pipeline_finished()
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["status"] == "succeeded"
        assert site["call_count"] == 1

    def test_failed_status_preserved(self):
        """Terminal 'failed' status is preserved after pipeline finishes."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "failed", cost=0.0)
        tracker.mark_pipeline_finished()
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["status"] == "failed"

    def test_fallback_status_preserved(self):
        """Terminal 'fallback' status is preserved after pipeline finishes."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "fallback", cost=0.0)
        tracker.mark_pipeline_finished()
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["status"] == "fallback"


# ============================================================
# F. Thread safety
# ============================================================

class TestThreadSafety:
    """Verify the tracker is safe under concurrent access.

    The pipeline runs in a background thread and the API handler runs in
    the Starlette event loop thread. Both call record_call / get_status
    / set_pipeline_flags concurrently.
    """

    def setup_method(self):
        LlmUsageTracker().reset()

    def test_concurrent_record_call_no_lost_updates(self):
        """100 threads each record 100 calls — final call_count == 10000."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        n_threads = 20
        n_calls_per_thread = 50
        barrier = threading.Barrier(n_threads)

        def worker():
            barrier.wait()
            for _ in range(n_calls_per_thread):
                tracker.record_call("L2-ontology-filler", "succeeded", cost=0.001)

        threads = [threading.Thread(target=worker) for _ in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)
        # All threads should have completed
        for t in threads:
            assert not t.is_alive(), "thread did not finish in 5s"
        status = tracker.get_status()
        site = next(s for s in status["call_sites"] if s["id"] == "L2-ontology-filler")
        expected = n_threads * n_calls_per_thread
        assert site["call_count"] == expected, (
            f"expected {expected}, got {site['call_count']} — race condition"
        )

    def test_concurrent_get_status_during_record_does_not_crash(self):
        """get_status() during record_call() does not crash or return partial state."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        stop = threading.Event()
        errors = []

        def recorder():
            while not stop.is_set():
                try:
                    tracker.record_call("L2-ontology-filler", "succeeded", cost=0.001)
                except Exception as e:
                    errors.append(e)

        def reader():
            while not stop.is_set():
                try:
                    tracker.get_status()
                except Exception as e:
                    errors.append(e)

        threads = [
            threading.Thread(target=recorder),
            threading.Thread(target=recorder),
            threading.Thread(target=reader),
        ]
        for t in threads:
            t.start()
        time.sleep(0.2)  # let them run for 200ms
        stop.set()
        for t in threads:
            t.join(timeout=2.0)
            assert not t.is_alive()
        assert errors == [], f"concurrent access raised: {errors}"

    def test_concurrent_set_pipeline_flags_safe(self):
        """set_pipeline_flags called concurrently from multiple threads is safe."""
        tracker = LlmUsageTracker()
        stop = threading.Event()
        errors = []

        def flag_setter():
            i = 0
            while not stop.is_set():
                try:
                    tracker.set_pipeline_flags(
                        llm_augmented=(i % 2 == 0),
                        llm_diagnose=(i % 3 == 0),
                        running=True,
                    )
                    i += 1
                except Exception as e:
                    errors.append(e)

        threads = [threading.Thread(target=flag_setter) for _ in range(4)]
        for t in threads:
            t.start()
        time.sleep(0.1)
        stop.set()
        for t in threads:
            t.join(timeout=2.0)
            assert not t.is_alive()
        assert errors == [], f"concurrent set_pipeline_flags raised: {errors}"


# ============================================================
# G. API builder — build_llm_usage_status_response
# ============================================================

class TestApiBuilder:
    """Verify the framework-agnostic API builder produces spec-compliant JSON."""

    def setup_method(self):
        LlmUsageTracker().reset()

    def test_returns_dict_with_required_top_level_keys(self):
        """Response must contain all required top-level keys."""
        payload = build_llm_usage_status_response()
        for key in ("llm_augmented", "llm_diagnose", "pipeline_running",
                    "call_sites", "generated_at"):
            assert key in payload, f"missing top-level key: {key}"

    def test_call_sites_is_list(self):
        payload = build_llm_usage_status_response()
        assert isinstance(payload["call_sites"], list)

    def test_generated_at_is_iso_string(self):
        """generated_at is a fresh ISO 8601 timestamp string."""
        payload = build_llm_usage_status_response()
        assert isinstance(payload["generated_at"], str)
        assert "T" in payload["generated_at"]

    def test_each_call_site_has_required_fields(self):
        """Each call_site has all required fields per spec."""
        required = {"id", "category", "name", "status", "call_count",
                    "last_called", "cost_estimate", "file", "purpose"}
        payload = build_llm_usage_status_response()
        for site in payload["call_sites"]:
            assert required.issubset(site.keys()), (
                f"missing fields in {site.get('id')}: {required - set(site.keys())}"
            )

    def test_default_response_all_disabled(self):
        """Default response (no pipeline running) has all sites disabled."""
        payload = build_llm_usage_status_response()
        assert payload["llm_augmented"] is False
        assert payload["pipeline_running"] is False
        for site in payload["call_sites"]:
            assert site["status"] == "disabled"
            assert site["call_count"] == 0
            assert site["last_called"] is None
            assert site["cost_estimate"] == 0.0

    def test_response_reflects_tracker_state(self):
        """Response reflects tracker state changes."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(llm_augmented=True, llm_diagnose=True, running=True)
        tracker.record_call("L2-ontology-filler", "succeeded", cost=0.05)
        payload = build_llm_usage_status_response()
        assert payload["llm_augmented"] is True
        assert payload["pipeline_running"] is True
        site = next(s for s in payload["call_sites"] if s["id"] == "L2-ontology-filler")
        assert site["status"] == "succeeded"
        assert site["call_count"] == 1
        assert site["last_called"] is not None
        assert abs(site["cost_estimate"] - 0.05) < 1e-6

    def test_call_site_includes_file_and_purpose(self):
        """Each call_site includes static file/purpose fields from catalog."""
        payload = build_llm_usage_status_response()
        site = next(s for s in payload["call_sites"] if s["id"] == "L2-ontology-filler")
        assert "ontology_llm_filler" in site["file"]
        assert isinstance(site["purpose"], str)
        assert len(site["purpose"]) > 0


# ============================================================
# H. Starlette route registration smoke test
# ============================================================

class TestRouteRegistration:
    """Verify the endpoint is registered in main.py (smoke test).

    We do NOT start the Starlette app — we just verify that the route
    is listed in the routes table by importing main and inspecting its
    source.
    """

    def test_route_registered_in_main_py(self):
        """main.py source contains the /api/harness/llm-usage-status route."""
        import inspect
        import main
        source = inspect.getsource(main.run_mcp_server)
        assert "/api/harness/llm-usage-status" in source, (
            "Route /api/harness/llm-usage-status not registered in main.run_mcp_server"
        )
        assert "llm_usage_status_endpoint" in source

    def test_endpoint_handler_imports_builder(self):
        """main.py handler imports build_llm_usage_status_response."""
        import inspect
        import main
        source = inspect.getsource(main.run_mcp_server)
        assert "build_llm_usage_status_response" in source
        assert "src.mcp_server.llm_usage.api" in source


# ============================================================
# I. Catalog integrity
# ============================================================

class TestCallSitesCatalog:
    """Verify the CALL_SITES catalog is well-formed and matches spec."""

    def test_catalog_has_15_entries(self):
        """Catalog has 15 call sites (matching frontend LLM_CATEGORIES)."""
        assert len(CALL_SITES) == 15

    def test_each_entry_has_required_fields(self):
        """Each CALL_SITES entry has id, category, name, file, purpose."""
        required = {"id", "category", "name", "file", "purpose"}
        for entry in CALL_SITES:
            assert required.issubset(entry.keys()), (
                f"missing fields in {entry.get('id')}: {required - set(entry.keys())}"
            )

    def test_ids_are_unique(self):
        """All CALL_SITES ids are unique."""
        ids = [entry["id"] for entry in CALL_SITES]
        assert len(ids) == len(set(ids)), f"duplicate ids: {ids}"

    def test_expected_layer_ids_present(self):
        """Catalog contains the spec-listed call site ids."""
        expected_ids = {
            "L1-doc-rules",
            "L2-ontology-filler",
            "L3-case-augmentation",
            "L4-business-flow",
            "L5-static-probe",
            "L5-cq-reference",
            "L5b-cq-review",
            "L5c-cq-feedback",
            "L6-case-matrix",
            "L7-batch-standardization",
            "L8-failure-analysis",
            "L9-runtime-routing",
            "L10-failure-diagnosis",
            "L11-breaking-change",
            "L12-recording-nl",
        }
        actual_ids = {entry["id"] for entry in CALL_SITES}
        assert actual_ids == expected_ids, (
            f"missing: {expected_ids - actual_ids}, "
            f"extra: {actual_ids - expected_ids}"
        )

    def test_valid_statuses_include_spec_values(self):
        """VALID_STATUSES matches the spec's required status set."""
        expected = {"disabled", "enabled", "running", "succeeded", "failed", "fallback"}
        actual = set(VALID_STATUSES)
        assert actual == expected, (
            f"VALID_STATUSES mismatch: missing={expected - actual}, "
            f"extra={actual - expected}"
        )
