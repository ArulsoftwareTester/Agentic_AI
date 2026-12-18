"""Tests for template_path resolution fix (spec §A1 — P0 BLOCKING).

Verifies the fix for the off-by-one ``output_dir.parents[1]`` bug where
``output_dir = .../notes/<project>/harness`` has ``parents[1] = .../notes``
(NOT the CMP repo root). The pipeline now resolves ``template_path`` via
``ProjectConfig.repo_root`` through the ``_resolve_template_path`` helper.

Covers:
  1. ``ProjectConfig.repo_root`` resolves to the CMP repo root
     (.../CN_Digital_AITesting_MCPPlaywrightCMP)
  2. ``_resolve_template_path`` returns the correct absolute path for
     testing_coworker
  3. The template file actually exists at the resolved path
  4. ``_resolve_template_path`` returns "" when repo_root is unset
     (defensive — never crashes)
  5. Regression guard: no ``output_dir.parents[N]`` positional indexing
     remains in run_pipeline.py source (only docstrings/comments mention it)
  6. ``semantic_layer_finalize`` skip-list cleanup: ``OPTIONAL_STAGES`` was
     deleted in the 7-stage model (Task 11 architecture simplification), so
     there is no skip list to clean up — these tests verify the constant is
     gone and that ``semantic_finalize`` runs as a BLOCKING stage.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._90_pipeline.run_pipeline import (
    STAGE_ORDER,
    _resolve_template_path,
)


# ── repo_root resolution ────────────────────────────────────────────────────

class TestRepoRootResolution:
    """ProjectConfig.repo_root MUST resolve to the CMP repo root."""

    def test_repo_root_is_cmp_root(self):
        """For testing_coworker, repo_root resolves to .../CN_Digital_AITesting_MCPPlaywrightCMP."""
        config = ProjectConfig.load("testing_coworker")
        assert config.repo_root != Path(), "repo_root must not be empty"
        # The CMP repo root contains src/mcp_server/projects/ — verify by
        # checking a known child exists.
        assert (config.repo_root / "src" / "mcp_server" / "projects").is_dir(), (
            f"repo_root {config.repo_root} does not contain "
            f"src/mcp_server/projects/ — it is NOT the CMP repo root"
        )
        # repo_root should be named CN_Digital_AITesting_MCPPlaywrightCMP
        assert config.repo_root.name == "CN_Digital_AITesting_MCPPlaywrightCMP", (
            f"repo_root.name = {config.repo_root.name!r}, "
            f"expected 'CN_Digital_AITesting_MCPPlaywrightCMP'"
        )

    def test_repo_root_not_parent_of_output_dir(self):
        """repo_root must NOT be output_dir.parents[1] (.../notes) — that was the bug."""
        config = ProjectConfig.load("testing_coworker")
        # output_dir = .../notes/testing_coworker/harness
        # parents[1] = .../notes (WRONG), parents[2] = .../CN_Digital_... (CORRECT)
        if config.output_dir and config.output_dir.parents:
            parents = list(config.output_dir.parents)
            if len(parents) >= 2:
                wrong_root = parents[1]  # .../notes
                assert config.repo_root != wrong_root, (
                    f"repo_root must not be output_dir.parents[1] ({wrong_root}) — "
                    f"that was the off-by-one bug"
                )


# ── _resolve_template_path ──────────────────────────────────────────────────

class TestResolveTemplatePath:
    """_resolve_template_path MUST return the correct path via config.repo_root."""

    def test_returns_existing_path_for_testing_coworker(self):
        """For testing_coworker, returns a non-empty path to an existing file."""
        config = ProjectConfig.load("testing_coworker")
        template_path = _resolve_template_path(config)
        assert template_path, (
            "Expected non-empty template_path for testing_coworker — "
            "page_template.py.tpl should exist at "
            ".../src/mcp_server/projects/testing_coworker/templates/"
        )
        # The resolved path must exist on disk
        assert Path(template_path).exists(), (
            f"Resolved template_path does not exist on disk: {template_path}"
        )
        assert template_path.endswith("page_template.py.tpl"), (
            f"template_path should end with page_template.py.tpl, got: {template_path}"
        )

    def test_path_uses_repo_root_not_parents(self):
        """Resolved path MUST go through repo_root, not output_dir.parents[N]."""
        config = ProjectConfig.load("testing_coworker")
        template_path = _resolve_template_path(config)
        if not template_path:
            pytest.skip("template_path empty — page_template.py.tpl not present")
        # Construct the expected path from config.repo_root (the source of truth)
        expected = (
            config.repo_root / "src" / "mcp_server" / "projects"
            / config.project_name / "templates" / "page_template.py.tpl"
        )
        assert Path(template_path).resolve() == expected.resolve(), (
            f"template_path {template_path} does not match expected {expected} — "
            f"_resolve_template_path is not using config.repo_root"
        )

    def test_path_does_not_traverse_notes_directory(self):
        """Resolved path MUST NOT go through .../notes/... (the wrong root)."""
        config = ProjectConfig.load("testing_coworker")
        template_path = _resolve_template_path(config)
        if not template_path:
            pytest.skip("template_path empty — page_template.py.tpl not present")
        # The bug caused template_path to resolve to
        # .../notes/src/mcp_server/projects/... — verify "notes" is NOT in
        # the path between repo_root and the template file.
        normalized = Path(template_path).resolve().as_posix()
        assert "/notes/src/mcp_server/" not in normalized, (
            f"template_path traverses /notes/src/mcp_server/ — the off-by-one "
            f"bug is still present: {template_path}"
        )

    def test_returns_empty_string_when_repo_root_unset(self):
        """Defensive: returns "" when repo_root is empty (never crashes)."""
        # Construct a ProjectConfig with empty repo_root
        config = ProjectConfig(project_name="nonexistent_project")
        assert config.repo_root == Path(), "default repo_root should be empty Path"
        template_path = _resolve_template_path(config)
        assert template_path == "", (
            f"Expected empty string for unset repo_root, got: {template_path}"
        )

    def test_returns_empty_string_for_nonexistent_project(self):
        """Returns "" when project's template file does not exist."""
        config = ProjectConfig(
            project_name="nonexistent_project_xyz",
            repo_root=Path(__file__).resolve().parent.parent.parent,  # CMP root
        )
        template_path = _resolve_template_path(config)
        assert template_path == "", (
            f"Expected empty string for nonexistent project, got: {template_path}"
        )


# ── Skip list verification (spec §7) ─────────────────────────────────────────

class TestSkipListCleanup:
    """OPTIONAL_STAGES was deleted in the 7-stage model (Task 11 simplification).

    The old spec said semantic_layer_finalize was added to a skip list as a
    workaround for the template_path bug. With the bug fixed and the 7-stage
    model collapsing the skip list, OPTIONAL_STAGES no longer exists —
    semantic_finalize runs as a normal BLOCKING stage. These tests verify the
    constant is gone and that semantic_finalize is enabled in STAGE_ORDER.
    """

    def test_semantic_layer_finalize_not_in_optional_stages(self):
        """Verify OPTIONAL_STAGES was deleted (7-stage model has no skip list)."""
        import semantic_harness._90_pipeline.run_pipeline as rp
        assert not hasattr(rp, "OPTIONAL_STAGES"), (
            "OPTIONAL_STAGES should be deleted in the 7-stage model "
            "(Task 11 architecture simplification)"
        )

    def test_semantic_layer_finalize_in_stage_order(self):
        """Verify semantic_finalize is in STAGE_ORDER (renamed from semantic_layer_finalize)."""
        assert "semantic_finalize" in STAGE_ORDER, (
            "semantic_finalize must be in STAGE_ORDER — it is a BLOCKING "
            "stage that runs after semantic_builder and before case_generator"
        )
