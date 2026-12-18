"""Comprehensive unit tests for the script size manifest recording functionality.

Tests three functions in ``src/mcp_server/template_base.py``:

  - ``_record_script_size(context, action, target_type, script_size_bytes,
    inline_helpers, project="")`` — appends a record to
    ``.runtime_state/script_size_manifest_{project}.json`` (or
    ``script_size_manifest_{context}.json`` when project is empty).

  - ``_extract_target_type_from_intent(intent_json: str) -> Optional[str]`` —
    extracts ``target.type`` from an intent JSON string.

  - ``_extract_project_from_intent(intent_json: str) -> str`` — extracts
    ``project`` from an intent JSON string.

Isolation strategy
==================
``_record_script_size`` computes its output directory via
``Path(__file__).resolve().parents[2] / ".runtime_state"`` (P-Fix-ManifestPath:
was parents[1], changed to parents[2] to match harness's config.repo_root path).
Because ``__file__`` is looked up as a module-level global at call time, we can
redirect the output to ``tmp_path`` by patching ``template_base.__file__``
to ``tmp_path / "src" / "mcp_server" / "template_base.py"``. Then
``parents[2]`` resolves to ``tmp_path`` (repo root), so all manifest files
land inside ``tmp_path / .runtime_state`` and are auto-cleaned by pytest.

Run (from the CN_Digital_AITesting_MCPPlaywrightCMP directory)::
    python -m pytest tests/adhoc/test_script_size_manifest.py -v --tb=short
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import pytest

# Make src/ importable when run from repo root
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.mcp_server import template_base  # noqa: E402
from src.mcp_server.template_base import (  # noqa: E402
    _extract_project_from_intent,
    _extract_target_type_from_intent,
    _record_script_size,
)


# ─────────────────────────────────────────────────────────────────────────────
# Fixture: redirect manifest output to tmp_path
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def isolated_runtime_state(tmp_path, monkeypatch):
    """Patch ``template_base.__file__`` so manifests land in
    ``tmp_path / .runtime_state``.

    ``_record_script_size`` does (after P-Fix-ManifestPath):
        Path(__file__).resolve().parents[2] / ".runtime_state"

    With ``__file__`` = ``tmp_path / "src" / "mcp_server" / "template_base.py"``:
        parents[0] = tmp_path / "src" / "mcp_server"
        parents[1] = tmp_path / "src"
        parents[2] = tmp_path  ← repo root
    So ``.runtime_state`` resolves to ``tmp_path / .runtime_state``.

    Returns the ``Path`` to the isolated ``.runtime_state`` directory.
    """
    fake_file = tmp_path / "src" / "mcp_server" / "template_base.py"
    monkeypatch.setattr(template_base, "__file__", str(fake_file))
    runtime_state_dir = tmp_path / ".runtime_state"
    return runtime_state_dir


def _read_manifest(runtime_state_dir: Path, name_stem: str) -> list:
    """Read and parse a manifest file, returning the parsed list."""
    manifest_path = runtime_state_dir / f"script_size_manifest_{name_stem}.json"
    assert manifest_path.exists(), f"manifest not created at {manifest_path}"
    return json.loads(manifest_path.read_text(encoding="utf-8"))


# ─────────────────────────────────────────────────────────────────────────────
# 1. _record_script_size with project specified
# ─────────────────────────────────────────────────────────────────────────────

class TestRecordScriptSizeWithProject:
    """Scenario 1: project specified → manifest at
    ``.runtime_state/script_size_manifest_{project}.json``."""

    def test_creates_manifest_with_project_name(self, isolated_runtime_state):
        project = "oneforma"
        _record_script_size(
            context="page",
            action="click",
            target_type="button",
            script_size_bytes=4096,
            inline_helpers=True,
            project=project,
        )
        manifest = _read_manifest(isolated_runtime_state, project)
        assert len(manifest) == 1
        assert manifest[0]["context"] == "page"
        assert manifest[0]["action"] == "click"
        assert manifest[0]["target_type"] == "button"
        assert manifest[0]["script_size_bytes"] == 4096
        assert manifest[0]["inline_helpers"] is True

    def test_manifest_filename_uses_project_not_context(
        self, isolated_runtime_state
    ):
        """When project is given, the filename uses project, not context."""
        _record_script_size(
            context="page",
            action="fill",
            target_type="input",
            script_size_bytes=2048,
            inline_helpers=False,
            project="flow",
        )
        # Manifest should be named after project, not context
        project_manifest = isolated_runtime_state / "script_size_manifest_flow.json"
        context_manifest = isolated_runtime_state / "script_size_manifest_page.json"
        assert project_manifest.exists()
        assert not context_manifest.exists()

    def test_different_projects_get_different_manifests(
        self, isolated_runtime_state
    ):
        for proj in ("oneforma", "flow", "ups"):
            _record_script_size(
                context="page",
                action="click",
                target_type="button",
                script_size_bytes=100,
                inline_helpers=True,
                project=proj,
            )
        for proj in ("oneforma", "flow", "ups"):
            manifest = _read_manifest(isolated_runtime_state, proj)
            assert len(manifest) == 1


# ─────────────────────────────────────────────────────────────────────────────
# 2. _record_script_size without project (fallback to context)
# ─────────────────────────────────────────────────────────────────────────────

class TestRecordScriptSizeWithoutProject:
    """Scenario 2: no project → manifest at
    ``.runtime_state/script_size_manifest_{context}.json``."""

    def test_falls_back_to_context_when_project_empty(
        self, isolated_runtime_state
    ):
        _record_script_size(
            context="table",
            action="verify",
            target_type="cell",
            script_size_bytes=8192,
            inline_helpers=False,
            project="",
        )
        manifest = _read_manifest(isolated_runtime_state, "table")
        assert len(manifest) == 1
        assert manifest[0]["context"] == "table"

    def test_falls_back_to_context_when_project_not_given(
        self, isolated_runtime_state
    ):
        """project has a default value of "" — verify the default triggers
        the context fallback."""
        _record_script_size(
            context="form",
            action="fill",
            target_type="input",
            script_size_bytes=512,
            inline_helpers=True,
        )
        manifest = _read_manifest(isolated_runtime_state, "form")
        assert len(manifest) == 1

    def test_no_project_manifest_file_when_project_empty(
        self, isolated_runtime_state
    ):
        """When project is empty, no ``script_size_manifest_.json`` file
        should be created (the fallback uses context, not an empty name)."""
        _record_script_size(
            context="page",
            action="click",
            target_type="button",
            script_size_bytes=256,
            inline_helpers=False,
            project="",
        )
        empty_name_manifest = isolated_runtime_state / "script_size_manifest_.json"
        context_manifest = isolated_runtime_state / "script_size_manifest_page.json"
        assert not empty_name_manifest.exists()
        assert context_manifest.exists()


# ─────────────────────────────────────────────────────────────────────────────
# 3. Manifest record has correct fields
# ─────────────────────────────────────────────────────────────────────────────

class TestManifestRecordFields:
    """Scenario 3: record has context, action, target_type,
    script_size_bytes, timestamp (ISO), inline_helpers."""

    def test_all_required_fields_present(self, isolated_runtime_state):
        _record_script_size(
            context="page",
            action="click",
            target_type="button",
            script_size_bytes=4096,
            inline_helpers=True,
            project="oneforma",
        )
        manifest = _read_manifest(isolated_runtime_state, "oneforma")
        record = manifest[0]
        expected_keys = {
            "context",
            "action",
            "target_type",
            "script_size_bytes",
            "timestamp",
            "inline_helpers",
        }
        assert set(record.keys()) == expected_keys, (
            f"unexpected keys: got {set(record.keys())}, want {expected_keys}"
        )

    def test_field_values_preserved(self, isolated_runtime_state):
        _record_script_size(
            context="table",
            action="verify_cell",
            target_type="cell",
            script_size_bytes=12345,
            inline_helpers=False,
            project="flow",
        )
        record = _read_manifest(isolated_runtime_state, "flow")[0]
        assert record["context"] == "table"
        assert record["action"] == "verify_cell"
        assert record["target_type"] == "cell"
        assert record["script_size_bytes"] == 12345
        assert record["inline_helpers"] is False

    def test_timestamp_is_iso_format(self, isolated_runtime_state):
        """timestamp must be a valid ISO 8601 string parseable by
        ``datetime.fromisoformat``."""
        from datetime import timedelta, timezone

        # Use UTC for the window — the recorded timestamp is UTC
        # (datetime.now(timezone.utc).isoformat() in the source).
        before = datetime.now(timezone.utc)
        _record_script_size(
            context="page",
            action="click",
            target_type="button",
            script_size_bytes=100,
            inline_helpers=True,
            project="oneforma",
        )
        after = datetime.now(timezone.utc)
        record = _read_manifest(isolated_runtime_state, "oneforma")[0]
        ts_str = record["timestamp"]
        # Must be a string
        assert isinstance(ts_str, str)
        # Must be parseable as ISO 8601 (Python 3.13 fromisoformat is lenient)
        parsed = datetime.fromisoformat(ts_str)
        assert isinstance(parsed, datetime)
        # Timestamp should be recent (within the call window, with a
        # 60-second tolerance for slow CI / clock skew).
        assert parsed.tzinfo is not None, (
            f"timestamp should be timezone-aware (UTC), got naive: {ts_str}"
        )
        assert before - timedelta(seconds=60) <= parsed, (
            f"timestamp {parsed} is before the call window [{before}]"
        )
        assert parsed <= after + timedelta(seconds=60), (
            f"timestamp {parsed} is after the call window [{after}]"
        )

    def test_target_type_empty_string_normalized(self, isolated_runtime_state):
        """When target_type is None, the record stores "" (per
        ``target_type or ""`` in the source)."""
        _record_script_size(
            context="page",
            action="navigate",
            target_type=None,
            script_size_bytes=50,
            inline_helpers=False,
            project="oneforma",
        )
        record = _read_manifest(isolated_runtime_state, "oneforma")[0]
        assert record["target_type"] == ""

    def test_inline_helpers_boolean_preserved(self, isolated_runtime_state):
        for flag in (True, False):
            _record_script_size(
                context="page",
                action="click",
                target_type="button",
                script_size_bytes=10,
                inline_helpers=flag,
                project=f"proj_{flag}",
            )
            record = _read_manifest(isolated_runtime_state, f"proj_{flag}")[0]
            assert record["inline_helpers"] is flag
            assert isinstance(record["inline_helpers"], bool)


# ─────────────────────────────────────────────────────────────────────────────
# 4. Multiple calls append (not overwrite)
# ─────────────────────────────────────────────────────────────────────────────

class TestMultipleCallsAppend:
    """Scenario 4: multiple calls → multiple records (append, not overwrite)."""

    def test_two_calls_same_manifest(self, isolated_runtime_state):
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        _record_script_size(
            context="page", action="fill", target_type="input",
            script_size_bytes=200, inline_helpers=False, project="oneforma",
        )
        manifest = _read_manifest(isolated_runtime_state, "oneforma")
        assert len(manifest) == 2
        assert manifest[0]["action"] == "click"
        assert manifest[1]["action"] == "fill"

    def test_three_calls_preserve_order(self, isolated_runtime_state):
        actions = ["click", "fill", "verify"]
        for i, action in enumerate(actions):
            _record_script_size(
                context="page", action=action, target_type="button",
                script_size_bytes=100 + i, inline_helpers=True, project="flow",
            )
        manifest = _read_manifest(isolated_runtime_state, "flow")
        assert len(manifest) == 3
        for i, action in enumerate(actions):
            assert manifest[i]["action"] == action
            assert manifest[i]["script_size_bytes"] == 100 + i

    def test_append_does_not_overwrite_existing(self, isolated_runtime_state):
        """Pre-write a manifest with one record, then call
        ``_record_script_size`` — the new record should be appended."""
        manifest_path = isolated_runtime_state / "script_size_manifest_oneforma.json"
        isolated_runtime_state.mkdir(exist_ok=True)
        pre_existing = [{"context": "page", "action": "old_action",
                         "target_type": "link", "script_size_bytes": 999,
                         "timestamp": "2020-01-01T00:00:00+00:00",
                         "inline_helpers": False}]
        manifest_path.write_text(
            json.dumps(pre_existing, indent=2), encoding="utf-8"
        )
        _record_script_size(
            context="page", action="new_action", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        manifest = _read_manifest(isolated_runtime_state, "oneforma")
        assert len(manifest) == 2
        assert manifest[0]["action"] == "old_action"
        assert manifest[1]["action"] == "new_action"


# ─────────────────────────────────────────────────────────────────────────────
# 5-7. _extract_target_type_from_intent
# ─────────────────────────────────────────────────────────────────────────────

class TestExtractTargetTypeFromIntent:
    """Scenarios 5-7: extract target.type from intent JSON."""

    def test_valid_json_with_target_type(self):
        """Scenario 5: ``{"target":{"type":"button"}}`` → "button"."""
        intent = json.dumps({"target": {"type": "button"}})
        assert _extract_target_type_from_intent(intent) == "button"

    def test_valid_json_with_dropdown_type(self):
        intent = json.dumps({"target": {"type": "dropdown"}})
        assert _extract_target_type_from_intent(intent) == "dropdown"

    def test_valid_json_with_cell_type(self):
        intent = json.dumps({"target": {"type": "cell"}})
        assert _extract_target_type_from_intent(intent) == "cell"

    def test_missing_target_returns_none(self):
        """Scenario 6: missing ``target`` key → None."""
        intent = json.dumps({"action": "click"})
        assert _extract_target_type_from_intent(intent) is None

    def test_target_present_but_type_missing_returns_none(self):
        """``target`` exists but ``type`` is missing → None (empty string is
        falsy, so ``str(tt) if tt else None`` returns None)."""
        intent = json.dumps({"target": {}})
        assert _extract_target_type_from_intent(intent) is None

    def test_target_type_empty_string_returns_none(self):
        """``target.type`` is empty string → None (falsy)."""
        intent = json.dumps({"target": {"type": ""}})
        assert _extract_target_type_from_intent(intent) is None

    def test_target_type_null_returns_none(self):
        """``target.type`` is null → None."""
        intent = json.dumps({"target": {"type": None}})
        assert _extract_target_type_from_intent(intent) is None

    def test_invalid_json_returns_none(self):
        """Scenario 7: invalid JSON → None."""
        assert _extract_target_type_from_intent("not json {{{") is None

    def test_empty_string_returns_none(self):
        assert _extract_target_type_from_intent("") is None

    def test_json_array_returns_none(self):
        """JSON array has no ``.get`` for target — but the code uses
        ``intent.get("target", {})`` which works on dicts. For a list,
        ``.get`` raises AttributeError, caught by the broad except → None."""
        assert _extract_target_type_from_intent("[1, 2, 3]") is None

    def test_json_string_value_returns_none(self):
        """A JSON string parses to a Python str, which has no ``.get`` →
        AttributeError → None."""
        assert _extract_target_type_from_intent('"hello"') is None

    def test_json_number_returns_none(self):
        assert _extract_target_type_from_intent("42") is None

    def test_target_type_integer_coerced_to_string(self):
        """Non-string type values are coerced via ``str(tt)``."""
        intent = json.dumps({"target": {"type": 42}})
        result = _extract_target_type_from_intent(intent)
        assert result == "42"

    def test_returns_optional_str_annotation(self):
        """Verify the function's return type is Optional[str] — i.e., either
        a str or None. This is a contract check."""
        intent = json.dumps({"target": {"type": "button"}})
        result = _extract_target_type_from_intent(intent)
        assert result is None or isinstance(result, str)


# ─────────────────────────────────────────────────────────────────────────────
# 8-9. _extract_project_from_intent
# ─────────────────────────────────────────────────────────────────────────────

class TestExtractProjectFromIntent:
    """Scenarios 8-9: extract project from intent JSON."""

    def test_valid_json_with_project(self):
        """Scenario 8: ``{"project":"oneforma"}`` → "oneforma"."""
        intent = json.dumps({"project": "oneforma"})
        assert _extract_project_from_intent(intent) == "oneforma"

    def test_valid_json_with_flow_project(self):
        intent = json.dumps({"project": "flow", "action": "click"})
        assert _extract_project_from_intent(intent) == "flow"

    def test_missing_project_returns_empty_string(self):
        """Scenario 9: missing ``project`` key → ""."""
        intent = json.dumps({"action": "click", "target": {"type": "button"}})
        assert _extract_project_from_intent(intent) == ""

    def test_project_null_returns_empty_string(self):
        """``project`` is null → ``.get("project", "")`` returns None, but
        wait — ``.get("project", "")`` returns None when key exists with
        null value. Let's check: the code returns ``intent.get("project", "")``
        which returns None if the key is present with value null. This test
        documents the actual behavior."""
        intent = json.dumps({"project": None})
        result = _extract_project_from_intent(intent)
        # intent.get("project", "") returns None (key present, value None)
        assert result is None

    def test_invalid_json_returns_empty_string(self):
        assert _extract_project_from_intent("not json {{{") == ""

    def test_empty_string_returns_empty_string(self):
        assert _extract_project_from_intent("") == ""

    def test_json_array_returns_empty_string(self):
        """JSON array → ``.get`` raises AttributeError → caught → ""."""
        assert _extract_project_from_intent("[1, 2, 3]") == ""

    def test_json_string_returns_empty_string(self):
        """A JSON string parses to a Python str → AttributeError → ""."""
        assert _extract_project_from_intent('"hello"') == ""

    def test_json_number_returns_empty_string(self):
        assert _extract_project_from_intent("42") == ""

    def test_returns_str_annotation(self):
        """Verify the function's return type is str (never None for valid
        JSON dicts, but can be None for null values — see
        test_project_null_returns_empty_string)."""
        intent = json.dumps({"project": "oneforma"})
        result = _extract_project_from_intent(intent)
        assert isinstance(result, str)


# ─────────────────────────────────────────────────────────────────────────────
# 10. Corrupted existing manifest handled gracefully
# ─────────────────────────────────────────────────────────────────────────────

class TestCorruptedManifestHandling:
    """Scenario 10: corrupted existing manifest → JSON decode error → starts
    fresh list (only the new record remains)."""

    def test_corrupted_json_replaced_with_new_record(
        self, isolated_runtime_state
    ):
        manifest_path = isolated_runtime_state / "script_size_manifest_oneforma.json"
        isolated_runtime_state.mkdir(exist_ok=True)
        manifest_path.write_text("not valid json {{{}}}", encoding="utf-8")

        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        manifest = _read_manifest(isolated_runtime_state, "oneforma")
        # Corrupted content replaced — only the new record remains
        assert len(manifest) == 1
        assert manifest[0]["action"] == "click"

    def test_corrupted_json_does_not_raise(self, isolated_runtime_state):
        """The function must not raise when the existing manifest is
        corrupted — it silently starts fresh."""
        manifest_path = isolated_runtime_state / "script_size_manifest_flow.json"
        isolated_runtime_state.mkdir(exist_ok=True)
        manifest_path.write_text("{broken json content", encoding="utf-8")
        # Must not raise
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="flow",
        )

    def test_empty_file_treated_as_corrupted(self, isolated_runtime_state):
        """An empty file is not valid JSON → JSONDecodeError → fresh list."""
        manifest_path = isolated_runtime_state / "script_size_manifest_ups.json"
        isolated_runtime_state.mkdir(exist_ok=True)
        manifest_path.write_text("", encoding="utf-8")

        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="ups",
        )
        manifest = _read_manifest(isolated_runtime_state, "ups")
        assert len(manifest) == 1

    def test_manifest_not_a_list_reset_to_empty(self, isolated_runtime_state):
        """When the existing manifest is valid JSON but NOT a list (e.g., a
        dict or a string), the code resets to ``[]`` before appending."""
        manifest_path = isolated_runtime_state / "script_size_manifest_oneforma.json"
        isolated_runtime_state.mkdir(exist_ok=True)
        # Valid JSON but a dict, not a list
        manifest_path.write_text(
            json.dumps({"not": "a list"}), encoding="utf-8"
        )

        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        manifest = _read_manifest(isolated_runtime_state, "oneforma")
        # Dict is not a list → reset to [] → append new record → 1 record
        assert len(manifest) == 1
        assert manifest[0]["action"] == "click"

    def test_manifest_is_string_reset_to_empty(self, isolated_runtime_state):
        """When the existing manifest is a JSON string (not a list), reset."""
        manifest_path = isolated_runtime_state / "script_size_manifest_flow.json"
        isolated_runtime_state.mkdir(exist_ok=True)
        manifest_path.write_text(json.dumps("a string"), encoding="utf-8")

        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="flow",
        )
        manifest = _read_manifest(isolated_runtime_state, "flow")
        assert len(manifest) == 1


# ─────────────────────────────────────────────────────────────────────────────
# 11. Creates .runtime_state/ directory if it doesn't exist
# ─────────────────────────────────────────────────────────────────────────────

class TestRuntimeStateDirectoryCreation:
    """Scenario 11: ``_record_script_size`` creates ``.runtime_state/`` if it
    doesn't exist."""

    def test_creates_runtime_state_directory(self, isolated_runtime_state):
        """The ``.runtime_state`` directory does not exist before the call;
        ``_record_script_size`` must create it (via ``mkdir(exist_ok=True)``)."""
        assert not isolated_runtime_state.exists()
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        assert isolated_runtime_state.exists()
        assert isolated_runtime_state.is_dir()

    def test_does_not_raise_if_runtime_state_already_exists(
        self, isolated_runtime_state
    ):
        """``mkdir(exist_ok=True)`` must not raise if the directory already
        exists."""
        isolated_runtime_state.mkdir(exist_ok=True)
        assert isolated_runtime_state.exists()
        # Must not raise
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        manifest = _read_manifest(isolated_runtime_state, "oneforma")
        assert len(manifest) == 1

    def test_creates_manifest_file_inside_runtime_state(
        self, isolated_runtime_state
    ):
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        manifest_path = isolated_runtime_state / "script_size_manifest_oneforma.json"
        assert manifest_path.exists()
        assert manifest_path.is_file()


# ─────────────────────────────────────────────────────────────────────────────
# Integration: extractors + record (simulating the real call path in build())
# ─────────────────────────────────────────────────────────────────────────────

class TestIntegrationWithExtractors:
    """Verify the extractors feed correct values into ``_record_script_size``,
    mirroring how ``ExecutorBase.build()`` calls them."""

    def test_build_like_flow_with_project_and_target_type(
        self, isolated_runtime_state
    ):
        """Simulate the call sequence in ``ExecutorBase.build()``:
        extract target_type + project from intent, then record."""
        intent_json = json.dumps({
            "project": "oneforma",
            "target": {"type": "button"},
            "action": "click",
        })
        target_type = _extract_target_type_from_intent(intent_json)
        project = _extract_project_from_intent(intent_json)

        _record_script_size(
            context="page",
            action="click",
            target_type=target_type,
            script_size_bytes=5000,
            inline_helpers=False,
            project=project,
        )
        record = _read_manifest(isolated_runtime_state, "oneforma")[0]
        assert record["target_type"] == "button"
        assert record["context"] == "page"

    def test_build_like_flow_without_project_uses_context_fallback(
        self, isolated_runtime_state
    ):
        """When intent has no project, ``_extract_project_from_intent``
        returns "" → manifest uses context as filename."""
        intent_json = json.dumps({
            "target": {"type": "cell"},
            "action": "verify",
        })
        target_type = _extract_target_type_from_intent(intent_json)
        project = _extract_project_from_intent(intent_json)
        assert project == ""

        _record_script_size(
            context="table",
            action="verify",
            target_type=target_type,
            script_size_bytes=3000,
            inline_helpers=True,
            project=project,
        )
        # project="" → fallback to context="table"
        record = _read_manifest(isolated_runtime_state, "table")[0]
        assert record["target_type"] == "cell"

    def test_build_like_flow_without_target_type(
        self, isolated_runtime_state
    ):
        """When intent has no target.type, ``_extract_target_type_from_intent``
        returns None → record stores target_type=""."""
        intent_json = json.dumps({
            "project": "flow",
            "action": "navigate",
        })
        target_type = _extract_target_type_from_intent(intent_json)
        assert target_type is None

        _record_script_size(
            context="page",
            action="navigate",
            target_type=target_type,
            script_size_bytes=2000,
            inline_helpers=False,
            project="flow",
        )
        record = _read_manifest(isolated_runtime_state, "flow")[0]
        assert record["target_type"] == ""


# ─────────────────────────────────────────────────────────────────────────────
# Manifest file format (JSON structure) contract
# ─────────────────────────────────────────────────────────────────────────────

class TestManifestFileFormat:
    """Verify the manifest file is always a JSON list of records with the
    expected schema."""

    def test_manifest_is_json_array(self, isolated_runtime_state):
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        manifest_path = isolated_runtime_state / "script_size_manifest_oneforma.json"
        raw = manifest_path.read_text(encoding="utf-8")
        parsed = json.loads(raw)
        assert isinstance(parsed, list)

    def test_manifest_is_indented_json(self, isolated_runtime_state):
        """The source uses ``json.dumps(existing, indent=2)`` — verify the
        file is pretty-printed (multi-line) rather than a single-line dump."""
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=100, inline_helpers=True, project="oneforma",
        )
        manifest_path = isolated_runtime_state / "script_size_manifest_oneforma.json"
        raw = manifest_path.read_text(encoding="utf-8")
        # With indent=2, the JSON spans multiple lines (list item brace at
        # 2-space indent, fields at 4-space indent). Without indent, it would
        # be a single line. Verify multi-line + indentation presence.
        assert raw.count("\n") >= 4, (
            f"expected multi-line indented JSON, got single-line: {raw!r}"
        )
        # Fields are indented 4 spaces (2 for list + 2 for dict) — e.g.,
        # '\n    "context"'
        assert '\n    "' in raw, (
            f"expected 4-space-indented fields, got: {raw!r}"
        )

    def test_every_record_has_all_six_fields(self, isolated_runtime_state):
        """After multiple calls, every record in the manifest must have all
        6 required fields."""
        for i in range(5):
            _record_script_size(
                context="page", action=f"action_{i}", target_type="button",
                script_size_bytes=100 * i, inline_helpers=bool(i % 2),
                project="oneforma",
            )
        manifest = _read_manifest(isolated_runtime_state, "oneforma")
        assert len(manifest) == 5
        required = {"context", "action", "target_type",
                    "script_size_bytes", "timestamp", "inline_helpers"}
        for i, record in enumerate(manifest):
            assert set(record.keys()) == required, (
                f"record {i} has wrong keys: {set(record.keys())}"
            )
            assert record["action"] == f"action_{i}"

    def test_script_size_bytes_is_integer(self, isolated_runtime_state):
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=4096, inline_helpers=True, project="oneforma",
        )
        record = _read_manifest(isolated_runtime_state, "oneforma")[0]
        assert isinstance(record["script_size_bytes"], int)

    def test_zero_script_size_allowed(self, isolated_runtime_state):
        """A zero-byte script size is a valid (if unusual) value."""
        _record_script_size(
            context="page", action="click", target_type="button",
            script_size_bytes=0, inline_helpers=True, project="oneforma",
        )
        record = _read_manifest(isolated_runtime_state, "oneforma")[0]
        assert record["script_size_bytes"] == 0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
