"""Test encode_custom_code function and the full encoding pipeline.

Tests:
1. encode_custom_code returns valid base64
2. Decoded code compiles successfully
3. Template structure is correct (has __exec__, try/except, return)
4. Timeout placeholders are replaced with actual values
5. All tool sample_codes can be encoded without errors
"""
import base64
import json
import re
import ast
from typing import List, Dict, Any
from pathlib import Path

import pytest

from tests.conftest import extract_sample_codes_with_re, get_all_tool_files, simulate_encode_custom_code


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


@pytest.fixture(scope="class")
def all_sample_codes():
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


class TestEncodeCustomCode:
    """Test the encode_custom_code function directly."""

    def test_encode_returns_valid_base64(self):
        """Test that encode_custom_code returns a valid base64 string."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'await page.goto("https://example.com")'
        encoded = encode_custom_code(custom_code)

        # Should be a string
        assert isinstance(encoded, str)
        # Should be valid base64 (decodable)
        decoded = base64.b64decode(encoded)
        assert isinstance(decoded, bytes)

    def test_decoded_code_compiles(self):
        """Test that the decoded code is valid Python that compiles."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'await page.goto("https://example.com")'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        # Should compile without syntax errors
        ast.parse(decoded)

    def test_template_has_exec_function(self):
        """Test that the encoded code contains __exec__ function."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'x = 1'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert 'async def __exec__' in decoded
        assert '__exec__' in decoded

    def test_template_has_try_except(self):
        """Test that the encoded code has try/except block."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'x = 1'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert 'try:' in decoded
        assert 'except Exception as e:' in decoded

    def test_template_has_return_passed(self):
        """Test that the encoded code has return json.dumps passed."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'x = 1'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert 'return json.dumps({"status": "passed"})' in decoded

    def test_template_has_return_failed(self):
        """Test that the encoded code has return json.dumps failed in except."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'x = 1'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert 'return json.dumps({"status": "failed", "error": str(e)})' in decoded

    def test_custom_code_embedded(self):
        """Test that the custom code is embedded in the template."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'await page.click("#button")'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert 'await page.click("#button")' in decoded

    def test_timeout_placeholders_replaced(self):
        """Test that {FAST_TIMEOUT}, {LOAD_TIMEOUT}, {NAV_TIMEOUT} are replaced."""
        from src.mcp_server.nl_tools_registry import encode_custom_code, FAST_TIMEOUT

        custom_code = 'await page.wait_for_timeout({FAST_TIMEOUT})'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        # Placeholders should be replaced with actual values
        assert '{FAST_TIMEOUT}' not in decoded
        assert str(FAST_TIMEOUT) in decoded

    def test_empty_custom_code(self):
        """Test that empty custom code still produces valid output."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = ''
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        # Should still compile
        ast.parse(decoded)
        assert 'return json.dumps({"status": "passed"})' in decoded

    def test_code_with_return_overrides_template(self):
        """Test that a return in custom code overrides the template's passed return."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'return json.dumps({"status": "failed", "error": "custom error"})'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        # The custom return should be present
        assert 'return json.dumps({"status": "failed", "error": "custom error"})' in decoded
        # The template's passed return should also be present (but won't be reached)
        assert 'return json.dumps({"status": "passed"})' in decoded


class TestAllToolsEncode:
    """Test that all tool sample_codes can be encoded without errors."""

    def test_all_tools_encode_successfully(self, all_sample_codes):
        """Test that every tool's sample_code can be encoded and decoded."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        failed_tools = []
        for entry in all_sample_codes:
            tool_name = entry["tool_name"]
            raw_code = entry["raw_code"]
            context = entry["context"]

            # Apply placeholder replacements (simulate what the tool does)
            processed_code = apply_replacements(raw_code)

            try:
                encoded = encode_custom_code(processed_code)
                decoded = base64.b64decode(encoded).decode('utf-8')
                # Should compile
                ast.parse(decoded)
            except Exception as e:
                failed_tools.append(f"{tool_name} ({context}): {str(e)}")

        if failed_tools:
            pytest.fail(
                f"Failed to encode {len(failed_tools)} tools:\n" +
                "\n".join(f"  - {msg}" for msg in failed_tools)
            )

    def test_all_decoded_codes_have_exec_function(self, all_sample_codes):
        """Test that all decoded codes have __exec__ function."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        for entry in all_sample_codes:
            tool_name = entry["tool_name"]
            raw_code = entry["raw_code"]
            processed_code = apply_replacements(raw_code)

            encoded = encode_custom_code(processed_code)
            decoded = base64.b64decode(encoded).decode('utf-8')

            assert 'async def __exec__' in decoded, \
                f"Tool {tool_name}: decoded code missing __exec__ function"

    def test_all_decoded_codes_have_try_except(self, all_sample_codes):
        """Test that all decoded codes have try/except block."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        for entry in all_sample_codes:
            tool_name = entry["tool_name"]
            raw_code = entry["raw_code"]
            processed_code = apply_replacements(raw_code)

            encoded = encode_custom_code(processed_code)
            decoded = base64.b64decode(encoded).decode('utf-8')

            assert 'try:' in decoded, f"Tool {tool_name}: missing try block"
            assert 'except Exception as e:' in decoded, \
                f"Tool {tool_name}: missing except block"

    def test_all_timeout_placeholders_replaced_in_decoded(self, all_sample_codes):
        """Test that all timeout placeholders are replaced in decoded codes."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        for entry in all_sample_codes:
            tool_name = entry["tool_name"]
            raw_code = entry["raw_code"]
            processed_code = apply_replacements(raw_code)

            encoded = encode_custom_code(processed_code)
            decoded = base64.b64decode(encoded).decode('utf-8')

            # No raw placeholders should remain
            assert '{FAST_TIMEOUT}' not in decoded, \
                f"Tool {tool_name}: FAST_TIMEOUT not replaced"
            assert '{LOAD_TIMEOUT}' not in decoded, \
                f"Tool {tool_name}: LOAD_TIMEOUT not replaced"
            assert '{NAV_TIMEOUT}' not in decoded, \
                f"Tool {tool_name}: NAV_TIMEOUT not replaced"


class TestEncodingEdgeCases:
    """Test edge cases in encoding."""

    def test_code_with_unicode(self):
        """Test that unicode characters are preserved."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'await page.fill("input", "中文测试")'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert '中文测试' in decoded

    def test_code_with_braces(self):
        """Test that curly braces in code are preserved."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'result = {"key": "value"}'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert '{"key": "value"}' in decoded

    def test_code_with_newlines(self):
        """Test that newlines in code are preserved."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'x = 1\ny = 2\nz = x + y'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert 'x = 1' in decoded
        assert 'y = 2' in decoded
        assert 'z = x + y' in decoded

    def test_code_with_triple_quotes(self):
        """Test that triple quotes in code are preserved."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        custom_code = 'text = """hello world"""'
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')

        assert '"""hello world"""' in decoded
