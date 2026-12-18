"""Test TrimSafety P3: AST validation upgrade (warning → raise).

Spec: docs/MCPPlaywright-TemplateTrimSafety-Spec.md §Phase P3

Strategy:
  - RAISE: SCREAMING_SNAKE_CASE undefined names (placeholder residue, e.g.
    {FAST_TIMEOUT} not replaced → bare FAST_TIMEOUT → NameError at runtime)
  - WARN: other undefined names (may be scope-analysis gaps: try/except,
    comprehension, walrus targets — conservative warn to avoid false positives)

Note: loguru 不兼容 pytest caplog/capsys，使用 loguru logger.add 拦截验证 warning。
"""
import base64
import io
import pytest
from loguru import logger as loguru_logger

from src.mcp_server.nl_tools_registry import encode_custom_code, _validate_generated_script


@pytest.fixture
def capture_loguru_warnings():
    """拦截 loguru warning 日志到内存 buffer，返回 (buffer, cleanup)。

    用法：
        buf, _ = capture_loguru_warnings
        # 执行触发 warning 的代码
        assert "xxx" in buf.getvalue()
    """
    buf = io.StringIO()
    handler_id = loguru_logger.add(buf, level="WARNING", format="{message}")
    yield buf
    loguru_logger.remove(handler_id)


# ============================================================
# P3 RAISE: placeholder residue (SCREAMING_SNAKE_CASE undefined)
# ============================================================

class TestP3RaiseOnPlaceholderResidue:
    """SCREAMING_SNAKE_CASE 未定义名必须 raise（占位符残留）。"""

    def test_fast_timeout_residue_raises(self):
        """{FAST_TIMEOUT} 未替换 → 裸 FAST_TIMEOUT → raise。"""
        # 故意不调用 .replace("{FAST_TIMEOUT}", "5000")
        # encode_custom_code 内部会替换 {FAST_TIMEOUT}，所以构造一个
        # 它不会替换的占位符：{MISSING_CONSTANT}
        custom_code = 'await page.wait_for_timeout({MISSING_CONSTANT})'
        # {MISSING_CONSTANT} 不在 encode_custom_code 的替换列表中
        # 但 f-string 解析后 MISSING_CONSTANT 是未定义名 → P3 应 raise
        # 注：{MISSING_CONSTANT} 在普通字符串里是字面量，不会触发
        # 需要构造真正的裸名引用
        custom_code = 'await page.wait_for_timeout(MISSING_CONSTANT)'
        with pytest.raises(ValueError, match="TrimSafety P3"):
            encode_custom_code(custom_code)

    def test_screaming_snake_name_raises(self):
        """裸引用 SCREAMING_SNAKE_CASE 名 → raise。"""
        custom_code = 'timeout = SOME_UNDEFINED_CONSTANT'
        with pytest.raises(ValueError, match="placeholder residue"):
            encode_custom_code(custom_code)

    def test_multiple_screaming_snake_names_raises(self):
        """多个 SCREAMING_SNAKE 未定义名 → raise（列出所有）。"""
        custom_code = 'x = FIRST_CONST + SECOND_CONST'
        with pytest.raises(ValueError) as exc_info:
            encode_custom_code(custom_code)
        msg = str(exc_info.value)
        assert "FIRST_CONST" in msg
        assert "SECOND_CONST" in msg

    def test_undefined_timeout_like_name_raises(self):
        """形如 TIMEOUT_XXX 的未定义常量 → raise。"""
        custom_code = 'await page.wait_for_load_state("load", timeout=UNDEFINED_TIMEOUT_MS)'
        with pytest.raises(ValueError, match="UNDEFINED_TIMEOUT_MS"):
            encode_custom_code(custom_code)


# ============================================================
# P3 WARN: scope-analysis gaps (non-SCREAMING_SNAKE undefined)
# ============================================================

class TestP3WarnOnScopeGaps:
    """非 SCREAMING_SNAKE_CASE 未定义名 → warn（保守不抛）。"""

    def test_lowercase_undefined_warns_not_raises(self, capture_loguru_warnings):
        """小写未定义名 → warn，不 raise（可能是 scope-analysis 盲区）。"""
        custom_code = 'x = some_undefined_var'
        # 不应抛异常
        encoded = encode_custom_code(custom_code)
        assert isinstance(encoded, str)
        # 应有 warning 日志
        buf = capture_loguru_warnings
        encode_custom_code(custom_code)
        assert "AST_WARNING" in buf.getvalue()
        assert "some_undefined_var" in buf.getvalue()

    def test_mixed_case_undefined_warns(self, capture_loguru_warnings):
        """混合大小写未定义名 → warn（非 SCREAMING_SNAKE）。"""
        custom_code = 'x = someVar'
        buf = capture_loguru_warnings
        encode_custom_code(custom_code)
        assert "someVar" in buf.getvalue()

    def test_camel_case_undefined_warns(self, capture_loguru_warnings):
        """camelCase 未定义名 → warn（非 SCREAMING_SNAKE）。"""
        custom_code = 'result = myVariable'
        buf = capture_loguru_warnings
        encode_custom_code(custom_code)
        assert "myVariable" in buf.getvalue()


# ============================================================
# P3 不误伤：已定义的 SCREAMING_SNAKE 名
# ============================================================

class TestP3NoFalsePositiveOnDefined:
    """已定义的 SCREAMING_SNAKE_CASE 名（白名单）不应误伤。"""

    def test_fast_timeout_replaced_no_raise(self):
        """{FAST_TIMEOUT} 已被 encode_custom_code 替换为 5000 → 不 raise。"""
        custom_code = 'await page.wait_for_timeout({FAST_TIMEOUT})'
        # encode_custom_code 内部会替换 {FAST_TIMEOUT} → 5000
        # 所以解码后无 FAST_TIMEOUT 裸名 → 不应 raise
        encoded = encode_custom_code(custom_code)
        decoded = base64.b64decode(encoded).decode('utf-8')
        assert '5000' in decoded
        assert '{FAST_TIMEOUT}' not in decoded

    def test_locally_assigned_screaming_snake_no_raise(self):
        """局部赋值的 SCREAMING_SNAKE 变量 → 不 raise（已定义）。"""
        custom_code = 'MY_CONST = 100\nx = MY_CONST + 1'
        # 不应抛异常
        encoded = encode_custom_code(custom_code)
        assert isinstance(encoded, str)

    def test_builtin_names_no_raise(self):
        """builtins（如 True/False/None/Exception）不 raise。"""
        custom_code = 'x = True and False or None'
        encoded = encode_custom_code(custom_code)
        assert isinstance(encoded, str)

    def test_template_injected_globals_no_raise(self):
        """模板注入的全局名（page/json/asyncio/logger 等）不 raise。"""
        custom_code = 'await page.goto("https://example.com")\nresult = json.dumps({"k": 1})'
        encoded = encode_custom_code(custom_code)
        assert isinstance(encoded, str)


# ============================================================
# P3 try/except scope gap 不误伤（Spec §8.3）
# ============================================================

class TestP3TryExceptScopeGap:
    """try/except 块内变量 → AST 能识别（不误伤）。"""

    def test_except_handler_var_no_raise(self):
        """except Exception as e 中的 e → AST 能识别（ExceptHandler.name）。"""
        custom_code = 'try:\n    x = 1\nexcept Exception as e:\n    msg = str(e)'
        # e 在 ExceptHandler.name 中被收集到 defined_names → 不 raise
        encoded = encode_custom_code(custom_code)
        assert isinstance(encoded, str)

    def test_try_block_assigned_var_no_raise(self):
        """try 块内赋值的变量 → AST 能识别（ast.Assign）。"""
        custom_code = 'try:\n    result = await page.title()\nexcept Exception:\n    result = ""'
        encoded = encode_custom_code(custom_code)
        assert isinstance(encoded, str)


# ============================================================
# P3 直接调用 _validate_generated_script
# ============================================================

class TestValidateGeneratedScriptDirect:
    """直接测试 _validate_generated_script 的 raise/warn 行为。"""

    def test_validate_raises_on_screaming_snake(self):
        """_validate_generated_script 对 SCREAMING_SNAKE 未定义名 raise。"""
        code = '''
import json
async def __exec__():
    try:
        x = UNDEFINED_CONST
        return json.dumps({"status": "passed"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})
'''
        with pytest.raises(ValueError, match="TrimSafety P3"):
            _validate_generated_script(code)

    def test_validate_warns_on_lowercase(self, capture_loguru_warnings):
        """_validate_generated_script 对小写未定义名 warn。"""
        code = '''
import json
async def __exec__():
    try:
        x = some_undefined
        return json.dumps({"status": "passed"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})
'''
        buf = capture_loguru_warnings
        _validate_generated_script(code)
        assert "some_undefined" in buf.getvalue()

    def test_validate_passes_on_clean_code(self, capture_loguru_warnings):
        """干净代码（无未定义名）→ 无 warning，无 raise。"""
        code = '''
import json
async def __exec__():
    try:
        x = 1
        return json.dumps({"status": "passed"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})
'''
        buf = capture_loguru_warnings
        _validate_generated_script(code)
        assert "AST_WARNING" not in buf.getvalue()
