"""App-case import tests — spec ``adapt-appium-to-harness`` Task 7.

Covers the import_postprocess platform marking (design doc 决策 2 / 决策 8 /
G5-A, §3.5 import 分支):
  1. ``_absolute_start_url`` — app cases keep ``app://…`` VERBATIM (no
     urljoin, no Environment lookup): the StartUrl column is the platform
     marker the C# AutoJob routes on.
  2. ``_is_platform_case`` unified with ``is_app_case`` — app cases never
     receive the Web project navigator Step-1, even for platform-named or
     legacy empty projects.
  3. ``build_intent_hints_json`` — envelope stays the locked 5 fields
     (INTENT_HINTS_SCHEMA_FIELDS), Target dict (mobile selector) passes
     through untouched, contract guard not triggered.
  4. ``compute_case_level_llm_eligible`` — ANY semantics unchanged; app
     hints stamped ``llm_fallback_eligible=false`` by standardize keep the
     case at False (Web 逻辑不误判).
  5. ``insert_case`` (mock DB) — app case row carries StartUrl=app://….
Web behavior regression anchors included in each group.
"""
from __future__ import annotations

import base64
import inspect
import json
import re
from unittest.mock import MagicMock, patch

import pytest

from semantic_harness._90_pipeline.case_importer import (
    INTENT_HINTS_SCHEMA_FIELDS,
    _absolute_start_url,
    _is_platform_case,
    _PROJECT_BASE_URL_CACHE,
    build_intent_hints_json,
    build_test_case_detail,
    build_test_step_complete,
    compute_case_level_llm_eligible,
    insert_case,
)


def _app_case() -> dict:
    return {
        "case_name": "App Login Flow",
        "project": "testing_coworker",  # deliberately platform-named
        "platform": "app",
        "start_url": "app://login",
        "steps": [
            {"step_no": 1, "action": "Tap 'Login' button", "expectation": "",
             "parameter": "", "contractType": 0,
             "intent_hint": {
                 "action": "click",
                 "target": {
                     "type": "element",
                     "label": "Login",
                     "value": {"strategy": "accessibility_id", "value": "login_btn"},
                     "semantic_locator": {"text": ""},
                 },
                 "llm_fallback_eligible": False,
             }},
        ],
    }


# ── 1. StartUrl app:// verbatim (G5-A) ──────────────────────────────────────

class _EnvCursor:
    def __init__(self, env_url):
        self._env_url = env_url

    def execute(self, sql, params=()):
        pass

    def fetchone(self):
        return (self._env_url,)


class _EnvConn:
    def __init__(self, env_url):
        self._env_url = env_url
        self.cursor_calls = 0

    def cursor(self):
        self.cursor_calls += 1
        return _EnvCursor(self._env_url)


@pytest.fixture(autouse=True)
def _clear_base_url_cache():
    _PROJECT_BASE_URL_CACHE.clear()
    yield
    _PROJECT_BASE_URL_CACHE.clear()


class TestAppStartUrlVerbatim:
    def test_platform_field_app_keeps_app_scheme(self):
        # Even with an env base URL present, app:// is returned untouched —
        # it is an absolute custom scheme, not a browser URL to resolve.
        conn = _EnvConn("http://localhost:5173")
        case = {"platform": "app", "start_url": "app://login"}
        assert _absolute_start_url(conn, 42, case) == "app://login"
        assert conn.cursor_calls == 0  # no Environment lookup at all

    def test_app_scheme_fallback_channel_verbatim(self):
        # Legacy/regen case dicts that lost the platform field are still
        # recognized via the app:// start_url prefix (is_app_case fallback).
        conn = _EnvConn("http://localhost:5173")
        case = {"project": "testing_coworker", "start_url": "app://main"}
        assert _absolute_start_url(conn, 42, case) == "app://main"
        assert conn.cursor_calls == 0

    def test_web_relative_still_resolves(self):
        # Web regression anchor: relative URL resolution unchanged.
        conn = _EnvConn("http://localhost:5173/home")
        case = {"project": "testing_coworker", "start_url": "/library"}
        assert _absolute_start_url(conn, 42, case) == "http://localhost:5173/library"


# ── 2. _is_platform_case unified with is_app_case ───────────────────────────

class TestPlatformCaseAppUnification:
    def test_app_case_never_platform_even_when_named_testing_coworker(self):
        assert _is_platform_case(_app_case()) is False

    def test_app_case_without_project_field(self):
        # Legacy empty-project app cases must not get the navigator step.
        assert _is_platform_case({"platform": "app"}) is False
        assert _is_platform_case({"start_url": "app://main"}) is False

    def test_web_platform_case_still_platform(self):
        # Web regression anchor: original gate behavior unchanged.
        assert _is_platform_case({"project": "testing_coworker"}) is True
        assert _is_platform_case({}) is True
        assert _is_platform_case({"project": "dealforce"}) is False


class TestAppCaseNoNavigatorStep:
    def test_tsc_has_no_navigator_step(self):
        result = json.loads(base64.b64decode(
            build_test_step_complete(_app_case(), project_id=1001196378115809280)
        ).decode("utf-8"))
        steps = result["steps"]
        assert len(steps) == 1
        assert steps[0]["step_no"] == 1  # NOT renumbered
        assert "project navigator" not in steps[0]["action"]

    def test_case_detail_has_no_navigator_step(self):
        detail = build_test_case_detail(_app_case(), project_id=1001196378115809280)
        assert "project navigator" not in detail
        assert detail.startswith("1.Tap 'Login' button")

    def test_intent_hints_have_no_dna_entry(self):
        entries = json.loads(build_intent_hints_json(
            _app_case(), project_id=1001196378115809280))
        assert len(entries) == 1
        assert entries[0]["Source"] == "harness_standardize"
        assert entries[0]["StepNo"] == 1  # NOT shifted


# ── 3. IntentHints envelope unchanged for app cases ─────────────────────────

class TestAppIntentHintsEnvelope:
    def test_envelope_stays_five_fields(self):
        entries = json.loads(build_intent_hints_json(_app_case(), project_id=999))
        assert entries, "app case with intent_hint must produce entries"
        for entry in entries:
            assert set(entry) == INTENT_HINTS_SCHEMA_FIELDS

    def test_mobile_selector_dict_passthrough(self):
        # Design doc §4: the Appium locator rides inside target.value
        # ({strategy, value} dict) — Target is a passthrough JObject on the
        # C# side, so the dict must survive build_intent_hints_json verbatim.
        entries = json.loads(build_intent_hints_json(_app_case(), project_id=999))
        target = entries[0]["Target"]["target"]
        assert target["type"] == "element"
        assert target["value"] == {"strategy": "accessibility_id", "value": "login_btn"}
        assert target["semantic_locator"] == {"text": ""}

    def test_web_case_envelope_unchanged(self):
        # Web regression anchor: same envelope contract for web cases.
        case = {
            "case_name": "Web Case",
            "project": "dealforce",
            "steps": [{"step_no": 1, "action": "Click 'Save'", "intent_hint": {
                "action": "click", "target_type": "button", "label": "Save",
                "llm_fallback_eligible": False}}],
        }
        entries = json.loads(build_intent_hints_json(case, project_id=999))
        assert set(entries[0]) == INTENT_HINTS_SCHEMA_FIELDS


# ── 4. Case-level llm_fallback_eligible — App 口径 ──────────────────────────

class TestAppCaseLevelLlmEligible:
    def test_app_case_all_false_hints_stay_false(self):
        # standardize (Task 4 mobile prompt) stamps app hints
        # llm_fallback_eligible=false → ANY semantics keep the case False.
        assert compute_case_level_llm_eligible(_app_case()) is False

    def test_app_case_any_true_hint_is_true(self):
        # ANY semantics unchanged (design doc 决策 8: compute_case_level_
        # llm_eligible 无需改) — a True hint (LLM disobeyed) still marks True.
        case = _app_case()
        case["steps"][0]["intent_hint"]["llm_fallback_eligible"] = True
        assert compute_case_level_llm_eligible(case) is True


# ── 5. insert_case (mock DB) — app row carries StartUrl app:// ──────────────

def _insert_params_by_column(sql: str, params: tuple) -> dict:
    """Map the insert_case INSERT column names onto their param values.

    The executed SQL carries ``?`` placeholders (_execute rewrites the
    ``%s`` source placeholders for pyodbc) — treat both as param slots.
    """
    m = re.search(r"\(([^)]+)\)\s*VALUES\s*\((.*)\)", sql, re.S)
    assert m, "INSERT statement not found in SQL"
    cols = [c.strip() for c in m.group(1).split(",")]
    vals = [v.strip() for v in m.group(2).split(",")]
    assert len(cols) == len(vals), "column/value count mismatch"
    out = {}
    it = iter(params)
    for col, v in zip(cols, vals):
        out[col] = next(it) if v in ("%s", "?") else v
    return out


def _run_insert_case(case: dict) -> dict:
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value = mock_cursor
    with patch("semantic_harness._90_pipeline.case_importer.generate_id",
               return_value=12345), \
         patch("semantic_harness._90_pipeline.case_importer.find_existing_case_id",
               return_value=None), \
         patch("semantic_harness._90_pipeline.case_importer._project_base_url",
               return_value=""):
        result = insert_case(mock_conn, case, project_id=100,
                             library_id=200)
    assert result.action == "inserted", getattr(result, "reason", "")
    sql, params = None, None
    for call in mock_cursor.execute.call_args_list:
        args = call[0]
        if args and "INSERT INTO TestCaseEntity" in str(args[0]):
            sql, params = args[0], args[1]
            break
    assert sql is not None, "insert_case never issued the TestCaseEntity INSERT"
    return _insert_params_by_column(sql, params)


class TestInsertCaseAppPlatform:
    def test_app_case_starturl_verbatim_in_row(self):
        by_col = _run_insert_case(_app_case())
        assert by_col["StartUrl"] == "app://login"

    def test_app_case_intent_hints_column_envelope(self):
        by_col = _run_insert_case(_app_case())
        entries = json.loads(by_col["IntentHints"])
        assert len(entries) == 1
        assert set(entries[0]) == INTENT_HINTS_SCHEMA_FIELDS
        assert entries[0]["Target"]["target"]["value"] == {
            "strategy": "accessibility_id", "value": "login_btn",
        }

    def test_web_case_starturl_resolution_unchanged(self):
        # Web regression anchor: relative start_url + empty env base → raw.
        case = {
            "case_name": "Web Regression",
            "project": "dealforce",
            "start_url": "?view=teams",
            "steps": [{"step_no": 1, "action": "Click header menu 'Teams'",
                       "intent_hint": {"action": "navigate",
                                       "target_type": "menu_item",
                                       "label": "Teams",
                                       "llm_fallback_eligible": False}}],
        }
        by_col = _run_insert_case(case)
        assert by_col["StartUrl"] == "?view=teams"

    def test_insert_sql_column_list_has_no_platform_column(self):
        # 硬约束: zero DB schema change — the INSERT column list must not
        # gain a Platform column (the app:// StartUrl prefix IS the marker).
        src = inspect.getsource(insert_case)
        # The SQL is split across adjacent string literals — flatten first.
        flat = src.replace('"', " ").replace("\n", " ")
        m = re.search(r"INSERT INTO TestCaseEntity\s*\((.*?)\)", flat, re.S)
        assert m, "INSERT column list not found in insert_case source"
        cols = [c.strip() for c in m.group(1).split(",")]
        assert not any("platform" in c.lower() for c in cols)
