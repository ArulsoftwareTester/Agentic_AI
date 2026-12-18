"""auto_execute platform marking tests — Task 7 (design doc 决策 5).

The enqueue payload stays {ProjectId, EnvironmentId, TestCaseIds[, SuiteId]}
(Web 零变化 red line + C# DTO silently drops unknown members). The platform
marker rides on TestCaseEntity.StartUrl ("app://…" written verbatim at
import, G5-A); auto_execute adds:
  - a routing WARNING when app cases are enqueued,
  - a ``platform_breakdown`` audit section in auto_execute_report.json.

C# side interface (backend repo, not this checkout): StartUrl starting with
"app://" (OrdinalIgnoreCase) ⇒ mobile ⇒ Appium execution channel — full
contract in docs/appium-harness-adaptation-design.md §附录.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._90_pipeline import run_pipeline


# ── _auto_execute_platform_breakdown (pure) ─────────────────────────────────

def _result(name, cid, action="inserted"):
    return {"case_name": name, "case_id": cid, "action": action}


class TestAutoExecutePlatformBreakdown:
    def test_app_and_web_bucketed(self):
        cases = [
            {"case_name": "App A", "platform": "app", "start_url": "app://main"},
            {"case_name": "Web B", "project": "dealforce", "start_url": "?view=teams"},
            # app:// fallback channel (platform field lost by legacy/regen).
            {"case_name": "App C", "start_url": "app://login"},
        ]
        results = [
            _result("App A", "101"),
            _result("Web B", "102"),
            _result("App C", "103", action="updated"),
        ]
        bd = run_pipeline._auto_execute_platform_breakdown(results, cases)
        assert bd["total_enqueued"] == 3
        assert bd["web_count"] == 1
        assert [r["case_name"] for r in bd["app"]] == ["App A", "App C"]
        assert bd["cases_source_available"] is True

    def test_skipped_and_error_results_excluded(self):
        cases = [{"case_name": "App A", "platform": "app"}]
        results = [
            _result("App A", "101"),
            _result("App A", "", action="skipped"),
            _result("App A", "999", action="error"),
        ]
        bd = run_pipeline._auto_execute_platform_breakdown(results, cases)
        assert bd["total_enqueued"] == 1
        assert len(bd["app"]) == 1

    def test_missing_cases_source_degrades_to_web(self):
        # Resolved/generated cases file unreadable → no app judgment possible
        # (best-effort audit, matches the CQ tracking degradation semantics).
        bd = run_pipeline._auto_execute_platform_breakdown(
            [_result("App A", "101")], [])
        assert bd["app"] == []
        assert bd["web_count"] == 1
        assert bd["cases_source_available"] is False

    def test_web_only_project_zero_app(self):
        cases = [{"case_name": "W", "start_url": "/home", "project": "p"}]
        bd = run_pipeline._auto_execute_platform_breakdown([_result("W", "7")], cases)
        assert bd["app"] == []
        assert bd["web_count"] == 1


# ── Stage 12 wiring (source-level contract, repo-standard pattern) ──────────

class TestAutoExecuteWiring:
    def test_payload_structure_unchanged(self):
        # Web 零变化: the enqueue payload must keep exactly the original
        # keys — platform fields would break the Web path and be silently
        # dropped by the C# DTO anyway.
        src = inspect.getsource(run_pipeline._run_auto_execute)
        assert '"ProjectId"' in src
        assert '"EnvironmentId"' in src
        assert '"TestCaseIds": case_ids' in src
        # The payload dict itself gains no platform key:
        payload_block = src.split('payload: Dict[str, Any] = {')[1].split("}")[0]
        assert "platform" not in payload_block.lower()

    def test_stage_consumes_platform_breakdown_helper(self):
        src = inspect.getsource(run_pipeline._run_auto_execute)
        assert "_auto_execute_platform_breakdown(results, _cq_all_cases)" in src
        assert '"platform_breakdown"' in src

    def test_routing_warning_references_app_scheme_and_csharp_contract(self):
        src = inspect.getsource(run_pipeline._run_auto_execute)
        assert "app://" in src
        assert "appium-harness-adaptation-design.md" in src

    def test_helper_docstring_documents_csharp_interface(self):
        doc = inspect.getdoc(run_pipeline._auto_execute_platform_breakdown)
        assert "app://" in doc
        assert "nl_tools_registry" in doc
        assert "docs/appium-harness-adaptation-design.md" in doc
