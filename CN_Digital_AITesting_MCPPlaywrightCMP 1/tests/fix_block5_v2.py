"""Fix navigate_hierarchical_menu - add 8 spaces to all lines except first."""
import re
from pathlib import Path

file_path = Path(r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP\src\mcp_server\nl_tools_registry.py")

with open(file_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Find the navigate_hierarchical_menu sample_code block
pattern = r'(sample_code = f"""menu_path = ".*?\.replace\("→",","\)\n)(.*?)(await last_locator\.click\(timeout=\{\{NAV_TIMEOUT\}\}\)""")'

match = re.search(pattern, content, re.DOTALL)
if not match:
    print("Block not found!")
    exit(1)

prefix = match.group(1)  # first line: sample_code = f"""menu_path = ...
middle = match.group(2)  # all middle lines
suffix = match.group(3)  # last line: await last_locator.click(...)"""

# Show current state
print("=== Current middle lines (first 5) ===")
mid_lines = middle.split('\n')
for i, line in enumerate(mid_lines[:5], 1):
    spaces = len(line) - len(line.lstrip()) if line.strip() else 0
    print(f"  L{i} ({spaces:2d} sp): |{line}|")

# Fix: add 8 spaces to all middle lines
fixed_mid_lines = []
for line in mid_lines:
    if line.strip():  # non-empty line
        fixed_mid_lines.append('        ' + line)
    else:
        fixed_mid_lines.append(line)  # keep empty lines as-is

# Also fix the suffix line
suffix_line = suffix.split('"""')[0]
fixed_suffix_line = '        ' + suffix_line
fixed_suffix = fixed_suffix_line + '"""'

# Show fixed state
print("\n=== Fixed middle lines (first 5) ===")
for i, line in enumerate(fixed_mid_lines[:5], 1):
    spaces = len(line) - len(line.lstrip()) if line.strip() else 0
    print(f"  L{i} ({spaces:2d} sp): |{line}|")

print(f"\n=== Fixed suffix ===")
print(f"  |{fixed_suffix}|")

# Rebuild
new_block = prefix + '\n'.join(fixed_mid_lines) + fixed_suffix

# Replace in content
new_content = content[:match.start()] + new_block + content[match.end():]

with open(file_path, 'w', encoding='utf-8') as f:
    f.write(new_content)

print("\n=== Fixed ===")
