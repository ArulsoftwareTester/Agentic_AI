"""Test sample_code syntax correctness for all MCP tools.

This module tests that all sample_code definitions in the MCP tools
generate syntactically valid Python code after encode_custom_code processing.

Test strategy:
1. Extract all sample_code definitions from tool files using AST
2. Simulate placeholder replacements
3. Run encode_custom_code processing
4. Verify the generated code compiles without SyntaxError
5. Check for common issues (unmatched braces, invalid placeholders, etc.)
"""
import ast
import re
import pytest
from pathlib import Path
from typing import Dict, List
from tests.conftest import (
    extract_sample_codes_from_file,
    extract_sample_codes_with_re,
    simulate_encode_custom_code,
    get_all_tool_files,
    FAST_TIMEOUT,
    LOAD_TIMEOUT,
    NAV_TIMEOUT,
)


# Default test values for placeholder replacement
DEFAULT_REPLACEMENTS = {
    "{label_placeholder}": "test_label",
    "{value_placeholder}": "test_value",
    "{label}": "test_label",
    "{value}": "test_value",
    "{title}": "test_title",
    "{menu_path}": "RECRUITMENT,Jobs",
    "{iconName}": "edit",
    "{index}": "1",
    "{action_type}": "click",
    "{check_type}": "exists",
    "{expected}": "true",
    "{moment}": "now",
    "{context_text}": "context",
    "{button_text}": "submit",
    "{option_list}": "option1,option2",
    "{file_name}": "test.txt",
    "{column_name}": "Name",
    "{column_value}": "John",
    "{text_length}": "10",
    "{direction}": "down",
    "{timeline}": "2024-01-01",
    "{source_timeline}": "2024-01-01",
    "{modified_timeline}": "2024-01-02",
    "{message}": "test message",
    "{large_file}": "0",
}


def apply_replacements(sample_code: str, replacements: Dict[str, str]) -> str:
    """Apply placeholder replacements to sample_code.

    Also handles f-string escape: {{ → { and }} → }
    (f-string sample_codes have {{ }} which need to be converted to { } for valid Python)
    """
    for placeholder, value in replacements.items():
        sample_code = sample_code.replace(placeholder, value)
    # Handle f-string escape sequences ({{ → {, }} → })
    sample_code = sample_code.replace("{{", "{").replace("}}", "}")
    return sample_code


class TestSampleCodeSyntax:
    """Test that all sample_code definitions generate valid Python syntax."""

    @pytest.fixture(scope="class")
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

    def test_sample_codes_extracted(self, all_sample_codes):
        """Verify that we extracted at least some sample_codes."""
        assert len(all_sample_codes) > 0, "No sample_codes were extracted"

    @pytest.mark.parametrize("idx", range(100))  # Will be limited by actual count
    def test_individual_sample_code_compiles(self, all_sample_codes, idx):
        """Test that each sample_code compiles after processing."""
        if idx >= len(all_sample_codes):
            pytest.skip(f"Only {len(all_sample_codes)} sample_codes available")

        entry = all_sample_codes[idx]
        tool_name = entry["tool_name"]
        raw_code = entry["raw_code"]
        context = entry["context"]

        # Apply default replacements
        processed_code = apply_replacements(raw_code, DEFAULT_REPLACEMENTS)

        # Simulate encode_custom_code
        full_code = simulate_encode_custom_code(processed_code)

        # Try to compile
        try:
            compile(full_code, f'<{context}>', 'exec')
        except SyntaxError as e:
            pytest.fail(
                f"SyntaxError in {tool_name} ({context}):\n"
                f"  Error: {e.msg} (line {e.lineno})\n"
                f"  Line: {e.text}\n"
                f"  Full code first 20 lines:\n" +
                '\n'.join(f"  L{i+1}: {line}" for i, line in enumerate(full_code.split('\n')[:20]))
            )

    def test_no_unmatched_braces(self, all_sample_codes):
        """Check for unmatched braces in sample_code (common f-string issue)."""
        for entry in all_sample_codes:
            raw_code = entry["raw_code"]
            tool_name = entry["tool_name"]
            context = entry["context"]

            # Count single braces (should be balanced after placeholder replacement)
            # Note: {{ and }} are escaped braces in f-strings, so we need to handle them
            processed_code = apply_replacements(raw_code, DEFAULT_REPLACEMENTS)

            # Remove escaped braces first
            code_without_escaped = processed_code.replace('{{', '').replace('}}', '')

            open_braces = code_without_escaped.count('{')
            close_braces = code_without_escaped.count('}')

            # Allow some imbalance for template placeholders like {FAST_TIMEOUT}
            # which will be replaced by encode_custom_code
            template_placeholders = ['{FAST_TIMEOUT}', '{LOAD_TIMEOUT}', '{NAV_TIMEOUT}']
            for ph in template_placeholders:
                open_braces -= code_without_escaped.count(ph)
                close_braces -= code_without_escaped.count(ph)

            if open_braces != close_braces:
                pytest.fail(
                    f"Unmatched braces in {tool_name} ({context}): "
                    f"{open_braces} open, {close_braces} close"
                )

    def test_timeout_placeholders_replaced(self, all_sample_codes):
        """Verify that timeout placeholders are properly handled."""
        for entry in all_sample_codes:
            raw_code = entry["raw_code"]
            tool_name = entry["tool_name"]
            context = entry["context"]

            # After encode_custom_code, these should be replaced
            full_code = simulate_encode_custom_code(raw_code)

            # Check that placeholders are replaced (unless they're in a different context)
            # Note: {{FAST_TIMEOUT}} in f-strings becomes {FAST_TIMEOUT} which is then replaced
            assert '{FAST_TIMEOUT}' not in full_code or '{FAST_TIMEOUT}' in raw_code.replace('{{', '').replace('}}', ''), \
                f"FAST_TIMEOUT placeholder not replaced in {tool_name} ({context})"
            assert '{LOAD_TIMEOUT}' not in full_code or '{LOAD_TIMEOUT}' in raw_code.replace('{{', '').replace('}}', ''), \
                f"LOAD_TIMEOUT placeholder not replaced in {tool_name} ({context})"
            assert '{NAV_TIMEOUT}' not in full_code or '{NAV_TIMEOUT}' in raw_code.replace('{{', '').replace('}}', ''), \
                f"NAV_TIMEOUT placeholder not replaced in {tool_name} ({context})"

    def test_no_return_after_return(self, all_sample_codes):
        """Check that there's no unreachable code after return statements."""
        for entry in all_sample_codes:
            raw_code = entry["raw_code"]
            tool_name = entry["tool_name"]
            context = entry["context"]

            lines = raw_code.split('\n')
            found_return = False
            return_indent = -1
            for i, line in enumerate(lines):
                stripped = line.strip()
                if not stripped or stripped.startswith('#'):
                    continue
                current_indent = len(line) - len(line.lstrip())

                # Reset if we exit the function scope where return was found
                if found_return and return_indent >= 0 and current_indent < return_indent:
                    found_return = False
                    return_indent = -1

                if stripped.startswith('return '):
                    found_return = True
                    return_indent = current_indent
                elif found_return:
                    # Skip non-statement lines (closing brackets, continuation)
                    if stripped in ('})', '})', '}', ')', ']', '),', '}),') or stripped.startswith((')', '}', ']')):
                        continue
                    # Reset on nested function/class definitions or new control flow blocks
                    if stripped.startswith(('async def ', 'def ', 'class ', 'if ', 'for ', 'while ', 'with ', 'try:', 'try ')):
                        found_return = False
                        return_indent = -1
                        continue
                    # Check if this is at the same or lower indentation level
                    if current_indent <= return_indent and not stripped.startswith(('except', 'else', 'elif', 'finally')):
                        pytest.fail(
                            f"Possible unreachable code after return in {tool_name} ({context}), line {i+1}: {stripped}"
                        )


class TestSpecificToolSyntax:
    """Test specific tools that have had known issues."""

    @pytest.mark.skip(reason="navigate_hierarchical_menu has been disabled and replaced by structured_intent_executor")
    def test_navigate_hierarchical_menu_compiles(self):
        """Test that navigate_hierarchical_menu compiles correctly (was broken)."""
        file_path = get_all_tool_files()[0]  # nl_tools_registry.py
        codes = extract_sample_codes_with_re(file_path)

        nav_code = None
        for tool_name, raw_code, context, _ in codes:
            if tool_name == "navigate_hierarchical_menu":
                nav_code = raw_code
                break

        assert nav_code is not None, "navigate_hierarchical_menu not found"

        # Apply replacement
        processed = nav_code.replace("{menu_path}", "RECRUITMENT,Jobs")
        full_code = simulate_encode_custom_code(processed)

        # Must compile
        compile(full_code, '<navigate_hierarchical_menu>', 'exec')

        # Check specific lines for correct indentation
        lines = full_code.split('\n')
        # Find the menu_path line
        for i, line in enumerate(lines):
            if 'menu_path = ' in line:
                spaces = len(line) - len(line.lstrip())
                assert spaces == 8, f"menu_path should have 8 spaces, got {spaces}: {line}"
                # Next line should also have 8 spaces
                next_line = lines[i + 1]
                next_spaces = len(next_line) - len(next_line.lstrip())
                assert next_spaces == 8, f"navigation_bar_names should have 8 spaces, got {next_spaces}: {next_line}"
                break

    @pytest.mark.skip(reason="fill_input_by_label_or_placeholder has been disabled and replaced by structured_intent_executor")
    def test_fill_input_by_label_compiles(self):
        """Test that fill_input_by_label_or_placeholder compiles."""
        file_path = get_all_tool_files()[0]
        codes = extract_sample_codes_with_re(file_path)

        for tool_name, raw_code, context, _ in codes:
            if tool_name == "fill_input_by_label_or_placeholder":
                processed = apply_replacements(raw_code, DEFAULT_REPLACEMENTS)
                full_code = simulate_encode_custom_code(processed)
                compile(full_code, '<fill_input>', 'exec')
                return

        pytest.fail("fill_input_by_label_or_placeholder not found")

    @pytest.mark.skip(reason="table_navigation has been disabled and replaced by structured_intent_executor")
    def test_table_navigation_compiles(self):
        """Test that table_navigation compiles."""
        file_path = get_all_tool_files()[0]
        codes = extract_sample_codes_with_re(file_path)

        for tool_name, raw_code, context, _ in codes:
            if tool_name == "table_navigation":
                processed = apply_replacements(raw_code, DEFAULT_REPLACEMENTS)
                full_code = simulate_encode_custom_code(processed)
                compile(full_code, '<table_navigation>', 'exec')
                return

        pytest.fail("table_navigation not found")


class TestPlaceholderReplacement:
    """Test that placeholder replacements work correctly."""

    def test_all_replace_calls_have_matching_placeholders(self, all_sample_codes=None):
        """Verify that all replace() calls have corresponding placeholders in the code."""
        if all_sample_codes is None:
            all_sample_codes = []
            for file_path in get_all_tool_files():
                if not file_path.exists():
                    continue
                codes = extract_sample_codes_with_re(file_path)
                for tool_name, raw_code, context, replace_calls in codes:
                    all_sample_codes.append({
                        "tool_name": tool_name,
                        "raw_code": raw_code,
                        "context": context,
                        "replace_calls": replace_calls,
                        "file": file_path.name,
                    })

        for entry in all_sample_codes:
            raw_code = entry["raw_code"]
            tool_name = entry["tool_name"]
            context = entry["context"]
            replace_calls = entry["replace_calls"]

            for placeholder, var_name in replace_calls:
                # Check that the placeholder exists in the raw code
                # Note: In f-strings, {{ becomes { so we need to check both
                escaped_placeholder = placeholder.replace('{', '{{').replace('}', '}}')
                if placeholder not in raw_code and escaped_placeholder not in raw_code:
                    pytest.fail(
                        f"Placeholder {placeholder} not found in {tool_name} ({context}) "
                        f"but has a replace() call"
                    )


# Import Dict here for type hints
from typing import Dict