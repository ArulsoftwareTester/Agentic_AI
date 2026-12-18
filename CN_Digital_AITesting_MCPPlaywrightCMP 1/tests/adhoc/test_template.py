"""验证 build_intune_page_executor_sample_code 返回的代码"""
import sys
from pathlib import Path
# Moved from project root to tests/adhoc/ on 2026-07-20.
# Replaced hardcoded absolute path with file-relative resolution.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

# 清除缓存
mods_to_clear = [k for k in sys.modules if 'intune' in k.lower() or 'page_executor' in k.lower() or 'template_base' in k.lower() or 'action_codegen' in k.lower()]
for m in mods_to_clear:
    del sys.modules[m]

import json
from src.mcp_server.projects.intune.page_executor import build_intune_page_executor_sample_code
from src.mcp_server.action_codegen import build_sample_code, get_action_builder

intent = {
    "action": "click",
    "target": {"type": "menu_item", "text": "Group=>New group"},
    "semantic": {"menu_path": "Group=>New group"}
}
intent_json = json.dumps(intent)

print("=== build_intune_page_executor_sample_code (fallback) ===")
code1 = build_intune_page_executor_sample_code(intent_json)
print(f"Code length: {len(code1)}")
print(f"Has P5-Fix-Button: {'P5-Fix-Button' in code1}")
print(f"Has P5-Fix-BladeWait: {'P5-Fix-BladeWait' in code1}")

print("\n=== build_sample_code (with routing) ===")
code2 = build_sample_code("intune_page", intent_json, build_intune_page_executor_sample_code)
print(f"Code length: {len(code2)}")
print(f"Has P5-Fix-Button: {'P5-Fix-Button' in code2}")
print(f"Has P5-Fix-BladeWait: {'P5-Fix-BladeWait' in code2}")

print("\n=== get_action_builder check ===")
builder = get_action_builder("intune_page", "click")
print(f"Builder: {builder}")

# 检查 _ACTION_BUILDERS
from src.mcp_server.action_codegen import _ACTION_BUILDERS
print(f"\n_ACTION_BUILDERS keys: {list(_ACTION_BUILDERS.keys())}")
