"""AST 校验测试脚本：验证修复后的 sample_code 不会产生未定义变量"""
import sys
from pathlib import Path
# Moved from project root to tests/adhoc/ on 2026-07-20.
# Resolve project root via parent.parent.parent (adhoc -> tests -> CMP root).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from src.mcp_server.nl_tools_registry import encode_custom_code, _validate_generated_script
import base64
import textwrap

TEMPLATE = """import json
import asyncio
import re
import os
import uuid
from datetime import datetime, timezone, timedelta
from loguru import logger
async def __exec__():
    try:
{customcode_placeholder}
        return json.dumps({{"status": "passed"}})
    except Exception as e:
        return json.dumps({{"status": "failed", "error": str(e)}})
"""


def make_full_code(sample_code):
    """构造完整的 __exec__ 脚本"""
    indented = textwrap.indent(sample_code, "        ")
    return TEMPLATE.replace("{customcode_placeholder}", indented)


def test_fixed_version_passes():
    """修复后版本（无 {{xxx}} 误用）应通过 AST 校验"""
    sample_code = """is_verify = False
user_option_list = "A,B,C".split(",")
select_locator = page.locator(".ant-select-selection-placeholder:has-text('Action')").first
if await select_locator.is_visible(timeout=2000):
    await select_locator.click()
    option_locators = await page.locator(".ant-select-item-option:visible").all()
    view_option_list = []
    for option in option_locators:
        text = (await option.text_content() or "").strip()
        if text:
            view_option_list.append(text)
    if len(view_option_list) == len(user_option_list):
        for user_option in user_option_list:
            if user_option not in view_option_list:
                return json.dumps({"status": "failed", "error": "not in options: " + str(user_option)})
        is_verify = True
if is_verify:
    return json.dumps({"status": "passed"})
return json.dumps({"status": "failed", "error": "Action options incorrect"})"""

    full_code = make_full_code(sample_code)
    try:
        _validate_generated_script(full_code)
        print("PASS: 修复后版本通过 AST 校验")
        return True
    except ValueError as e:
        print(f"FAIL: 修复后版本误报: {e}")
        return False


def test_buggy_version_detected():
    """bug 版本（{Action} 在 f-string 中）应被 AST 校验检测到"""
    sample_code = """is_verify = False
selected_options_locator = page.locator(f"//div[@testing_copilot_dropdown_id='{Action}']")
return json.dumps({"status": "failed", "error": f"{Action} options incorrect"})"""

    full_code = make_full_code(sample_code)
    try:
        _validate_generated_script(full_code)
        print("FAIL: AST 校验未检测到 bug 版本的未定义变量 'Action'!")
        return False
    except ValueError as e:
        if 'Action' in str(e):
            print(f"PASS: AST 校验成功检测到 bug 版本: {e}")
            return True
        else:
            print(f"FAIL: AST 校验报错但不是预期的: {e}")
            return False


def test_fstring_correct_version_passes():
    """f-string 中正确引用 Python 变量（如 {user_option}）应通过校验"""
    sample_code = """user_option_list = "A,B,C".split(",")
for user_option in user_option_list:
    if user_option not in ["A", "B"]:
        return json.dumps({"status": "failed", "error": f"{user_option} not in options"})
return json.dumps({"status": "passed"})"""

    full_code = make_full_code(sample_code)
    try:
        _validate_generated_script(full_code)
        print("PASS: f-string 正确引用变量版本通过 AST 校验")
        return True
    except ValueError as e:
        print(f"FAIL: f-string 正确版本误报: {e}")
        return False


def test_except_handler_e_passes():
    """except Exception as e 中的 e 不应误报"""
    sample_code = """try:
    locator = page.locator(".test")
except Exception as e:
    return json.dumps({"status": "failed", "error": str(e)})
return json.dumps({"status": "passed"})"""

    full_code = make_full_code(sample_code)
    try:
        _validate_generated_script(full_code)
        print("PASS: except Exception as e 通过 AST 校验")
        return True
    except ValueError as e:
        print(f"FAIL: except as e 误报: {e}")
        return False


if __name__ == "__main__":
    print("=" * 60)
    print("AST 校验测试")
    print("=" * 60)
    results = [
        test_fixed_version_passes(),
        test_buggy_version_detected(),
        test_fstring_correct_version_passes(),
        test_except_handler_e_passes(),
    ]
    print("=" * 60)
    if all(results):
        print(f"ALL PASS ({sum(results)}/{len(results)})")
    else:
        print(f"FAIL ({sum(results)}/{len(results)})")
        sys.exit(1)
