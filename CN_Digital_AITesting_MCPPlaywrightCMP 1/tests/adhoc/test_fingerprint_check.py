"""Unit tests for template fingerprint check functionality.

Spec: harness-alignment-with-script-externalization-and-routing
Updated by spec: fix-fingerprint-fallback-breaks-helper-injection —
_FORCE_INLINE_FALLBACK is observability-only: it no longer disables helper
injection (is_externalization_enabled() ignores it).

Tests the following functions in src/mcp_server/helper_bundle.py:
  - get_template_fingerprints(project): reads template_fingerprints from
        notes/{project}/harness/snapshot.json (file-based, NOT via
        config_loader.get_semantic_snapshot).
  - validate_template_fingerprints(project): validates MCP templates against harness
  - run_startup_fingerprint_check(projects): called at startup, sets _FORCE_INLINE_FALLBACK

Test scenarios (7 required + edge cases):
  1. All match → no fallback, _FORCE_INLINE_FALLBACK stays False
  2. Mismatch + P2 (INLINE_HELPERS not "1") → ERROR + _FORCE_INLINE_FALLBACK=True
     (observability-only flag; externalization stays enabled)
  3. Mismatch + INLINE_HELPERS=1 already set → WARNING, _FORCE_INLINE_FALLBACK stays False
  4. snapshot.json missing fingerprints field → WARNING, startup proceeds, returns (True, [])
  5. snapshot.json file missing → WARNING, startup proceeds, returns (True, [])
  6. _FORCE_INLINE_FALLBACK flag is settable and persists
  7. Flag persists across multiple validate calls (process-wide)
  + edge cases: empty fingerprints dict, partial mismatch, multiple projects,
    file missing, JSON parse error, hash computation correctness,
    flag not modified by validate calls.

Mock strategy:
  get_template_fingerprints now reads notes/{project}/harness/snapshot.json
  directly (file-based, not via config_loader.get_semantic_snapshot). Tests
  mock Path.exists / Path.read_text / Path.read_bytes to simulate:
    - snapshot.json present with template_fingerprints field
    - snapshot.json present without template_fingerprints field
    - snapshot.json file missing
    - snapshot.json contains invalid JSON
    - template files present/missing with specific content

Run: python -m pytest tests/adhoc/test_fingerprint_check.py -v --tb=short
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Dict
from unittest.mock import patch

import pytest

# Make src/ importable when run from repo root
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server import helper_bundle  # noqa: E402


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_force_inline_fallback():
    """Reset _FORCE_INLINE_FALLBACK to False before and after each test.

    This module-level flag is mutated by run_startup_fingerprint_check and
    must be reset between tests to prevent cross-test state leakage.
    """
    helper_bundle._FORCE_INLINE_FALLBACK = False
    yield
    helper_bundle._FORCE_INLINE_FALLBACK = False


@pytest.fixture
def clean_inline_env(monkeypatch):
    """Remove INLINE_HELPERS env var (default P2 externalization mode).

    This simulates the normal production state where INLINE_HELPERS is not set
    and externalization is enabled (P2 mode).
    """
    monkeypatch.delenv("INLINE_HELPERS", raising=False)


@pytest.fixture
def inline_helpers_env(monkeypatch):
    """Set INLINE_HELPERS=1 (legacy inline mode).

    This simulates the fallback mode where helpers are inlined into
    sample_code instead of externalized.
    """
    monkeypatch.setenv("INLINE_HELPERS", "1")


# ── Helpers ────────────────────────────────────────────────────────────────


def _hash(content: bytes) -> str:
    """Compute sha256 hexdigest of content.

    This mirrors the hash algorithm used by validate_template_fingerprints
    (hashlib.sha256(abs_path.read_bytes()).hexdigest()).
    """
    return hashlib.sha256(content).hexdigest()


def _snapshot_json(
    fingerprints: Dict[str, str] = None,
    extra: Dict = None,
) -> str:
    """Build a JSON string mimicking notes/{project}/harness/snapshot.json.

    Real snapshot.json structure:
        {
          "project": "...",
          "framework": "...",
          "snapshot": {
            "template_fingerprints": {...},
            ...other fields...
          },
          "generated_at": "...",
          "source": "..."
        }

    Args:
        fingerprints: dict of rel_path -> hash. None means omit the field.
        extra: extra fields to merge into the snapshot dict.

    Returns:
        JSON string suitable for use as snapshot.json file content.
    """
    snapshot = dict(extra or {})
    if fingerprints is not None:
        snapshot["template_fingerprints"] = fingerprints
    return json.dumps({"snapshot": snapshot})


def _make_path_mocks(
    file_contents: Dict[str, bytes] = None,
    snapshots: Dict[str, str] = None,
    snapshot_missing_projects: set = None,
):
    """Build side_effect functions for Path.exists/read_bytes/read_text.

    Mocks three Path methods simultaneously to support both:
      - get_template_fingerprints: reads notes/{project}/harness/snapshot.json
        via Path.exists + Path.read_text(encoding="utf-8").
      - validate_template_fingerprints: reads template files via
        Path.exists + Path.read_bytes.

    Args:
        file_contents: dict mapping rel_path (posix, e.g.
            "src/mcp_server/shared_ui_helpers.py.tpl") -> bytes content.
            Used by validate_template_fingerprints to compute MCP-side hashes.
        snapshots: dict mapping project name -> snapshot.json content (string).
            Used by get_template_fingerprints for project-specific snapshots.
            If a project is not in this dict and not in
            snapshot_missing_projects, the real filesystem is used (which
            would read the actual notes/{project}/harness/snapshot.json).
        snapshot_missing_projects: set of project names whose snapshot.json
            should be treated as missing (Path.exists returns False).

    Returns:
        (mock_exists, mock_read_bytes, mock_read_text) tuple suitable for
        use with patch.object(Path, "exists", ...), etc.

    For paths NOT in file_contents/snapshots, the real Path methods are
    used (so other filesystem operations during the test are unaffected).
    """
    real_exists = Path.exists
    real_read_bytes = Path.read_bytes
    real_read_text = Path.read_text
    file_contents = file_contents or {}
    snapshots = snapshots or {}
    snapshot_missing_projects = snapshot_missing_projects or set()

    snapshot_rel_suffix = "harness/snapshot.json"

    def _get_project_from_path(path_str):
        # Path looks like .../notes/{project}/harness/snapshot.json
        # Extract {project} from the path.
        if "/notes/" in path_str:
            after_notes = path_str.split("/notes/", 1)[1]
            if "/harness/snapshot.json" in after_notes:
                return after_notes.split("/harness/snapshot.json")[0]
        return None

    def mock_exists(self):
        # Normalize to posix for suffix matching (Windows uses backslashes)
        path_str = str(self).replace("\\", "/")
        # Check template files
        for rel_path in file_contents:
            if path_str.endswith(rel_path):
                return True
        # Check snapshot.json
        if path_str.endswith(snapshot_rel_suffix):
            project = _get_project_from_path(path_str)
            if project in snapshot_missing_projects:
                return False
            if project in snapshots:
                return True
        # Fall back to real implementation for uncontrolled paths
        return real_exists(self)

    def mock_read_bytes(self):
        path_str = str(self).replace("\\", "/")
        for rel_path, content in file_contents.items():
            if path_str.endswith(rel_path):
                return content
        return real_read_bytes(self)

    def mock_read_text(self, *args, **kwargs):
        path_str = str(self).replace("\\", "/")
        if path_str.endswith(snapshot_rel_suffix):
            project = _get_project_from_path(path_str)
            if project in snapshots:
                return snapshots[project]
        return real_read_text(self, *args, **kwargs)

    return mock_exists, mock_read_bytes, mock_read_text


# Shared test data — relative paths used by harness fingerprints.
# These match the structure under CN_Digital_AITesting_MCPPlaywrightCMP/.
_SHARED_HELPERS_REL = "src/mcp_server/shared_ui_helpers.py.tpl"
_PAGE_TEMPLATE_REL = "src/mcp_server/projects/testing_coworker/templates/page_template.py.tpl"
_TABLE_TEMPLATE_REL = "src/mcp_server/projects/testing_coworker/templates/table_template.py.tpl"


# ============================================================
# Tests for get_template_fingerprints
# ============================================================


class TestGetTemplateFingerprints:
    """Verify get_template_fingerprints() reads template_fingerprints from
    notes/{project}/harness/snapshot.json."""

    def test_returns_fingerprints_when_present(self):
        """When snapshot.json has template_fingerprints, return it as a dict."""
        fps = {
            _SHARED_HELPERS_REL: _hash(b"# shared"),
            _PAGE_TEMPLATE_REL: _hash(b"# page"),
        }
        snapshots = {
            "testing_coworker": _snapshot_json(
                fingerprints=fps,
                extra={"table": {"container": ".ant-table"}},
            ),
        }
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            result = helper_bundle.get_template_fingerprints("testing_coworker")

        assert result == fps

    def test_returns_empty_when_field_absent(self):
        """When snapshot.json has no template_fingerprints field, return {}."""
        snapshots = {
            "testing_coworker": _snapshot_json(
                extra={"table": {"container": ".ant-table"}},
            ),
        }
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            result = helper_bundle.get_template_fingerprints("testing_coworker")
        assert result == {}

    def test_returns_empty_when_snapshot_empty(self):
        """When snapshot.json contains an empty snapshot dict, return {}."""
        snapshots = {"testing_coworker": _snapshot_json()}  # {"snapshot": {}}
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            result = helper_bundle.get_template_fingerprints("testing_coworker")
        assert result == {}

    def test_returns_empty_when_snapshot_file_missing(self):
        """When snapshot.json file is missing, return empty dict (not crash).

        The function checks snapshot_path.exists() and returns {} if missing.
        This replaces the old "snapshot is None" scenario — in the file-based
        implementation, the equivalent of None is a missing file.
        """
        mock_exists, _, mock_read_text = _make_path_mocks(
            snapshot_missing_projects={"testing_coworker"},
        )
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            result = helper_bundle.get_template_fingerprints("testing_coworker")
        assert result == {}

    def test_returns_empty_when_json_parse_fails(self):
        """When snapshot.json contains invalid JSON, return empty dict.

        The function wraps file reading + JSON parsing in try/except and
        returns {} on any exception. This replaces the old
        "get_semantic_snapshot raises" scenario — the equivalent is a
        JSON parse error or file read error.
        """
        snapshots = {"testing_coworker": "not valid json {{ broken"}
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            result = helper_bundle.get_template_fingerprints("testing_coworker")
        assert result == {}

    def test_returns_empty_dict_not_none_in_all_failure_modes(self):
        """Return value must always be a dict (never None), even on errors.

        This is a contract test: callers (validate_template_fingerprints) rely
        on the return value being a dict to call .items() / truthiness check.
        """
        # Test multiple failure modes — all should return an empty dict
        test_cases = [
            # empty snapshot dict
            {"snapshots": {"testing_coworker": _snapshot_json()}},
            # snapshot.json file missing
            {"snapshot_missing_projects": {"testing_coworker"}},
            # invalid JSON content
            {"snapshots": {"testing_coworker": "not valid json"}},
            # snapshot without fingerprints field
            {"snapshots": {
                "testing_coworker": _snapshot_json(
                    extra={"table": {"container": "x"}},
                ),
            }},
        ]
        for case in test_cases:
            mock_exists, _, mock_read_text = _make_path_mocks(**case)
            with patch.object(Path, "exists", mock_exists), \
                 patch.object(Path, "read_text", mock_read_text):
                result = helper_bundle.get_template_fingerprints("testing_coworker")
            assert isinstance(result, dict), (
                f"Expected dict, got {type(result).__name__} "
                f"for case={case!r}"
            )
            assert result == {}, (
                f"Expected empty dict, got {result!r} "
                f"for case={case!r}"
            )


# ============================================================
# Tests for validate_template_fingerprints
# ============================================================


class TestValidateTemplateFingerprints:
    """Verify validate_template_fingerprints() detects matches and mismatches."""

    def test_all_match_returns_true_empty_mismatched(self):
        """All files match → (True, [])."""
        shared_content = b"# shared helpers content v1"
        page_content = b"# page template content v1"
        file_contents = {
            _SHARED_HELPERS_REL: shared_content,
            _PAGE_TEMPLATE_REL: page_content,
        }
        # Build harness fingerprints from the SAME content (so they match)
        harness_fps = {
            _SHARED_HELPERS_REL: _hash(shared_content),
            _PAGE_TEMPLATE_REL: _hash(page_content),
        }
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=file_contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is True
        assert mismatched == []

    def test_mismatch_returns_false_with_mismatched_files(self):
        """Some files mismatch → (False, [mismatched_files])."""
        shared_content = b"# shared helpers content v1"
        page_content = b"# page template content v1"  # MCP version
        file_contents = {
            _SHARED_HELPERS_REL: shared_content,
            _PAGE_TEMPLATE_REL: page_content,
        }
        # Build harness fingerprints — page template has DIFFERENT content
        different_page_content = b"# page template content v2 (harness)"
        harness_fps = {
            _SHARED_HELPERS_REL: _hash(shared_content),         # matches
            _PAGE_TEMPLATE_REL: _hash(different_page_content),  # mismatch
        }
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=file_contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is False
        assert _PAGE_TEMPLATE_REL in mismatched
        assert _SHARED_HELPERS_REL not in mismatched
        assert len(mismatched) == 1

    def test_partial_mismatch_only_lists_mismatched_files(self):
        """Partial mismatch: only mismatched files in list (matches excluded)."""
        contents = {
            _SHARED_HELPERS_REL: b"shared",
            _PAGE_TEMPLATE_REL: b"page_v1",
            _TABLE_TEMPLATE_REL: b"table_v1",
        }
        harness_fps = {
            _SHARED_HELPERS_REL: _hash(b"shared"),       # match
            _PAGE_TEMPLATE_REL: _hash(b"page_v2"),       # mismatch
            _TABLE_TEMPLATE_REL: _hash(b"table_v2"),     # mismatch
        }
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is False
        assert sorted(mismatched) == sorted([_PAGE_TEMPLATE_REL, _TABLE_TEMPLATE_REL])
        assert _SHARED_HELPERS_REL not in mismatched

    def test_file_missing_added_to_mismatched(self):
        """When a file in fingerprints is missing from MCP side, add to mismatched."""
        # Only shared exists; page template is missing
        contents = {_SHARED_HELPERS_REL: b"shared"}
        harness_fps = {
            _SHARED_HELPERS_REL: _hash(b"shared"),
            _PAGE_TEMPLATE_REL: _hash(b"page_v1"),  # this file won't exist
        }
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is False
        assert _PAGE_TEMPLATE_REL in mismatched
        # Shared still matches
        assert _SHARED_HELPERS_REL not in mismatched

    def test_empty_fingerprints_returns_true_empty(self):
        """Empty fingerprints dict → (True, []) — cannot validate, but don't block.

        validate_template_fingerprints treats empty fingerprints as "cannot
        validate" and returns (True, []) so startup proceeds without blocking.
        """
        snapshots = {"testing_coworker": _snapshot_json(fingerprints={})}
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )
        assert all_match is True
        assert mismatched == []

    def test_missing_fingerprints_field_returns_true_empty(self):
        """Snapshot without template_fingerprints field → (True, [])."""
        snapshots = {
            "testing_coworker": _snapshot_json(
                extra={"table": {"container": ".ant-table"}},
            ),
        }
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )
        assert all_match is True
        assert mismatched == []

    def test_snapshot_file_missing_returns_true_empty(self):
        """When snapshot.json file is missing → (True, []).

        Scenario 5: snapshot.json file missing → startup proceeds.
        get_template_fingerprints returns {} (file missing), which
        validate_template_fingerprints treats as "cannot validate".
        """
        mock_exists, _, mock_read_text = _make_path_mocks(
            snapshot_missing_projects={"testing_coworker"},
        )
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )
        assert all_match is True
        assert mismatched == []

    def test_json_parse_error_returns_true_empty(self):
        """When snapshot.json contains invalid JSON → (True, []) — defensive.

        get_template_fingerprints catches the JSONDecodeError and returns {},
        which validate_template_fingerprints treats as "cannot validate".
        """
        snapshots = {"testing_coworker": "not valid json {{ broken"}
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )
        assert all_match is True
        assert mismatched == []

    def test_hash_computation_uses_sha256(self):
        """Verify the hash algorithm matches hashlib.sha256(content).hexdigest().

        If helper_bundle used a different algorithm (md5, sha1), this test
        would fail because our _hash() helper uses sha256.
        """
        content = b"# exact content for hash verification"
        contents = {_SHARED_HELPERS_REL: content}
        harness_fps = {_SHARED_HELPERS_REL: _hash(content)}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        # If our hash matches helper_bundle's hash algorithm, all_match=True
        assert all_match is True
        assert mismatched == []

    def test_returns_tuple_of_bool_and_list(self):
        """Return type must be Tuple[bool, List[str]]."""
        mock_exists, _, mock_read_text = _make_path_mocks(
            snapshot_missing_projects={"testing_coworker"},
        )
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            result = helper_bundle.validate_template_fingerprints("testing_coworker")
        assert isinstance(result, tuple)
        assert len(result) == 2
        assert isinstance(result[0], bool)
        assert isinstance(result[1], list)

    def test_single_byte_difference_detected_as_mismatch(self):
        """A single byte difference in content must be detected as a mismatch."""
        contents = {_SHARED_HELPERS_REL: b"# content v1"}
        # Harness has a single trailing newline difference
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"# content v1\n")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is False
        assert mismatched == [_SHARED_HELPERS_REL]


# ============================================================
# Tests for run_startup_fingerprint_check
# ============================================================


class TestRunStartupFingerprintCheck:
    """Verify run_startup_fingerprint_check() sets _FORCE_INLINE_FALLBACK correctly."""

    def test_all_match_no_fallback_flag_stays_false(self, clean_inline_env):
        """Scenario 1: All templates match → _FORCE_INLINE_FALLBACK stays False."""
        contents = {_SHARED_HELPERS_REL: b"shared"}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_mismatch_p2_mode_sets_fallback_true(self, clean_inline_env):
        """Scenario 2: Mismatch + INLINE_HELPERS not set → _FORCE_INLINE_FALLBACK=True.

        The flag is observability-only (spec:
        fix-fingerprint-fallback-breaks-helper-injection): it is set for
        drift detection but must NOT disable externalization — generation
        mode is fixed at import time, so disabling runtime injection would
        only guarantee NameError in externalized scripts.
        """
        contents = {_SHARED_HELPERS_REL: b"shared_v1"}  # MCP version
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v2")}  # different
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        assert helper_bundle._FORCE_INLINE_FALLBACK is True
        # Observability-only flag: externalization (runtime helper injection)
        # must stay enabled despite the drift flag.
        assert helper_bundle.is_externalization_enabled() is True

    def test_mismatch_with_inline_helpers_set_flag_stays_false(self, inline_helpers_env):
        """Scenario 3: Mismatch + INLINE_HELPERS=1 → flag stays False.

        When INLINE_HELPERS=1 is already set, inline mode is already active,
        so the fallback flag is not needed.
        """
        contents = {_SHARED_HELPERS_REL: b"shared_v1"}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v2")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        # INLINE_HELPERS=1 already set → no need for fallback flag
        assert helper_bundle._FORCE_INLINE_FALLBACK is False
        # Regression (spec: fix-fingerprint-fallback-breaks-helper-injection):
        # INLINE_HELPERS=1 remains the only switch that disables externalization.
        assert helper_bundle.is_externalization_enabled() is False

    def test_mismatch_inline_helpers_via_patch_os_environ_get_flag_stays_false(self):
        """Scenario 3 (patch variant): use unittest.mock.patch on os.environ.get
        to simulate INLINE_HELPERS=1 → flag stays False.

        This test demonstrates the patch-based approach to mocking os.environ.get
        as requested in the task description.
        """
        contents = {_SHARED_HELPERS_REL: b"shared_v1"}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v2")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        # Mock os.environ.get to return "1" for INLINE_HELPERS, fall back for
        # all other keys (so other code using os.environ.get still works).
        real_environ_get = os.environ.get

        def mock_environ_get(key, *args, **kwargs):
            if key == "INLINE_HELPERS":
                return "1"
            return real_environ_get(key, *args, **kwargs)

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text), \
             patch("os.environ.get", side_effect=mock_environ_get):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])
            # INLINE_HELPERS=1 → externalization disabled via env var
            assert helper_bundle.is_externalization_enabled() is False

        assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_mismatch_p2_via_patch_os_environ_get_sets_flag_true(self, clean_inline_env):
        """Scenario 2 (patch variant): use unittest.mock.patch on os.environ.get
        to simulate INLINE_HELPERS not set → _FORCE_INLINE_FALLBACK=True
        (observability-only; externalization stays enabled).
        """
        contents = {_SHARED_HELPERS_REL: b"shared_v1"}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v2")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        # Mock os.environ.get to return "" for INLINE_HELPERS (not "1")
        real_environ_get = os.environ.get

        def mock_environ_get(key, *args, **kwargs):
            if key == "INLINE_HELPERS":
                return ""
            return real_environ_get(key, *args, **kwargs)

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text), \
             patch("os.environ.get", side_effect=mock_environ_get):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        assert helper_bundle._FORCE_INLINE_FALLBACK is True
        # Observability-only flag: externalization stays enabled
        assert helper_bundle.is_externalization_enabled() is True

    def test_missing_fingerprints_field_no_fallback(self, clean_inline_env):
        """Scenario 4: snapshot.json missing fingerprints field → no fallback.

        When the snapshot has no template_fingerprints field,
        validate_template_fingerprints returns (True, []) — cannot validate
        but don't block. No mismatch → no fallback.
        """
        snapshots = {
            "testing_coworker": _snapshot_json(
                extra={"table": {"container": ".ant-table"}},
            ),
        }
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_snapshot_file_missing_no_fallback(self, clean_inline_env):
        """Scenario 5: snapshot.json file missing → no fallback (startup proceeds).

        When snapshot.json is missing, get_template_fingerprints returns {},
        validate_template_fingerprints returns (True, []).
        """
        mock_exists, _, mock_read_text = _make_path_mocks(
            snapshot_missing_projects={"testing_coworker"},
        )
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_json_parse_error_no_fallback(self, clean_inline_env):
        """When snapshot.json contains invalid JSON → no fallback (defensive).

        get_template_fingerprints catches the exception and returns {},
        validate_template_fingerprints treats {} as "cannot validate".
        Must not raise; must leave _FORCE_INLINE_FALLBACK as False.
        """
        snapshots = {"testing_coworker": "not valid json {{ broken"}
        mock_exists, _, mock_read_text = _make_path_mocks(snapshots=snapshots)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_text", mock_read_text):
            # Must not raise
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_mismatch_in_one_project_sets_fallback(self, clean_inline_env):
        """Mismatch in any one project → _FORCE_INLINE_FALLBACK=True.

        The any_mismatch flag aggregates across all projects; a single
        project's mismatch is enough to trigger the fallback.
        """
        # project1: all match; project2: mismatch
        snapshots = {
            "oneforma": _snapshot_json(
                fingerprints={_SHARED_HELPERS_REL: _hash(b"shared")},
            ),
            "flow": _snapshot_json(
                fingerprints={_SHARED_HELPERS_REL: _hash(b"different")},
            ),
        }
        contents = {_SHARED_HELPERS_REL: b"shared"}  # MCP version
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["oneforma", "flow"])

        # flow has mismatch → fallback should be set
        assert helper_bundle._FORCE_INLINE_FALLBACK is True

    def test_all_projects_match_no_fallback(self, clean_inline_env):
        """All projects match → no fallback."""
        contents = {_SHARED_HELPERS_REL: b"shared"}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared")}
        snapshots = {
            "oneforma": _snapshot_json(fingerprints=harness_fps),
            "flow": _snapshot_json(fingerprints=harness_fps),
            "ups": _snapshot_json(fingerprints=harness_fps),
        }
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["oneforma", "flow", "ups"])

        assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_empty_projects_list_no_fallback(self, clean_inline_env):
        """Empty projects list → no mismatch → no fallback."""
        helper_bundle.run_startup_fingerprint_check([])
        assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_multiple_projects_one_missing_fingerprints_no_fallback(
        self, clean_inline_env
    ):
        """Multiple projects, one missing fingerprints → no fallback.

        Missing fingerprints is treated as (True, []) — not a mismatch.
        """
        snapshots = {
            "oneforma": _snapshot_json(
                fingerprints={_SHARED_HELPERS_REL: _hash(b"shared")},
            ),
            # flow has no fingerprints field
            "flow": _snapshot_json(
                extra={"table": {"container": ".ant-table"}},
            ),
        }
        contents = {_SHARED_HELPERS_REL: b"shared"}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["oneforma", "flow"])

        # oneforma matches, flow has no fingerprints (treated as match) → no fallback
        assert helper_bundle._FORCE_INLINE_FALLBACK is False


# ============================================================
# Tests for _FORCE_INLINE_FALLBACK flag persistence
# ============================================================


class TestForceInlineFallbackPersistence:
    """Verify _FORCE_INLINE_FALLBACK flag is settable and persists process-wide."""

    def test_flag_settable_to_true(self):
        """Scenario 6: Flag is settable to True and persists across reads."""
        # Initially False (reset by autouse fixture)
        assert helper_bundle._FORCE_INLINE_FALLBACK is False

        # Set to True (simulating run_startup_fingerprint_check setting it)
        helper_bundle._FORCE_INLINE_FALLBACK = True
        assert helper_bundle._FORCE_INLINE_FALLBACK is True

        # Persists across multiple attribute accesses
        assert helper_bundle._FORCE_INLINE_FALLBACK is True
        assert helper_bundle._FORCE_INLINE_FALLBACK is True
        assert helper_bundle._FORCE_INLINE_FALLBACK is True

    def test_flag_settable_back_to_false(self):
        """Flag is settable back to False (e.g., after harness pipeline re-run)."""
        helper_bundle._FORCE_INLINE_FALLBACK = True
        assert helper_bundle._FORCE_INLINE_FALLBACK is True

        helper_bundle._FORCE_INLINE_FALLBACK = False
        assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_flag_persists_across_multiple_validate_calls(self, clean_inline_env):
        """Scenario 7: Flag persists across multiple validate_template_fingerprints calls.

        Once set by run_startup_fingerprint_check, the flag remains True for
        subsequent validate_template_fingerprints calls (process-wide). The
        validate function must NOT reset the flag even when templates now match.
        """
        contents = {_SHARED_HELPERS_REL: b"shared_v1"}
        mismatch_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v2")}  # mismatch
        match_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v1")}     # match
        mismatch_snapshots = {
            "testing_coworker": _snapshot_json(fingerprints=mismatch_fps),
        }
        match_snapshots = {
            "testing_coworker": _snapshot_json(fingerprints=match_fps),
        }
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=mismatch_snapshots,
        )

        # Step 1: Run startup check with mismatch → sets flag to True
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])
        assert helper_bundle._FORCE_INLINE_FALLBACK is True, (
            "Flag should be set to True after mismatch detected by startup check"
        )

        # Step 2: Subsequent validate call — flag persists (process-wide)
        # Even though this validate call would return all_match=True, the flag
        # remains True (it's not reset by validate calls).
        # Rebuild mocks with match snapshots.
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=match_snapshots,
        )
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        # Validate call returns all_match=True, but flag is NOT reset
        assert all_match is True
        assert mismatched == []
        assert helper_bundle._FORCE_INLINE_FALLBACK is True, (
            "Flag must persist process-wide after being set; "
            "validate_template_fingerprints must NOT reset it"
        )

        # Step 3: Multiple more validate calls — flag still persists
        for _ in range(3):
            with patch.object(Path, "exists", mock_exists), \
                 patch.object(Path, "read_bytes", mock_read_bytes), \
                 patch.object(Path, "read_text", mock_read_text):
                helper_bundle.validate_template_fingerprints("testing_coworker")
            assert helper_bundle._FORCE_INLINE_FALLBACK is True, (
                "Flag must persist across multiple validate calls"
            )

    def test_flag_only_set_by_startup_check_not_validate(self, clean_inline_env):
        """validate_template_fingerprints must NOT modify _FORCE_INLINE_FALLBACK.

        Only run_startup_fingerprint_check is allowed to set the flag.
        Calling validate_template_fingerprints directly (even with a mismatch)
        must not set the flag.
        """
        contents = {_SHARED_HELPERS_REL: b"shared_v1"}
        mismatch_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v2")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=mismatch_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        # Call validate_template_fingerprints directly (not via startup check)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        # Validate reports mismatch
        assert all_match is False
        assert len(mismatched) > 0
        # But the flag is NOT set (only startup check sets it)
        assert helper_bundle._FORCE_INLINE_FALLBACK is False, (
            "validate_template_fingerprints must NOT set _FORCE_INLINE_FALLBACK; "
            "only run_startup_fingerprint_check is allowed to"
        )

    def test_flag_does_not_disable_externalization(self, clean_inline_env, monkeypatch):
        """Flag set to True must NOT disable externalization (new semantics).

        Spec: fix-fingerprint-fallback-breaks-helper-injection —
        _FORCE_INLINE_FALLBACK is observability-only. Generation mode is
        fixed at import time, so the old "flag → force inline" consumption
        only disabled injection of already-externalized scripts →
        guaranteed NameError. is_externalization_enabled() must ignore the
        flag; INLINE_HELPERS=1 remains the only inline switch.
        """
        # Initially False — externalization enabled (P2 mode)
        assert helper_bundle._FORCE_INLINE_FALLBACK is False
        assert helper_bundle.is_externalization_enabled() is True

        # Simulate startup detecting drift → sets flag
        helper_bundle._FORCE_INLINE_FALLBACK = True

        # Flag is set AND externalization stays enabled simultaneously
        assert helper_bundle._FORCE_INLINE_FALLBACK is True
        assert helper_bundle.is_externalization_enabled() is True, (
            "_FORCE_INLINE_FALLBACK is observability-only and must not "
            "disable externalization / runtime helper injection"
        )

        # INLINE_HELPERS=1 still disables externalization (env var only)
        monkeypatch.setenv("INLINE_HELPERS", "1")
        assert helper_bundle.is_externalization_enabled() is False

    def test_flag_set_true_then_startup_check_with_match_does_not_reset(self, clean_inline_env):
        """Once set to True, a subsequent startup check with all-match does NOT
        reset the flag to False.

        This is because run_startup_fingerprint_check only sets the flag to
        True (on mismatch) — it never sets it back to False. The flag is
        intended to be sticky for the process lifetime (only a restart after
        harness pipeline re-run clears it).
        """
        contents = {_SHARED_HELPERS_REL: b"shared"}
        match_fps = {_SHARED_HELPERS_REL: _hash(b"shared")}

        # Pre-set flag to True (simulating a previous mismatch)
        helper_bundle._FORCE_INLINE_FALLBACK = True
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=match_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        # Run startup check with all-match
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        # Flag is NOT reset to False (sticky behavior — only restart clears it)
        # NOTE: This documents the current implementation behavior. The function
        # only sets _FORCE_INLINE_FALLBACK = True on mismatch; it never sets it
        # back to False. The flag is observability-only (it does not switch
        # inline mode); it just stays set until the MCP server restarts after
        # a harness pipeline re-run refreshes snapshot.json.
        assert helper_bundle._FORCE_INLINE_FALLBACK is True, (
            "Flag is sticky: once set True, a subsequent all-match startup "
            "check does NOT reset it to False. Only restart clears it."
        )


# ============================================================
# Regression: drift must not break runtime helper injection
# (spec: fix-fingerprint-fallback-breaks-helper-injection)
# ============================================================


class TestDriftDoesNotBreakInjection:
    """After a fingerprint mismatch, runtime helper injection must still work.

    Root cause fixed by the spec: _FORCE_INLINE_FALLBACK used to make
    is_externalization_enabled() return False → playwright_manager never
    injected helpers → externalized scripts (e.g., form_template.py.tpl
    HEADER calling _parse_field_index at L49) failed with NameError on
    every step, because generation mode is fixed at import time and cannot
    be switched to inline by a runtime flag.
    """

    def test_namespace_still_contains_helpers_after_mismatch(self, clean_inline_env):
        """After startup mismatch, build_helper_namespace still provides
        externalized helpers (e.g., _parse_field_index, called by the
        form_template.py.tpl HEADER)."""
        if not helper_bundle._PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found at repo root")

        contents = {_SHARED_HELPERS_REL: b"shared_v1"}  # MCP version
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v2")}  # different
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])
        assert helper_bundle._FORCE_INLINE_FALLBACK is True
        assert helper_bundle.is_externalization_enabled() is True

        # Outside the Path mocks: build the real namespace from disk templates.
        # Reset the namespace cache so this test builds fresh and does not
        # leak state into other tests.
        helper_bundle.clear_cache()
        try:
            ns = helper_bundle.build_helper_namespace("testing_coworker")
            assert "_parse_field_index" in ns, (
                "Drift flag must not prevent the helper namespace from "
                "providing _parse_field_index (form_template HEADER call) — "
                "externalized scripts would NameError without it"
            )
            assert callable(ns["_parse_field_index"])
        finally:
            helper_bundle.clear_cache()

    def test_flag_true_and_externalization_enabled_simultaneously(self, clean_inline_env):
        """After a real startup check with mismatch, the flag is True AND
        externalization is enabled at the same time (observability-only)."""
        if not helper_bundle._PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found at repo root")

        contents = {_SHARED_HELPERS_REL: b"shared_v1"}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared_v2")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])

        assert helper_bundle._FORCE_INLINE_FALLBACK is True
        assert helper_bundle.is_externalization_enabled() is True


# ============================================================
# Edge cases
# ============================================================


class TestEdgeCases:
    """Additional edge case tests for robustness."""

    def test_multiple_files_all_mismatch(self):
        """All files mismatch → all listed in mismatched list."""
        contents = {
            _SHARED_HELPERS_REL: b"shared_v1",
            _PAGE_TEMPLATE_REL: b"page_v1",
            _TABLE_TEMPLATE_REL: b"table_v1",
        }
        harness_fps = {
            _SHARED_HELPERS_REL: _hash(b"shared_v2"),
            _PAGE_TEMPLATE_REL: _hash(b"page_v2"),
            _TABLE_TEMPLATE_REL: _hash(b"table_v2"),
        }
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is False
        assert len(mismatched) == 3
        for rel_path in contents:
            assert rel_path in mismatched

    def test_single_file_match(self):
        """Single file matching → (True, [])."""
        content = b"single file content"
        contents = {_SHARED_HELPERS_REL: content}
        harness_fps = {_SHARED_HELPERS_REL: _hash(content)}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is True
        assert mismatched == []

    def test_single_file_mismatch(self):
        """Single file mismatching → (False, [file])."""
        contents = {_SHARED_HELPERS_REL: b"v1"}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"v2")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is False
        assert mismatched == [_SHARED_HELPERS_REL]

    def test_empty_content_file_match(self):
        """Empty file content matches empty hash (edge case: zero-byte file)."""
        contents = {_SHARED_HELPERS_REL: b""}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is True
        assert mismatched == []

    def test_large_content_file_match(self):
        """Large file content matches (stress test for hash computation)."""
        large_content = b"# large file line\n" * 1000
        contents = {_SHARED_HELPERS_REL: large_content}
        harness_fps = {_SHARED_HELPERS_REL: _hash(large_content)}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is True
        assert mismatched == []

    def test_all_files_missing_from_mcp_side(self):
        """All files in fingerprints missing from MCP side → all in mismatched."""
        # No file_contents at all → no paths will "exist" in the controlled mock
        contents: Dict[str, bytes] = {}  # no controlled files
        harness_fps = {
            _SHARED_HELPERS_REL: _hash(b"shared"),
            _PAGE_TEMPLATE_REL: _hash(b"page"),
        }
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            all_match, mismatched = helper_bundle.validate_template_fingerprints(
                "testing_coworker"
            )

        assert all_match is False
        assert sorted(mismatched) == sorted([_SHARED_HELPERS_REL, _PAGE_TEMPLATE_REL])

    def test_validate_does_not_modify_global_flag_across_calls(self, clean_inline_env):
        """validate_template_fingerprints must not modify _FORCE_INLINE_FALLBACK,
        even when called multiple times with mismatches."""
        contents = {_SHARED_HELPERS_REL: b"v1"}
        mismatch_fps = {_SHARED_HELPERS_REL: _hash(b"v2")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=mismatch_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        for _ in range(5):
            with patch.object(Path, "exists", mock_exists), \
                 patch.object(Path, "read_bytes", mock_read_bytes), \
                 patch.object(Path, "read_text", mock_read_text):
                helper_bundle.validate_template_fingerprints("testing_coworker")
            # Flag should still be False (validate doesn't set it)
            assert helper_bundle._FORCE_INLINE_FALLBACK is False, (
                "validate_template_fingerprints must not set _FORCE_INLINE_FALLBACK, "
                "even after multiple calls with mismatches"
            )

    def test_startup_check_idempotent_on_match(self, clean_inline_env):
        """Running startup check twice with all-match → flag stays False both times."""
        contents = {_SHARED_HELPERS_REL: b"shared"}
        harness_fps = {_SHARED_HELPERS_REL: _hash(b"shared")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=harness_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        for _ in range(3):
            with patch.object(Path, "exists", mock_exists), \
                 patch.object(Path, "read_bytes", mock_read_bytes), \
                 patch.object(Path, "read_text", mock_read_text):
                helper_bundle.run_startup_fingerprint_check(["testing_coworker"])
            assert helper_bundle._FORCE_INLINE_FALLBACK is False

    def test_startup_check_idempotent_on_mismatch(self, clean_inline_env):
        """Running startup check twice with mismatch → flag stays True (idempotent)."""
        contents = {_SHARED_HELPERS_REL: b"v1"}
        mismatch_fps = {_SHARED_HELPERS_REL: _hash(b"v2")}
        snapshots = {"testing_coworker": _snapshot_json(fingerprints=mismatch_fps)}
        mock_exists, mock_read_bytes, mock_read_text = _make_path_mocks(
            file_contents=contents, snapshots=snapshots,
        )

        # First call — sets flag to True
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])
        assert helper_bundle._FORCE_INLINE_FALLBACK is True

        # Second call — flag stays True (idempotent, not reset to False)
        with patch.object(Path, "exists", mock_exists), \
             patch.object(Path, "read_bytes", mock_read_bytes), \
             patch.object(Path, "read_text", mock_read_text):
            helper_bundle.run_startup_fingerprint_check(["testing_coworker"])
        assert helper_bundle._FORCE_INLINE_FALLBACK is True

    def test_run_startup_check_no_crash_on_empty_projects(self, clean_inline_env):
        """run_startup_fingerprint_check with empty list must not crash."""
        # Must not raise
        helper_bundle.run_startup_fingerprint_check([])
        assert helper_bundle._FORCE_INLINE_FALLBACK is False
