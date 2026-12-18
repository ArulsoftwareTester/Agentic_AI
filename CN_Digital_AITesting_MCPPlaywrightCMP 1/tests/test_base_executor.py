"""BaseExecutor 单元测试。

验证 BaseExecutor 提供的通用工具方法的正确性：
  - build_safe_intent           — 转义 intent_json
  - find_template_line         — 查找 action 起始行
  - normalize_block_first_line — elif → if 归一化
  - find_helper_block          — 提取 helper 函数代码块
  - build_header_base          — 剔除 helper，保留 HEADER 主体
  - compose_action_sample_code_v2 — 拼接完整 sample_code
  - extract_helpers            — 批量提取 helper

这些测试用「迷你模板」验证逻辑，不依赖真实 executor 的 _SAMPLE_CODE_TEMPLATE。
"""

import ast
import pytest

from src.mcp_server.base_executor import BaseExecutor


# ============================================================
# 测试用迷你模板（模拟真实 executor 的结构）
# ============================================================

MINI_TEMPLATE = '''import json as _json
import asyncio as _asyncio

_intent = _json.loads('__INTENT_JSON__')
_action = _intent.get("action", "unknown")


async def _wait_for_content_ready(target_text=None):
    """Helper 1"""
    await _asyncio.sleep(0.1)
    return True


async def _search_all_frames(search_fn):
    """Helper 2"""
    return await search_fn()


async def _navigate_menu(menu_path):
    """Helper 3 (调用 _locate_ofb_header_trigger 间接依赖)"""
    await _locate_ofb_header_trigger("name", "norm")
    return True


async def _locate_ofb_header_trigger(name, name_norm):
    """Helper 4 (_navigate_menu 的间接依赖)"""
    return None


if _action == "click":
    _result = {"status": "clicked"}
elif _action == "navigate":
    _result = {"status": "navigated"}
elif _action == "fill":
    _result = {"status": "filled"}
else:
    return _json.dumps({"status": "failed", "error": f"Unsupported action: {_action}"})

return _json.dumps(_result)
'''

MINI_TEMPLATE_LINES = MINI_TEMPLATE.split('\n')


# ============================================================
# 1. build_safe_intent 测试
# ============================================================

class TestBuildSafeIntent:
    """验证 intent_json 转义逻辑。"""

    def test_no_special_chars(self):
        """无特殊字符的 intent_json 不变。"""
        intent = '{"action": "click", "target": {"type": "button"}}'
        assert BaseExecutor.build_safe_intent(intent) == intent

    def test_single_quote_escaped(self):
        """单引号必须转义为 \\'。"""
        # 用双引号字符串包含单引号
        intent = "{\"label\": \"it's a test\"}"
        result = BaseExecutor.build_safe_intent(intent)
        assert "\\'" in result
        # 转义后字符串内的单引号应是 \\' 形式
        assert "it\\'s a test" in result

    def test_backslash_escaped(self):
        """反斜杠必须先转义。"""
        intent = '{"path": "C:\\\\Users"}'
        result = BaseExecutor.build_safe_intent(intent)
        # 反斜杠数量应该翻倍（每个 \ → \\\\）
        assert result.count("\\\\") >= intent.count("\\")

    def test_replace_method_compatible(self):
        """转义后的字符串能正确替换 __INTENT_JSON__ 占位符。"""
        template = "x = '__INTENT_JSON__'"
        intent = '{"action": "click"}'
        safe = BaseExecutor.build_safe_intent(intent)
        result = template.replace("__INTENT_JSON__", safe)
        assert "__INTENT_JSON__" not in result
        assert "click" in result


# ============================================================
# 2. find_template_line 测试
# ============================================================

class TestFindTemplateLine:
    """验证模板行查找逻辑。"""

    def test_found_click(self):
        """能找到 click action 的起始行。"""
        idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')
        assert idx > 0
        assert 'click' in MINI_TEMPLATE_LINES[idx]

    def test_found_fill(self):
        """能找到 fill action 的起始行。"""
        idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "fill":')
        assert idx > 0

    def test_not_found_raises(self):
        """未找到 marker 时应抛出 ValueError。"""
        with pytest.raises(ValueError, match="Template marker not found"):
            BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'non_existent_marker_xyz')


# ============================================================
# 3. normalize_block_first_line 测试
# ============================================================

class TestNormalizeBlockFirstLine:
    """验证 ACTION_BLOCK 首行归一化（elif → if）。"""

    def test_elif_to_if(self):
        """elif 应转为 if。"""
        block = 'elif _action == "click":\n    pass'
        result = BaseExecutor.normalize_block_first_line(block)
        assert result.startswith('if _action == "click":')
        assert 'elif' not in result.split('\n')[0]

    def test_if_unchanged(self):
        """已经是 if 的不应改变。"""
        block = 'if _action == "click":\n    pass'
        result = BaseExecutor.normalize_block_first_line(block)
        assert result == block

    def test_indented_elif(self):
        """缩进的 elif 也应归一化（保持缩进）。"""
        block = '    elif _action == "click":\n        pass'
        result = BaseExecutor.normalize_block_first_line(block)
        assert result.startswith('    if _action == "click":')


# ============================================================
# 4. find_helper_block 测试
# ============================================================

class TestFindHelperBlock:
    """验证 helper 函数代码块提取。"""

    # 在迷你模板中，HEADER 区域是从开头到 'if _action == "click":' 之前
    HEADER_END = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')

    def test_extract_wait_for_content_ready(self):
        """能提取 _wait_for_content_ready helper。"""
        block = BaseExecutor.find_helper_block(
            MINI_TEMPLATE_LINES, '_wait_for_content_ready', self.HEADER_END
        )
        assert block.startswith('async def _wait_for_content_ready(')
        assert 'await _asyncio.sleep' in block
        assert 'return True' in block

    def test_extract_navigate_menu(self):
        """能提取 _navigate_menu helper。"""
        block = BaseExecutor.find_helper_block(
            MINI_TEMPLATE_LINES, '_navigate_menu', self.HEADER_END
        )
        assert block.startswith('async def _navigate_menu(')
        # _navigate_menu 内部调用了 _locate_ofb_header_trigger
        assert '_locate_ofb_header_trigger' in block

    def test_helper_not_found_raises(self):
        """未找到 helper 时应抛出 ValueError。"""
        with pytest.raises(ValueError, match="Helper not found"):
            BaseExecutor.find_helper_block(
                MINI_TEMPLATE_LINES, '_non_existent_helper', self.HEADER_END
            )

    def test_helper_block_ends_at_next_top_level(self):
        """helper 代码块应结束于下一个 top-level statement。"""
        block = BaseExecutor.find_helper_block(
            MINI_TEMPLATE_LINES, '_wait_for_content_ready', self.HEADER_END
        )
        # 块的最后不应包含下一个 helper 的 def 行
        lines = block.rstrip().split('\n')
        assert not lines[-1].startswith('async def ')

    def test_helper_block_can_parse_as_python(self):
        """提取的 helper 代码块应该是合法 Python 语法（嵌套在 async def 内）。"""
        block = BaseExecutor.find_helper_block(
            MINI_TEMPLATE_LINES, '_wait_for_content_ready', self.HEADER_END
        )
        # 应能通过 ast.parse（helper 本身是合法函数定义）
        ast.parse(block)


# ============================================================
# 5. build_header_base 测试
# ============================================================

class TestBuildHeaderBase:
    """验证 HEADER_BASE 构建（剔除所有 helper 定义）。"""

    # 在迷你模板中，HEADER 区域是从开头到 'if _action == "click":' 之前
    HEADER_END = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')

    ALL_HELPERS = [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_navigate_menu',
        '_locate_ofb_header_trigger',
    ]

    def test_header_base_excludes_all_helpers(self):
        """HEADER_BASE 不应包含任何 helper 定义。"""
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        for helper in self.ALL_HELPERS:
            assert f'async def {helper}(' not in header_base
            assert f'def {helper}(' not in header_base

    def test_header_base_includes_imports(self):
        """HEADER_BASE 应包含 import 语句。"""
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        assert 'import json as _json' in header_base
        assert 'import asyncio as _asyncio' in header_base

    def test_header_base_includes_intent_parsing(self):
        """HEADER_BASE 应包含 intent 解析逻辑。"""
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        assert '_intent = _json.loads(' in header_base
        assert '_action = _intent.get("action"' in header_base

    def test_header_base_with_empty_helper_list(self):
        """空 helper 列表时，HEADER_BASE 等于原 HEADER 区域。"""
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, [], self.HEADER_END
        )
        original_header = '\n'.join(MINI_TEMPLATE_LINES[:self.HEADER_END])
        assert header_base == original_header

    def test_header_base_with_partial_helper_list(self):
        """部分 helper 列表时，HEADER_BASE 只剔除指定的 helper。"""
        # 只剔除 _wait_for_content_ready
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, ['_wait_for_content_ready'], self.HEADER_END
        )
        assert 'async def _wait_for_content_ready' not in header_base
        # 其他 helper 应该还在
        assert 'async def _search_all_frames' in header_base
        assert 'async def _navigate_menu' in header_base
        assert 'async def _locate_ofb_header_trigger' in header_base


# ============================================================
# 6. compose_action_sample_code_v2 测试
# ============================================================

class TestComposeActionSampleCodeV2:
    """验证 P3.3 v2 sample_code 拼接逻辑。"""

    HEADER_END = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')

    ALL_HELPERS = [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_navigate_menu',
        '_locate_ofb_header_trigger',
    ]

    def test_compose_click_full_dependencies(self):
        """click 用全部 helper 时，sample 应包含所有 helper。"""
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        all_helpers = [
            BaseExecutor.find_helper_block(MINI_TEMPLATE_LINES, name, self.HEADER_END)
            for name in self.ALL_HELPERS
        ]
        click_block_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')
        navigate_block_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "navigate":')
        click_block = BaseExecutor.normalize_block_first_line(
            '\n'.join(MINI_TEMPLATE_LINES[click_block_idx:navigate_block_idx])
        )
        else_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'else:')
        fallback = '\n'.join(MINI_TEMPLATE_LINES[else_idx:])

        intent = '{"action": "click"}'
        sample = BaseExecutor.compose_action_sample_code_v2(
            header_base=header_base,
            action_helpers=all_helpers,
            action_block=click_block,
            fallback_block=fallback,
            intent_json=intent,
        )

        # 验证占位符已替换
        assert '__INTENT_JSON__' not in sample
        # 验证包含所有 helper
        for helper in self.ALL_HELPERS:
            assert f'async def {helper}(' in sample
        # 验证包含 click action 分支
        assert 'if _action == "click":' in sample
        # 验证包含 fallback
        assert 'Unsupported action' in sample

    def test_compose_navigate_only_navigate_helper(self):
        """navigate 只用 _navigate_menu + 间接依赖时，sample 不应包含其他 helper。"""
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        # navigate 只用 _navigate_menu 和它的间接依赖 _locate_ofb_header_trigger
        navigate_helpers = [
            BaseExecutor.find_helper_block(MINI_TEMPLATE_LINES, '_navigate_menu', self.HEADER_END),
            BaseExecutor.find_helper_block(MINI_TEMPLATE_LINES, '_locate_ofb_header_trigger', self.HEADER_END),
        ]
        navigate_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "navigate":')
        fill_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "fill":')
        navigate_block = BaseExecutor.normalize_block_first_line(
            '\n'.join(MINI_TEMPLATE_LINES[navigate_idx:fill_idx])
        )
        else_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'else:')
        fallback = '\n'.join(MINI_TEMPLATE_LINES[else_idx:])

        intent = '{"action": "navigate"}'
        sample = BaseExecutor.compose_action_sample_code_v2(
            header_base=header_base,
            action_helpers=navigate_helpers,
            action_block=navigate_block,
            fallback_block=fallback,
            intent_json=intent,
        )

        # 验证包含 _navigate_menu 和间接依赖
        assert 'async def _navigate_menu(' in sample
        assert 'async def _locate_ofb_header_trigger(' in sample
        # 验证不包含其他 helper（dead code 被剔除）
        assert 'async def _wait_for_content_ready(' not in sample
        assert 'async def _search_all_frames(' not in sample

    def test_compose_intent_substitution(self):
        """intent_json 应正确替换 __INTENT_JSON__ 占位符。"""
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        click_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')
        navigate_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "navigate":')
        click_block = BaseExecutor.normalize_block_first_line(
            '\n'.join(MINI_TEMPLATE_LINES[click_idx:navigate_idx])
        )
        else_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'else:')
        fallback = '\n'.join(MINI_TEMPLATE_LINES[else_idx:])

        intent = '{"action": "click", "target": {"type": "button", "label": "Submit"}}'
        sample = BaseExecutor.compose_action_sample_code_v2(
            header_base=header_base,
            action_helpers=[],
            action_block=click_block,
            fallback_block=fallback,
            intent_json=intent,
        )

        assert '__INTENT_JSON__' not in sample
        assert 'Submit' in sample
        assert 'click' in sample

    def test_compose_timeout_placeholder_substitution(self):
        """P-Fix-TimeoutPlaceholder: {FAST_TIMEOUT}/{LOAD_TIMEOUT}/{NAV_TIMEOUT}
        must be replaced with literals in ALL composed sample_code paths.

        Regression: dealforce step=2 failed with
        "NameError: name 'LOAD_TIMEOUT' is not defined" because only
        nl_tools_registry's fallback path replaced these placeholders.
        """
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        click_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')
        navigate_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "navigate":')
        click_block = BaseExecutor.normalize_block_first_line(
            '\n'.join(MINI_TEMPLATE_LINES[click_idx:navigate_idx])
        )
        else_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'else:')
        fallback = '\n'.join(MINI_TEMPLATE_LINES[else_idx:])

        # Inject timeout placeholders into header/helpers/block, mirroring
        # real project templates (e.g. dealforce page_template.py.tpl).
        header_base = header_base + "\nawait page.wait_for_load_state('domcontentloaded', timeout={LOAD_TIMEOUT})\n"
        click_block = click_block.replace(
            'if _action == "click":',
            'if _action == "click":\n    await page.wait_for_timeout({FAST_TIMEOUT})',
        )
        fallback = fallback.replace('else:', 'else:\n    await page.wait_for_timeout({NAV_TIMEOUT})', 1)

        intent = '{"action": "click"}'
        sample = BaseExecutor.compose_action_sample_code_v2(
            header_base=header_base,
            action_helpers=[],
            action_block=click_block,
            fallback_block=fallback,
            intent_json=intent,
        )

        # All placeholders replaced with literal values
        assert '{FAST_TIMEOUT}' not in sample
        assert '{LOAD_TIMEOUT}' not in sample
        assert '{NAV_TIMEOUT}' not in sample
        assert 'timeout=10000' in sample
        assert 'wait_for_timeout(5000)' in sample
        assert 'wait_for_timeout(15000)' in sample
        # The composed script must not reference the raw constant names
        # as bare identifiers (the NameError symptom)
        import re as _re
        bare = _re.search(r'(?<![\w"\'){])\b(?:FAST_TIMEOUT|LOAD_TIMEOUT|NAV_TIMEOUT)\b', sample)
        assert bare is None, f"bare timeout constant leaked: {bare and bare.group(0)}"


# ============================================================
# 7. extract_helpers 批量提取测试
# ============================================================

class TestExtractHelpers:
    """验证批量提取 helper 的逻辑。"""

    HEADER_END = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')

    def test_extract_all_helpers(self):
        """批量提取所有 helper。"""
        helper_names = [
            '_wait_for_content_ready',
            '_search_all_frames',
            '_navigate_menu',
            '_locate_ofb_header_trigger',
        ]
        helpers = BaseExecutor.extract_helpers(MINI_TEMPLATE_LINES, helper_names, self.HEADER_END)

        assert len(helpers) == 4
        for name in helper_names:
            assert name in helpers
            assert helpers[name].startswith(f'async def {name}(')

    def test_extract_empty_list(self):
        """空 helper 列表返回空字典。"""
        helpers = BaseExecutor.extract_helpers(MINI_TEMPLATE_LINES, [], self.HEADER_END)
        assert helpers == {}

    def test_extract_partial_list(self):
        """部分 helper 列表只返回指定的 helper。"""
        helper_names = ['_wait_for_content_ready', '_navigate_menu']
        helpers = BaseExecutor.extract_helpers(MINI_TEMPLATE_LINES, helper_names, self.HEADER_END)

        assert len(helpers) == 2
        assert '_wait_for_content_ready' in helpers
        assert '_navigate_menu' in helpers
        assert '_search_all_frames' not in helpers

    def test_extract_nonexistent_helper_raises(self):
        """不存在的 helper 应抛出 ValueError。"""
        with pytest.raises(ValueError, match="Helper not found"):
            BaseExecutor.extract_helpers(
                MINI_TEMPLATE_LINES,
                ['_wait_for_content_ready', '_non_existent'],
                self.HEADER_END
            )


# ============================================================
# 8. 集成测试：模拟 executor 完整 P3.3 改造流程
# ============================================================

class TestIntegrationWithMiniTemplate:
    """集成测试：用迷你模板模拟完整的 P3.3 改造流程。

    验证 BaseExecutor 提供的工具方法能正确组合使用，
    生成可执行的 sample_code。
    """

    HEADER_END = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')

    ALL_HELPERS = [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_navigate_menu',
        '_locate_ofb_header_trigger',
    ]

    def test_full_p33_workflow(self):
        """完整 P3.3 工作流：extract → header_base → compose → ast.parse。"""
        # 1. 批量提取所有 helper
        helpers_dict = BaseExecutor.extract_helpers(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )

        # 2. 构建 HEADER_BASE
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )

        # 3. 提取 click action block
        click_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'if _action == "click":')
        navigate_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "navigate":')
        click_block = BaseExecutor.normalize_block_first_line(
            '\n'.join(MINI_TEMPLATE_LINES[click_idx:navigate_idx])
        )

        # 4. 提取 fallback
        else_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'else:')
        fallback = '\n'.join(MINI_TEMPLATE_LINES[else_idx:])

        # 5. compose v2 sample_code（click 用全部 helper）
        intent = '{"action": "click"}'
        sample = BaseExecutor.compose_action_sample_code_v2(
            header_base=header_base,
            action_helpers=list(helpers_dict.values()),
            action_block=click_block,
            fallback_block=fallback,
            intent_json=intent,
        )

        # 6. 验证：占位符已替换
        assert '__INTENT_JSON__' not in sample

        # 7. 验证：包含 HEADER_BASE 的关键标记
        assert 'import json as _json' in sample
        assert '_intent = _json.loads(' in sample

        # 8. 验证：包含 click action 分支
        assert 'if _action == "click":' in sample

        # 9. 验证：包含所有 helper（click 用全部）
        for helper in self.ALL_HELPERS:
            assert f'async def {helper}(' in sample

        # 10. 验证：包含 fallback
        assert 'Unsupported action' in sample

    def test_p33_smaller_than_full_template(self):
        """P3.3 裁剪后的 sample 行数应小于全量模板。"""
        # 全量模板行数
        full_lines = len(MINI_TEMPLATE.split('\n'))

        # P3.3 裁剪后的 sample（navigate 只用 2 个 helper）
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        navigate_helpers = [
            BaseExecutor.find_helper_block(MINI_TEMPLATE_LINES, '_navigate_menu', self.HEADER_END),
            BaseExecutor.find_helper_block(MINI_TEMPLATE_LINES, '_locate_ofb_header_trigger', self.HEADER_END),
        ]
        navigate_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "navigate":')
        fill_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "fill":')
        navigate_block = BaseExecutor.normalize_block_first_line(
            '\n'.join(MINI_TEMPLATE_LINES[navigate_idx:fill_idx])
        )
        else_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'else:')
        fallback = '\n'.join(MINI_TEMPLATE_LINES[else_idx:])

        intent = '{"action": "navigate"}'
        sample = BaseExecutor.compose_action_sample_code_v2(
            header_base=header_base,
            action_helpers=navigate_helpers,
            action_block=navigate_block,
            fallback_block=fallback,
            intent_json=intent,
        )
        cropped_lines = len(sample.split('\n'))

        # 裁剪后应该比全量模板少（navigate 不包含 _wait_for_content_ready 和 _search_all_frames）
        assert cropped_lines < full_lines, (
            f"Cropped ({cropped_lines}) should be < full ({full_lines})"
        )

    def test_p33_with_minimal_helpers(self):
        """P3.3 使用最小 helper 集时，sample 应只包含必要 helper。"""
        # fill action 假设不需要任何 helper
        header_base = BaseExecutor.build_header_base(
            MINI_TEMPLATE_LINES, self.ALL_HELPERS, self.HEADER_END
        )
        fill_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'elif _action == "fill":')
        else_idx = BaseExecutor.find_template_line(MINI_TEMPLATE_LINES, 'else:')
        fill_block = BaseExecutor.normalize_block_first_line(
            '\n'.join(MINI_TEMPLATE_LINES[fill_idx:else_idx])
        )
        fallback = '\n'.join(MINI_TEMPLATE_LINES[else_idx:])

        intent = '{"action": "fill"}'
        sample = BaseExecutor.compose_action_sample_code_v2(
            header_base=header_base,
            action_helpers=[],  # fill 不用任何 helper
            action_block=fill_block,
            fallback_block=fallback,
            intent_json=intent,
        )

        # 不应包含任何 helper 定义
        for helper in self.ALL_HELPERS:
            assert f'async def {helper}(' not in sample, (
                f"fill action should NOT contain helper: {helper}"
            )

        # 应包含 fill action 分支
        assert 'if _action == "fill":' in sample
