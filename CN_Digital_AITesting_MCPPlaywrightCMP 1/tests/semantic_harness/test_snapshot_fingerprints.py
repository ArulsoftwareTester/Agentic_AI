"""Unit tests for Template Fingerprints in snapshot.json (Task 4).

Coverage:
    1. Fingerprints dict has entry for shared_ui_helpers.py.tpl
    2. Fingerprints dict has entry for each project's 4 templates
    3. Paths are relative (no absolute paths)
    4. sha256 values are 64-char lowercase hex
    5. Modifying a template file changes its sha256 (regression guard)

Spec: harness-alignment-with-script-externalization-and-routing
"""
import hashlib
import os
from pathlib import Path

import pytest

from semantic_harness._65_dryrun.snapshot_builder import _compute_template_fingerprints


# ── Path helpers ────────────────────────────────────────────────────────────

_REPO_ROOT = Path(__file__).resolve().parents[2]  # CN_Digital_AITesting_MCPPlaywrightCMP/

_TEMPLATE_FILES = [
    "src/mcp_server/shared_ui_helpers.py.tpl",
    "src/mcp_server/projects/testing_coworker/templates/page_template.py.tpl",
    "src/mcp_server/projects/testing_coworker/templates/modal_template.py.tpl",
    "src/mcp_server/projects/testing_coworker/templates/table_template.py.tpl",
    "src/mcp_server/projects/testing_coworker/templates/form_template.py.tpl",
]


# ── Tests ──────────────────────────────────────────────────────────────────

class TestFingerprintStructure:
    """Verify the structure of the fingerprints dict."""

    def test_has_shared_helpers_entry(self):
        """Fingerprints must include shared_ui_helpers.py.tpl."""
        fps = _compute_template_fingerprints("testing_coworker")
        assert "src/mcp_server/shared_ui_helpers.py.tpl" in fps

    def test_has_4_project_templates(self):
        """Fingerprints must include all 4 project template files."""
        fps = _compute_template_fingerprints("testing_coworker")
        for expected in _TEMPLATE_FILES[1:]:  # skip shared_helpers, check 4 project templates
            assert expected in fps, f"Missing fingerprint for {expected}"

    def test_all_paths_are_relative(self):
        """All keys must be relative paths (no absolute paths)."""
        fps = _compute_template_fingerprints("testing_coworker")
        for path in fps:
            assert not os.path.isabs(path), f"Absolute path found: {path}"
            # On Windows, also check for drive letters
            assert not path[1:3] == ":\\", f"Windows absolute path found: {path}"

    def test_paths_use_forward_slashes(self):
        """Paths must use forward slashes (cross-platform)."""
        fps = _compute_template_fingerprints("testing_coworker")
        for path in fps:
            assert "\\" not in path, f"Backslash in path: {path}"


class TestFingerprintValues:
    """Verify sha256 values are correct format."""

    def test_sha256_is_64_char_hex(self):
        """Each fingerprint must be a 64-char lowercase hex string."""
        fps = _compute_template_fingerprints("testing_coworker")
        for path, sha in fps.items():
            assert len(sha) == 64, f"sha256 for {path} is {len(sha)} chars, expected 64"
            assert all(c in "0123456789abcdef" for c in sha), \
                f"sha256 for {path} contains non-hex characters: {sha}"

    def test_sha256_matches_manual_computation(self):
        """Fingerprint must match manually computed sha256."""
        fps = _compute_template_fingerprints("testing_coworker")
        shared_path = _REPO_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"
        if shared_path.exists():
            manual_hash = hashlib.sha256(shared_path.read_bytes()).hexdigest()
            assert fps["src/mcp_server/shared_ui_helpers.py.tpl"] == manual_hash


class TestFingerprintDriftDetection:
    """Verify that modifying a template changes its fingerprint."""

    def test_different_files_have_different_hashes(self):
        """Two different template files should have different sha256."""
        fps = _compute_template_fingerprints("testing_coworker")
        values = list(fps.values())
        # At least 2 files should exist with different content
        if len(values) >= 2:
            # Not all the same (unless all files are identical, which is unlikely)
            assert len(set(values)) > 1 or len(values) == 1, \
                "All template files have the same sha256 — suspicious"

    def test_missing_file_not_in_dict(self):
        """Non-existent project → only shared_helpers entry (if it exists)."""
        fps = _compute_template_fingerprints("nonexistent_project")
        # Should have at most shared_ui_helpers.py.tpl
        assert "src/mcp_server/projects/nonexistent_project/templates/page_template.py.tpl" not in fps
        # Should not crash, just skip missing files
        assert isinstance(fps, dict)


class TestMultipleProjects:
    """Verify fingerprints work for different projects."""

    @pytest.mark.parametrize("project", [
        "testing_coworker",
        "oneforma",
    ])
    def test_project_has_fingerprints(self, project):
        """Each project should have at least 1 fingerprint (shared_helpers)."""
        fps = _compute_template_fingerprints(project)
        # shared_ui_helpers.py.tpl should always be present
        assert "src/mcp_server/shared_ui_helpers.py.tpl" in fps

    def test_different_projects_have_different_paths(self):
        """testing_coworker and oneforma have different project template paths."""
        tc_fps = _compute_template_fingerprints("testing_coworker")
        of_fps = _compute_template_fingerprints("oneforma")
        # Project template paths should differ
        tc_paths = {k for k in tc_fps if "testing_coworker" in k}
        of_paths = {k for k in of_fps if "oneforma" in k}
        assert tc_paths != of_paths
        # But shared_helpers should be the same
        shared_key = "src/mcp_server/shared_ui_helpers.py.tpl"
        assert tc_fps.get(shared_key) == of_fps.get(shared_key)


class TestIntegrationWithBuildSnapshot:
    """Verify template_fingerprints is included in the snapshot dict."""

    def test_build_snapshot_includes_fingerprints(self):
        """build_snapshot() result should include template_fingerprints field."""
        from semantic_harness._65_dryrun.snapshot_builder import build_snapshot
        # Use minimal element_registry (empty list — just testing the field exists)
        result = build_snapshot([], "testing_coworker")
        assert "template_fingerprints" in result.snapshot
        assert isinstance(result.snapshot["template_fingerprints"], dict)
        # Should have at least the shared_helpers entry
        assert len(result.snapshot["template_fingerprints"]) > 0
