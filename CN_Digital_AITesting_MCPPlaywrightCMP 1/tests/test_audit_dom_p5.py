"""
Unit tests for P5 — audit_dom scan_engine integration & fallback.
"""
import sys
import os
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch, AsyncMock

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


class TestScanEngineToggle:
    """Test SCAN_ENGINE_ENABLED environment variable toggle."""

    @pytest.fixture(autouse=True)
    def _clear_env(self):
        """Auto-clear SCAN_ENGINE_ENABLED before each test to avoid module state leak."""
        os.environ.pop("SCAN_ENGINE_ENABLED", None)
        yield
        os.environ.pop("SCAN_ENGINE_ENABLED", None)

    def test_default_disabled(self):
        """SCAN_ENGINE_ENABLED should default to False when env not set."""
        # .env file may set SCAN_ENGINE_ENABLED=1; patch.dict overrides all sources
        import importlib
        with patch.dict(os.environ, {"SCAN_ENGINE_ENABLED": "0"}, clear=False):
            from src.config import app_config
            importlib.reload(app_config)
            import src.mcp_server.playwright_tools as pt
            importlib.reload(pt)
            assert pt.SCAN_ENGINE_ENABLED is False

    def test_enabled_when_env_set(self):
        """SCAN_ENGINE_ENABLED should be True when env var is '1'."""
        with patch.dict(os.environ, {"SCAN_ENGINE_ENABLED": "1"}):
            import importlib
            from src.config import app_config
            importlib.reload(app_config)
            import src.mcp_server.playwright_tools as pt
            importlib.reload(pt)
            assert pt.SCAN_ENGINE_ENABLED is True

    def test_disabled_when_env_not_1(self):
        """SCAN_ENGINE_ENABLED should be False for any value other than true-ish."""
        # Note: "True" is treated as True because AppConfig does .lower() in ("true", "1", "yes")
        for val in ["0", "false", "no", "", "FALSE", "off"]:
            with patch.dict(os.environ, {"SCAN_ENGINE_ENABLED": val}):
                import importlib
                from src.config import app_config
                importlib.reload(app_config)
                import src.mcp_server.playwright_tools as pt
                importlib.reload(pt)
                assert pt.SCAN_ENGINE_ENABLED is False, f"Failed for value: {val}"


class TestBuildInlineAuditJs:
    """Test _build_inline_audit_js fallback function."""

    def test_returns_non_empty_string(self):
        from src.mcp_server.playwright_tools import _build_inline_audit_js
        js = _build_inline_audit_js()
        assert isinstance(js, str)
        assert len(js) > 1000  # Should be substantial JS code

    def test_contains_audit_mode_placeholder(self):
        from src.mcp_server.playwright_tools import _build_inline_audit_js
        js = _build_inline_audit_js()
        assert "__AUDIT_MODE__" in js

    def test_contains_isvisible_function(self):
        from src.mcp_server.playwright_tools import _build_inline_audit_js
        js = _build_inline_audit_js()
        assert "isVisible" in js

    def test_contains_selector_counts(self):
        from src.mcp_server.playwright_tools import _build_inline_audit_js
        js = _build_inline_audit_js()
        assert "el-select" in js
        assert "ant-select" in js
        assert "el-table" in js

    def test_contains_iframe_scan(self):
        from src.mcp_server.playwright_tools import _build_inline_audit_js
        js = _build_inline_audit_js()
        assert "iframe" in js.lower()

    def test_starts_with_iife(self):
        """JS should start with () => { (arrow function IIFE)."""
        from src.mcp_server.playwright_tools import _build_inline_audit_js
        js = _build_inline_audit_js()
        assert js.startswith("() => {")

    def test_ends_with_closing_brace(self):
        from src.mcp_server.playwright_tools import _build_inline_audit_js
        js = _build_inline_audit_js()
        assert js.rstrip().endswith("}")

    def test_replace_audit_mode_works(self):
        """Test that __AUDIT_MODE__ placeholder can be replaced."""
        from src.mcp_server.playwright_tools import _build_inline_audit_js
        js = _build_inline_audit_js()
        replaced = js.replace("__AUDIT_MODE__", "summary")
        assert "__AUDIT_MODE__" not in replaced
        assert "summary" in replaced


class TestAuditDomFallback:
    """Test audit_dom falls back to inline JS when scan_engine disabled."""

    @pytest.mark.asyncio
    async def test_audit_dom_uses_inline_when_disabled(self):
        """When SCAN_ENGINE_ENABLED=False, should use _build_inline_audit_js."""
        import src.mcp_server.playwright_tools as pt

        # Ensure disabled
        with patch.object(pt, 'SCAN_ENGINE_ENABLED', False):
            with patch.object(pt, '_build_inline_audit_js', return_value='inline_js') as mock_inline:
                with patch.object(pt, 'encode_custom_code', return_value='encoded'):
                    with patch.object(pt, 'base64') as mock_b64:
                        mock_b64.b64decode.return_value.decode.return_value = 'full_code'
                        mock_controller = MagicMock()
                        mock_controller.execute_script = AsyncMock(return_value={'status': 'passed'})
                        with patch.object(pt, 'playwright_controller', mock_controller):
                            # Call audit_dom
                            result = await pt.audit_dom('browser1', runGuid='test')
                            # Verify _build_inline_audit_js was called
                            mock_inline.assert_called_once()

    @pytest.mark.asyncio
    async def test_audit_dom_uses_scan_engine_when_enabled(self):
        """When SCAN_ENGINE_ENABLED=True, should use scan_engine."""
        import src.mcp_server.playwright_tools as pt

        with patch.object(pt, 'SCAN_ENGINE_ENABLED', True):
            with patch.object(pt, '_build_inline_audit_js') as mock_inline:
                # Mock scan_engine imports
                mock_engine = MagicMock()
                mock_engine.generate_scan_js.return_value = '// scan js'
                with patch('src.mcp_server.scan_engine.ScanEngine', return_value=mock_engine):
                    with patch('src.mcp_server.config_loader.detect_project', return_value='default'):
                        with patch.object(pt, 'playwright_controller') as mock_controller:
                            mock_controller._get_page = AsyncMock(return_value=None)
                            with patch.object(pt, 'encode_custom_code', return_value='encoded'):
                                with patch.object(pt, 'base64') as mock_b64:
                                    mock_b64.b64decode.return_value.decode.return_value = 'full_code'
                                    mock_controller.execute_script = AsyncMock(return_value={'status': 'passed'})
                                    # Call audit_dom
                                    result = await pt.audit_dom('browser1', runGuid='test')
                                    # Verify _build_inline_audit_js was NOT called
                                    mock_inline.assert_not_called()

    @pytest.mark.asyncio
    async def test_audit_dom_falls_back_on_scan_engine_error(self):
        """When scan_engine raises, should fall back to inline JS."""
        import src.mcp_server.playwright_tools as pt

        with patch.object(pt, 'SCAN_ENGINE_ENABLED', True):
            with patch.object(pt, '_build_inline_audit_js', return_value='inline_js') as mock_inline:
                # Mock scan_engine to raise
                with patch('src.mcp_server.scan_engine.ScanEngine', side_effect=Exception('scan failed')):
                    with patch('src.mcp_server.config_loader.detect_project', return_value='default'):
                        with patch.object(pt, 'playwright_controller') as mock_controller:
                            mock_controller._get_page = AsyncMock(return_value=None)
                            with patch.object(pt, 'encode_custom_code', return_value='encoded'):
                                with patch.object(pt, 'base64') as mock_b64:
                                    mock_b64.b64decode.return_value.decode.return_value = 'full_code'
                                    mock_controller.execute_script = AsyncMock(return_value={'status': 'passed'})
                                    # Call audit_dom
                                    result = await pt.audit_dom('browser1', runGuid='test')
                                    # Verify fallback was called
                                    mock_inline.assert_called_once()


class TestAuditDomErrorHandling:
    """Test audit_dom error handling."""

    @pytest.mark.asyncio
    async def test_empty_browser_id_returns_error(self):
        import src.mcp_server.playwright_tools as pt
        result = await pt.audit_dom('', runGuid='test')
        assert result['status'] == 'error'
        assert 'browser_id' in result['error']

    @pytest.mark.asyncio
    async def test_none_browser_id_returns_error(self):
        import src.mcp_server.playwright_tools as pt
        result = await pt.audit_dom(None, runGuid='test')
        assert result['status'] == 'error'

    @pytest.mark.asyncio
    async def test_execute_script_error_handled(self):
        """When execute_script raises, should return error status."""
        import src.mcp_server.playwright_tools as pt

        with patch.object(pt, 'SCAN_ENGINE_ENABLED', False):
            with patch.object(pt, '_build_inline_audit_js', return_value='js'):
                with patch.object(pt, 'encode_custom_code', return_value='encoded'):
                    with patch.object(pt, 'base64') as mock_b64:
                        mock_b64.b64decode.return_value.decode.return_value = 'full_code'
                        mock_controller = MagicMock()
                        mock_controller.execute_script = AsyncMock(side_effect=Exception('exec failed'))
                        with patch.object(pt, 'playwright_controller', mock_controller):
                            result = await pt.audit_dom('browser1', runGuid='test')
                            assert result['status'] == 'error'
                            assert 'exec failed' in result['error']
