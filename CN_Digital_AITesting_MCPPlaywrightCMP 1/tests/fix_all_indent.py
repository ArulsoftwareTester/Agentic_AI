"""Batch fix sample_code indentation in nl_tools_registry.py.

The issue: sample_code uses 12 spaces for first-level code inside try block,
but should use 8 spaces (0 in sample_code + 8 from template prefix).

This script reduces indentation by 4 spaces for all sample_code blocks.
"""
import re
from pathlib import Path

file_path = Path(r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP\src\mcp_server\nl_tools_registry.py")

with open(file_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Pattern to match sample_code = """...""" or '''...''' or f"""..."""
# We need to find all sample_code blocks and fix their indentation
pattern = r'(sample_code\s*=\s*(?:f?"""|f?\'\'\'))(.*?)(?:"""|\'\'\')'

def fix_indentation(match):
    prefix = match.group(1)  # sample_code = """ or f"""
    code = match.group(2)    # the actual code content

    # Split into lines
    lines = code.split('\n')

    # Fix each line: reduce indentation by 4 spaces if line starts with 4+ spaces
    fixed_lines = []
    for line in lines:
        if line.startswith('    '):
            # Remove 4 leading spaces
            fixed_lines.append(line[4:])
        else:
            fixed_lines.append(line)

    fixed_code = '\n'.join(fixed_lines)
    return f'{prefix}{fixed_code}"""'


# Count matches before fixing
matches_before = list(re.finditer(pattern, content, re.DOTALL))
print(f"Found {len(matches_before)} sample_code blocks")

# Apply fixes
new_content = re.sub(pattern, fix_indentation, content, flags=re.DOTALL)

# Write back
with open(file_path, 'w', encoding='utf-8') as f:
    f.write(new_content)

print(f"Fixed indentation for {len(matches_before)} sample_code blocks")

# Verify by showing first few lines of each fixed block
matches_after = list(re.finditer(pattern, new_content, re.DOTALL))
print(f"\nVerification - first 3 lines of each fixed block:")
for i, match in enumerate(matches_after):
    code = match.group(2)
    lines = code.split('\n')
    print(f"\n--- Block {i+1} ---")
    for j, line in enumerate(lines[:4]):
        spaces = len(line) - len(line.lstrip()) if line.strip() else 0
        print(f"  L{j+1} ({spaces:2d} sp): |{line}|")
