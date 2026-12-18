"""验证 IntunePageExecutor.build("click") 是否包含 P5-Fix-Button"""
import sys
from pathlib import Path
# Moved from project root to tests/adhoc/ on 2026-07-20.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from src.mcp_server.projects.intune.page_executor import IntunePageExecutor, build_intune_page_executor_sample_code

# 测试 intent
intent = '{"action":"click","target":{"type":"menu_item","semantic_locator":{"context":"menu","label":"Group=>New group"}}}'

# 方法1: build_intune_page_executor_sample_code (使用完整 SAMPLE_TEMPLATE)
code1 = build_intune_page_executor_sample_code(intent)
print(f"=== build_intune_page_executor_sample_code ===")
print(f"Length: {len(code1)}")
print(f"Has P5-Fix-Button: {'P5-Fix-Button' in code1}")
print(f"Has P5-Fix-BladeWait: {'P5-Fix-BladeWait' in code1}")
print(f"Has P5-Fix=>: {'P5-Fix=>' in code1}")
print(f"Has P5-Fix-menu_item: {'P5-Fix-menu_item' in code1}")
print()

# 方法2: IntunePageExecutor.build("click", intent) (使用 ACTION_BLOCKS 拼接)
try:
    code2 = IntunePageExecutor.build("click", intent)
    print(f"=== IntunePageExecutor.build('click') ===")
    print(f"Length: {len(code2)}")
    print(f"Has P5-Fix-Button: {'P5-Fix-Button' in code2}")
    print(f"Has P5-Fix-BladeWait: {'P5-Fix-BladeWait' in code2}")
    print(f"Has P5-Fix=>: {'P5-Fix=>' in code2}")
    print(f"Has P5-Fix-menu_item: {'P5-Fix-menu_item' in code2}")
    print(f"Has _intune_navigate_sidebar: {'_intune_navigate_sidebar' in code2}")
    print(f"Has fxs-blade-open: {'fxs-blade-open' in code2}")
except Exception as e:
    print(f"Error: {e}")
print()

# 检查 _HELPER_BLOCKS 是否包含 _intune_navigate_sidebar
print(f"=== _HELPER_BLOCKS keys ===")
print(f"Keys: {list(IntunePageExecutor._HELPER_BLOCKS.keys())}")
print()

# 检查 _intune_navigate_sidebar helper 块是否包含 P5-Fix-Button
nav_helper = IntunePageExecutor._HELPER_BLOCKS.get('_intune_navigate_sidebar', '')
print(f"=== _intune_navigate_sidebar helper ===")
print(f"Length: {len(nav_helper)}")
print(f"Has P5-Fix-Button: {'P5-Fix-Button' in nav_helper}")
print(f"Has P5-Fix-BladeWait: {'P5-Fix-BladeWait' in nav_helper}")
print(f"Has fxs-blade-open: {'fxs-blade-open' in nav_helper}")
