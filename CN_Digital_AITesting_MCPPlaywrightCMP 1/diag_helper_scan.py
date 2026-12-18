"""Diagnostic: check which _click_with_spa_wait definition backward scan picks."""
import sys
sys.path.insert(0, '.')
from src.mcp_server.projects.testing_coworker.page_executor import _TEMPLATE_LINES, _CLICK_START
from src.mcp_server.base_executor import BaseExecutor

# Find all _click_with_spa_wait definitions
defs = []
for i, line in enumerate(_TEMPLATE_LINES):
    if line.startswith('async def _click_with_spa_wait(') or line.startswith('def _click_with_spa_wait('):
        defs.append((i, line.strip()))

print(f'_CLICK_START = {_CLICK_START}')
print(f'Total template lines = {len(_TEMPLATE_LINES)}')
print(f'Found {len(defs)} definitions:')
for idx, (ln, txt) in enumerate(defs):
    print(f'  [{idx}] line {ln}: {txt}')

# Run backward scan
block = BaseExecutor.find_helper_block(_TEMPLATE_LINES, '_click_with_spa_wait', _CLICK_START)
first_line = block.split('\n')[0] if block else 'NONE'
print(f'\nBackward scan picked: {first_line}')
print(f'Returns dict? {"return {" in block}')
print(f'Returns bool? {"return True" in block or "return False" in block}')
