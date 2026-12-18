"""Unit tests for P-Fix-BrowserContention: Playwright trace recording.

Tests verify source code structure (without importing playwright_manager, which
has circular import issues when MCP server isn't running). We use AST/source
inspection + AppConfig env var test instead.

Covers:
1. AppConfig.TRACE_DIR reads from MCP_TRACE_DIR env var
2. playwright_manager.py source contains tracing.start / tracing.stop calls
3. playwright_manager.py source contains _trace_dir attribute
4. _destroy_session stops trace with path containing trace.zip
"""
import ast
import os
import sys
import unittest

_PROJECT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)


# Path to playwright_manager.py source
_PM_PATH = os.path.join(
    _PROJECT_ROOT, "src", "playwright_server", "playwright_manager.py"
)


def _load_pm_source() -> str:
    with open(_PM_PATH, "r", encoding="utf-8") as f:
        return f.read()


class TestAppConfigTraceDir(unittest.TestCase):
    """Test AppConfig.TRACE_DIR reads from env var."""

    def test_trace_dir_default_is_traces(self):
        """Default TRACE_DIR is 'traces' (not empty, so trace is enabled by default)."""
        os.environ.pop("MCP_TRACE_DIR", None)
        import importlib
        from src.config import app_config
        importlib.reload(app_config)
        self.assertEqual(app_config.AppConfig.TRACE_DIR, "traces")

    def test_trace_dir_reads_from_env(self):
        """When MCP_TRACE_DIR is set, TRACE_DIR should use that value."""
        os.environ["MCP_TRACE_DIR"] = "/custom/trace/path"
        import importlib
        from src.config import app_config
        importlib.reload(app_config)
        self.assertEqual(app_config.AppConfig.TRACE_DIR, "/custom/trace/path")
        # Cleanup
        os.environ.pop("MCP_TRACE_DIR", None)
        importlib.reload(app_config)


class TestPlaywrightManagerSourceStructure(unittest.TestCase):
    """Verify playwright_manager.py source contains trace-related code."""

    def setUp(self):
        self.source = _load_pm_source()
        self.tree = ast.parse(self.source)

    def test_source_has_trace_dir_branch(self):
        """_create_session should contain a TRACE_DIR branch that calls tracing.start."""
        # Find _create_session method body
        start_session_node = None
        for node in ast.walk(self.tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_create_session":
                start_session_node = node
                break
        self.assertIsNotNone(start_session_node, "_create_session method must exist")

        body_src = ast.get_source_segment(self.source, start_session_node)
        self.assertIn("TRACE_DIR", body_src,
                      "_create_session must reference TRACE_DIR config")
        self.assertIn("tracing.start", body_src,
                      "_create_session must call context.tracing.start")
        self.assertIn("screenshots=True", body_src,
                      "tracing.start must enable screenshots")
        self.assertIn("snapshots=True", body_src,
                      "tracing.start must enable snapshots")
        self.assertIn("sources=True", body_src,
                      "tracing.start must enable sources")
        self.assertIn("_trace_dir", body_src,
                      "_create_session must set _trace_dir on session")

    def test_source_has_debug_mode_gate(self):
        """_create_session must gate trace recording behind debug_mode=1."""
        start_session_node = None
        for node in ast.walk(self.tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_create_session":
                start_session_node = node
                break
        body_src = ast.get_source_segment(self.source, start_session_node)
        # Must check debug_mode == 1 before enabling trace
        self.assertIn("debug_mode == 1", body_src,
                      "trace recording must be gated by debug_mode == 1")

    def test_source_has_destroy_session_trace_stop(self):
        """_destroy_session should call tracing.stop(path=...) when _trace_dir is set."""
        destroy_node = None
        for node in ast.walk(self.tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_destroy_session":
                destroy_node = node
                break
        self.assertIsNotNone(destroy_node, "_destroy_session method must exist")

        body_src = ast.get_source_segment(self.source, destroy_node)
        self.assertIn("_trace_dir", body_src,
                      "_destroy_session must check _trace_dir")
        self.assertIn("tracing.stop", body_src,
                      "_destroy_session must call tracing.stop")
        self.assertIn("trace.zip", body_src,
                      "tracing.stop path must end with trace.zip")

    def test_source_has_trace_dir_skipped_when_empty(self):
        """_create_session must skip trace when TRACE_DIR is empty (log 'skip trace')."""
        start_session_node = None
        for node in ast.walk(self.tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_create_session":
                start_session_node = node
                break
        body_src = ast.get_source_segment(self.source, start_session_node)
        self.assertIn("TRACE_DIR not configured", body_src,
                      "_create_session must log when TRACE_DIR is not configured")

    def test_source_has_trace_save_log(self):
        """_destroy_session must log trace saved path."""
        destroy_node = None
        for node in ast.walk(self.tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_destroy_session":
                destroy_node = node
                break
        body_src = ast.get_source_segment(self.source, destroy_node)
        self.assertIn("Trace saved", body_src,
                      "_destroy_session must log 'Trace saved' message")

    def test_source_has_trace_non_fatal_warning(self):
        """_destroy_session must warn non-fatally when trace stop fails."""
        destroy_node = None
        for node in ast.walk(self.tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_destroy_session":
                destroy_node = node
                break
        body_src = ast.get_source_segment(self.source, destroy_node)
        self.assertIn("non-fatal", body_src,
                      "_destroy_session must mark trace stop failure as non-fatal")


class TestAppConfigSourceStructure(unittest.TestCase):
    """Verify AppConfig has TRACE_DIR attribute."""

    def test_app_config_has_trace_dir(self):
        """AppConfig must define TRACE_DIR class attribute."""
        from src.config.app_config import AppConfig
        self.assertTrue(hasattr(AppConfig, "TRACE_DIR"),
                        "AppConfig must have TRACE_DIR attribute")

    def test_app_config_trace_dir_comment(self):
        """AppConfig.TRACE_DIR must be documented."""
        app_config_path = os.path.join(
            _PROJECT_ROOT, "src", "config", "app_config.py"
        )
        with open(app_config_path, "r", encoding="utf-8") as f:
            source = f.read()
        # Should reference MCP_TRACE_DIR env var
        self.assertIn("MCP_TRACE_DIR", source,
                      "AppConfig must read MCP_TRACE_DIR env var")
        # Should have a comment explaining the purpose
        self.assertIn("trace", source.lower(),
                      "AppConfig should have a comment explaining TRACE_DIR purpose")


if __name__ == "__main__":
    unittest.main()
