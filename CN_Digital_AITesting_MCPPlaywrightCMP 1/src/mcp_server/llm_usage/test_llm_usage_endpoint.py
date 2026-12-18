"""HTTP-level unit tests for the /api/harness/llm-usage-status endpoint.

Tests the endpoint through Starlette's ``TestClient`` — verifying HTTP
status codes, JSON content-type, body shape, and live state reflection
through the real builder (``build_llm_usage_status_response``) that
``main.run_mcp_server`` wires onto the same route.

Why a minimal Starlette app (not the real ``run_mcp_server`` app):
  The real app in ``main.run_mcp_server`` mounts the full MCP server
  (``streamable_http_app``) plus all project MCP mounts, which require
  live MCP/Playwright initialization — too heavy for a unit test. The
  real endpoint handler is a one-liner::

      async def llm_usage_status_endpoint(request):
          from src.mcp_server.llm_usage.api import build_llm_usage_status_response
          return JSONResponse(build_llm_usage_status_response())

  We replicate that one-liner on a minimal Starlette app, so these tests
  exercise the actual HTTP layer (status code, JSON, all call sites,
  state reflection) using the real builder. Route registration in the
  real app is already covered by
  ``tests/test_llm_usage_api.py::TestRouteRegistration``.

Coverage matrix (SubTask 1.5 Part A):
  1. GET /api/harness/llm-usage-status returns 200 with all call sites.
  2. All call sites have the required fields (id, status, call_count,
     last_called, cost_estimate, category, name, file, purpose).
  3. When --llm-augmented is off → all sites status="disabled".
  4. When --llm-augmented is on + LLM succeeded → site status="succeeded".
  5. When --llm-augmented is on + LLM failed/ruled out → site
     status="fallback" (rule-based used).
  6. When a pipeline is running → response includes pipeline_running=true.

Spec: integrate-llm-augmentation-into-pipeline Phase 1 (SubTask 1.5 Part A)
"""
from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from src.mcp_server.llm_usage.api import build_llm_usage_status_response
from src.mcp_server.llm_usage.tracker import CALL_SITES, LlmUsageTracker


# ── Minimal test app (mirrors main.py:llm_usage_status_endpoint) ───────────
async def llm_usage_status_endpoint(request):
    """Real endpoint handler, mirroring main.py one-liner exactly."""
    return JSONResponse(build_llm_usage_status_response())


@pytest.fixture
def client() -> TestClient:
    """TestClient wired to a minimal Starlette app that registers the
    /api/harness/llm-usage-status route with the SAME handler the real
    server uses (delegating to ``build_llm_usage_status_response``)."""
    app = Starlette(
        routes=[
            Route(
                "/api/harness/llm-usage-status",
                llm_usage_status_endpoint,
                methods=["GET"],
            ),
        ]
    )
    return TestClient(app)


@pytest.fixture(autouse=True)
def _reset_tracker():
    """Reset the singleton tracker before each test (state isolation)."""
    LlmUsageTracker().reset()
    yield
    LlmUsageTracker().reset()


# ============================================================
# 1. HTTP contract: GET returns 200 with all call sites
# ============================================================
class TestEndpointHttpResponse:
    """Verify the HTTP-level contract of the endpoint."""

    def test_get_returns_200_ok(self, client: TestClient):
        """GET /api/harness/llm-usage-status returns HTTP 200."""
        resp = client.get("/api/harness/llm-usage-status")
        assert resp.status_code == 200

    def test_get_returns_json_content_type(self, client: TestClient):
        """Response Content-Type is application/json."""
        resp = client.get("/api/harness/llm-usage-status")
        assert resp.headers["content-type"].startswith("application/json")

    def test_response_body_is_json_dict(self, client: TestClient):
        """Response body parses to a JSON dict."""
        body = client.get("/api/harness/llm-usage-status").json()
        assert isinstance(body, dict)

    def test_response_has_top_level_flag_keys(self, client: TestClient):
        """Response exposes llm_augmented / llm_diagnose / pipeline_running."""
        body = client.get("/api/harness/llm-usage-status").json()
        for key in ("llm_augmented", "llm_diagnose", "pipeline_running"):
            assert key in body, f"missing top-level flag: {key}"

    def test_response_has_generated_at_iso_timestamp(self, client: TestClient):
        """Response includes a fresh generated_at ISO 8601 timestamp."""
        body = client.get("/api/harness/llm-usage-status").json()
        assert "generated_at" in body
        assert isinstance(body["generated_at"], str)
        assert "T" in body["generated_at"]  # ISO 8601 marker

    def test_call_sites_array_has_all_entries(self, client: TestClient):
        """call_sites array length matches the CALL_SITES catalog (15)."""
        body = client.get("/api/harness/llm-usage-status").json()
        assert isinstance(body["call_sites"], list)
        assert len(body["call_sites"]) == len(CALL_SITES)
        assert len(body["call_sites"]) == 15

    def test_two_requests_return_consistent_shape(self, client: TestClient):
        """Two consecutive GETs both return 200 with the full catalog."""
        a = client.get("/api/harness/llm-usage-status").json()
        b = client.get("/api/harness/llm-usage-status").json()
        assert len(a["call_sites"]) == len(b["call_sites"]) == 15
        # generated_at is fresh per request — ids stay the same.
        assert [s["id"] for s in a["call_sites"]] == [s["id"] for s in b["call_sites"]]


# ============================================================
# 2. Required fields on every call site
# ============================================================
class TestEndpointCallSiteFields:
    """Verify every call site exposes the spec-required fields.

    The task brief lists ``call_site_id``; per the API contract the
    actual field is ``id`` (snake_case, mirroring the Python dict). This
    class asserts the real field names.
    """

    REQUIRED_FIELDS = (
        "id", "status", "call_count", "last_called", "cost_estimate",
        "category", "name", "file", "purpose",
    )

    def test_every_call_site_has_all_required_fields(self, client: TestClient):
        body = client.get("/api/harness/llm-usage-status").json()
        for site in body["call_sites"]:
            missing = set(self.REQUIRED_FIELDS) - set(site.keys())
            assert not missing, f"site {site.get('id')} missing: {missing}"

    def test_call_site_id_field_present(self, client: TestClient):
        """Each call site exposes its id (the call_site_id)."""
        body = client.get("/api/harness/llm-usage-status").json()
        for site in body["call_sites"]:
            assert isinstance(site["id"], str) and site["id"]

    def test_call_site_status_is_string(self, client: TestClient):
        body = client.get("/api/harness/llm-usage-status").json()
        for site in body["call_sites"]:
            assert isinstance(site["status"], str)

    def test_call_site_call_count_is_int(self, client: TestClient):
        body = client.get("/api/harness/llm-usage-status").json()
        for site in body["call_sites"]:
            assert isinstance(site["call_count"], int)

    def test_call_site_last_called_is_null_initially(self, client: TestClient):
        body = client.get("/api/harness/llm-usage-status").json()
        for site in body["call_sites"]:
            assert site["last_called"] is None

    def test_call_site_cost_estimate_is_number(self, client: TestClient):
        body = client.get("/api/harness/llm-usage-status").json()
        for site in body["call_sites"]:
            assert isinstance(site["cost_estimate"], (int, float))

    def test_call_site_ids_match_catalog(self, client: TestClient):
        """Returned call site ids exactly match the CALL_SITES catalog."""
        body = client.get("/api/harness/llm-usage-status").json()
        actual_ids = [s["id"] for s in body["call_sites"]]
        expected_ids = [s["id"] for s in CALL_SITES]
        assert actual_ids == expected_ids


# ============================================================
# 3. --llm-augmented OFF → all sites disabled
# ============================================================
class TestEndpointAugmentedOff:
    """When --llm-augmented is off, every site reports status='disabled'."""

    def test_all_sites_disabled_when_augmented_off(self, client: TestClient):
        LlmUsageTracker().set_pipeline_flags(
            llm_augmented=False, llm_diagnose=False, running=True,
        )
        body = client.get("/api/harness/llm-usage-status").json()
        assert body["llm_augmented"] is False
        for site in body["call_sites"]:
            assert site["status"] == "disabled", (
                f"{site['id']} should be disabled when --llm-augmented is off"
            )

    def test_all_sites_disabled_when_flags_off_and_not_running(self, client: TestClient):
        LlmUsageTracker().set_pipeline_flags(
            llm_augmented=False, llm_diagnose=False, running=False,
        )
        body = client.get("/api/harness/llm-usage-status").json()
        for site in body["call_sites"]:
            assert site["status"] == "disabled"

    def test_default_state_all_disabled(self, client: TestClient):
        """No set_pipeline_flags call → all sites disabled by default."""
        body = client.get("/api/harness/llm-usage-status").json()
        for site in body["call_sites"]:
            assert site["status"] == "disabled"


# ============================================================
# 4. --llm-augmented ON + LLM succeeded → site status='succeeded'
# ============================================================
class TestEndpointAugmentedOnSucceeded:
    """When --llm-augmented is on and an LLM call succeeds, the site
    reports status='succeeded' through the HTTP endpoint."""

    def test_site_succeeded_reflected_through_http(self, client: TestClient):
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=True,
        )
        tracker.record_call("L2-ontology-filler", "succeeded", cost=0.05)

        body = client.get("/api/harness/llm-usage-status").json()
        assert body["llm_augmented"] is True

        site = next(
            s for s in body["call_sites"] if s["id"] == "L2-ontology-filler"
        )
        assert site["status"] == "succeeded"
        assert site["call_count"] == 1
        assert site["last_called"] is not None
        assert abs(site["cost_estimate"] - 0.05) < 1e-9

    def test_enabled_sites_when_augmented_on_no_calls_yet(self, client: TestClient):
        """Augmented on, no calls yet → augmented sites 'enabled' (not 'disabled')."""
        LlmUsageTracker().set_pipeline_flags(
            llm_augmented=True, llm_diagnose=False, running=True,
        )
        body = client.get("/api/harness/llm-usage-status").json()
        site = next(
            s for s in body["call_sites"] if s["id"] == "L2-ontology-filler"
        )
        assert site["status"] == "enabled"

    def test_multiple_succeeded_sites_reflected(self, client: TestClient):
        """Multiple succeeded sites are all reflected in one HTTP response."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=True,
        )
        tracker.record_call("L1-doc-rules", "succeeded", cost=0.01)
        tracker.record_call("L5-static-probe", "succeeded", cost=0.02)

        body = client.get("/api/harness/llm-usage-status").json()
        by_id = {s["id"]: s for s in body["call_sites"]}
        assert by_id["L1-doc-rules"]["status"] == "succeeded"
        assert by_id["L5-static-probe"]["status"] == "succeeded"
        assert by_id["L1-doc-rules"]["call_count"] == 1
        assert by_id["L5-static-probe"]["call_count"] == 1


# ============================================================
# 5. --llm-augmented ON + LLM failed → site status='fallback'
# ============================================================
class TestEndpointAugmentedOnFallback:
    """When an LLM call falls back to rule-based, the site reports
    status='fallback' through the HTTP endpoint."""

    def test_site_fallback_reflected_through_http(self, client: TestClient):
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=True,
        )
        tracker.record_call("L2-ontology-filler", "fallback", cost=0.0)

        body = client.get("/api/harness/llm-usage-status").json()
        site = next(
            s for s in body["call_sites"] if s["id"] == "L2-ontology-filler"
        )
        assert site["status"] == "fallback"
        assert site["call_count"] == 1

    def test_fallback_counts_as_a_call(self, client: TestClient):
        """A fallback call still increments call_count (LLM was invoked)."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=True,
        )
        tracker.record_call("L5-cq-reference", "fallback", cost=0.0)
        tracker.record_call("L5-cq-reference", "fallback", cost=0.0)

        body = client.get("/api/harness/llm-usage-status").json()
        site = next(
            s for s in body["call_sites"] if s["id"] == "L5-cq-reference"
        )
        assert site["status"] == "fallback"
        assert site["call_count"] == 2

    def test_failed_status_also_reflected(self, client: TestClient):
        """A hard LLM failure surfaces as status='failed' through HTTP."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=True,
        )
        tracker.record_call("L3-case-augmentation", "failed", cost=0.0)

        body = client.get("/api/harness/llm-usage-status").json()
        site = next(
            s for s in body["call_sites"] if s["id"] == "L3-case-augmentation"
        )
        assert site["status"] == "failed"
        assert site["call_count"] == 1


# ============================================================
# 6. Pipeline running → response includes pipeline_running=true
# ============================================================
class TestEndpointPipelineRunning:
    """Verify the pipeline_running flag is reflected in the HTTP response."""

    def test_pipeline_running_true_when_running(self, client: TestClient):
        LlmUsageTracker().set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=True,
        )
        body = client.get("/api/harness/llm-usage-status").json()
        assert body["pipeline_running"] is True

    def test_pipeline_running_false_when_not_running(self, client: TestClient):
        LlmUsageTracker().set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=False,
        )
        body = client.get("/api/harness/llm-usage-status").json()
        assert body["pipeline_running"] is False

    def test_pipeline_running_false_in_default_state(self, client: TestClient):
        body = client.get("/api/harness/llm-usage-status").json()
        assert body["pipeline_running"] is False

    def test_running_false_disables_all_sites_even_with_flags_on(
        self, client: TestClient,
    ):
        """running=False overrides flags — every site stays disabled."""
        LlmUsageTracker().set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=False,
        )
        body = client.get("/api/harness/llm-usage-status").json()
        assert body["pipeline_running"] is False
        for site in body["call_sites"]:
            assert site["status"] == "disabled"

    def test_mark_pipeline_finished_clears_running_flag(self, client: TestClient):
        """After mark_pipeline_finished, pipeline_running is False via HTTP."""
        tracker = LlmUsageTracker()
        tracker.set_pipeline_flags(
            llm_augmented=True, llm_diagnose=True, running=True,
        )
        tracker.record_call("L2-ontology-filler", "succeeded", cost=0.01)
        tracker.mark_pipeline_finished()

        body = client.get("/api/harness/llm-usage-status").json()
        assert body["pipeline_running"] is False
        # Terminal 'succeeded' status preserved (last pipeline result visible).
        site = next(
            s for s in body["call_sites"] if s["id"] == "L2-ontology-filler"
        )
        assert site["status"] == "succeeded"
