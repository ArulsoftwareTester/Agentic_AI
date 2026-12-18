"""Unit tests for routing_coverage/api.py — Routing Coverage Visualization API builder.

Verifies the shared ``build_routing_coverage_response`` function that powers
both the FastAPI endpoint (port 8000) and the Starlette route (port 8002).

Spec: harness-alignment-with-script-externalization-and-routing
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from src.mcp_server.routing_coverage.api import (
    build_routing_coverage_response,
    _build_single_project_response,
    _compute_stats,
    _discover_projects,
    _read_json_file,
    _repo_root,
)


# ============================================================
# A. _repo_root — path computation
# ============================================================

class TestRepoRoot:
    """Verify _repo_root correctly resolves to the CMP repo root."""

    def test_returns_path_object(self):
        """_repo_root must return a Path object."""
        root = _repo_root()
        assert isinstance(root, Path)

    def test_returns_path_with_src_directory(self):
        """_repo_root must contain the src/ directory."""
        root = _repo_root()
        assert (root / "src").exists(), "repo root must contain src/ directory"
        assert (root / "src" / "mcp_server").exists(), (
            "repo root must contain src/mcp_server/ directory"
        )

    def test_returns_path_with_notes_directory(self):
        """_repo_root must contain the notes/ directory (harness output)."""
        root = _repo_root()
        assert (root / "notes").exists(), "repo root must contain notes/ directory"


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

    def test_appends_error_on_permission_denied(self, tmp_path):
        """Permission-denied file → returns None, appends error."""
        f = tmp_path / "locked.json"
        f.write_text('{"key": "value"}', encoding="utf-8")
        # Mock to simulate read failure
        errors = []
        with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            result = _read_json_file(f, errors, "locked.json")
        assert result is None
        assert len(errors) == 1
        assert "locked.json read failed" in errors[0]


# ============================================================
# C. _compute_stats — aggregate stats
# ============================================================

class TestComputeStats:
    """Verify _compute_stats correctly counts contexts/actions/target_types/gaps."""

    def test_returns_zeros_for_empty_matrix_and_gaps(self):
        """Empty matrix and gaps → all stats are zero/default."""
        stats = _compute_stats({}, [])
        assert stats == {
            "total_contexts": 0,
            "total_actions": 0,
            "total_target_types": 0,
            "total_gaps": 0,
            "error_gaps": 0,
            "warn_gaps": 0,
            "coverage_percentage": 100.0,
        }

    def test_returns_defaults_for_none_matrix(self):
        """None matrix → defaults (coverage 100%)."""
        stats = _compute_stats(None, None)
        assert stats["total_contexts"] == 0
        assert stats["coverage_percentage"] == 100.0

    def test_counts_total_contexts(self):
        """total_contexts counts top-level keys in matrix."""
        matrix = {
            "page": {"click": ["button"]},
            "modal": {"submit": []},
            "table": {"verify": ["cell"]},
        }
        stats = _compute_stats(matrix, [])
        assert stats["total_contexts"] == 3

    def test_counts_total_actions(self):
        """total_actions counts all action keys across all contexts."""
        matrix = {
            "page": {"click": ["button"], "navigate": ["menu_item"]},
            "modal": {"submit": [], "close": []},
        }
        stats = _compute_stats(matrix, [])
        assert stats["total_actions"] == 4

    def test_counts_total_target_types(self):
        """total_target_types sums all target_type list lengths."""
        matrix = {
            "page": {
                "click": ["button", "link", "menu_item"],
                "navigate": ["menu_item"],
            },
            "modal": {
                "submit": [],
                "verify": ["text", "body"],
            },
        }
        stats = _compute_stats(matrix, [])
        # 3 + 1 + 0 + 2 = 6
        assert stats["total_target_types"] == 6

    def test_counts_error_and_warn_gaps(self):
        """error_gaps and warn_gaps count by severity field."""
        gaps = [
            {"severity": "error", "context": "sidebar", "action": "click"},
            {"severity": "error", "context": "page", "action": "drag"},
            {"severity": "warn", "context": "page", "action": "click", "target_type": "tab"},
            {"severity": "warn", "context": "table", "action": "click", "target_type": "icon"},
        ]
        stats = _compute_stats({}, gaps)
        assert stats["total_gaps"] == 4
        assert stats["error_gaps"] == 2
        assert stats["warn_gaps"] == 2

    def test_coverage_percentage_with_no_errors(self):
        """No error gaps → coverage 100%."""
        matrix = {"page": {"click": ["button", "link"]}}
        gaps = [
            {"severity": "warn", "context": "page", "action": "click", "target_type": "tab"},
        ]
        stats = _compute_stats(matrix, gaps)
        assert stats["coverage_percentage"] == 100.0

    def test_coverage_percentage_with_errors(self):
        """Error gaps reduce coverage percentage."""
        matrix = {
            "page": {
                "click": ["button", "link", "menu_item", "icon", "tab"],
            },
        }
        # 5 target_types, 2 error gaps → (1 - 2/5) * 100 = 60%
        gaps = [
            {"severity": "error", "context": "page", "action": "drag"},
            {"severity": "error", "context": "sidebar", "action": "click"},
        ]
        stats = _compute_stats(matrix, gaps)
        assert stats["coverage_percentage"] == 60.0

    def test_coverage_percentage_clamped_to_zero(self):
        """More errors than supported tuples → coverage clamped to 0%."""
        matrix = {"page": {"click": ["button"]}}
        gaps = [
            {"severity": "error", "context": "page", "action": "drag"},
            {"severity": "error", "context": "page", "action": "hover"},
            {"severity": "error", "context": "sidebar", "action": "click"},
        ]
        stats = _compute_stats(matrix, gaps)
        assert stats["coverage_percentage"] == 0.0

    def test_coverage_percentage_rounded_to_one_decimal(self):
        """Coverage percentage is rounded to 1 decimal place."""
        matrix = {
            "page": {"click": ["button", "link", "menu_item"]},
        }
        # 3 target_types, 1 error gap → (1 - 1/3) * 100 = 66.666... → 66.7
        gaps = [{"severity": "error", "context": "page", "action": "drag"}]
        stats = _compute_stats(matrix, gaps)
        assert stats["coverage_percentage"] == 66.7

    def test_handles_non_dict_matrix(self):
        """Non-dict matrix (e.g., list) → doesn't crash, returns defaults."""
        stats = _compute_stats(["not", "a", "dict"], [])
        assert stats["total_contexts"] == 0

    def test_handles_non_list_target_types(self):
        """Non-list target_types value → skipped gracefully."""
        matrix = {
            "page": {
                "click": "button",  # string, not list
                "navigate": ["menu_item"],
            },
        }
        stats = _compute_stats(matrix, [])
        # Only navigate has a list → 1 target_type
        assert stats["total_target_types"] == 1
        # Both actions counted
        assert stats["total_actions"] == 2

    def test_handles_non_list_gaps(self):
        """Non-list gaps (e.g., dict) → doesn't crash."""
        stats = _compute_stats({}, {"not": "a list"})
        assert stats["total_gaps"] == 0

    def test_handles_gaps_with_missing_severity(self):
        """Gaps without 'severity' field → not counted as error or warn."""
        gaps = [
            {"context": "page", "action": "click"},  # no severity
            {"severity": "error", "context": "page", "action": "drag"},
        ]
        stats = _compute_stats({}, gaps)
        assert stats["total_gaps"] == 2
        assert stats["error_gaps"] == 1
        assert stats["warn_gaps"] == 0


# ============================================================
# D. _discover_projects — project discovery
# ============================================================

class TestDiscoverProjects:
    """Verify _discover_projects finds projects with routing coverage data."""

    def test_returns_empty_list_for_missing_notes_dir(self, tmp_path):
        """Non-existent notes/ → empty list."""
        result = _discover_projects(tmp_path / "nonexistent")
        assert result == []

    def test_discovers_project_with_matrix_file(self, tmp_path):
        """Project with only routing_coverage_matrix.json → discovered."""
        proj_dir = tmp_path / "myproject" / "harness"
        proj_dir.mkdir(parents=True)
        (proj_dir / "routing_coverage_matrix.json").write_text("{}", encoding="utf-8")

        result = _discover_projects(tmp_path)
        assert result == ["myproject"]

    def test_discovers_project_with_gaps_file(self, tmp_path):
        """Project with only routing_coverage_gaps.json → discovered."""
        proj_dir = tmp_path / "myproject" / "harness"
        proj_dir.mkdir(parents=True)
        (proj_dir / "routing_coverage_gaps.json").write_text("[]", encoding="utf-8")

        result = _discover_projects(tmp_path)
        assert result == ["myproject"]

    def test_discovers_project_with_both_files(self, tmp_path):
        """Project with both files → discovered."""
        proj_dir = tmp_path / "myproject" / "harness"
        proj_dir.mkdir(parents=True)
        (proj_dir / "routing_coverage_matrix.json").write_text("{}", encoding="utf-8")
        (proj_dir / "routing_coverage_gaps.json").write_text("[]", encoding="utf-8")

        result = _discover_projects(tmp_path)
        assert result == ["myproject"]

    def test_skips_project_without_routing_files(self, tmp_path):
        """Project with other harness files but no routing coverage → skipped."""
        proj_dir = tmp_path / "myproject" / "harness"
        proj_dir.mkdir(parents=True)
        (proj_dir / "snapshot.json").write_text("{}", encoding="utf-8")
        (proj_dir / "element_registry.json").write_text("{}", encoding="utf-8")

        result = _discover_projects(tmp_path)
        assert result == []

    def test_discovers_multiple_projects_sorted(self, tmp_path):
        """Multiple projects → returned sorted alphabetically."""
        for proj in ["zebra", "alpha", "mid"]:
            proj_dir = tmp_path / proj / "harness"
            proj_dir.mkdir(parents=True)
            (proj_dir / "routing_coverage_matrix.json").write_text("{}", encoding="utf-8")

        result = _discover_projects(tmp_path)
        assert result == ["alpha", "mid", "zebra"]

    def test_skips_files_in_notes_root(self, tmp_path):
        """Files directly in notes/ (not dirs) → skipped."""
        (tmp_path / "stray.json").write_text("{}", encoding="utf-8")

        result = _discover_projects(tmp_path)
        assert result == []

    def test_skips_project_without_harness_subdir(self, tmp_path):
        """Project dir without harness/ subdir → skipped."""
        (tmp_path / "myproject").mkdir()
        (tmp_path / "myproject" / "routing_coverage_matrix.json").write_text(
            "{}", encoding="utf-8"
        )

        result = _discover_projects(tmp_path)
        assert result == []


# ============================================================
# E. build_routing_coverage_response — single project mode
# ============================================================

class TestBuildResponseSingleProject:
    """Verify the response payload for a single project."""

    def test_returns_dict_with_required_keys(self):
        """Response must contain all required top-level keys."""
        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=Path("/nonexistent"),
        ):
            result = build_routing_coverage_response(project="test_proj")
        for key in ("status", "project", "matrix", "gaps", "stats", "generated_at", "errors"):
            assert key in result, f"missing key: {key}"

    def test_status_is_partial_when_files_missing(self, tmp_path):
        """Missing files → status='partial'."""
        notes = tmp_path / "notes"
        notes.mkdir()
        (notes / "test_proj").mkdir()

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="test_proj")
        assert result["status"] == "partial"
        assert any("routing_coverage_matrix.json not found" in e for e in result["errors"])

    def test_status_is_ok_when_both_files_exist(self, tmp_path):
        """Both files present → status='ok'."""
        harness_dir = tmp_path / "notes" / "test_proj" / "harness"
        harness_dir.mkdir(parents=True)
        (harness_dir / "routing_coverage_matrix.json").write_text(
            json.dumps({"page": {"click": ["button"]}}), encoding="utf-8"
        )
        (harness_dir / "routing_coverage_gaps.json").write_text(
            json.dumps([]), encoding="utf-8"
        )

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="test_proj")
        assert result["status"] == "ok"
        assert result["errors"] == []

    def test_matrix_returned_from_file(self, tmp_path):
        """Matrix data is read from the JSON file."""
        matrix = {"page": {"click": ["button", "link"], "navigate": ["menu_item"]}}
        harness_dir = tmp_path / "notes" / "proj" / "harness"
        harness_dir.mkdir(parents=True)
        (harness_dir / "routing_coverage_matrix.json").write_text(
            json.dumps(matrix), encoding="utf-8"
        )
        (harness_dir / "routing_coverage_gaps.json").write_text("[]", encoding="utf-8")

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="proj")
        assert result["matrix"] == matrix

    def test_gaps_returned_from_file(self, tmp_path):
        """Gaps data is read from the JSON file."""
        gaps = [
            {"context": "page", "action": "drag", "target_type": "",
             "severity": "error", "extension_layer": 2},
        ]
        harness_dir = tmp_path / "notes" / "proj" / "harness"
        harness_dir.mkdir(parents=True)
        (harness_dir / "routing_coverage_matrix.json").write_text("{}", encoding="utf-8")
        (harness_dir / "routing_coverage_gaps.json").write_text(
            json.dumps(gaps), encoding="utf-8"
        )

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="proj")
        assert result["gaps"] == gaps

    def test_stats_computed_from_matrix_and_gaps(self, tmp_path):
        """Stats are computed from the loaded matrix and gaps."""
        matrix = {
            "page": {"click": ["button", "link", "menu_item"]},
            "modal": {"submit": []},
        }
        gaps = [
            {"severity": "error", "context": "page", "action": "drag"},
            {"severity": "warn", "context": "page", "action": "click", "target_type": "tab"},
        ]
        harness_dir = tmp_path / "notes" / "proj" / "harness"
        harness_dir.mkdir(parents=True)
        (harness_dir / "routing_coverage_matrix.json").write_text(
            json.dumps(matrix), encoding="utf-8"
        )
        (harness_dir / "routing_coverage_gaps.json").write_text(
            json.dumps(gaps), encoding="utf-8"
        )

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="proj")
        assert result["stats"]["total_contexts"] == 2
        assert result["stats"]["total_actions"] == 2
        assert result["stats"]["total_target_types"] == 3
        assert result["stats"]["error_gaps"] == 1
        assert result["stats"]["warn_gaps"] == 1

    def test_generated_at_is_iso_string(self):
        """generated_at must be an ISO-formatted timestamp string."""
        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=Path("/nonexistent"),
        ):
            result = build_routing_coverage_response(project="proj")
        ts = result["generated_at"]
        assert isinstance(ts, str)
        assert "T" in ts

    def test_project_field_matches_input(self, tmp_path):
        """project field matches the requested project name."""
        notes = tmp_path / "notes"
        notes.mkdir()
        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="my_project")
        assert result["project"] == "my_project"

    def test_partial_when_matrix_missing_but_gaps_exist(self, tmp_path):
        """Matrix missing but gaps present → status='partial', gaps returned."""
        harness_dir = tmp_path / "notes" / "proj" / "harness"
        harness_dir.mkdir(parents=True)
        (harness_dir / "routing_coverage_gaps.json").write_text(
            json.dumps([{"severity": "error"}]), encoding="utf-8"
        )

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="proj")
        assert result["status"] == "partial"
        assert result["matrix"] == {}
        assert len(result["gaps"]) == 1
        assert any("routing_coverage_matrix.json not found" in e for e in result["errors"])

    def test_partial_when_gaps_missing_but_matrix_exists(self, tmp_path):
        """Matrix present but gaps missing → status='partial', matrix returned."""
        harness_dir = tmp_path / "notes" / "proj" / "harness"
        harness_dir.mkdir(parents=True)
        (harness_dir / "routing_coverage_matrix.json").write_text(
            json.dumps({"page": {"click": ["button"]}}), encoding="utf-8"
        )

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="proj")
        assert result["status"] == "partial"
        assert result["matrix"] != {}
        assert result["gaps"] == []
        assert any("routing_coverage_gaps.json not found" in e for e in result["errors"])

    def test_partial_when_matrix_invalid_json(self, tmp_path):
        """Invalid matrix JSON → status='partial'."""
        harness_dir = tmp_path / "notes" / "proj" / "harness"
        harness_dir.mkdir(parents=True)
        (harness_dir / "routing_coverage_matrix.json").write_text(
            "{invalid json", encoding="utf-8"
        )
        (harness_dir / "routing_coverage_gaps.json").write_text("[]", encoding="utf-8")

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response(project="proj")
        assert result["status"] == "partial"
        assert any("routing_coverage_matrix.json read failed" in e for e in result["errors"])


# ============================================================
# F. build_routing_coverage_response — multi-project mode
# ============================================================

class TestBuildResponseMultiProject:
    """Verify the response payload when no project is specified."""

    def test_returns_dict_with_projects_key(self):
        """Multi-project response must have 'projects' key."""
        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=Path("/nonexistent"),
        ):
            result = build_routing_coverage_response()
        assert "projects" in result
        assert isinstance(result["projects"], dict)

    def test_project_is_none_in_multi_mode(self):
        """project field must be None in multi-project mode."""
        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=Path("/nonexistent"),
        ):
            result = build_routing_coverage_response()
        assert result["project"] is None

    def test_returns_partial_when_no_projects_found(self, tmp_path):
        """No projects with routing data → status='partial' with error."""
        notes = tmp_path / "notes"
        notes.mkdir()

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response()
        assert result["status"] == "partial"
        assert any("No projects with routing coverage data" in e for e in result["errors"])
        assert result["projects"] == {}

    def test_discovers_and_returns_multiple_projects(self, tmp_path):
        """Multiple projects with routing files → all returned."""
        notes = tmp_path / "notes"
        for proj in ["alpha", "beta"]:
            harness_dir = notes / proj / "harness"
            harness_dir.mkdir(parents=True)
            (harness_dir / "routing_coverage_matrix.json").write_text(
                json.dumps({"page": {"click": ["button"]}}), encoding="utf-8"
            )
            (harness_dir / "routing_coverage_gaps.json").write_text("[]", encoding="utf-8")

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response()
        assert "alpha" in result["projects"]
        assert "beta" in result["projects"]
        assert result["projects"]["alpha"]["status"] == "ok"
        assert result["projects"]["beta"]["status"] == "ok"

    def test_partial_when_one_project_has_missing_files(self, tmp_path):
        """One project with missing files → overall status='partial'."""
        notes = tmp_path / "notes"

        # alpha: complete
        h1 = notes / "alpha" / "harness"
        h1.mkdir(parents=True)
        (h1 / "routing_coverage_matrix.json").write_text("{}", encoding="utf-8")
        (h1 / "routing_coverage_gaps.json").write_text("[]", encoding="utf-8")

        # beta: missing gaps file
        h2 = notes / "beta" / "harness"
        h2.mkdir(parents=True)
        (h2 / "routing_coverage_matrix.json").write_text("{}", encoding="utf-8")

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response()
        assert result["status"] == "partial"
        assert result["projects"]["alpha"]["status"] == "ok"
        assert result["projects"]["beta"]["status"] == "partial"

    def test_each_project_has_full_structure(self, tmp_path):
        """Each project in multi-mode has all required keys."""
        notes = tmp_path / "notes"
        harness_dir = notes / "alpha" / "harness"
        harness_dir.mkdir(parents=True)
        (harness_dir / "routing_coverage_matrix.json").write_text(
            json.dumps({"page": {"click": ["button"]}}), encoding="utf-8"
        )
        (harness_dir / "routing_coverage_gaps.json").write_text("[]", encoding="utf-8")

        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = build_routing_coverage_response()
        proj_data = result["projects"]["alpha"]
        for key in ("status", "project", "matrix", "gaps", "stats", "generated_at", "errors"):
            assert key in proj_data, f"project data missing key: {key}"

    def test_generated_at_in_multi_mode(self):
        """Multi-project response has its own generated_at."""
        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=Path("/nonexistent"),
        ):
            result = build_routing_coverage_response()
        assert "generated_at" in result
        assert isinstance(result["generated_at"], str)
        assert "T" in result["generated_at"]


# ============================================================
# G. _build_single_project_response — internal helper
# ============================================================

class TestBuildSingleProjectResponse:
    """Verify the internal _build_single_project_response helper."""

    def test_returns_correct_project_name(self, tmp_path):
        """project field in response matches input."""
        notes = tmp_path / "notes"
        notes.mkdir()
        with patch(
            "src.mcp_server.routing_coverage.api._repo_root",
            return_value=tmp_path,
        ):
            result = _build_single_project_response(notes, "myproj")
        assert result["project"] == "myproj"

    def test_returns_empty_matrix_when_missing(self, tmp_path):
        """Missing matrix file → matrix={}, status='partial'."""
        notes = tmp_path / "notes"
        notes.mkdir()
        result = _build_single_project_response(notes, "proj")
        assert result["matrix"] == {}
        assert result["status"] == "partial"

    def test_returns_empty_gaps_when_missing(self, tmp_path):
        """Missing gaps file → gaps=[], status='partial'."""
        notes = tmp_path / "notes"
        notes.mkdir()
        result = _build_single_project_response(notes, "proj")
        assert result["gaps"] == []
        assert result["status"] == "partial"

    def test_stats_computed_even_when_partial(self, tmp_path):
        """Stats are computed (zeros) even when files are missing."""
        notes = tmp_path / "notes"
        notes.mkdir()
        result = _build_single_project_response(notes, "proj")
        assert result["stats"]["total_contexts"] == 0
        assert result["stats"]["coverage_percentage"] == 100.0


# ============================================================
# H. End-to-end with real harness output (if present)
# ============================================================

class TestEndToEndWithRealData:
    """Verify the response against real routing coverage files.

    These tests only run when the harness pipeline has been run with the
    new routing coverage audit (Stage 6 Step 6a-pre).
    """

    @pytest.fixture(autouse=True)
    def _check_real_data_exists(self):
        """Skip if no real routing coverage files exist."""
        root = _repo_root()
        notes = root / "notes"
        if not notes.exists():
            pytest.skip("notes/ directory not found")
        # Check if any project has routing coverage files
        found = False
        for proj_dir in notes.iterdir():
            if not proj_dir.is_dir():
                continue
            harness = proj_dir / "harness"
            if harness.is_dir():
                if (harness / "routing_coverage_matrix.json").exists():
                    found = True
                    break
        if not found:
            pytest.skip("No routing_coverage_matrix.json found (run harness pipeline first)")

    def test_real_response_has_projects(self):
        """Multi-project response has at least one project."""
        result = build_routing_coverage_response()
        assert len(result["projects"]) > 0

    def test_real_project_has_matrix(self):
        """Each real project has a non-empty matrix."""
        result = build_routing_coverage_response()
        for proj_name, proj_data in result["projects"].items():
            if proj_data["status"] == "ok":
                assert proj_data["matrix"] != {}, (
                    f"project {proj_name} has ok status but empty matrix"
                )

    def test_real_matrix_has_known_contexts(self):
        """Real matrix contains at least one of page/modal/table/form."""
        result = build_routing_coverage_response()
        known_contexts = {"page", "modal", "table", "form"}
        for proj_name, proj_data in result["projects"].items():
            if proj_data["status"] == "ok":
                matrix = proj_data["matrix"]
                found = any(ctx in matrix for ctx in known_contexts)
                assert found, (
                    f"project {proj_name} matrix has no known contexts: {list(matrix.keys())}"
                )

    def test_real_stats_are_consistent(self):
        """Stats are consistent with matrix and gaps data."""
        result = build_routing_coverage_response()
        for proj_name, proj_data in result["projects"].items():
            if proj_data["status"] != "ok":
                continue
            matrix = proj_data["matrix"]
            gaps = proj_data["gaps"]
            stats = proj_data["stats"]

            # total_contexts = len(matrix)
            assert stats["total_contexts"] == len(matrix)

            # total_gaps = len(gaps)
            assert stats["total_gaps"] == len(gaps)

            # error_gaps + warn_gaps <= total_gaps (some may have no severity)
            assert stats["error_gaps"] + stats["warn_gaps"] <= stats["total_gaps"]
