"""Appium dry-run tests — spec ``adapt-appium-to-harness`` Task 5.

Covers the Stage 6 validation app-platform branch (design doc 决策 7 + G7)
against the standard-library FakeAppiumServer (no device required):
  1. End-to-end 12-verb smoke (tap / input / find_element / deep_link /
     scroll): IntentHint → hint_to_appium_intent → execute_intent → results
     folded back into the report (HTTP round-trips asserted via the fake
     server's requests_log).
  2. Report isomorphism — payload has the DryRunReport top-level keys plus
     ``execution_engine: "appium"``; case entries carry the Web fields
     (case 级通过/失败/原因 + step 级结果) plus the engine markers.
  3. Environment-unavailable path — unreachable server → every case marked
     ``failed_stage="session_create"`` + ``environment_unavailable=True``,
     structurally complete, stage NOT blocked (report still produced).
  4. Per-case non-blocking failures — unknown action word → intent_map;
     session rejection → session_create; step execution failure → execute
     with the executor's failure_artifacts passed through.
  5. run_pipeline._run_validation platform split — mixed batches route per
     case via is_app_case(); web-only batches never invoke the app branch;
     pure-app batches never touch the Web engine.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from semantic_harness._65_dryrun.appium_dry_run import (
    resolve_appium_server_url,
    mobile_dry_run_cases,
)
from semantic_harness._65_dryrun.dry_run_engine import DryRunReport
from semantic_harness._90_pipeline.case_importer import is_app_case
from tests.appium_server.fake_appium_server import FakeAppiumServer

# DryRunReport.to_dict() top-level keys (dry_run_engine.py L129-150) — the
# isomorphism contract for dry_run_report.json.
_WEB_REPORT_KEYS = {
    "total_cases", "passed", "failed", "rejected_by_template_gap",
    "rejected_by_mock_run", "failures", "template_gaps", "snapshot_path",
    "snapshot_framework", "duration_sec", "case_results",
}
# CaseDryRunResult.to_dict() keys (dry_run_engine.py L92-105) — the Web case
# entry field set the app entries must mirror.
_WEB_CASE_KEYS = {
    "case_name", "passed", "failed_stage", "failed_step", "root_cause",
    "intent_hints", "script_results", "mock_run_result",
}
# Documented app-branch markers (Web entries have none of these).
_APP_MARKER_KEYS = {"execution_engine", "server_url"}


def _element_hint(action: str, strategy: str = "accessibility_id",
                  value: str = "Login", label: str = "Login", **extra) -> dict:
    return {
        "action": action,
        "target": {
            "type": "element",
            "value": {"strategy": strategy, "value": value},
            "semantic_locator": {"label": label},
        },
        "label": label,
        "llm_fallback_eligible": False,
        **extra,
    }


def _app_case(name: str, steps: list, **extra) -> dict:
    return {
        "case_name": name,
        "platform": "app",
        "start_url": "app://main",
        "scenario_id": "scn-1",
        "page_name": "Main",
        "steps": steps,
        **extra,
    }


def _log(server: FakeAppiumServer, method: str, substr: str) -> list:
    return [
        r for r in server.requests_log
        if r["method"] == method and substr in r["path"]
    ]


# ── 1. End-to-end 12-verb smoke via FakeAppiumServer ────────────────────────

class TestEndToEndVerbSmoke:
    def test_tap_input_find_element_deep_link_scroll_smoke(self):
        """任务要求的最低动词覆盖：tap/input/find_element/deep_link/scroll
        各一个用例，端到端 IntentHint→intent→execute_intent→报告回填。"""
        cases = [
            _app_case("app_tap", [
                {"step_no": 1, "action": "click 登录",
                 "intent_hint": _element_hint("click", value="Login")},
            ]),
            _app_case("app_input", [
                {"step_no": 1, "action": "fill 用户名",
                 "intent_hint": _element_hint(
                     "fill", strategy="android_uiautomator",
                     value='new UiSelector().text("Username")', label="Username"),
                 },
            ]),
            _app_case("app_verify", [
                {"step_no": 1, "action": "verify 欢迎文案",
                 "intent_hint": _element_hint("verify", value="Welcome")},
            ]),
            _app_case("app_deeplink", [
                {"step_no": 1, "action": "navigate 订单页",
                 "intent_hint": _element_hint(
                     "deep_link", label="Orders", url="app://orders")},
            ]),
            _app_case("app_scroll", [
                {"step_no": 1, "action": "scroll down",
                 "intent_hint": {"action": "scroll", "direction": "down",
                                 "llm_fallback_eligible": False}},
            ]),
        ]
        # input 的 text 放进 target.semantic_locator.text（mobile prompt 约定）。
        cases[1]["steps"][0]["intent_hint"]["target"]["semantic_locator"]["text"] = "user01"

        server = FakeAppiumServer()
        server.start()
        try:
            report = mobile_dry_run_cases(cases, server_url=server.base_url)
            log_snapshot = list(server.requests_log)
        finally:
            server.stop()

        assert report["passed"] == 5, report["failures"]
        assert report["failed"] == 0
        by_name = {c["case_name"]: c for c in report["case_results"]}

        # tap: find_element + click 走到 fake server
        tap_log = [r for r in log_snapshot
                   if r["method"] == "POST" and r["path"].endswith("/click")]
        assert tap_log, "tap must POST .../element/{id}/click"
        assert by_name["app_tap"]["script_results"][1]["success"] is True

        # input: send_keys 携带 semantic_locator.text 的文本
        value_posts = [r for r in log_snapshot
                       if r["method"] == "POST" and r["path"].endswith("/value")]
        assert value_posts and value_posts[0]["body"] == {"text": "user01"}

        # find_element (verify): 元素读取 displayed（弱存在性断言）
        displayed = [r for r in log_snapshot
                     if r["method"] == "GET" and r["path"].endswith("/displayed")]
        assert displayed

        # deep_link: mobile: deepLink execute_script 携带 url
        scripts = [r for r in log_snapshot
                   if r["method"] == "POST" and r["path"].endswith("/execute/sync")]
        deep = [r for r in scripts
                if isinstance(r["body"], dict) and r["body"].get("script") == "mobile: deepLink"]
        assert deep and deep[0]["body"]["args"] == [{"url": "app://orders"}]

        # scroll: Android scrollGesture（window/size → 动态边界框）
        sizes = [r for r in log_snapshot
                 if r["method"] == "GET" and r["path"].endswith("/window/size")]
        assert sizes
        gestures = [r for r in scripts
                    if isinstance(r["body"], dict)
                    and r["body"].get("script") == "mobile: scrollGesture"]
        assert gestures
        rect = gestures[0]["body"]["args"][0]
        assert rect["direction"] == "down" and rect["percent"] == 0.75

    def test_multi_step_case_first_failure_stops(self):
        """第一步失败 → 用例失败且后续步不执行（对齐 Web mock 首败语义）。"""
        case = _app_case("app_two_steps", [
            {"step_no": 1, "action": "click 登录",
             "intent_hint": _element_hint("click", value="Missing")},
            {"step_no": 2, "action": "fill 用户名",
             "intent_hint": _element_hint("fill", value="Username")},
        ])
        server = FakeAppiumServer(error_injections={"element": 404})
        server.start()
        try:
            report = mobile_dry_run_cases([case], server_url=server.base_url)
        finally:
            server.stop()

        assert report["passed"] == 0 and report["failed"] == 1
        entry = report["case_results"][0]
        assert entry["failed_stage"] == "execute"
        assert entry["failed_step"] == 1
        assert "tap" in entry["root_cause"]
        assert 2 not in entry["script_results"]  # step 2 never executed
        assert entry["mock_run_result"]["steps_executed"] == 0
        assert report["failures"][0]["case_name"] == "app_two_steps"


# ── 2. Report isomorphism (dry_run_report.json) ─────────────────────────────

class TestReportIsomorphism:
    def test_top_level_keys_isomorphic_plus_engine_marker(self):
        server = FakeAppiumServer()
        server.start()
        try:
            report = mobile_dry_run_cases(
                [_app_case("app_ok", [{"step_no": 1, "action": "click 登录",
                                       "intent_hint": _element_hint("click")}],
                            )],
                server_url=server.base_url,
            )
        finally:
            server.stop()

        assert set(report) == _WEB_REPORT_KEYS | {"execution_engine"}
        assert report["execution_engine"] == "appium"
        # totals consistent with the Web report's semantics
        assert report["total_cases"] == 1
        assert report["passed"] + report["failed"] == report["total_cases"]

    def test_case_entries_carry_web_fields_plus_markers(self):
        server = FakeAppiumServer()
        server.start()
        try:
            report = mobile_dry_run_cases(
                [_app_case("app_ok", [{"step_no": 1, "action": "click 登录",
                                       "intent_hint": _element_hint("click")}]),
                 _app_case("app_bad", [{"step_no": 1, "action": "click 登录",
                                        "intent_hint": _element_hint("click")}])],
                server_url=server.base_url,
            )
            # inject a failure via a second run against an injecting server
            server2 = FakeAppiumServer(error_injections={"element": 404})
            server2.start()
            try:
                failed = mobile_dry_run_cases(
                    [_app_case("app_exec_fail", [{"step_no": 1, "action": "click 登录",
                                                  "intent_hint": _element_hint("click")}])],
                    server_url=server2.base_url,
                )
            finally:
                server2.stop()
        finally:
            server.stop()

        for entry in report["case_results"] + failed["case_results"]:
            assert _WEB_CASE_KEYS <= set(entry)
            assert _APP_MARKER_KEYS <= set(entry)
            assert entry["execution_engine"] == "appium"
            # step-level results present even on PASSED entries (smoke evidence)
            assert entry["script_results"]
        fail_entry = failed["case_results"][0]
        assert fail_entry["passed"] is False
        assert fail_entry["root_cause"]
        assert fail_entry["intent_hints"][1]["action"] == "click"


# ── 3. Environment unavailable (non-blocking) ───────────────────────────────

class TestEnvironmentUnavailable:
    def test_unreachable_server_marks_all_cases_non_blocking(self, monkeypatch):
        dead = FakeAppiumServer()
        url = dead.start()
        dead.stop()  # port now closed → connect error

        monkeypatch.setenv("FAKE_APPIUM_URL", url)
        assert resolve_appium_server_url() == url  # FAKE wins (Task 6 order)

        cases = [_app_case(f"app_{i}", [{"step_no": 1, "action": "click 登录",
                                         "intent_hint": _element_hint("click")}])
                 for i in range(3)]
        report = mobile_dry_run_cases(cases)  # server via FAKE_APPIUM_URL

        assert report["total_cases"] == 3
        assert report["passed"] == 0 and report["failed"] == 3
        for entry in report["case_results"]:
            # 环境不可用标记 + 结构完整（不卡死、不缺字段）
            assert entry["passed"] is False
            assert entry["failed_stage"] == "session_create"
            assert entry["environment_unavailable"] is True
            assert entry["root_cause"].startswith("appium_server_unreachable:")
            assert _WEB_CASE_KEYS <= set(entry)
            assert _APP_MARKER_KEYS <= set(entry)
            assert entry["mock_run_result"]["steps_executed"] == 0

    def test_http_error_status_counts_as_unreachable(self):
        server = FakeAppiumServer(error_injections={"status": 500})
        server.start()
        try:
            report = mobile_dry_run_cases(
                [_app_case("app_x", [{"step_no": 1, "action": "click 登录",
                                      "intent_hint": _element_hint("click")}])],
                server_url=server.base_url,
            )
        finally:
            server.stop()
        assert report["case_results"][0]["environment_unavailable"] is True

    def test_batch_probes_server_once(self):
        """探活按 URL 缓存：N 个用例只打一次 /status（不卡死且不 N 倍超时）。"""
        server = FakeAppiumServer()
        server.start()
        try:
            cases = [_app_case(f"app_{i}", [{"step_no": 1, "action": "click 登录",
                                             "intent_hint": _element_hint("click")}])
                     for i in range(4)]
            mobile_dry_run_cases(cases, server_url=server.base_url)
            status_probes = [r for r in server.requests_log
                             if r["method"] == "GET" and r["path"] == "/status"]
        finally:
            server.stop()
        assert len(status_probes) == 1


# ── 4. Per-case non-blocking failures ───────────────────────────────────────

class TestNonBlockingFailures:
    def test_unknown_action_word_fails_intent_map_loudly(self):
        cases = [
            _app_case("app_typo", [{"step_no": 1, "action": "hover 菜单",
                                    "intent_hint": {"action": "hover",
                                                    "llm_fallback_eligible": False}}]),
            _app_case("app_ok", [{"step_no": 1, "action": "click 登录",
                                  "intent_hint": _element_hint("click")}]),
        ]
        server = FakeAppiumServer()
        server.start()
        try:
            report = mobile_dry_run_cases(cases, server_url=server.base_url)
        finally:
            server.stop()

        by_name = {c["case_name"]: c for c in report["case_results"]}
        assert by_name["app_typo"]["failed_stage"] == "intent_map"
        assert by_name["app_typo"]["failed_step"] == 1
        assert "unknown action word" in by_name["app_typo"]["root_cause"]
        # 响亮但不阻塞同批其它用例
        assert by_name["app_ok"]["passed"] is True
        assert report["failed"] == 1 and report["passed"] == 1

    def test_step_without_hint_falls_back_to_action_text(self):
        """无 intent_hint 的步骤 → 动词首词合成 hint（回归防御路径）。"""
        case = _app_case("app_nohint", [
            {"step_no": 1, "action": "click 登录"},
        ])
        server = FakeAppiumServer()
        server.start()
        try:
            report = mobile_dry_run_cases([case], server_url=server.base_url)
            log = [r for r in server.requests_log
                   if r["method"] == "POST" and r["path"].endswith("/click")]
        finally:
            server.stop()
        assert report["passed"] == 1
        assert log, "fallback hint must still drive the executor"
        assert report["case_results"][0]["intent_hints"][1] == {
            "action": "click", "label": "登录",
        }

    def test_session_rejected_is_session_create_not_unavailable(self):
        """server 活着但 session 被拒（如 capabilities 错）→ session_create
        失败但非"环境不可用"。"""
        server = FakeAppiumServer(session_failures=1)
        server.start()
        try:
            report = mobile_dry_run_cases(
                [_app_case("app_caps", [{"step_no": 1, "action": "click 登录",
                                         "intent_hint": _element_hint("click")}])],
                server_url=server.base_url,
            )
        finally:
            server.stop()
        entry = report["case_results"][0]
        assert entry["failed_stage"] == "session_create"
        assert entry["root_cause"].startswith("session_create_failed:")
        assert "environment_unavailable" not in entry

    def test_execution_failure_passes_failure_artifacts_through(self):
        """失败路径：executor 内置 failure_artifacts（截图 + page_source）
        透传到报告（appium_executor 已内置，本分支只透传）。"""
        server = FakeAppiumServer(error_injections={"element": 404})
        server.start()
        try:
            report = mobile_dry_run_cases(
                [_app_case("app_fail", [{"step_no": 1, "action": "click 登录",
                                         "intent_hint": _element_hint("click")}])],
                server_url=server.base_url,
            )
        finally:
            server.stop()
        step_result = report["case_results"][0]["script_results"][1]
        assert step_result["success"] is False
        artifacts = step_result["failure_artifacts"]
        assert artifacts["screenshot_b64"]  # fake 1x1 PNG
        assert artifacts["page_source"].startswith("<?xml")

    def test_navigate_without_url_is_skipped_launch_to_home(self):
        """无 url 的 navigate = 启动即达 → 跳过该步且用例通过。"""
        case = _app_case("app_launch", [
            {"step_no": 1, "action": "打开 App",
             "intent_hint": {"action": "navigate", "target_type": "url"}},
            {"step_no": 2, "action": "click 登录",
             "intent_hint": _element_hint("click")},
        ])
        server = FakeAppiumServer()
        server.start()
        try:
            report = mobile_dry_run_cases([case], server_url=server.base_url)
        finally:
            server.stop()
        assert report["passed"] == 1
        entry = report["case_results"][0]
        assert entry["script_results"][1]["skipped"] is True
        assert entry["script_results"][2]["success"] is True
        assert entry["mock_run_result"]["skipped"] == [1]

    def test_empty_case_list_produces_empty_report(self):
        report = mobile_dry_run_cases([])
        assert report["total_cases"] == 0
        assert report["case_results"] == []
        assert report["execution_engine"] == "appium"


# ── 5. run_pipeline._run_validation platform split ──────────────────────────

def _fake_web_case(name: str) -> dict:
    return {
        "case_name": name, "platform": "web", "start_url": "/home",
        "scenario_id": "s1", "page_name": "Home",
        "steps": [{"action": "click 保存"}],
    }


def _web_report_entry(name: str) -> dict:
    # Passed Web entries are summary-only (CaseDryRunResult.to_dict(False)).
    return {"case_name": name, "passed": True}


class _AuditPatches:
    """Silence the three BLOCKING audit gates so the test reaches Step 6c."""

    @staticmethod
    def apply(monkeypatch) -> None:
        from semantic_harness._99_audit import case_semantic_auditor as csa
        from semantic_harness._70_audit import convergence_audit as ca
        from semantic_harness._90_pipeline import run_pipeline as rp

        monkeypatch.setattr(csa, "audit_cases", lambda *a, **k: [])
        monkeypatch.setattr(ca, "audit_cases",
                            lambda *a, **k: {"passed": True, "rejections": []})
        monkeypatch.setattr(rp, "_run_rule_check_executor_capability",
                            lambda *a, **k: (True, []))


def _setup_output_dir(tmp_path: Path, cases: list) -> SimpleNamespace:
    out = tmp_path / "harness"
    out.mkdir()
    (out / "generated_cases_v2_resolved.json").write_text(
        json.dumps({"cases": cases}), encoding="utf-8",
    )
    (out / "semantic_layer_bundle").mkdir()
    (out / "semantic_layer_bundle" / "intent_hints.json").write_text("{}", encoding="utf-8")
    (out / "static_probe_results.json").write_text(
        json.dumps({"route_inventory": []}), encoding="utf-8",
    )
    (out / "element_registry.json").write_text("[]", encoding="utf-8")
    return SimpleNamespace(
        project_name="split_p", output_dir=out, repo_root=None,
        scenario="source_driven",
    )


class TestStageValidationPlatformSplit:
    @pytest.fixture(autouse=True)
    def _isolate_runtime_labels_cache(self):
        """_run_validation mutates case_semantic_auditor module-level state
        (runtime labels cache, census-skipped / routing-skipped flags) as a
        side effect; restore it so later tests see the unit-test baseline
        (empty cache + _CENSUS_SKIPPED=False → missing labels stay BLOCKING)."""
        from semantic_harness._99_audit import case_semantic_auditor as csa
        saved_labels = set(csa._RUNTIME_LABELS_CACHE)
        saved_census = csa._CENSUS_SKIPPED
        saved_matrix = csa._ROUTING_MATRIX_CACHE
        saved_routing = csa._ROUTING_AUDIT_SKIPPED
        yield
        csa._RUNTIME_LABELS_CACHE.clear()
        csa._RUNTIME_LABELS_CACHE.update(saved_labels)
        csa._CENSUS_SKIPPED = saved_census
        csa._ROUTING_MATRIX_CACHE = saved_matrix
        csa._ROUTING_AUDIT_SKIPPED = saved_routing

    def _args(self) -> SimpleNamespace:
        return SimpleNamespace(skip_routing_audit=True, llm_diagnose=False)

    def test_mixed_batch_splits_per_case_and_folds_report(
        self, tmp_path: Path, monkeypatch,
    ):
        from semantic_harness._90_pipeline import run_pipeline as rp

        _AuditPatches.apply(monkeypatch)
        received_web: list = []
        received_app: list = []

        def _fake_web_dry_run(*, cases, **kwargs):
            received_web.extend(c.get("case_name", "") for c in cases)
            report = DryRunReport()
            for c in cases:
                report.case_results.append(_web_report_entry(c["case_name"]))
            report.total_cases = len(cases)
            report.passed = len(cases)
            return report

        def _fake_app_dry_run(cases, **kwargs):
            received_app.extend(c.get("case_name", "") for c in cases)
            return {
                "total_cases": len(cases), "passed": len(cases), "failed": 0,
                "rejected_by_template_gap": 0, "rejected_by_mock_run": 0,
                "failures": [], "template_gaps": [], "snapshot_path": "",
                "snapshot_framework": "", "duration_sec": 0.1,
                "case_results": [{
                    "case_name": c["case_name"], "passed": True,
                    "failed_stage": "", "failed_step": None, "root_cause": "",
                    "intent_hints": {}, "script_results": {1: {"success": True}},
                    "mock_run_result": {"passed": True, "engine": "appium"},
                    "execution_engine": "appium", "server_url": "http://fake",
                } for c in cases],
                "execution_engine": "appium",
            }

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.dry_run_engine.dry_run_cases",
            _fake_web_dry_run,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.appium_dry_run.mobile_dry_run_cases",
            _fake_app_dry_run,
        )

        cases = [_app_case("app_case_1", [{"action": "click 登录"}]),
                 _fake_web_case("web_case_1")]
        config = _setup_output_dir(tmp_path, cases)
        stamp = rp._run_validation(config, self._args())

        assert stamp.status == "ok"
        assert received_web == ["web_case_1"]   # per-case split
        assert received_app == ["app_case_1"]
        doc = json.loads(
            (config.output_dir / "dry_run_report.json").read_text(encoding="utf-8")
        )
        by_name = {c["case_name"]: c for c in doc["case_results"]}
        assert set(by_name) == {"web_case_1", "app_case_1"}
        # Web entry untouched (Web writer's own shape, no app markers).
        assert by_name["web_case_1"] == _web_report_entry("web_case_1")
        # App entry carries the engine marker + step-level results.
        assert by_name["app_case_1"]["execution_engine"] == "appium"
        # JSON round-trip turns int step keys into strings.
        assert by_name["app_case_1"]["script_results"]["1"] == {"success": True}
        assert doc["total_cases"] == 2 and doc["passed"] == 2
        # Downstream funnel sees both entries (dict entries handled).
        funnel = rp._FUNNEL_TRACKER
        assert funnel

    def test_pure_app_batch_never_touches_web_engine(
        self, tmp_path: Path, monkeypatch,
    ):
        from semantic_harness._90_pipeline import run_pipeline as rp

        _AuditPatches.apply(monkeypatch)
        web_engine = MagicMock(
            side_effect=AssertionError("pure-app batch must not run the Web engine")
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.dry_run_engine.dry_run_cases", web_engine,
        )
        server = FakeAppiumServer()
        server.start()
        monkeypatch.setenv("FAKE_APPIUM_URL", server.base_url)
        try:
            config = _setup_output_dir(tmp_path, [
                _app_case("app_only_1", [{"action": "click 登录",
                                          "intent_hint": _element_hint("click")}]),
            ])
            stamp = rp._run_validation(config, self._args())
        finally:
            server.stop()

        assert stamp.status == "ok"
        web_engine.assert_not_called()
        doc = json.loads(
            (config.output_dir / "dry_run_report.json").read_text(encoding="utf-8")
        )
        assert [c["case_name"] for c in doc["case_results"]] == ["app_only_1"]
        assert doc["case_results"][0]["passed"] is True
        assert doc["case_results"][0]["execution_engine"] == "appium"
        assert doc["passed"] == 1 and doc["failed"] == 0

    def test_web_only_batch_never_invokes_app_branch(
        self, tmp_path: Path, monkeypatch,
    ):
        from semantic_harness._90_pipeline import run_pipeline as rp

        _AuditPatches.apply(monkeypatch)
        app_branch = MagicMock(
            side_effect=AssertionError("web-only batch must not branch")
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.appium_dry_run.mobile_dry_run_cases",
            app_branch,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.dry_run_engine.dry_run_cases",
            lambda *, cases, **kwargs: _fake_simple_web_report(cases),
        )
        config = _setup_output_dir(tmp_path, [_fake_web_case("web_case_1")])
        stamp = rp._run_validation(config, self._args())

        assert stamp.status == "ok"
        app_branch.assert_not_called()
        doc = json.loads(
            (config.output_dir / "dry_run_report.json").read_text(encoding="utf-8")
        )
        assert [c["case_name"] for c in doc["case_results"]] == ["web_case_1"]
        assert "execution_engine" not in doc  # Web report untouched

    def test_app_server_unreachable_does_not_fail_the_stage(
        self, tmp_path: Path, monkeypatch,
    ):
        from semantic_harness._90_pipeline import run_pipeline as rp

        _AuditPatches.apply(monkeypatch)
        dead = FakeAppiumServer()
        url = dead.start()
        dead.stop()
        monkeypatch.setenv("FAKE_APPIUM_URL", url)

        config = _setup_output_dir(tmp_path, [
            _app_case("app_env_1", [{"action": "click 登录",
                                     "intent_hint": _element_hint("click")}]),
        ])
        stamp = rp._run_validation(config, self._args())

        # 非阻塞：stage 照常 ok，报告结构完整且标记环境不可用
        assert stamp.status == "ok"
        doc = json.loads(
            (config.output_dir / "dry_run_report.json").read_text(encoding="utf-8")
        )
        entry = doc["case_results"][0]
        assert entry["failed_stage"] == "session_create"
        assert entry["environment_unavailable"] is True
        assert doc["failed"] == 1


def _fake_simple_web_report(cases: list) -> DryRunReport:
    report = DryRunReport()
    for c in cases:
        report.case_results.append(_web_report_entry(c["case_name"]))
    report.total_cases = len(cases)
    report.passed = len(cases)
    return report
