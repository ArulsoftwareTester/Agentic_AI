"""Platform carrier tests — spec ``adapt-appium-to-harness`` Task 3.

Covers the platform载体基建 (design doc 决策 2):
  1. ``case_importer.is_app_case`` — case-level platform judgment
     (platform field wins, ``app://`` start_url fallback, web default).
  2. ``ProjectConfig.platform`` — project-level platform source
     (config.yaml load, "web" default, "mobile" alias normalization).
  3. ``case_generator_v2.save_cases`` — case JSON top-level ``platform``
     stamping at the generation funnel ("web" default / "app" /
     setdefault semantics).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._60_generator.case_generator_v2 import save_cases
from semantic_harness._90_pipeline.case_importer import is_app_case


# ── is_app_case: platform field wins ────────────────────────────────────────

class TestIsAppCasePlatformField:
    def test_platform_app(self):
        assert is_app_case({"platform": "app"}) is True

    def test_platform_mobile_alias(self):
        # "mobile" accepted as app alias (design-doc era value)
        assert is_app_case({"platform": "mobile"}) is True

    def test_platform_case_insensitive(self):
        assert is_app_case({"platform": "APP"}) is True
        assert is_app_case({"platform": "App"}) is True

    def test_platform_web(self):
        assert is_app_case({"platform": "web"}) is False

    def test_platform_web_overrides_app_start_url(self):
        # Explicit platform field wins over the start_url fallback.
        assert is_app_case({"platform": "web", "start_url": "app://login"}) is False

    def test_platform_empty_falls_through_to_start_url(self):
        assert is_app_case({"platform": "", "start_url": "app://main"}) is True

    def test_platform_ios_alias(self):
        # Unified platform alias contract: "ios" is the app channel (route
        # int 2 at the C# runtime); the harness only needs the web/app bool.
        assert is_app_case({"platform": "ios"}) is True
        assert is_app_case({"platform": "iOS"}) is True

    def test_platform_android_alias(self):
        assert is_app_case({"platform": "android"}) is True
        assert is_app_case({"platform": "ANDROID"}) is True

    def test_platform_unknown_falls_through_to_start_url(self):
        # Behavior-flip lock: a non-empty UNKNOWN value now falls through to
        # the app:// fallback (mirrors the C# TestPlatformHelper switch
        # fall-through). Previously any unrecognized non-empty value
        # short-circuited False.
        assert is_app_case({"platform": "desktop", "start_url": "app://x"}) is True

    def test_platform_unknown_without_fallback_is_web(self):
        assert is_app_case({"platform": "desktop"}) is False


# ── is_app_case: app:// start_url fallback ──────────────────────────────────

class TestIsAppCaseStartUrlFallback:
    def test_app_scheme(self):
        assert is_app_case({"start_url": "app://login"}) is True

    def test_app_scheme_case_insensitive(self):
        assert is_app_case({"start_url": "APP://MAIN"}) is True

    def test_web_url_is_not_app(self):
        assert is_app_case({"start_url": "/home"}) is False
        assert is_app_case({"start_url": "https://x.example/home"}) is False

    def test_empty_case_is_web(self):
        assert is_app_case({}) is False
        assert is_app_case({"start_url": ""}) is False


# ── ProjectConfig.platform ──────────────────────────────────────────────────

def _write_project_yaml(base_dir: Path, project: str, extra: str = "") -> None:
    cfg_dir = base_dir / "scripts" / "semantic_harness" / "_00_config" / "projects" / project
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.yaml").write_text(
        f"project_name: {project}\nproject_id: 0\n{extra}",
        encoding="utf-8",
    )


class TestProjectConfigPlatform:
    def test_default_platform_is_web(self):
        cfg = ProjectConfig(project_name="p")
        assert cfg.platform == "web"

    def test_load_platform_app(self, tmp_path: Path):
        _write_project_yaml(tmp_path, "myapp", "platform: app\n")
        cfg = ProjectConfig.load("myapp", base_dir=tmp_path)
        assert cfg.platform == "app"

    def test_load_platform_mobile_alias_normalized(self, tmp_path: Path):
        _write_project_yaml(tmp_path, "myapp2", "platform: mobile\n")
        cfg = ProjectConfig.load("myapp2", base_dir=tmp_path)
        assert cfg.platform == "app"

    def test_load_platform_missing_defaults_web(self, tmp_path: Path):
        _write_project_yaml(tmp_path, "webproj")
        cfg = ProjectConfig.load("webproj", base_dir=tmp_path)
        assert cfg.platform == "web"

    def test_load_platform_garbage_defaults_web(self, tmp_path: Path):
        # A malformed value must never flip the pipeline onto the app path.
        _write_project_yaml(tmp_path, "webproj2", "platform: desktop\n")
        cfg = ProjectConfig.load("webproj2", base_dir=tmp_path)
        assert cfg.platform == "web"


# ── save_cases platform stamping ────────────────────────────────────────────

class TestSaveCasesPlatformStamp:
    def _case(self, name: str = "P1 - Create (P1)") -> dict:
        return {
            "case_name": name,
            "scenario_id": "P1",
            "scenario_name": "Create",
            "steps": [{"step_no": 1, "action": "Navigate", "expected": "page loads"}],
            "page_name": "P1",
            "start_url": "/home",
            "module": "",
        }

    def test_default_stamps_web(self, tmp_path: Path):
        out = tmp_path / "cases.json"
        save_cases([self._case()], out, project="proj")
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["cases"][0]["platform"] == "web"

    def test_app_platform_stamp(self, tmp_path: Path):
        out = tmp_path / "cases.json"
        save_cases([self._case()], out, project="app_proj", platform="app")
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["cases"][0]["platform"] == "app"
        assert is_app_case(data["cases"][0]) is True

    def test_mobile_normalized_to_app(self, tmp_path: Path):
        out = tmp_path / "cases.json"
        save_cases([self._case()], out, platform="mobile")
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["cases"][0]["platform"] == "app"

    def test_existing_platform_never_overwritten(self, tmp_path: Path):
        # setdefault semantics: a merged/legacy case keeps its explicit stamp.
        case = self._case()
        case["platform"] = "app"
        out = tmp_path / "cases.json"
        save_cases([case], out, platform="web")
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["cases"][0]["platform"] == "app"

    def test_stamp_applies_to_every_case(self, tmp_path: Path):
        out = tmp_path / "cases.json"
        save_cases([self._case("A"), self._case("B")], out, platform="app")
        data = json.loads(out.read_text(encoding="utf-8"))
        assert all(c["platform"] == "app" for c in data["cases"])


# ── Unified platform alias contract (resolve_platform_value + consumers) ────

class TestResolvePlatformValueContract:
    """The single resolver is the authoritative alias→value mapping."""

    def test_app_aliases(self):
        from semantic_harness._00_config.project_config import (
            PLATFORM_APP_ALIASES,
            resolve_platform_value,
        )
        for alias in PLATFORM_APP_ALIASES:
            assert resolve_platform_value(alias) == "app"
            assert resolve_platform_value(alias.upper()) == "app"

    def test_web_alias(self):
        from semantic_harness._00_config.project_config import (
            PLATFORM_WEB_ALIASES,
            resolve_platform_value,
        )
        for alias in PLATFORM_WEB_ALIASES:
            assert resolve_platform_value(alias) == "web"
            assert resolve_platform_value(alias.upper()) == "web"

    def test_ios_alias(self):
        from semantic_harness._00_config.project_config import (
            PLATFORM_IOS_ALIASES,
            resolve_platform_value,
        )
        for alias in PLATFORM_IOS_ALIASES:
            assert resolve_platform_value(alias) == "ios"
            assert resolve_platform_value(alias.upper()) == "ios"

    def test_unknown_and_empty_resolve_to_empty(self):
        from semantic_harness._00_config.project_config import resolve_platform_value
        assert resolve_platform_value("") == ""
        assert resolve_platform_value(None) == ""
        assert resolve_platform_value("desktop") == ""
        assert resolve_platform_value("  Mobile  ") == "app"


class TestPlatformAliasConsumersInSync:
    """All harness consumers route "ios"/"android" to the app branch."""

    def test_normalize_platform_matches_resolver(self):
        from semantic_harness._00_config.project_config import (
            _normalize_platform,
            resolve_platform_value,
        )
        for raw in ("web", "app", "android", "mobile", "ios", "", None, "desktop"):
            expected = "app" if resolve_platform_value(raw) in ("app", "ios") else "web"
            assert _normalize_platform(raw) == expected

    def test_normalize_platform_ios_and_android_are_app(self):
        from semantic_harness._00_config.project_config import _normalize_platform
        assert _normalize_platform("ios") == "app"
        assert _normalize_platform("android") == "app"
        assert _normalize_platform("mobile") == "app"
        assert _normalize_platform("desktop") == "web"  # garbage stays web

    def test_is_app_project_duck_config(self):
        from types import SimpleNamespace

        from semantic_harness._90_pipeline.run_pipeline import _is_app_project
        assert _is_app_project(SimpleNamespace(platform="ios")) is True
        assert _is_app_project(SimpleNamespace(platform="android")) is True
        assert _is_app_project(SimpleNamespace(platform="app")) is True
        assert _is_app_project(SimpleNamespace(platform="mobile")) is True
        assert _is_app_project(SimpleNamespace(platform="web")) is False
        assert _is_app_project(SimpleNamespace(platform="desktop")) is False
        assert _is_app_project(SimpleNamespace()) is False

    def test_is_app_platform_intent_resolver(self):
        from semantic_harness._55_semantic_layer.intent_resolver import _is_app_platform
        assert _is_app_platform("ios") is True
        assert _is_app_platform("android") is True
        assert _is_app_platform("app") is True
        assert _is_app_platform("mobile") is True
        assert _is_app_platform("web") is False
        assert _is_app_platform("") is False
        assert _is_app_platform(None) is False

    def test_normalize_prompt_platform_ios_selects_mobile(self):
        from semantic_harness._65_dryrun.batch_standardizer import (
            _normalize_prompt_platform,
        )
        assert _normalize_prompt_platform("ios") == "mobile"
        assert _normalize_prompt_platform("android") == "mobile"
        assert _normalize_prompt_platform("mobile") == "mobile"
        assert _normalize_prompt_platform("web") == "web"
        assert _normalize_prompt_platform("") == "web"
        assert _normalize_prompt_platform(None) == "web"

    def test_case_is_app_defensive_fallback(self):
        from semantic_harness._75_import.llm_fallback_classifier import _case_is_app
        # Primary path (is_app_case import succeeds) — aliases route to app.
        assert _case_is_app({"platform": "ios"}) is True
        assert _case_is_app({"platform": "android"}) is True
        # Fallback semantics shared with is_app_case: explicit web
        # short-circuits False, unknown value falls through to app://.
        assert _case_is_app({"platform": "web", "start_url": "app://x"}) is False
        assert _case_is_app({"platform": "desktop", "start_url": "app://x"}) is True
        assert _case_is_app({}) is False

    def test_save_cases_stamps_only_web_or_app(self, tmp_path: Path):
        from semantic_harness._60_generator.case_generator_v2 import save_cases
        out = tmp_path / "cases_ios.json"
        save_cases([self._case()], out, project="proj", platform="ios")
        data = json.loads(out.read_text(encoding="utf-8"))
        # Carrier NEVER carries "ios" — collapses to canonical "app".
        assert data["cases"][0]["platform"] == "app"
        assert is_app_case(data["cases"][0]) is True

        out2 = tmp_path / "cases_garbage.json"
        save_cases([self._case()], out2, project="proj", platform="desktop")
        data2 = json.loads(out2.read_text(encoding="utf-8"))
        assert data2["cases"][0]["platform"] == "web"

    def _case(self) -> dict:
        return {
            "case_name": "P1 - Create (P1)",
            "scenario_id": "P1",
            "scenario_name": "Create",
            "steps": [{"step_no": 1, "action": "Navigate", "expected": "page loads"}],
            "page_name": "P1",
            "start_url": "/home",
            "module": "",
        }
