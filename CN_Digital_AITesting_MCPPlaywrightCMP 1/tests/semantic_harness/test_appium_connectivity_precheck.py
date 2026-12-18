"""Appium connectivity precheck tests — spec ``adapt-appium-to-harness`` Task 6.

Covers the Stage 7.5 precheck app-platform branch (design doc 决策 4 + G6)
against the standard-library FakeAppiumServer (no device required):
  1. Connectivity precheck — server probe (GET /status) passed →
     "passed"; unreachable → "skipped" (environment issue, non-blocking,
     complete result structure); optional session smoke (create→delete)
     opt-in via APPIUM_PRECHECK_SESSION_SMOKE=1 — OFF creates no session,
     ON round-trips, failure → "failed" (RunStatus=Blocked at import).
  2. Artifact isomorphism — precheck_results.json same top-level keys as
     the Web writer, app entries carry execution_engine="appium" +
     verify_template_fingerprint="appium_no_template".
  3. case_importer alignment — the Web-side RunStatus=Blocked rule applies
     to app "failed" verdicts unchanged (no importer modification).
  4. run_pipeline._run_precheck platform split — mixed batches split per
     case via is_app_case(); web-only batches never invoke the app branch;
     pure-app batches write the app payload.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from semantic_harness._80_precheck.appium_connectivity_precheck import (
    APPIUM_NO_TEMPLATE_FINGERPRINT,
    APPIUM_PRECHECK_DEPTH,
    AppiumConnectivityPrecheck,
    fold_appium_results,
    load_device_configs_from_db,
    run_appium_connectivity_precheck,
    session_smoke_enabled,
)
from semantic_harness._90_pipeline.case_importer import (
    _load_precheck_results,
    _resolve_precheck_fields,
    _RUN_STATUS_DEFAULT,
    is_app_case,
)
from appium_server.appium_rest_client import AppiumRestClient
from tests.appium_server.fake_appium_server import FakeAppiumServer

# Same per-case keys as RuntimeExecutabilityPrecheck._make_*_result — the
# contract case_importer._resolve_precheck_fields consumes.
_WEB_ISOMORPHIC_KEYS = {
    "case_name", "scenario_id", "page_name", "precheck_result",
    "precheck_failed_step", "precheck_failed_reason", "side_effects",
    "steps_executed",
}
# Documented app-branch markers (Web entries have none of these).
_APP_MARKER_KEYS = {
    "execution_engine", "precheck_kind", "verify_template_fingerprint",
    "server_url", "session_smoke",
}


def _app_case(name: str = "app_case_1") -> dict:
    return {
        "case_name": name,
        "platform": "app",
        "start_url": "app://main",
        "scenario_id": "scn-1",
        "page_name": "Main",
        "steps": [{"action": "click 登录"}],
    }


def _filter_log(server: FakeAppiumServer, *, method: str, path: str) -> list:
    return [
        r for r in server.requests_log
        if r["method"] == method and r["path"] == path
    ]


def _filter_log_srv(log: list, method: str, path: str) -> list:
    return [r for r in log if r["method"] == method and r["path"] == path]


def make_entry(name: str, verdict: str, reason: str = "") -> dict:
    return {
        "case_name": name,
        "scenario_id": "",
        "page_name": "",
        "precheck_result": verdict,
        "precheck_failed_step": None,
        "precheck_failed_reason": reason or None,
        "side_effects": [],
        "steps_executed": 0,
        "execution_engine": "appium",
        "precheck_kind": "appium_connectivity",
        "verify_template_fingerprint": APPIUM_NO_TEMPLATE_FINGERPRINT,
    }


# ── Connectivity precheck against FakeAppiumServer ──────────────────────────

class TestConnectivityPrecheck:
    def test_probe_passed_no_session_by_default(self, tmp_path: Path):
        """必检档：探活成功 → passed；session 冒烟默认关闭 → 不建 session。"""
        server = FakeAppiumServer()
        server.start()
        try:
            results = asyncio.run(AppiumConnectivityPrecheck(
                project="app_p", output_dir=tmp_path,
                server_url=server.base_url,
            ).run([_app_case("a1"), _app_case("a2")]))
            log_snapshot = list(server.requests_log)
        finally:
            server.stop()

        assert [r["precheck_result"] for r in results] == ["passed", "passed"]
        # One batch-level /status probe; NO session created (smoke OFF).
        assert len(_filter_log_srv(log_snapshot, "GET", "/status")) == 1
        assert _filter_log_srv(log_snapshot, "POST", "/session") == []
        for r in results:
            assert _WEB_ISOMORPHIC_KEYS <= set(r)
            assert _APP_MARKER_KEYS <= set(r)
            assert r["execution_engine"] == "appium"
            assert r["precheck_kind"] == "appium_connectivity"
            assert r["verify_template_fingerprint"] == APPIUM_NO_TEMPLATE_FINGERPRINT
            assert r["session_smoke"] is False

    def test_server_unreachable_skipped_structure_complete(self):
        """不可达 → skipped（环境问题，非 Blocked）且结果结构完整。"""
        dead = FakeAppiumServer()
        url = dead.start()
        dead.stop()  # port now closed → connect error
        results = asyncio.run(AppiumConnectivityPrecheck(
            project="app_p", server_url=url,
        ).run([_app_case("a1"), _app_case("a2")]))

        for r in results:
            assert r["precheck_result"] == "skipped"
            assert r["precheck_failed_step"] is None
            assert r["precheck_failed_reason"].startswith("appium_server_unreachable:")
            # Structure complete even on the failure path.
            assert _WEB_ISOMORPHIC_KEYS <= set(r)
            assert _APP_MARKER_KEYS <= set(r)
            assert r["side_effects"] == []
            assert r["steps_executed"] == 0

    def test_status_http_error_counts_as_unreachable(self):
        server = FakeAppiumServer(error_injections={"status": 500})
        server.start()
        try:
            results = asyncio.run(AppiumConnectivityPrecheck(
                server_url=server.base_url,
            ).run([_app_case()]))
        finally:
            server.stop()
        assert results[0]["precheck_result"] == "skipped"
        assert "HTTP 500" in results[0]["precheck_failed_reason"]

    def test_session_smoke_opt_in_creates_and_deletes(self, monkeypatch):
        """可选档：APPIUM_PRECHECK_SESSION_SMOKE=1 → create→delete 走通。"""
        monkeypatch.setenv("APPIUM_PRECHECK_SESSION_SMOKE", "1")
        server = FakeAppiumServer()
        server.start()
        try:
            results = asyncio.run(AppiumConnectivityPrecheck(
                server_url=server.base_url,
            ).run([_app_case()]))
            posts = _filter_log(server, method="POST", path="/session")
            deletes = [
                r for r in server.requests_log
                if r["method"] == "DELETE" and r["path"].startswith("/session/")
            ]
        finally:
            server.stop()

        assert results[0]["precheck_result"] == "passed"
        assert len(posts) == 1
        assert len(deletes) == 1
        assert results[0]["session_smoke"] is True

    def test_session_smoke_failure_marks_failed(self, monkeypatch):
        """冒烟建 session 失败 → failed（import 时 RunStatus=Blocked）。"""
        monkeypatch.setenv("APPIUM_PRECHECK_SESSION_SMOKE", "1")
        server = FakeAppiumServer(session_failures=1)
        server.start()
        try:
            results = asyncio.run(AppiumConnectivityPrecheck(
                server_url=server.base_url,
            ).run([_app_case("a1"), _app_case("a2")]))
        finally:
            server.stop()

        assert [r["precheck_result"] for r in results] == ["failed", "failed"]
        for r in results:
            assert r["precheck_failed_reason"].startswith("session_create_failed:")
            assert r["precheck_failed_step"] is None
            assert r["session_smoke"] is True

    def test_session_smoke_explicit_false_overrides_env(self, monkeypatch):
        monkeypatch.setenv("APPIUM_PRECHECK_SESSION_SMOKE", "1")
        precheck = AppiumConnectivityPrecheck(session_smoke=False)
        assert precheck.session_smoke is False
        assert session_smoke_enabled() is True

    def test_empty_cases_no_requests(self):
        server = FakeAppiumServer()
        server.start()
        try:
            results = asyncio.run(AppiumConnectivityPrecheck(
                server_url=server.base_url,
            ).run([]))
        finally:
            server.stop()
        assert results == []
        assert server.requests_log == []

    def test_sync_wrapper_contains_crash(self, tmp_path: Path):
        """asyncio.run 层崩溃 → 全部 skipped（非阻塞），不向 stage 抛异常。"""
        dead = FakeAppiumServer()
        url = dead.start()
        dead.stop()
        results = run_appium_connectivity_precheck(
            [_app_case()], project="app_p", output_dir=tmp_path, server_url=url,
        )
        assert results[0]["precheck_result"] == "skipped"


# ── Artifact isomorphism (precheck_results.json) ────────────────────────────

class TestArtifactIsomorphism:
    def test_pure_app_payload_isomorphic(self, tmp_path: Path):
        server = FakeAppiumServer()
        server.start()
        precheck = AppiumConnectivityPrecheck(
            project="app_p", output_dir=tmp_path, server_url=server.base_url,
        )
        try:
            results = asyncio.run(precheck.run([_app_case()]))
        finally:
            server.stop()
        path = precheck.write_results(results)

        doc = json.loads(path.read_text(encoding="utf-8"))
        # Same top-level keys as the Web writer + the engine marker.
        assert set(doc) == {
            "project", "generated_at", "depth", "verify_template_fingerprint",
            "total", "summary", "results", "execution_engine",
        }
        assert doc["project"] == "app_p"
        assert doc["total"] == 1
        assert doc["depth"] == APPIUM_PRECHECK_DEPTH
        assert doc["verify_template_fingerprint"] == APPIUM_NO_TEMPLATE_FINGERPRINT
        assert doc["execution_engine"] == "appium"
        assert doc["summary"]["passed"] == 1
        assert sum(doc["summary"].values()) == doc["total"]

    def test_fold_into_web_results_mixed_batch(self, tmp_path: Path):
        """混批：app 条目按 case_name 并入 Web writer 的文件，Web 顶层元数据保留。"""
        precheck_path = tmp_path / "precheck_results.json"
        web_doc = {
            "project": "mixed_p",
            "generated_at": "2026-09-21T00:00:00+00:00",
            "depth": 4,
            "verify_template_fingerprint": "web-fp-123",
            "total": 1,
            "summary": {"not_run": 0, "passed": 1, "failed": 0, "skipped": 0},
            "results": [{
                "case_name": "web_case_1", "precheck_result": "passed",
                "precheck_failed_step": None, "precheck_failed_reason": None,
                "side_effects": [], "steps_executed": 2,
            }],
        }
        precheck_path.write_text(json.dumps(web_doc), encoding="utf-8")

        app_results = [
            make_entry("app_case_1", "passed"),
            make_entry("app_case_2", "skipped", "appium_server_unreachable: x"),
        ]
        fold_appium_results(precheck_path, app_results, project="mixed_p")

        merged = json.loads(precheck_path.read_text(encoding="utf-8"))
        assert merged["total"] == 3
        names = [r["case_name"] for r in merged["results"]]
        assert names == ["web_case_1", "app_case_1", "app_case_2"]
        # Web entry untouched (byte-level field preservation), Web writer's
        # top-level metadata kept (merge only appends app entries).
        assert merged["results"][0] == web_doc["results"][0]
        assert merged["depth"] == 4
        assert merged["verify_template_fingerprint"] == "web-fp-123"
        # Summary recomputed across both platforms.
        assert merged["summary"] == {
            "not_run": 0, "passed": 2, "failed": 0, "skipped": 1,
        }
        # App entries keep their own markers.
        assert merged["results"][1]["execution_engine"] == "appium"
        assert (
            merged["results"][2]["verify_template_fingerprint"]
            == APPIUM_NO_TEMPLATE_FINGERPRINT
        )

    def test_fold_rewrites_empty_web_file_as_app_payload(self, tmp_path: Path):
        """纯 App 批：Web runner 留下的空文件 → 重写为 app payload。"""
        precheck_path = tmp_path / "precheck_results.json"
        precheck_path.write_text(json.dumps({
            "project": "app_p", "generated_at": "x", "depth": 4,
            "verify_template_fingerprint": "web-fp",
            "total": 0,
            "summary": {"not_run": 0, "passed": 0, "failed": 0, "skipped": 0},
            "results": [],
        }), encoding="utf-8")

        fold_appium_results(
            precheck_path, [make_entry("app_case_1", "passed")], project="app_p",
        )
        doc = json.loads(precheck_path.read_text(encoding="utf-8"))
        assert doc["execution_engine"] == "appium"
        assert doc["verify_template_fingerprint"] == APPIUM_NO_TEMPLATE_FINGERPRINT
        assert doc["total"] == 1
        assert doc["results"][0]["case_name"] == "app_case_1"


# ── case_importer alignment (Blocked rule, zero importer changes) ───────────

class TestCaseImporterAlignment:
    def test_failed_verdict_keeps_default_run_status(self, tmp_path: Path):
        precheck = AppiumConnectivityPrecheck(project="app_p", output_dir=tmp_path)
        precheck.write_results([
            make_entry("app_failed", "failed", "session_create_failed: 500"),
            make_entry("app_skipped", "skipped", "appium_server_unreachable: x"),
            make_entry("app_passed", "passed"),
        ])
        precheck_map = _load_precheck_results(tmp_path)

        verdict, step, reason, run_status = _resolve_precheck_fields(
            "app_failed", precheck_map,
        )
        assert (verdict, step) == ("failed", None)
        assert reason.startswith("session_create_failed:")
        # repair-cases-only-pipeline-drop-gates: a failed precheck is advisory
        # (stamps PrecheckResult/Reason) and never changes RunStatus.
        assert run_status == _RUN_STATUS_DEFAULT

        for name in ("app_skipped", "app_passed"):
            verdict, step, reason, run_status = _resolve_precheck_fields(
                name, precheck_map,
            )
            assert run_status == _RUN_STATUS_DEFAULT  # not Blocked
            assert step is None


# ── run_pipeline._run_precheck platform split ───────────────────────────────

class _FakeWebPrecheck:
    """Stands in for RuntimeExecutabilityPrecheck: records the cases it
    receives and honors the writer contract (always writes
    precheck_results.json from run(), like _write_results does)."""

    received_cases: list = []
    instances: list = []

    def __init__(self, *, project, output_dir, concurrency=1):
        self.project = project
        self.output_dir = Path(output_dir)
        _FakeWebPrecheck.instances.append(self)

    async def run(self, cases):
        _FakeWebPrecheck.received_cases.extend(
            c.get("case_name", "") for c in cases
        )
        results = [{
            "case_name": c.get("case_name", ""),
            "precheck_result": "passed",
            "precheck_failed_step": None,
            "precheck_failed_reason": None,
            "side_effects": [],
            "steps_executed": 0,
        } for c in cases]
        summary = {"not_run": 0, "passed": len(results), "failed": 0, "skipped": 0}
        (self.output_dir / "precheck_results.json").write_text(
            json.dumps({
                "project": self.project, "generated_at": "fake", "depth": 4,
                "verify_template_fingerprint": "web-fake-fp",
                "total": len(results), "summary": summary, "results": results,
            }),
            encoding="utf-8",
        )
        return results


class TestStagePrecheckPlatformSplit:
    def _setup(self, tmp_path: Path, cases: list) -> tuple:
        (tmp_path / "generated_cases_v2_resolved.json").write_text(
            json.dumps({"cases": cases}), encoding="utf-8",
        )
        return SimpleNamespace(
            project_name="split_p", output_dir=tmp_path, platform="web",
        ), SimpleNamespace(
            skip_precheck=False, precheck_concurrency=1, failed_only=False,
        )

    def _reset_fake(self):
        _FakeWebPrecheck.received_cases = []
        _FakeWebPrecheck.instances = []

    def test_mixed_batch_splits_per_case(self, tmp_path: Path, monkeypatch):
        from semantic_harness._90_pipeline import run_pipeline as rp

        self._reset_fake()
        monkeypatch.setattr(rp, "RuntimeExecutabilityPrecheck", _FakeWebPrecheck)
        server = FakeAppiumServer()
        base_url = server.start()
        monkeypatch.setenv("FAKE_APPIUM_URL", base_url)
        config, args = self._setup(tmp_path, [
            {**_app_case("app_case_1")},
            {
                "case_name": "web_case_1", "platform": "web",
                "start_url": "/home", "scenario_id": "s1",
                "page_name": "Home", "steps": [{"action": "click 保存"}],
            },
        ])
        try:
            stamp = rp._run_precheck(config, args)
            status_probes = _filter_log(server, method="GET", path="/status")
        finally:
            server.stop()

        assert stamp.status == "ok"
        # Per-case split: only the web case reached the browser precheck.
        assert _FakeWebPrecheck.received_cases == ["web_case_1"]
        assert len(status_probes) == 1  # app case went to the /status probe
        doc = json.loads(
            (tmp_path / "precheck_results.json").read_text(encoding="utf-8")
        )
        names = {r["case_name"]: r for r in doc["results"]}
        assert set(names) == {"web_case_1", "app_case_1"}
        # Web entry: Web writer's verdict, no app markers.
        assert names["web_case_1"]["precheck_result"] == "passed"
        assert "execution_engine" not in names["web_case_1"]
        # App entry: connectivity verdict with markers.
        assert names["app_case_1"]["precheck_result"] == "passed"
        assert names["app_case_1"]["execution_engine"] == "appium"
        assert doc["total"] == 2
        assert doc["summary"]["passed"] == 2

    def test_pure_app_batch_never_touches_browser_runner(
        self, tmp_path: Path, monkeypatch,
    ):
        from semantic_harness._90_pipeline import run_pipeline as rp

        self._reset_fake()
        monkeypatch.setattr(rp, "RuntimeExecutabilityPrecheck", _FakeWebPrecheck)
        server = FakeAppiumServer()
        monkeypatch.setenv("FAKE_APPIUM_URL", server.start())
        config, args = self._setup(tmp_path, [_app_case("app_only_1")])
        try:
            stamp = rp._run_precheck(config, args)
        finally:
            server.stop()

        assert stamp.status == "ok"
        assert _FakeWebPrecheck.received_cases == []  # 0 web cases → run([])
        doc = json.loads(
            (tmp_path / "precheck_results.json").read_text(encoding="utf-8")
        )
        # Pure-app batch → the app payload (app top-level metadata).
        assert doc["execution_engine"] == "appium"
        assert doc["verify_template_fingerprint"] == APPIUM_NO_TEMPLATE_FINGERPRINT
        assert doc["total"] == 1
        assert doc["results"][0]["case_name"] == "app_only_1"

    def test_web_only_batch_never_invokes_app_branch(
        self, tmp_path: Path, monkeypatch,
    ):
        from semantic_harness._90_pipeline import run_pipeline as rp

        self._reset_fake()
        monkeypatch.setattr(rp, "RuntimeExecutabilityPrecheck", _FakeWebPrecheck)
        app_branch = MagicMock(
            side_effect=AssertionError("web-only batch must not branch")
        )
        monkeypatch.setattr(rp, "_run_appium_precheck_branch", app_branch)
        config, args = self._setup(tmp_path, [{
            "case_name": "web_case_1", "platform": "web",
            "start_url": "/home", "steps": [{"action": "click 保存"}],
        }])
        stamp = rp._run_precheck(config, args)

        assert stamp.status == "ok"
        app_branch.assert_not_called()
        assert _FakeWebPrecheck.received_cases == ["web_case_1"]
        doc = json.loads(
            (tmp_path / "precheck_results.json").read_text(encoding="utf-8")
        )
        # Web writer's file untouched — no app fold, no engine marker.
        assert "execution_engine" not in doc
        assert [r["case_name"] for r in doc["results"]] == ["web_case_1"]

    def test_app_server_unreachable_is_non_blocking(
        self, tmp_path: Path, monkeypatch,
    ):
        from semantic_harness._90_pipeline import run_pipeline as rp

        self._reset_fake()
        monkeypatch.setattr(rp, "RuntimeExecutabilityPrecheck", _FakeWebPrecheck)
        dead = FakeAppiumServer()
        url = dead.start()
        dead.stop()
        monkeypatch.setenv("FAKE_APPIUM_URL", url)
        config, args = self._setup(tmp_path, [
            _app_case("app_case_1"),
            {
                "case_name": "web_case_1", "platform": "web",
                "start_url": "/home", "steps": [{"action": "click 保存"}],
            },
        ])
        stamp = rp._run_precheck(config, args)

        # Stage continues; unreachable server → skipped, not failed/Blocked.
        assert stamp.status == "ok"
        doc = json.loads(
            (tmp_path / "precheck_results.json").read_text(encoding="utf-8")
        )
        by_name = {r["case_name"]: r for r in doc["results"]}
        assert by_name["app_case_1"]["precheck_result"] == "skipped"
        assert by_name["app_case_1"]["precheck_failed_reason"].startswith(
            "appium_server_unreachable:"
        )

    def test_split_helper_module_unavailable_marks_skipped(
        self, monkeypatch,
    ):
        """Appium 预检模块不可用 → app 用例全 skipped（非阻塞）。"""
        from semantic_harness._90_pipeline import run_pipeline as rp

        import builtins
        real_import = builtins.__import__

        def _fake_import(name, *a, **k):
            if name.endswith("appium_connectivity_precheck"):
                raise ImportError("simulated module unavailable")
            return real_import(name, *a, **k)

        monkeypatch.setattr(builtins, "__import__", _fake_import)
        results = rp._run_appium_precheck_branch(
            SimpleNamespace(project_name="app_p"), [_app_case("app_case_1")],
        )
        assert results[0]["precheck_result"] == "skipped"
        assert results[0]["precheck_failed_reason"].startswith(
            "appium_precheck_module_unavailable:"
        )
        assert results[0]["execution_engine"] == "appium"


# ── is_app_case spot checks (split predicate, Task 3 helper) ────────────────

class TestSplitPredicate:
    def test_is_app_case_channels(self):
        assert is_app_case({"platform": "app"}) is True
        assert is_app_case({"platform": "mobile"}) is True
        assert is_app_case({"start_url": "app://main"}) is True
        assert is_app_case({"platform": "web", "start_url": "/home"}) is False
        assert is_app_case({}) is False


# ── P-Role-DeviceRoute Phase 5：Role 分组探测 + loader 注入 + 诊断字段（§8）──

class TestRoleRoutedPrecheck:
    """design-role-device-routing §8：命中 TestCaseDeviceConfig 的 Role 独立
    成组探测配置 server/udid；无配置走缺省链口径（现状行为不变）。"""

    @staticmethod
    def _loader(configs: dict):
        def _load(role_ids):
            return {r: configs[r] for r in role_ids if r in configs}
        return _load

    @staticmethod
    def _boom_loader(role_ids):
        raise RuntimeError("db down")

    @staticmethod
    def _dead_server_url() -> str:
        dead = FakeAppiumServer()
        url = dead.start()
        dead.stop()  # port now closed → connect error
        return url

    def test_routed_case_probes_configured_server_with_diagnostics(self):
        routed = FakeAppiumServer()
        routed_url = routed.start()
        dead_default = self._dead_server_url()  # default 组若被探测必 skipped
        try:
            case = {**_app_case("pm_1"), "role": "PM"}
            results = asyncio.run(AppiumConnectivityPrecheck(
                server_url=dead_default,
                device_config_loader=self._loader({
                    "PM": {
                        "appium_server_url": routed_url,
                        "device_udid": "emulator-5556",
                    },
                }),
            ).run([case]))
            log = list(routed.requests_log)
        finally:
            routed.stop()

        assert results[0]["precheck_result"] == "passed"
        assert results[0]["role_id"] == "PM"
        assert results[0]["routed_server_url"] == routed_url
        assert results[0]["routed_udid"] == "emulator-5556"
        assert "udid_busy" not in results[0]
        # 探测序列：/status 存活 + /sessions 占用；smoke OFF 不建 session
        assert len(_filter_log_srv(log, "GET", "/status")) == 1
        assert len(_filter_log_srv(log, "GET", "/sessions")) == 1
        assert _filter_log_srv(log, "POST", "/session") == []

    def test_routed_server_unreachable_skipped_non_blocking(self):
        dead_url = self._dead_server_url()
        case = {**_app_case("pm_1"), "role": "PM"}
        results = asyncio.run(AppiumConnectivityPrecheck(
            server_url=dead_url,
            device_config_loader=self._loader({
                "PM": {"appium_server_url": dead_url, "device_udid": "e1"},
            }),
        ).run([case]))

        assert results[0]["precheck_result"] == "skipped"
        assert results[0]["precheck_failed_reason"].startswith(
            "environment_unavailable:"
        )
        assert results[0]["routed_server_url"] == dead_url
        assert results[0]["role_id"] == "PM"
        assert results[0]["precheck_failed_step"] is None

    def test_udid_busy_passes_with_marker(self):
        server = FakeAppiumServer()
        url = server.start()
        try:
            async def _flow():
                occupier = await AppiumRestClient.create_session(url, {
                    "platformName": "Android",
                    "automationName": "uiautomator2",
                    "udid": "emulator-5556",
                })
                results = await AppiumConnectivityPrecheck(
                    server_url=url,
                    device_config_loader=self._loader({
                        "PM": {
                            "appium_server_url": url,
                            "device_udid": "emulator-5556",
                        },
                    }),
                ).run([{**_app_case("pm_1"), "role": "PM"}])
                await occupier.delete_session()
                return results

            results = asyncio.run(_flow())
        finally:
            server.stop()

        # udid 被占用 → passed + udid_busy 标注（警告不阻塞，§8.2）
        assert results[0]["precheck_result"] == "passed"
        assert results[0]["udid_busy"] is True

    def test_routed_no_udid_skips_busy_probe(self):
        server = FakeAppiumServer()
        url = server.start()
        try:
            case = {**_app_case("pm_1"), "role_id": "PM"}
            results = asyncio.run(AppiumConnectivityPrecheck(
                server_url=url,
                device_config_loader=self._loader(
                    {"PM": {"appium_server_url": url}},
                ),
            ).run([case]))
            log = list(server.requests_log)
        finally:
            server.stop()

        assert results[0]["precheck_result"] == "passed"
        assert results[0]["routed_udid"] == "auto"
        # udid=auto 无从比对占用 → 不探测 /sessions
        assert _filter_log_srv(log, "GET", "/sessions") == []

    def test_loader_empty_or_raising_falls_back_to_default(self):
        """DB 不可用（loader 返回 {} / 抛异常）→ 全部走"无配置"口径。"""
        server = FakeAppiumServer()
        url = server.start()
        try:
            case = {**_app_case("pm_1"), "role": "PM"}
            for loader in (lambda ids: {}, self._boom_loader):
                results = asyncio.run(AppiumConnectivityPrecheck(
                    server_url=url, device_config_loader=loader,
                ).run([case]))
                assert results[0]["precheck_result"] == "passed"
                assert "role_id" not in results[0]
                assert "routed_server_url" not in results[0]
                assert "routed_udid" not in results[0]
        finally:
            server.stop()

    def test_default_group_and_routed_group_probe_independently(self):
        """混批：PM 组探测配置 server，无配置 case 走 default server，互不干扰。"""
        server_a = FakeAppiumServer()
        url_a = server_a.start()
        server_b = FakeAppiumServer()
        url_b = server_b.start()
        try:
            cases = [
                {**_app_case("pm_1"), "role": "PM"},
                {**_app_case("pm_2"), "role": "PM"},
                _app_case("no_role_1"),
                {**_app_case("qa_1"), "RoleId": "QA"},  # RoleId 键同样识别
            ]
            results = asyncio.run(AppiumConnectivityPrecheck(
                server_url=url_b,
                device_config_loader=self._loader({
                    "PM": {
                        "appium_server_url": url_a,
                        "device_udid": "emulator-5556",
                    },
                }),
            ).run(cases))
            log_a = list(server_a.requests_log)
            log_b = list(server_b.requests_log)
        finally:
            server_a.stop()
            server_b.stop()

        by_name = {r["case_name"]: r for r in results}
        assert by_name["pm_1"]["precheck_result"] == "passed"
        assert by_name["pm_1"]["routed_server_url"] == url_a
        assert by_name["pm_2"]["routed_server_url"] == url_a
        # QA 无配置 → default 组 → server_url 为 default server、无路由字段
        assert by_name["qa_1"]["precheck_result"] == "passed"
        assert by_name["qa_1"]["server_url"] == url_b
        assert "role_id" not in by_name["qa_1"]
        assert by_name["no_role_1"]["precheck_result"] == "passed"
        # PM 组整组一次探测（非每 case）；default 组一次探测
        assert len(_filter_log_srv(log_a, "GET", "/status")) == 1
        assert len(_filter_log_srv(log_a, "GET", "/sessions")) == 1
        assert len(_filter_log_srv(log_b, "GET", "/status")) == 1

    def test_db_loader_shortcuts(self, monkeypatch):
        """role_ids 为空 / 连接串未配置 / 连接失败 → {}（无配置口径）。"""
        import semantic_harness._90_pipeline.case_importer as ci

        assert load_device_configs_from_db([]) == {}

        monkeypatch.setattr(ci, "DEFAULT_CONN_STR", "")
        assert load_device_configs_from_db(["PM"]) == {}

        monkeypatch.setattr(
            ci, "DEFAULT_CONN_STR",
            "Server=x;Database=y;User ID=u;Password=p",
        )

        def _raise(conn_str):
            raise RuntimeError("no db")

        monkeypatch.setattr(ci, "_get_connection", _raise)
        assert load_device_configs_from_db(["PM"]) == {}

    def test_pipeline_branch_injects_db_loader(self, monkeypatch):
        """run_pipeline._run_appium_precheck_branch 装配 DB 直查 loader（§8.1）。"""
        import semantic_harness._80_precheck.appium_connectivity_precheck as ap
        from semantic_harness._90_pipeline import run_pipeline as rp

        captured: dict = {}

        def _fake_run(cases, **kwargs):
            captured["loader"] = kwargs.get("device_config_loader")
            return []

        monkeypatch.setattr(ap, "run_appium_connectivity_precheck", _fake_run)
        rp._run_appium_precheck_branch(
            SimpleNamespace(project_name="app_p", output_dir=None),
            [_app_case("a1")],
        )
        assert captured["loader"] is ap.load_device_configs_from_db
