"""Appium census probe tests — spec ``adapt-appium-to-harness`` Task 3.

Covers the Stage 2 runtime_census app-platform branch (design doc 决策 1 +
G8-B) against the standard-library FakeAppiumServer (no device required):
  1. ``run_appium_census`` happy path — page_source dump → isomorphic
     artifacts (runtime_dom_inventory.json + test_points.json) with the
     ``execution_engine: "appium"`` marker.
  2. Server URL resolution — explicit arg > FAKE_APPIUM_URL > APPIUM_SERVER_URL
     > default (no-device fake-server mode).
  3. Loud failure philosophy — missing mobile_pages.json / unreachable
     server / session failure raise AppiumCensusError (no silent empty
     artifacts).
  4. run_pipeline branching — app project routes to the Appium census
     runner; web project never loads it.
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

from appium_server.appium_rest_client import AppiumRestClient
from semantic_harness._12_runtime_probe.appium_census import (
    DEFAULT_APPIUM_SERVER_URL,
    AppiumCensusError,
    _default_capabilities,
    _load_mobile_pages,
    _parse_page_source,
    resolve_appium_server_url,
    run_appium_census,
)
from tests.appium_server.fake_appium_server import FakeAppiumServer


def _make_config(output_dir: Path, project: str = "my_app") -> SimpleNamespace:
    """Minimal ProjectConfig stand-in (only project_name + output_dir used)."""
    return SimpleNamespace(project_name=project, output_dir=output_dir)


def _write_pages_manifest(output_dir: Path, pages: list) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "mobile_pages.json").write_text(
        json.dumps({"pages": pages}), encoding="utf-8",
    )


# ── Happy path against FakeAppiumServer ─────────────────────────────────────

class TestRunAppiumCensusHappyPath:
    def test_produces_isomorphic_artifacts(self, tmp_path: Path):
        server = FakeAppiumServer()
        base_url = server.start()
        try:
            _write_pages_manifest(tmp_path, [
                {"page": "Login", "deep_link": "app://login"},
                {"page": "Home"},
            ])
            inventory = run_appium_census(_make_config(tmp_path), server_url=base_url)
        finally:
            server.stop()

        # Return value: Web-census isomorphic inventory + engine marker.
        assert inventory["project"] == "my_app"
        assert inventory["skipped"] is False
        assert inventory["skip_reason"] == ""
        assert inventory["execution_engine"] == "appium"
        assert inventory["login_succeeded"] is True
        assert set(inventory["pages"]) == {"Login", "Home"}
        login_page = inventory["pages"]["Login"]
        # Same page_record keys as the Web census writer.
        assert set(login_page) == {"url", "spa_url_after_nav", "loading_state", "elements"}
        assert login_page["url"] == "app://login"
        assert login_page["loading_state"] == "ready"
        # FAKE_PAGE_SOURCE: root container + labeled Button → 2 elements.
        assert len(login_page["elements"]) == 2

        # Artifacts written and JSON-isomorphic with the Web census schema.
        inv = json.loads(
            (tmp_path / "runtime_dom_inventory.json").read_text(encoding="utf-8")
        )
        assert inv["execution_engine"] == "appium"
        assert set(inv["pages"]) == {"Login", "Home"}

        tp = json.loads((tmp_path / "test_points.json").read_text(encoding="utf-8"))
        assert tp["execution_engine"] == "appium"
        assert tp["skipped"] is False
        assert tp["total_test_points"] == len(tp["test_points"])
        assert tp["total_test_points"] >= 1
        for point in tp["test_points"]:
            # Same test_point keys as census_probe._build_test_point.
            assert set(point) >= {"page", "label", "selector", "type", "action_verb", "container_type"}
        # The fake Button ("fake text", resource-id …/login) → button test point.
        buttons = [p for p in tp["test_points"] if p["type"] == "button"]
        assert buttons, "expected the fake Button to be enumerated as a button test point"
        assert buttons[0]["label"] == "fake text"
        assert "id=" in buttons[0]["selector"]
        assert buttons[0]["page"] in ("Login", "Home")

    def test_single_session_and_delete(self, tmp_path: Path):
        server = FakeAppiumServer()
        base_url = server.start()
        try:
            _write_pages_manifest(tmp_path, [{"page": "P1"}])
            run_appium_census(_make_config(tmp_path), server_url=base_url)
        finally:
            server.stop()
        paths = [f"{r['method']} {r['path']}" for r in server.requests_log]
        assert paths.count("POST /session") == 1
        delete_count = sum(1 for p in paths if p.startswith("DELETE /session/"))
        assert delete_count == 1
        source_count = sum(1 for p in paths if p.endswith("/source"))
        assert source_count == 1

    def test_async_probe_directly_wrapped_with_asyncio_run(self, tmp_path: Path):
        """The probe's async internals run fine under asyncio.run (sync wrapper)."""
        from semantic_harness._12_runtime_probe.appium_census import _probe_all_pages

        async def _drive():
            server = FakeAppiumServer()
            base_url = server.start()
            client = await AppiumRestClient.create_session(
                base_url, _default_capabilities(1),
            )
            try:
                return await _probe_all_pages(
                    client, [{"page": "P1", "deep_link": "app://p1"}],
                )
            finally:
                await client.delete_session()
                server.stop()

        pages, test_points = asyncio.run(_drive())
        assert set(pages) == {"P1"}
        assert pages["P1"]["url"] == "app://p1"
        assert test_points


# ── Server URL resolution ───────────────────────────────────────────────────

class TestServerUrlResolution:
    def test_explicit_arg_wins(self, monkeypatch):
        monkeypatch.setenv("FAKE_APPIUM_URL", "http://fake:1000")
        monkeypatch.setenv("APPIUM_SERVER_URL", "http://real:2000")
        assert resolve_appium_server_url() == "http://fake:1000"

    def test_env_fallback_order(self, monkeypatch):
        monkeypatch.setenv("APPIUM_SERVER_URL", "http://real:2000")
        monkeypatch.delenv("FAKE_APPIUM_URL", raising=False)
        assert resolve_appium_server_url() == "http://real:2000"

    def test_default_when_no_env(self, monkeypatch):
        monkeypatch.delenv("FAKE_APPIUM_URL", raising=False)
        monkeypatch.delenv("APPIUM_SERVER_URL", raising=False)
        assert resolve_appium_server_url() == DEFAULT_APPIUM_SERVER_URL

    def test_fake_server_via_env_used_for_no_device_run(self, tmp_path: Path, monkeypatch):
        """No-device mode: FAKE_APPIUM_URL alone drives the whole census."""
        server = FakeAppiumServer()
        base_url = server.start()
        monkeypatch.setenv("FAKE_APPIUM_URL", base_url)
        monkeypatch.delenv("APPIUM_SERVER_URL", raising=False)
        try:
            _write_pages_manifest(tmp_path, [{"page": "P1"}])
            inventory = run_appium_census(_make_config(tmp_path))
        finally:
            server.stop()
        assert inventory["execution_engine"] == "appium"
        assert any(r["path"] == "/session" for r in server.requests_log)


# ── Loud failure philosophy ─────────────────────────────────────────────────

class TestLoudFailures:
    def test_missing_manifest_is_loud(self, tmp_path: Path):
        with pytest.raises(AppiumCensusError, match="mobile_pages.json"):
            run_appium_census(_make_config(tmp_path), pages=None)

    def test_empty_manifest_is_loud(self, tmp_path: Path):
        _write_pages_manifest(tmp_path, [])
        with pytest.raises(AppiumCensusError, match="no pages"):
            run_appium_census(_make_config(tmp_path))

    def test_no_artifact_written_on_failure(self, tmp_path: Path, monkeypatch):
        monkeypatch.delenv("FAKE_APPIUM_URL", raising=False)
        monkeypatch.delenv("APPIUM_SERVER_URL", raising=False)
        _write_pages_manifest(tmp_path, [{"page": "P1"}])
        # Closed port → connection refused → loud error, no artifacts.
        dead_server = FakeAppiumServer()
        dead_port = dead_server.start().rsplit(":", 1)[1]
        dead_server.stop()
        with pytest.raises(AppiumCensusError):
            run_appium_census(
                _make_config(tmp_path), server_url=f"http://127.0.0.1:{dead_port}",
            )
        assert not (tmp_path / "runtime_dom_inventory.json").exists()
        assert not (tmp_path / "test_points.json").exists()

    def test_session_failure_is_loud(self, tmp_path: Path):
        server = FakeAppiumServer(session_failures=99)
        base_url = server.start()
        try:
            _write_pages_manifest(tmp_path, [{"page": "P1"}])
            with pytest.raises(AppiumCensusError, match="session"):
                run_appium_census(_make_config(tmp_path), server_url=base_url)
        finally:
            server.stop()
        assert not (tmp_path / "runtime_dom_inventory.json").exists()

    def test_injected_source_error_is_loud(self, tmp_path: Path):
        server = FakeAppiumServer(error_injections={"source": 500})
        base_url = server.start()
        try:
            _write_pages_manifest(tmp_path, [{"page": "P1"}])
            with pytest.raises(AppiumCensusError, match="page_source"):
                run_appium_census(_make_config(tmp_path), server_url=base_url)
        finally:
            server.stop()


# ── Parsing helpers ─────────────────────────────────────────────────────────

class TestPageSourceParsing:
    def test_bare_container_yields_element_but_no_test_point(self):
        xml = (
            '<hierarchy><node text="" resource-id="com.example:id/root" '
            'class="android.widget.FrameLayout"/></hierarchy>'
        )
        elements, test_points = _parse_page_source("P", xml)
        assert "com.example:id/root" in elements
        assert test_points == []

    def test_button_node_yields_button_test_point(self):
        xml = (
            '<hierarchy><node text="登录" content-desc="login button" '
            'resource-id="com.example:id/login" class="android.widget.Button" '
            'enabled="true"/></hierarchy>'
        )
        _, test_points = _parse_page_source("P", xml)
        assert len(test_points) == 1
        point = test_points[0]
        assert point["page"] == "P"
        assert point["label"] == "登录"
        assert point["type"] == "button"
        assert point["selector"] == 'accessibility_id="login button"'
        assert point["action_verb"]

    def test_duplicate_label_nodes_deduped_within_page(self):
        xml = (
            "<hierarchy>"
            '<node text="OK" class="android.widget.Button"/>'
            '<node text="OK" class="android.widget.Button"/>'
            "</hierarchy>"
        )
        _, test_points = _parse_page_source("P", xml)
        assert len(test_points) == 1

    def test_disabled_node_records_enabled_false(self):
        xml = (
            '<hierarchy><node text="Save" class="android.widget.Button" '
            'enabled="false"/></hierarchy>'
        )
        elements, _ = _parse_page_source("P", xml)
        assert all(rec["enabled"] is False for rec in elements.values())


# ── Manifest loading ────────────────────────────────────────────────────────

class TestMobilePagesManifest:
    def test_bare_list_accepted(self, tmp_path: Path):
        (tmp_path / "mobile_pages.json").write_text(
            json.dumps([{"page": "P1"}]), encoding="utf-8",
        )
        pages = _load_mobile_pages(_make_config(tmp_path))
        assert pages == [{"page": "P1", "deep_link": ""}]

    def test_entry_without_page_name_skipped(self, tmp_path: Path):
        _write_pages_manifest(tmp_path, [{"deep_link": "app://x"}, {"page": "P1"}])
        pages = _load_mobile_pages(_make_config(tmp_path))
        assert [p["page"] for p in pages] == ["P1"]

    def test_pages_override_bypasses_manifest_file(self, tmp_path: Path):
        pages = _load_mobile_pages(
            _make_config(tmp_path), pages=[{"page": "Inline"}],
        )
        assert [p["page"] for p in pages] == ["Inline"]


# ── run_pipeline branching ──────────────────────────────────────────────────

class TestRunPipelineBranching:
    def _runner(self):
        from semantic_harness._90_pipeline import run_pipeline
        return run_pipeline

    def test_app_project_routes_to_appium_runner(self, monkeypatch):
        rp = self._runner()
        sentinel = SimpleNamespace(stage="runtime_census")
        appium_runner = MagicMock(return_value=sentinel)
        monkeypatch.setattr(rp, "_run_runtime_census_appium", appium_runner)
        config = SimpleNamespace(project_name="app_p", platform="app")
        args = SimpleNamespace(skip_runtime_probe=False)
        result = rp._run_runtime_census(config, args)
        appium_runner.assert_called_once_with(config, args)
        assert result is sentinel

    def test_web_project_never_loads_appium_runner(self, monkeypatch):
        rp = self._runner()
        appium_runner = MagicMock(side_effect=AssertionError("web must not branch"))
        monkeypatch.setattr(rp, "_run_runtime_census_appium", appium_runner)
        config = SimpleNamespace(project_name="web_p", platform="web")
        args = SimpleNamespace(skip_runtime_probe=True)
        result = rp._run_runtime_census(config, args)
        appium_runner.assert_not_called()
        assert result.status == "skipped"

    def test_is_app_project_default_web(self):
        rp = self._runner()
        assert rp._is_app_project(SimpleNamespace(project_name="p")) is False
        assert rp._is_app_project(SimpleNamespace(project_name="p", platform="app")) is True
        assert rp._is_app_project(SimpleNamespace(project_name="p", platform="web")) is False

    def test_appium_stage_error_wraps_census_error(self, monkeypatch):
        rp = self._runner()

        def _boom(config):
            raise AppiumCensusError("server unreachable")

        # The stage imports the symbol at call time — patch the module attr
        # the import resolves against.
        import semantic_harness._12_runtime_probe.appium_census as census_mod
        monkeypatch.setattr(census_mod, "run_appium_census", _boom)
        config = SimpleNamespace(project_name="app_p", platform="app",
                                 output_dir=Path("."), repo_root=None)
        args = SimpleNamespace(skip_runtime_probe=False)
        with pytest.raises(rp.StageError, match="runtime_census \\(appium\\) failed"):
            rp._run_runtime_census_appium(config, args)

    def test_skip_flag_short_circuits_appium_branch(self):
        rp = self._runner()
        config = SimpleNamespace(project_name="app_p", platform="app",
                                 output_dir=Path("."), repo_root=None)
        args = SimpleNamespace(skip_runtime_probe=True)
        stamp = rp._run_runtime_census_appium(config, args)
        assert stamp.status == "skipped"
