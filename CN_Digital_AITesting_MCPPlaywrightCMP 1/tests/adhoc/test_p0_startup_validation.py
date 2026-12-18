"""P0 unit tests for _validate_snapshot_on_startup in nl_tools_registry.py.

Task 3 (Phase 0): Add startup snapshot validation. The first time
structured_intent_executor is called for a project, it validates that
get_semantic_snapshot(project) returns a non-empty snapshot with
table.container. If empty/missing, logs ERROR (so the root cause appears
BEFORE the "No row found" error in the executor). If valid, logs INFO.

Test coverage:
  1. Empty snapshot → ERROR logged with project name + path hint
  2. Snapshot present but table.container missing → ERROR logged
  3. Valid snapshot with table.container → INFO logged with value
  4. get_semantic_snapshot raises → ERROR logged (defensive, no crash)
  5. Validation runs only ONCE per project (second call doesn't log)
  6. Different projects validated independently
  7. Project added to _VALIDATED_PROJECTS after validation

Note: nl_tools_registry uses loguru (not standard logging), so we capture
logs via loguru_logger.add(buf, ...) instead of pytest caplog.
"""
import io
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from loguru import logger as loguru_logger

# Make src/ importable when run from repo root
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.mcp_server import config_loader  # noqa: E402
from src.mcp_server import nl_tools_registry  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_validated_projects():
    """Reset _VALIDATED_PROJECTS before each test so each starts fresh."""
    nl_tools_registry._VALIDATED_PROJECTS.clear()
    yield
    nl_tools_registry._VALIDATED_PROJECTS.clear()


@pytest.fixture
def capture_loguru_logs():
    """Capture loguru logs (INFO+) into a StringIO buffer.

    Each log line is formatted as "LEVEL|message" so tests can assert
    on both level and message content. Returns the buffer.
    """
    buf = io.StringIO()
    handler_id = loguru_logger.add(buf, level="INFO", format="{level}|{message}")
    yield buf
    loguru_logger.remove(handler_id)


# ============================================================
# Logging behavior: ERROR on empty/missing, INFO on valid
# ============================================================

class TestStartupValidationLogging:
    """Verify _validate_snapshot_on_startup logs ERROR/INFO correctly."""

    def test_empty_snapshot_logs_error(self, capture_loguru_logs):
        """Empty snapshot → ERROR logged with project name + path hint."""
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value={}):
            nl_tools_registry._validate_snapshot_on_startup("testing_coworker")

        log_text = capture_loguru_logs.getvalue()
        assert "ERROR|" in log_text
        assert "[StartupValidation]" in log_text
        assert "project=testing_coworker" in log_text
        assert "NO semantic_snapshot.table.container" in log_text
        assert "config/scan_profiles/testing_coworker.yaml" in log_text
        # No INFO logged on the empty path
        assert "snapshot OK" not in log_text

    def test_missing_table_container_logs_error(self, capture_loguru_logs):
        """Snapshot present but table.container missing → ERROR logged."""
        snapshot_no_table = {"css_prefix": "ai-testing"}  # no table.container
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value=snapshot_no_table):
            nl_tools_registry._validate_snapshot_on_startup("oneforma")

        log_text = capture_loguru_logs.getvalue()
        assert "ERROR|" in log_text
        assert "[StartupValidation]" in log_text
        assert "project=oneforma" in log_text
        assert "NO semantic_snapshot.table.container" in log_text

    def test_none_snapshot_logs_error(self, capture_loguru_logs):
        """get_semantic_snapshot returns None → ERROR logged (treated as empty)."""
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value=None):
            nl_tools_registry._validate_snapshot_on_startup("flow")

        log_text = capture_loguru_logs.getvalue()
        assert "ERROR|" in log_text
        assert "[StartupValidation]" in log_text
        assert "project=flow" in log_text
        assert "NO semantic_snapshot.table.container" in log_text

    def test_valid_snapshot_logs_info(self, capture_loguru_logs):
        """Valid snapshot with table.container → INFO logged with value."""
        snapshot_ok = {
            "table": {"container": ".ai-testing-table"},
            "css_prefix": "ai-testing",
        }
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value=snapshot_ok):
            nl_tools_registry._validate_snapshot_on_startup("testing_coworker")

        log_text = capture_loguru_logs.getvalue()
        assert "INFO|" in log_text
        assert "[StartupValidation]" in log_text
        assert "project=testing_coworker" in log_text
        assert "snapshot OK" in log_text
        assert "table.container=.ai-testing-table" in log_text
        # No ERROR logged on the valid path
        assert "ERROR|" not in log_text

    def test_get_semantic_snapshot_raises_logs_error(self, capture_loguru_logs):
        """get_semantic_snapshot raises → ERROR logged (defensive, no crash)."""
        with patch.object(config_loader, "get_semantic_snapshot",
                          side_effect=RuntimeError("yaml parse error")):
            # Must not raise
            nl_tools_registry._validate_snapshot_on_startup("flow")

        log_text = capture_loguru_logs.getvalue()
        assert "ERROR|" in log_text
        assert "[StartupValidation]" in log_text
        assert "project=flow" in log_text
        assert "get_semantic_snapshot raised" in log_text
        assert "RuntimeError" in log_text
        assert "yaml parse error" in log_text

    def test_non_blocking_on_empty_snapshot(self, capture_loguru_logs):
        """Validation must NOT raise on empty snapshot (non-blocking by design)."""
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value={}):
            # Should return None without raising
            result = nl_tools_registry._validate_snapshot_on_startup("ups")

        assert result is None
        # Project still added to validated set (don't re-validate on next call)
        assert "ups" in nl_tools_registry._VALIDATED_PROJECTS


# ============================================================
# Idempotency: validation runs only ONCE per project
# ============================================================

class TestStartupValidationOncePerProject:
    """Verify validation runs only ONCE per project per process lifetime."""

    def test_second_call_does_not_log(self, capture_loguru_logs):
        """Second call for same project → no additional log or snapshot fetch."""
        snapshot_ok = {"table": {"container": ".ant-table"}}
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value=snapshot_ok) as mock_get:
            nl_tools_registry._validate_snapshot_on_startup("oneforma")
            nl_tools_registry._validate_snapshot_on_startup("oneforma")
            nl_tools_registry._validate_snapshot_on_startup("oneforma")

        # get_semantic_snapshot should only be called ONCE (first call)
        assert mock_get.call_count == 1
        # Only one INFO log line for the first call
        info_lines = [
            line for line in capture_loguru_logs.getvalue().splitlines()
            if "INFO|" in line and "[StartupValidation]" in line
        ]
        assert len(info_lines) == 1

    def test_second_call_after_error_still_skipped(self, capture_loguru_logs):
        """Even if first call logged ERROR, second call is skipped (no retry)."""
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value={}) as mock_get:
            nl_tools_registry._validate_snapshot_on_startup("ups")
            nl_tools_registry._validate_snapshot_on_startup("ups")

        # Only one call despite ERROR — avoids log spam on every step
        assert mock_get.call_count == 1
        error_lines = [
            line for line in capture_loguru_logs.getvalue().splitlines()
            if "ERROR|" in line and "[StartupValidation]" in line
        ]
        assert len(error_lines) == 1

    def test_different_projects_validated_independently(self, capture_loguru_logs):
        """Different projects validated independently (no cross-project skip)."""
        snapshot_ok = {"table": {"container": ".ant-table"}}
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value=snapshot_ok) as mock_get:
            nl_tools_registry._validate_snapshot_on_startup("oneforma")
            nl_tools_registry._validate_snapshot_on_startup("flow")
            nl_tools_registry._validate_snapshot_on_startup("ups")

        # Each project should trigger one call
        assert mock_get.call_count == 3
        # Three INFO log lines (one per project)
        info_lines = [
            line for line in capture_loguru_logs.getvalue().splitlines()
            if "INFO|" in line and "[StartupValidation]" in line
        ]
        assert len(info_lines) == 3
        # Each project name appears in the log
        log_text = capture_loguru_logs.getvalue()
        assert "project=oneforma" in log_text
        assert "project=flow" in log_text
        assert "project=ups" in log_text

    def test_project_added_to_validated_set_on_success(self, capture_loguru_logs):
        """After successful validation, project is added to _VALIDATED_PROJECTS."""
        snapshot_ok = {"table": {"container": ".ant-table"}}
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value=snapshot_ok):
            nl_tools_registry._validate_snapshot_on_startup("ups")

        assert "ups" in nl_tools_registry._VALIDATED_PROJECTS

    def test_project_added_to_validated_set_on_error(self, capture_loguru_logs):
        """Even on ERROR path, project is added (don't retry on every step)."""
        with patch.object(config_loader, "get_semantic_snapshot",
                          return_value={}):
            nl_tools_registry._validate_snapshot_on_startup("ups")

        # Added BEFORE the snapshot check — so even on error, it's tracked
        assert "ups" in nl_tools_registry._VALIDATED_PROJECTS
