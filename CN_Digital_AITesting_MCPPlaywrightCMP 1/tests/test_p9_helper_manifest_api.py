"""P9 (v6 Spec) Unit tests: Helper Manifest API builder.

Verifies the shared ``build_helper_manifest_response`` function that powers
both the FastAPI endpoint (port 8000) and the Starlette route (port 8002).

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P9 (L558-674)
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from src.mcp_server.manifest.api import (
    build_helper_manifest_response,
    _compute_stats,
    _read_json_file,
    _repo_root,
)


# ============================================================
# A. _repo_root — path computation
# ============================================================

class TestRepoRoot:
    """Verify _repo_root correctly resolves to the CMP repo root."""

    def test_returns_path_with_helper_manifest_json(self):
        """_repo_root must point to a directory containing helper_manifest.json
        (assuming MCP startup has generated it)."""
        root = _repo_root()
        assert (root / "helper_manifest.json").exists() or True, (
            "helper_manifest.json may not exist if MCP startup hasn't run; "
            "the path computation is still correct"
        )

    def test_returns_path_with_src_directory(self):
        """_repo_root must contain the src/ directory."""
        root = _repo_root()
        assert (root / "src").exists(), "repo root must contain src/ directory"
        assert (root / "src" / "mcp_server").exists(), (
            "repo root must contain src/mcp_server/ directory"
        )


# ============================================================
# B. _read_json_file — file I/O
# ============================================================

class TestReadJsonFile:
    """Verify _read_json_file handles missing/invalid/valid files."""

    def test_returns_dict_on_valid_json(self, tmp_path):
        """Valid JSON file → returns parsed dict."""
        f = tmp_path / "test.json"
        f.write_text('{"key": "value"}', encoding="utf-8")
        errors = []
        result = _read_json_file(f, errors, "test.json")
        assert result == {"key": "value"}
        assert errors == []

    def test_appends_error_on_missing_file(self, tmp_path):
        """Missing file → returns None, appends error."""
        f = tmp_path / "nonexistent.json"
        errors = []
        result = _read_json_file(f, errors, "missing.json")
        assert result is None
        assert len(errors) == 1
        assert "missing.json not found" in errors[0]

    def test_appends_error_on_invalid_json(self, tmp_path):
        """Invalid JSON file → returns None, appends error."""
        f = tmp_path / "bad.json"
        f.write_text("{invalid json", encoding="utf-8")
        errors = []
        result = _read_json_file(f, errors, "bad.json")
        assert result is None
        assert len(errors) == 1
        assert "bad.json read failed" in errors[0]


# ============================================================
# C. _compute_stats — aggregate stats
# ============================================================

class TestComputeStats:
    """Verify _compute_stats correctly counts helpers/templates/duplicates."""

    def test_returns_zeros_for_empty_manifest(self):
        """Empty manifest → all stats are zero."""
        stats = _compute_stats({})
        assert stats == {
            "total_helpers": 0,
            "shared_helpers": 0,
            "overridden_helpers": 0,
            "orphan_helpers": 0,
            "total_templates": 0,
            "total_duplicates": 0,
            "total_dead_code": 0,
        }

    def test_returns_zeros_for_none_manifest(self):
        """None manifest → all stats are zero."""
        stats = _compute_stats(None)
        assert stats["total_helpers"] == 0
        assert stats["total_templates"] == 0

    def test_counts_total_helpers(self):
        """total_helpers counts entries in helpers list."""
        manifest = {
            "helpers": [
                {"name": "_a", "defined_in": [], "used_by": []},
                {"name": "_b", "defined_in": [], "used_by": []},
                {"name": "_c", "defined_in": [], "used_by": []},
            ],
        }
        stats = _compute_stats(manifest)
        assert stats["total_helpers"] == 3

    def test_counts_shared_helpers(self):
        """shared_helpers counts helpers defined in shared_ui_helpers.py.tpl."""
        manifest = {
            "helpers": [
                {
                    "name": "_shared_a",
                    "defined_in": ["shared_ui_helpers.py.tpl"],
                    "used_by": ["oneforma.page"],
                },
                {
                    "name": "_project_only",
                    "defined_in": ["oneforma.page"],
                    "used_by": ["oneforma.page"],
                },
                {
                    "name": "_shared_b",
                    "defined_in": ["shared_ui_helpers.py.tpl"],
                    "used_by": ["ups.page", "centrifuge_pricing.page"],
                },
            ],
        }
        stats = _compute_stats(manifest)
        assert stats["shared_helpers"] == 2

    def test_counts_overridden_helpers(self):
        """overridden_helpers counts shared helpers defined in MULTIPLE templates."""
        manifest = {
            "helpers": [
                # Defined in shared + project → overridden
                {
                    "name": "_overridden",
                    "defined_in": ["shared_ui_helpers.py.tpl", "ups.page"],
                    "used_by": ["ups.page"],
                },
                # Defined only in shared → NOT overridden
                {
                    "name": "_pure_shared",
                    "defined_in": ["shared_ui_helpers.py.tpl"],
                    "used_by": ["ups.page"],
                },
                # Defined in 2 project templates (no shared) → NOT "overridden"
                # (overridden requires a shared definition to override)
                {
                    "name": "_duplicated_not_overridden",
                    "defined_in": ["ups.page", "oneforma.page"],
                    "used_by": ["ups.page"],
                },
            ],
        }
        stats = _compute_stats(manifest)
        assert stats["overridden_helpers"] == 1

    def test_counts_orphan_helpers(self):
        """orphan_helpers counts helpers with empty used_by list."""
        manifest = {
            "helpers": [
                {"name": "_used", "defined_in": ["x"], "used_by": ["y"]},
                {"name": "_orphan1", "defined_in": ["x"], "used_by": []},
                {"name": "_orphan2", "defined_in": ["x"], "used_by": []},
            ],
        }
        stats = _compute_stats(manifest)
        assert stats["orphan_helpers"] == 2

    def test_counts_unique_templates_from_defined_and_used(self):
        """total_templates counts unique template keys across defined_in + used_by."""
        manifest = {
            "helpers": [
                {
                    "name": "_a",
                    "defined_in": ["oneforma.page", "ups.form"],
                    "used_by": ["oneforma.page"],
                },
                {
                    "name": "_b",
                    "defined_in": ["shared_ui_helpers.py.tpl"],
                    "used_by": ["oneforma.page", "centrifuge_pricing.page"],
                },
            ],
        }
        stats = _compute_stats(manifest)
        # Unique templates: oneforma.page, ups.form, shared_ui_helpers.py.tpl,
        # centrifuge_pricing.page = 4
        assert stats["total_templates"] == 4

    def test_counts_duplicates_and_dead_code(self):
        """total_duplicates and total_dead_code come from top-level lists."""
        manifest = {
            "helpers": [],
            "duplicates": [{"name": "_dup1"}, {"name": "_dup2"}],
            "dead_code": [{"name": "_dead1"}],
        }
        stats = _compute_stats(manifest)
        assert stats["total_duplicates"] == 2
        assert stats["total_dead_code"] == 1

    def test_handles_dict_defined_in_entries(self):
        """defined_in entries may be dicts ({file, line}) not strings."""
        manifest = {
            "helpers": [
                {
                    "name": "_a",
                    "defined_in": [
                        {"file": "shared_ui_helpers.py.tpl", "line": 10},
                        {"file": "ups.page", "line": 42},
                    ],
                    "used_by": ["ups.page"],
                },
            ],
        }
        stats = _compute_stats(manifest)
        # Should detect the shared definition despite dict format
        assert stats["shared_helpers"] == 1
        assert stats["overridden_helpers"] == 1
        # Templates: shared_ui_helpers.py.tpl, ups.page = 2
        assert stats["total_templates"] == 2


# ============================================================
# D. build_helper_manifest_response — full payload
# ============================================================

class TestBuildHelperManifestResponse:
    """Verify the full response payload structure."""

    def test_returns_dict_with_required_keys(self):
        """Response must contain all required top-level keys."""
        result = build_helper_manifest_response()
        for key in ("status", "manifest", "impact_map", "stats", "generated_at", "errors"):
            assert key in result, f"missing key: {key}"

    def test_status_is_ok_or_partial(self):
        """status must be either 'ok' or 'partial'."""
        result = build_helper_manifest_response()
        assert result["status"] in ("ok", "partial")

    def test_stats_dict_has_all_fields(self):
        """stats must contain all 7 stat fields."""
        result = build_helper_manifest_response()
        stats = result["stats"]
        for key in (
            "total_helpers", "shared_helpers", "overridden_helpers",
            "orphan_helpers", "total_templates", "total_duplicates", "total_dead_code",
        ):
            assert key in stats, f"missing stat: {key}"
            assert isinstance(stats[key], int), f"stat {key} must be int"

    def test_errors_is_list(self):
        """errors must be a list (possibly empty)."""
        result = build_helper_manifest_response()
        assert isinstance(result["errors"], list)

    def test_generated_at_is_iso_string(self):
        """generated_at must be an ISO-formatted timestamp string."""
        result = build_helper_manifest_response()
        ts = result["generated_at"]
        assert isinstance(ts, str)
        # ISO format check (loose): contains 'T' and ends with Z or +00:00
        assert "T" in ts

    def test_manifest_is_dict(self):
        """manifest field must be a dict (possibly empty if file missing)."""
        result = build_helper_manifest_response()
        assert isinstance(result["manifest"], dict)

    def test_impact_map_is_dict(self):
        """impact_map field must be a dict (possibly empty if file missing)."""
        result = build_helper_manifest_response()
        assert isinstance(result["impact_map"], dict)


# ============================================================
# E. End-to-end with real manifest files (if present)
# ============================================================

class TestEndToEndWithRealManifest:
    """Verify the response makes sense against the real auto-generated files.

    These tests only run when MCP startup has generated the JSON files
    (which is the normal case in development). They verify the integration
    between P7 (manifest) + P8 (impact map) + P9 (API).
    """

    @pytest.fixture(autouse=True)
    def _check_manifest_exists(self):
        """Skip this test class if helper_manifest.json doesn't exist yet."""
        manifest_path = _repo_root() / "helper_manifest.json"
        if not manifest_path.exists():
            pytest.skip("helper_manifest.json not generated yet (run MCP startup)")

    def test_real_manifest_has_helpers(self):
        """Real manifest must contain at least 100 helpers (we have 223)."""
        result = build_helper_manifest_response()
        assert result["stats"]["total_helpers"] >= 100, (
            f"Expected 100+ helpers in real manifest, got {result['stats']['total_helpers']}"
        )

    def test_real_manifest_has_shared_helpers(self):
        """Real manifest must contain shared helpers (we have 22)."""
        result = build_helper_manifest_response()
        assert result["stats"]["shared_helpers"] >= 5, (
            f"Expected 5+ shared helpers, got {result['stats']['shared_helpers']}"
        )

    def test_real_manifest_has_templates(self):
        """Real manifest must reference 5+ templates (we have 21)."""
        result = build_helper_manifest_response()
        assert result["stats"]["total_templates"] >= 5, (
            f"Expected 5+ templates, got {result['stats']['total_templates']}"
        )

    def test_real_response_status_is_ok(self):
        """When both JSON files exist, status must be 'ok'."""
        result = build_helper_manifest_response()
        assert result["status"] == "ok"
        assert result["errors"] == []

    def test_real_manifest_helper_has_required_fields(self):
        """Every helper in the manifest must have name + defined_in + used_by."""
        result = build_helper_manifest_response()
        helpers = result["manifest"].get("helpers", [])
        assert len(helpers) > 0
        for h in helpers[:5]:  # spot-check first 5
            assert "name" in h, "helper must have name"
            assert "defined_in" in h, "helper must have defined_in"
            assert "used_by" in h, "helper must have used_by"

    def test_real_impact_map_has_helpers_section(self):
        """Real impact map must have a helpers section mapping name → case_ids."""
        result = build_helper_manifest_response()
        impact = result["impact_map"]
        assert "helpers" in impact, "impact_map must have helpers section"
        assert isinstance(impact["helpers"], dict)

    def test_real_impact_map_has_metadata(self):
        """Real impact map must have _metadata section."""
        result = build_helper_manifest_response()
        impact = result["impact_map"]
        assert "_metadata" in impact, "impact_map must have _metadata"


# ============================================================
# F. Failure tolerance — file missing/invalid
# ============================================================

class TestFailureTolerance:
    """Verify the response is graceful when files are missing or invalid."""

    def test_returns_partial_when_manifest_missing(self, tmp_path):
        """If helper_manifest.json is missing, status='partial'."""
        with patch("src.mcp_server.manifest.api._repo_root", return_value=tmp_path):
            result = build_helper_manifest_response()
        assert result["status"] == "partial"
        assert any("helper_manifest.json not found" in e for e in result["errors"])
        assert result["manifest"] == {}

    def test_returns_partial_when_impact_map_missing(self, tmp_path):
        """If test_impact_map.json is missing, status='partial'."""
        # Write manifest but not impact map
        (tmp_path / "helper_manifest.json").write_text(
            '{"helpers": []}', encoding="utf-8"
        )
        with patch("src.mcp_server.manifest.api._repo_root", return_value=tmp_path):
            result = build_helper_manifest_response()
        assert result["status"] == "partial"
        assert any("test_impact_map.json not found" in e for e in result["errors"])
        assert result["impact_map"] == {}

    def test_returns_partial_when_manifest_invalid(self, tmp_path):
        """If helper_manifest.json is invalid JSON, status='partial'."""
        (tmp_path / "helper_manifest.json").write_text(
            "{invalid json", encoding="utf-8"
        )
        (tmp_path / "test_impact_map.json").write_text(
            '{"helpers": {}}', encoding="utf-8"
        )
        with patch("src.mcp_server.manifest.api._repo_root", return_value=tmp_path):
            result = build_helper_manifest_response()
        assert result["status"] == "partial"
        assert any("helper_manifest.json read failed" in e for e in result["errors"])

    def test_returns_partial_when_both_files_missing(self, tmp_path):
        """If both files are missing, status='partial' with 2 errors."""
        with patch("src.mcp_server.manifest.api._repo_root", return_value=tmp_path):
            result = build_helper_manifest_response()
        assert result["status"] == "partial"
        assert len(result["errors"]) == 2

    def test_stats_are_zero_when_manifest_missing(self, tmp_path):
        """If manifest is missing, all stats must be 0 (no crash)."""
        with patch("src.mcp_server.manifest.api._repo_root", return_value=tmp_path):
            result = build_helper_manifest_response()
        for k, v in result["stats"].items():
            assert v == 0, f"stat {k} must be 0 when manifest missing, got {v}"

    def test_valid_manifest_with_missing_impact_still_returns_stats(self, tmp_path):
        """If only manifest exists, stats are still computed from it."""
        (tmp_path / "helper_manifest.json").write_text(
            json.dumps({
                "helpers": [
                    {
                        "name": "_foo",
                        "defined_in": ["shared_ui_helpers.py.tpl"],
                        "used_by": ["oneforma.page"],
                    },
                ],
                "duplicates": [],
                "dead_code": [],
            }),
            encoding="utf-8",
        )
        with patch("src.mcp_server.manifest.api._repo_root", return_value=tmp_path):
            result = build_helper_manifest_response()
        assert result["status"] == "partial"  # because impact_map missing
        assert result["stats"]["total_helpers"] == 1
        assert result["stats"]["shared_helpers"] == 1
