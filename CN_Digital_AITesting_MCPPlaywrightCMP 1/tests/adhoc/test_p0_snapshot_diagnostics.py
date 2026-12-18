"""P0 unit tests for SnapshotLoader diagnostic logging in config_loader.py.

Task 1 (Phase 0): get_semantic_snapshot() previously returned {} silently
when files were missing or merge failed. This caused the CSS prefix to fall
back to .ant- for testing_coworker (which uses .ai-testing- prefix), leading
to "No row found" errors.

Fix: Added diagnostic logging at the END of the legacy yaml path:
  - WARNING + ERROR when result is empty or table.container is missing
  - INFO when result is valid, showing table.container and css_prefix

Test coverage:
  1. Empty gen+manual snapshots → WARNING + ERROR logged, result empty
  2. Valid snapshot with table.container → INFO logged with container+prefix
  3. Snapshot present but table.container missing → WARNING + ERROR
  4. Uses pytest caplog fixture
"""
import logging
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Make src/ importable when run from repo root
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.mcp_server import config_loader  # noqa: E402


class TestSnapshotLoaderDiagnostics:
    """Verify diagnostic logging in get_semantic_snapshot (legacy yaml path)."""

    def test_empty_snapshots_log_warning_and_error(self, caplog):
        """Empty gen + manual snapshots → WARNING + ERROR logged, result empty."""
        # gen_path.exists() -> False (no .gen.yaml discovered)
        # get_scan_profile -> empty semantic_snapshot (no .yaml override)
        # _fetch_semantic_snapshot_from_db -> None (DB miss, falls back to yaml)
        with patch.object(Path, "exists", return_value=False), \
             patch.object(config_loader, "_fetch_semantic_snapshot_from_db",
                          return_value=None), \
             patch.object(config_loader, "get_scan_profile",
                          return_value={"semantic_snapshot": {}}):
            caplog.set_level(logging.DEBUG, logger="src.mcp_server.config_loader")
            result = config_loader.get_semantic_snapshot(project="testing_coworker")

        assert result == {}

        warning_msgs = [r.message for r in caplog.records
                        if r.levelname == "WARNING"]
        error_msgs = [r.message for r in caplog.records
                      if r.levelname == "ERROR"]
        info_msgs = [r.message for r in caplog.records if r.levelname == "INFO"]

        # WARNING: snapshot EMPTY with diagnostic context (project + source + keys)
        assert any("[SnapshotLoader]" in m and "snapshot EMPTY" in m
                   for m in warning_msgs), \
            f"Expected snapshot EMPTY WARNING, got: {warning_msgs}"
        assert any("project=testing_coworker" in m for m in warning_msgs)
        # Task 9 changed the warning format: now includes "source=yaml" (DB
        # source label) instead of ".gen.yaml path=" (since DB is now the
        # primary source and .gen.yaml is only the fallback).
        assert any("source=yaml" in m for m in warning_msgs)
        assert any("merge result keys=[]" in m for m in warning_msgs)

        # ERROR: CSS prefix fall back to .ant- warning
        assert any("[SnapshotLoader]" in m and ".ant-" in m
                   for m in error_msgs), \
            f"Expected CSS prefix fallback ERROR, got: {error_msgs}"

        # No INFO logged on the empty path
        assert not any("[SnapshotLoader]" in m for m in info_msgs)

    def test_valid_snapshot_logs_info(self, caplog):
        """Valid snapshot with table.container → INFO logged with values."""
        gen_snapshot = {
            "semantic_snapshot": {
                "table": {"container": ".ai-testing-table"},
                "css_prefix": "ai-testing",
            }
        }
        # gen_path.exists() -> True; _load_yaml returns gen snapshot
        # get_scan_profile -> empty manual override (gen wins)
        # _fetch_semantic_snapshot_from_db -> None (DB miss, falls back to yaml)
        with patch.object(Path, "exists", return_value=True), \
             patch.object(config_loader, "_fetch_semantic_snapshot_from_db",
                          return_value=None), \
             patch.object(config_loader, "_load_yaml",
                          return_value=gen_snapshot), \
             patch.object(config_loader, "get_scan_profile",
                          return_value={"semantic_snapshot": {}}):
            caplog.set_level(logging.DEBUG, logger="src.mcp_server.config_loader")
            result = config_loader.get_semantic_snapshot(project="testing_coworker")

        assert result.get("table", {}).get("container") == ".ai-testing-table"
        assert result.get("css_prefix") == "ai-testing"

        info_msgs = [r.message for r in caplog.records if r.levelname == "INFO"]
        warning_msgs = [r.message for r in caplog.records
                        if r.levelname == "WARNING"]
        error_msgs = [r.message for r in caplog.records
                      if r.levelname == "ERROR"]

        # INFO: valid snapshot with container + prefix + project
        assert any("[SnapshotLoader]" in m
                   and "table.container=.ai-testing-table" in m
                   and "css_prefix=ai-testing" in m
                   and "project=testing_coworker" in m
                   for m in info_msgs), \
            f"Expected valid snapshot INFO, got: {info_msgs}"

        # No WARNING / ERROR logged on the valid path
        assert not any("[SnapshotLoader]" in m for m in warning_msgs)
        assert not any("[SnapshotLoader]" in m for m in error_msgs)

    def test_missing_table_container_logs_warning(self, caplog):
        """Snapshot present but table.container missing → WARNING + ERROR."""
        gen_snapshot = {
            "semantic_snapshot": {
                "css_prefix": "ai-testing",
                # NOTE: no table.container — harness gap
            }
        }
        with patch.object(Path, "exists", return_value=True), \
             patch.object(config_loader, "_fetch_semantic_snapshot_from_db",
                          return_value=None), \
             patch.object(config_loader, "_load_yaml",
                          return_value=gen_snapshot), \
             patch.object(config_loader, "get_scan_profile",
                          return_value={"semantic_snapshot": {}}):
            caplog.set_level(logging.DEBUG, logger="src.mcp_server.config_loader")
            result = config_loader.get_semantic_snapshot(project="testing_coworker")

        # table.container missing → treated as empty (triggers WARNING/ERROR)
        assert not result.get("table", {}).get("container", "")

        warning_msgs = [r.message for r in caplog.records
                        if r.levelname == "WARNING"]
        error_msgs = [r.message for r in caplog.records
                      if r.levelname == "ERROR"]

        assert any("snapshot EMPTY" in m for m in warning_msgs)
        assert any(".ant-" in m for m in error_msgs)
