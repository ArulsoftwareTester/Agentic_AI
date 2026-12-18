"""Test MCP tool calls with mocking.

Tests:
1. Tool registration: all tools are registered correctly
2. Tool return structure: all tools return dict with type/name/mime_type/url
3. Tool parameter validation: tools accept correct parameters
4. End-to-end encoding pipeline: sample_code → encode → base64 → decode → compile

NOTE: These tests target the legacy multi-tool registration architecture where
each tool (fill_input, click_button, etc.) was a separate MCP tool.
The architecture has been refactored to a unified structured_intent_executor.
The entire module is skipped to avoid false failures.
"""
import base64
import json
import ast
import asyncio
from typing import Dict, Any, List, Callable
from unittest.mock import MagicMock, patch, AsyncMock

import pytest

pytestmark = pytest.mark.skip(reason="Legacy multi-tool tests — architecture now uses unified structured_intent_executor")

from tests.conftest import extract_sample_codes_with_re, get_all_tool_files


def apply_replacements(sample_code: str, replacements: Dict[str, str] = None) -> str:
    """Apply placeholder replacements to sample_code.

    Also handles f-string escape: {{ → { and }} → }
    """
    if replacements is None:
        replacements = {
            "{FAST_TIMEOUT}": "5000",
            "{LOAD_TIMEOUT}": "10000",
            "{NAV_TIMEOUT}": "15000",
        }
    for placeholder, value in replacements.items():
        sample_code = sample_code.replace(placeholder, value)
    # Handle f-string escape sequences ({{ → {, }} → })
    sample_code = sample_code.replace("{{", "{").replace("}}", "}")
    return sample_code


class MockMCP:
    """Mock FastMCP server to capture tool registrations."""

    def __init__(self):
        self.tools: Dict[str, Callable] = {}

    def tool(self):
        """Decorator that captures tool functions."""
        def decorator(func):
            self.tools[func.__name__] = func
            return func
        return decorator


# Actual registered tool names (verified from register_nl_tools)
EXPECTED_TOOLS = [
    "fill_input_by_label_or_placeholder",
    "select_option_from_dropdown_or_radio",
    "click_button_or_text_or_breadcrumb",
    "close_current_page",
    "navigate_hierarchical_menu",
    "table_navigation",
    "table_first_row_action_click",
    "click_icon_async",
    "keyboard_input_async",
    "upload_file",
    "check_option",
    "verify_time_correct",
    "verify_element_state",
    "verify_dropdown_options",
    "verify_value",
    "verify_first_row_column_value_correct",
]


class TestToolRegistration:
    """Test that all tools are registered correctly."""

    def test_all_tools_registered(self):
        """Test that register_nl_tools registers all expected tools."""
        from src.mcp_server.nl_tools_registry import register_nl_tools

        mock_mcp = MockMCP()
        register_nl_tools(mock_mcp)

        registered_tools = list(mock_mcp.tools.keys())
        for tool_name in EXPECTED_TOOLS:
            assert tool_name in mock_mcp.tools, \
                f"Tool '{tool_name}' not registered. Registered: {sorted(registered_tools)}"

    def test_all_tools_are_async(self):
        """Test that all registered tools are async functions."""
        from src.mcp_server.nl_tools_registry import register_nl_tools

        mock_mcp = MockMCP()
        register_nl_tools(mock_mcp)

        for tool_name, tool_func in mock_mcp.tools.items():
            assert asyncio.iscoroutinefunction(tool_func), \
                f"Tool '{tool_name}' is not an async function"

    def test_tool_count(self):
        """Test that the expected number of tools are registered."""
        from src.mcp_server.nl_tools_registry import register_nl_tools

        mock_mcp = MockMCP()
        register_nl_tools(mock_mcp)

        assert len(mock_mcp.tools) >= 16, \
            f"Expected at least 16 tools, got {len(mock_mcp.tools)}"


class TestToolReturnStructure:
    """Test that all tools return the expected structure."""

    @pytest.fixture
    def mock_mcp_with_tools(self):
        """Register tools with mocked _encode_and_upload."""
        from src.mcp_server.nl_tools_registry import register_nl_tools

        mock_mcp = MockMCP()
        register_nl_tools(mock_mcp)
        return mock_mcp

    def _call_tool(self, mock_mcp, tool_name, **kwargs):
        """Call a tool with mocked _encode_and_upload."""
        mock_result = {
            "type": "file",
            "name": "output.txt",
            "mime_type": "text/plain",
            "url": "http://mock-server/file/123"
        }
        tool = mock_mcp.tools[tool_name]
        with patch('src.mcp_server.nl_tools_registry._encode_and_upload', return_value=mock_result):
            return asyncio.get_event_loop().run_until_complete(tool(**kwargs))

    def test_fill_input_returns_dict(self, mock_mcp_with_tools):
        """Test fill_input_by_label_or_placeholder returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "fill_input_by_label_or_placeholder",
                                 identifier="test_label", value="test_value")

        assert isinstance(result, dict)
        assert result["type"] == "file"
        assert result["name"] == "output.txt"
        assert result["mime_type"] == "text/plain"
        assert "url" in result

    def test_select_option_returns_dict(self, mock_mcp_with_tools):
        """Test select_option_from_dropdown_or_radio returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "select_option_from_dropdown_or_radio",
                                 title="test_title", value="test_value")

        assert isinstance(result, dict)
        assert result["type"] == "file"

    def test_click_button_returns_dict(self, mock_mcp_with_tools):
        """Test click_button_or_text_or_breadcrumb returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "click_button_or_text_or_breadcrumb",
                                 context_text="test_context", button_text="test_button")

        assert isinstance(result, dict)
        assert result["type"] == "file"

    def test_close_current_page_returns_dict(self, mock_mcp_with_tools):
        """Test close_current_page returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "close_current_page")

        assert isinstance(result, dict)
        assert result["type"] == "file"

    def test_navigate_menu_returns_dict(self, mock_mcp_with_tools):
        """Test navigate_hierarchical_menu returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "navigate_hierarchical_menu",
                                 menu_path="Menu1->Menu2")

        assert isinstance(result, dict)
        assert result["type"] == "file"

    def test_verify_time_correct_returns_dict(self, mock_mcp_with_tools):
        """Test verify_time_correct returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "verify_time_correct",
                                 title="test_title", moment="now")

        assert isinstance(result, dict)
        assert result["type"] == "file"

    def test_verify_value_returns_dict(self, mock_mcp_with_tools):
        """Test verify_value returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "verify_value",
                                 title="test_title", value="test_value")

        assert isinstance(result, dict)
        assert result["type"] == "file"

    def test_verify_element_state_returns_dict(self, mock_mcp_with_tools):
        """Test verify_element_state returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "verify_element_state",
                                 title="test_title", check_type="visible", expected="true")

        assert isinstance(result, dict)
        assert result["type"] == "file"

    def test_verify_dropdown_options_returns_dict(self, mock_mcp_with_tools):
        """Test verify_dropdown_options returns correct structure."""
        result = self._call_tool(mock_mcp_with_tools, "verify_dropdown_options",
                                 title="test_title", option_list="opt1,opt2", check_type="selected")

        assert isinstance(result, dict)
        assert result["type"] == "file"


class TestToolParameterValidation:
    """Test that tools accept and handle parameters correctly."""

    @pytest.fixture
    def mock_mcp_with_tools(self):
        """Register tools with mocked _encode_and_upload."""
        from src.mcp_server.nl_tools_registry import register_nl_tools

        mock_mcp = MockMCP()
        register_nl_tools(mock_mcp)
        return mock_mcp

    def _call_tool(self, mock_mcp, tool_name, **kwargs):
        """Call a tool with mocked _encode_and_upload."""
        mock_result = {
            "type": "file",
            "name": "output.txt",
            "mime_type": "text/plain",
            "url": "http://mock-server/file/123"
        }
        tool = mock_mcp.tools[tool_name]
        with patch('src.mcp_server.nl_tools_registry._encode_and_upload', return_value=mock_result):
            return asyncio.get_event_loop().run_until_complete(tool(**kwargs))

    def test_fill_input_accepts_optional_value(self, mock_mcp_with_tools):
        """Test fill_input accepts optional value parameter."""
        result = self._call_tool(mock_mcp_with_tools, "fill_input_by_label_or_placeholder",
                                 identifier="test_label")
        assert isinstance(result, dict)

    def test_navigate_menu_accepts_arrow_separator(self, mock_mcp_with_tools):
        """Test navigate_hierarchical_menu accepts -> separator."""
        result = self._call_tool(mock_mcp_with_tools, "navigate_hierarchical_menu",
                                 menu_path="Menu1->Menu2->Menu3")
        assert isinstance(result, dict)

    def test_navigate_menu_accepts_comma_separator(self, mock_mcp_with_tools):
        """Test navigate_hierarchical_menu accepts comma separator."""
        result = self._call_tool(mock_mcp_with_tools, "navigate_hierarchical_menu",
                                 menu_path="Menu1,Menu2,Menu3")
        assert isinstance(result, dict)

    def test_verify_element_state_accepts_expected_param(self, mock_mcp_with_tools):
        """Test verify_element_state accepts expected parameter."""
        result = self._call_tool(mock_mcp_with_tools, "verify_element_state",
                                 title="test_title", check_type="exists", expected="true")
        assert isinstance(result, dict)


class TestEndToEndEncodingPipeline:
    """Test the full encoding pipeline from sample_code to executable code."""

    @pytest.fixture
    def all_sample_codes(self):
        """Extract all sample_code definitions from all tool files."""
        all_codes = []
        for file_path in get_all_tool_files():
            if not file_path.exists():
                continue
            codes = extract_sample_codes_with_re(file_path)
            for tool_name, raw_code, context, replace_calls in codes:
                all_codes.append({
                    "tool_name": tool_name,
                    "raw_code": raw_code,
                    "context": context,
                    "replace_calls": replace_calls,
                    "file": file_path.name,
                })
        return all_codes

    def test_all_tools_produce_compilable_code(self, all_sample_codes):
        """Test that all tools produce code that compiles after encoding."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        failed_tools = []
        for entry in all_sample_codes:
            tool_name = entry["tool_name"]
            raw_code = entry["raw_code"]
            context = entry["context"]

            # Apply placeholder replacements
            processed_code = apply_replacements(raw_code)

            try:
                # Encode
                encoded = encode_custom_code(processed_code)
                # Decode
                decoded = base64.b64decode(encoded).decode('utf-8')
                # Compile
                ast.parse(decoded)
            except Exception as e:
                failed_tools.append(f"{tool_name} ({context}): {str(e)}")

        if failed_tools:
            pytest.fail(
                f"Encoding pipeline failed for {len(failed_tools)} tools:\n" +
                "\n".join(f"  - {msg}" for msg in failed_tools)
            )

    def test_all_tools_have_exec_function_in_decoded(self, all_sample_codes):
        """Test that all decoded codes contain __exec__ function."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        for entry in all_sample_codes:
            tool_name = entry["tool_name"]
            raw_code = entry["raw_code"]
            processed_code = apply_replacements(raw_code)

            encoded = encode_custom_code(processed_code)
            decoded = base64.b64decode(encoded).decode('utf-8')

            assert 'async def __exec__' in decoded, \
                f"Tool {tool_name}: __exec__ function not found in decoded code"

    def test_all_tools_have_error_handling(self, all_sample_codes):
        """Test that all decoded codes have try/except error handling."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        for entry in all_sample_codes:
            tool_name = entry["tool_name"]
            raw_code = entry["raw_code"]
            processed_code = apply_replacements(raw_code)

            encoded = encode_custom_code(processed_code)
            decoded = base64.b64decode(encoded).decode('utf-8')

            assert 'try:' in decoded, f"Tool {tool_name}: missing try block"
            assert 'except Exception' in decoded, \
                f"Tool {tool_name}: missing except block"

    def test_all_tools_return_json_status(self, all_sample_codes):
        """Test that all decoded codes return json.dumps with status."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        for entry in all_sample_codes:
            tool_name = entry["tool_name"]
            raw_code = entry["raw_code"]
            processed_code = apply_replacements(raw_code)

            encoded = encode_custom_code(processed_code)
            decoded = base64.b64decode(encoded).decode('utf-8')

            # Template always has "passed" return
            assert 'json.dumps({"status": "passed"})' in decoded or \
                   'json.dumps({"status": "failed"' in decoded, \
                f"Tool {tool_name}: missing json.dumps status return"


class TestFlowToolRegistration:
    """Test Flow platform tool registration."""

    def test_flow_tools_registered(self):
        """Test that Flow platform tools are registered."""
        try:
            from src.mcp_server.flow_tools import register_flow_tools
            mock_mcp = MockMCP()
            register_flow_tools(mock_mcp)

            # Flow tools should include scroll_page and other Flow-specific tools
            assert len(mock_mcp.tools) > 0, "No Flow tools registered"

        except ImportError:
            pytest.skip("Flow tools not available")

    def test_flow_scroll_page_registered(self):
        """Test that scroll_page tool is registered in Flow tools."""
        try:
            from src.mcp_server.flow_tools import register_flow_tools
            mock_mcp = MockMCP()
            register_flow_tools(mock_mcp)

            # Check for scroll_page or similar scroll tool
            scroll_tools = [name for name in mock_mcp.tools if 'scroll' in name.lower()]
            assert len(scroll_tools) > 0, \
                f"No scroll tools found. Available: {list(mock_mcp.tools.keys())}"

        except ImportError:
            pytest.skip("Flow tools not available")


class TestOneFormaToolRegistration:
    """Test OneForma platform tool registration."""

    def test_oneforma_tools_registered(self):
        """Test that OneForma platform tools are registered."""
        try:
            from src.mcp_server.oneforma_tools import register_oneforma_tools
            mock_mcp = MockMCP()
            register_oneforma_tools(mock_mcp)

            assert len(mock_mcp.tools) > 0, "No OneForma tools registered"

        except ImportError:
            pytest.skip("OneForma tools not available")
