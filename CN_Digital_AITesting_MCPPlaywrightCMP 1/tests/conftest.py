"""Pytest configuration and shared fixtures."""
import sys
import os
import re
import ast
import textwrap
from pathlib import Path
from typing import Dict, List, Tuple, Any

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))
# Add scripts/ so `from semantic_harness.xxx import yyy` works in all tests
# (previously only added by tests/semantic_harness/conftest.py, causing
# ModuleNotFoundError when running from root with tests/semantic_harness/*.py)
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))


# Constants matching nl_tools_registry.py
FAST_TIMEOUT = 5000
LOAD_TIMEOUT = 10000
NAV_TIMEOUT = 15000


def extract_sample_codes_from_file(file_path: Path) -> List[Tuple[str, str, str]]:
    """Extract all sample_code definitions from a Python file.

    Returns list of (tool_name, sample_code_raw, context) tuples.
    Uses AST to accurately parse the code structure.
    """
    with open(file_path, 'r', encoding='utf-8') as f:
        source = f.read()

    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return [("PARSE_ERROR", "", f"Failed to parse {file_path}: {e}")]

    results = []
    lines = source.split('\n')

    # Walk the AST to find sample_code assignments
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == 'sample_code':
                    # Found a sample_code assignment
                    # Get the enclosing function name (tool name)
                    tool_name = _find_enclosing_function(tree, node)
                    # Extract the raw string value
                    raw_value = _extract_string_value(node.value, lines)
                    if raw_value is not None:
                        results.append((tool_name, raw_value, f"{file_path.name}:{node.lineno}"))

    return results


def _find_enclosing_function(tree, target_node):
    """Find the name of the function containing the target node."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for child in ast.walk(node):
                if child is target_node:
                    return node.name
    return "unknown"


def _extract_string_value(node, lines):
    """Extract the string value from an AST node (handles f-strings, regular strings)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    elif isinstance(node, ast.JoinedStr):
        # f-string: reconstruct from parts
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                # This is a {variable} part - we need to get the source
                if hasattr(value, 'value') and isinstance(value.value, ast.Name):
                    parts.append('{' + value.value.id + '}')
                elif hasattr(value, 'value') and isinstance(value.value, ast.Attribute):
                    parts.append('{' + _get_attribute_name(value.value) + '}')
                else:
                    parts.append('{var}')
        return ''.join(parts)
    return None


def _get_attribute_name(node):
    """Get the full attribute name (e.g., 'menu_path' from f'{menu_path}')."""
    if isinstance(node, ast.Name):
        return node.id
    elif isinstance(node, ast.Attribute):
        return _get_attribute_name(node.value) + '.' + node.attr
    return 'unknown'


def extract_sample_codes_with_re(file_path: Path) -> List[Tuple[str, str, str, List[str]]]:
    """Extract sample_code definitions using regex (fallback method).

    Returns list of (tool_name, sample_code_raw, context, replace_calls) tuples.
    """
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    results = []

    # Pattern to match sample_code = """...""" or f"""...""" or '''...''' or f'''...'''
    # Exclude __exec__ (template function inside encode_custom_code, not a real tool)
    # Use backreference \3 to ensure opening and closing quotes match (""" or ''')
    pattern = r'async\s+def\s+(?!__exec__)(\w+)\s*\([^)]*\)[^:]*:.*?(?:sample_code\s*=\s*(f?)(\'\'\'|""")(.*?)\3)'

    for match in re.finditer(pattern, content, re.DOTALL):
        tool_name = match.group(1)
        # Skip commented-out tool definitions (the async def line starts with #)
        match_start = match.start()
        line_start = content.rfind('\n', 0, match_start) + 1
        prefix = content[line_start:match_start]
        if prefix.lstrip().startswith('#'):
            continue
        raw_code = match.group(4)

        # Find replace calls after this sample_code
        start_pos = match.end()
        # Look for the next _encode_and_upload call
        encode_pos = content.find('_encode_and_upload', start_pos)
        if encode_pos == -1:
            encode_pos = len(content)

        # Extract replace calls between sample_code and _encode_and_upload
        replace_section = content[start_pos:encode_pos]
        replace_calls = re.findall(r'sample_code\s*=\s*sample_code\.replace\(["\'](\{[^}]+\})["\'],\s*(\w+)\)', replace_section)

        results.append((tool_name, raw_code, f"{file_path.name}:{match.start()}", replace_calls))

    return results


def simulate_encode_custom_code(custom_code: str) -> str:
    """Simulate the encode_custom_code function from nl_tools_registry.py.

    Handles: 归一化缩进 → indent("        ") → embed in try template
    """
    template = """import json
import asyncio
import re
import os
import uuid
from datetime import datetime, timezone, timedelta
async def __exec__():
    try:
{customcode_placeholder}
        return json.dumps({"status": "passed"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})
"""
    # Normalize indentation:
    # 1. Remove leading whitespace from first line
    # 2. Find min indent of remaining lines
    # 3. Remove min indent from remaining lines
    # 4. Indent all lines 8 spaces for try block
    lines = custom_code.split('\n')
    if lines:
        lines[0] = lines[0].lstrip()
    min_indent = float('inf')
    for line in lines[1:]:
        if line.strip():
            indent = len(line) - len(line.lstrip())
            min_indent = min(min_indent, indent)
    if min_indent == float('inf') or min_indent < 0:
        min_indent = 0
    processed_lines = [lines[0]] if lines else []
    for line in lines[1:]:
        if line.strip() and len(line) >= min_indent:
            processed_lines.append(line[min_indent:])
        else:
            processed_lines.append(line)
    normalized_code = '\n'.join(processed_lines)
    indented_code = textwrap.indent(normalized_code, "        ")
    standardized_code = template.replace("{customcode_placeholder}", indented_code)
    standardized_code = standardized_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    standardized_code = standardized_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    standardized_code = standardized_code.replace("{NAV_TIMEOUT}", str(NAV_TIMEOUT))
    return standardized_code


def get_all_tool_files() -> List[Path]:
    """Get all tool files that contain sample_code definitions."""
    mcp_server_dir = PROJECT_ROOT / "src" / "mcp_server"
    return [
        mcp_server_dir / "nl_tools_registry.py",
        mcp_server_dir / "flow_tools.py",
        mcp_server_dir / "oneforma_tools.py",
        mcp_server_dir / "playwright_tools.py",
    ]
