"""P1 Semantic Snapshot Fast-Path 单元测试。

验证 form_executor 的 P1 fast-path 逻辑：
  1. JSON 注入正确性 — __INTENT_JSON__ / __SEMANTIC_SNAPSHOT_JSON__ 占位符正确替换，
     无 "Expecting value: line 1 column 1 (char 0)" 错误（__pycache__ 回归 Bug）
  2. snapshot 为空时 fast-path 不触发 — 回退到原始 6 层 cascade（向后兼容）
  3. snapshot 非空时 fast-path 触发 — _intune_locate_form 优先用 snapshot 选择器
  4. 缩进一致性 — sample_code 经 encode_custom_code 后无 "unexpected indent"
  5. 所有项目 executor 导入路径正确 — intune/oneforma/flow/wcx
  6. locked testscript 不受影响 — fast-path 只在 structured_intent_executor 路径触发

回归 Bug 背景：
  2026-06-30 发现 __pycache__ 缓存了旧版 form_executor.py，导致运行时加载的
  sample_code 不包含 P1 头部（_intent = _json.loads(...) / _semantic_snapshot = _json.loads(...)），
  但保留了 _intune_locate_form 中的 _semantic_snapshot 引用 → NameError 被 except 捕获
  → 错误表现为 "Expecting value"（实际是 NameError: _semantic_snapshot 未定义）。
  修复：清除 __pycache__ + 重启 MCP Server。
"""
import ast
import json
import base64
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.mcp_server.nl_tools_registry import encode_custom_code
from src.mcp_server.config_loader import get_semantic_snapshot
from src.mcp_server.projects.intune.form_executor import build_intune_form_executor_sample_code
from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
from src.mcp_server.projects.oneforma.form_executor import build_oneforma_form_executor_sample_code
from src.mcp_server.projects.flow.form_executor import build_flow_form_executor_sample_code


# ============================================================
# 测试数据
# ============================================================

INTENT_FORM_FILL_NO_PROJECT = json.dumps({
    "action": "fill",
    "target": {
        "type": "input",
        "semantic_locator": {"context": "form", "label": "Group Name"}
    },
    "value": "User-user004-g"
})

INTENT_FORM_FILL_WITH_PROJECT_WCX = json.dumps({
    "action": "fill",
    "target": {
        "type": "input",
        "semantic_locator": {"context": "form", "label": "Group Name"}
    },
    "value": "User-user004-g",
    "project": "wcx"
})

INTENT_TABLE_CLICK = json.dumps({
    "action": "click",
    "target": {
        "type": "link",
        "semantic_locator": {"context": "table", "column": "Name", "row": "first"}
    },
    "value": "test_link"
})


# ============================================================
# Test 1: JSON 注入正确性（回归 __pycache__ Bug）
# ============================================================

class TestJsonInjection:
    """验证 __INTENT_JSON__ / __SEMANTIC_SNAPSHOT_JSON__ 占位符正确替换。

    回归 Bug：__pycache__ 缓存旧版 form_executor.py，导致 sample_code 缺少头部，
    运行时报 "Expecting value: line 1 column 1 (char 0)"。
    """

    def test_intent_json_placeholder_replaced(self):
        """__INTENT_JSON__ 占位符应被替换为实际 JSON 字符串。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        assert "__INTENT_JSON__" not in sample, "__INTENT_JSON__ 占位符未替换"

    def test_snapshot_json_placeholder_replaced(self):
        """__SEMANTIC_SNAPSHOT_JSON__ 占位符应被替换为实际 JSON 字符串。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        assert "__SEMANTIC_SNAPSHOT_JSON__" not in sample, "__SEMANTIC_SNAPSHOT_JSON__ 占位符未替换"

    def test_intent_json_loads_succeeds(self):
        """生成的 _intent = _json.loads('...') 应能正确解析，无 Expecting value 错误。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        # 找到 _intent = _json.loads(...) 行
        intent_line = None
        for line in sample.split('\n'):
            if '_intent = _json.loads' in line:
                intent_line = line.strip()
                break
        assert intent_line is not None, "sample_code 缺少 _intent = _json.loads(...) 行"

        # 执行该行，验证 json.loads 不抛异常（需注入 _json 到 namespace）
        namespace = {'_json': json, 'json': json}
        exec(intent_line, namespace)
        assert namespace['_intent']['action'] == 'fill'
        assert namespace['_intent']['target']['semantic_locator']['label'] == 'Group Name'

    def test_snapshot_json_loads_succeeds_empty(self):
        """snapshot 为空 dict {} 时，_semantic_snapshot = _json.loads('{}') 应成功。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        snapshot_line = None
        for line in sample.split('\n'):
            if '_semantic_snapshot = _json.loads' in line:
                snapshot_line = line.strip()
                break
        assert snapshot_line is not None, "sample_code 缺少 _semantic_snapshot = _json.loads(...) 行"

        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        # intent 无 project 字段 → 默认 "intune" → intune 无 snapshot → {}
        assert namespace['_semantic_snapshot'] == {}

    def test_snapshot_json_loads_succeeds_nonempty(self):
        """snapshot 非空时（wcx 项目），_semantic_snapshot 应包含 form/table/icon 选择器。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_WITH_PROJECT_WCX)
        snapshot_line = None
        for line in sample.split('\n'):
            if '_semantic_snapshot = _json.loads' in line:
                snapshot_line = line.strip()
                break
        assert snapshot_line is not None

        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        snapshot = namespace['_semantic_snapshot']
        assert 'form' in snapshot, "wcx snapshot 应包含 form 选择器"
        assert 'blade_form' in snapshot['form'], "wcx form snapshot 应包含 blade_form"
        assert 'table' in snapshot, "wcx snapshot 应包含 table 选择器"

    def test_snapshot_json_with_single_quotes_in_selectors(self):
        """snapshot 中的 CSS 选择器含单引号（如 iframe[src*='reactblade']）时，JSON 应正确转义。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_WITH_PROJECT_WCX)
        snapshot_line = None
        for line in sample.split('\n'):
            if '_semantic_snapshot = _json.loads' in line:
                snapshot_line = line.strip()
                break

        # 验证含单引号的 CSS 选择器能正确解析
        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        snapshot = namespace['_semantic_snapshot']
        iframe_sel = snapshot['form']['iframe_form']
        assert "reactblade" in iframe_sel, "iframe_form 选择器应包含 reactblade"

    def test_full_script_exec_no_expecting_value_error(self):
        """完整脚本经 encode_custom_code 包装后，exec 应无 'Expecting value' 错误。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        encoded = encode_custom_code(sample)
        full_code = base64.b64decode(encoded).decode('utf-8')

        # exec 完整脚本（page=None 会失败，但不应是 JSON 解析错误）
        namespace = {'page': None}
        exec(full_code, namespace)

        import asyncio
        async def run():
            return await namespace['__exec__']()
        result = asyncio.run(run())

        result_obj = json.loads(result)
        # 应为 passed/failed，而非 "Expecting value" JSON 解析错误
        assert result_obj['status'] in ('passed', 'failed'), \
            f"脚本执行应返回 passed/failed，而非 JSON 解析错误: {result}"
        assert 'Expecting value' not in result_obj.get('error', ''), \
            f"不应出现 'Expecting value' 错误（__pycache__ 回归 Bug）: {result_obj.get('error')}"


# ============================================================
# Test 2: Fast-Path 触发逻辑（向后兼容）
# ============================================================

class TestFastPathTrigger:
    """验证 fast-path 在 snapshot 为空时不触发，回退到原始 cascade。"""

    def test_fast_path_skipped_when_snapshot_empty(self):
        """snapshot 为空时，_snap_form = {}.get('form', {}) → if _snap_form: False → 跳过 fast-path。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        # 验证 fast-path 代码存在但不会执行（因为 _semantic_snapshot 是 {}）
        assert '_snap_form = _semantic_snapshot.get("form", {})' in sample
        assert 'if _snap_form:' in sample

        # 验证 _semantic_snapshot 是空 dict
        snapshot_line = [l.strip() for l in sample.split('\n')
                         if '_semantic_snapshot = _json.loads' in l][0]
        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        assert namespace['_semantic_snapshot'] == {}, \
            "无 project 字段时，snapshot 应为空 dict（intune 无 snapshot 定义）"

    def test_fast_path_triggered_when_snapshot_nonempty(self):
        """snapshot 非空时（wcx），_snap_form 包含 form 选择器 → fast-path 代码会执行。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_WITH_PROJECT_WCX)
        snapshot_line = [l.strip() for l in sample.split('\n')
                         if '_semantic_snapshot = _json.loads' in l][0]
        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        snapshot = namespace['_semantic_snapshot']

        # 验证 snapshot 包含 form 选择器，fast-path 会触发
        assert snapshot.get('form', {}).get('blade_form') is not None
        assert snapshot.get('form', {}).get('modal_form') is not None

    def test_fallback_cascade_present(self):
        """原始 6 层 cascade 应保留作为 fallback（snapshot 全部 miss 时）。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        # 验证 fallback cascade 代码存在
        assert '.ms-Dialog:visible' in sample, "fallback cascade 应包含 .ms-Dialog 定位"
        assert 'iframe' in sample.lower(), "fallback cascade 应包含 iframe 定位"


# ============================================================
# Test 3: 缩进一致性（encode_custom_code 处理后）
# ============================================================

class TestIndentationConsistency:
    """验证 sample_code 经 encode_custom_code 后无 unexpected indent。"""

    def test_syntax_valid_after_encode(self):
        """encode_custom_code 包装后的完整脚本应通过 ast.parse 语法检查。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        encoded = encode_custom_code(sample)
        full_code = base64.b64decode(encoded).decode('utf-8')

        # ast.parse 不抛 SyntaxError 即表示缩进一致
        tree = ast.parse(full_code)
        assert tree is not None

    def test_syntax_valid_with_wcx_snapshot(self):
        """wcx snapshot（含单引号 CSS 选择器）经 encode_custom_code 后语法正确。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_WITH_PROJECT_WCX)
        encoded = encode_custom_code(sample)
        full_code = base64.b64decode(encoded).decode('utf-8')

        tree = ast.parse(full_code)
        assert tree is not None

    def test_no_unexpected_indent_in_sample_code(self):
        """sample_code 第一行无前导空格，后续行缩进一致。"""
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        lines = sample.split('\n')
        # 第一行应无前导空格（紧贴 '''）
        assert lines[0] == lines[0].lstrip(), \
            f"sample_code 第一行不应有前导空格: {lines[0][:50]}"


# ============================================================
# Test 4: 所有项目 executor 导入路径正确
# ============================================================

class TestProjectImportPaths:
    """验证所有项目的 executor 导入路径正确（重构后统一为 .projects.{project}.{executor}）。

    回归 Bug：nl_tools_registry.py 曾使用旧路径 from .intune_formexecutor import ...，
    导致 No module named 'src.mcp_server.intune_formexecutor'。
    """

    def test_intune_form_executor_import(self):
        from src.mcp_server.projects.intune.form_executor import build_intune_form_executor_sample_code
        assert callable(build_intune_form_executor_sample_code)

    def test_intune_table_executor_import(self):
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        assert callable(build_intune_table_executor_sample_code)

    def test_intune_page_executor_import(self):
        from src.mcp_server.projects.intune.page_executor import build_intune_page_executor_sample_code
        assert callable(build_intune_page_executor_sample_code)

    def test_oneforma_form_executor_import(self):
        from src.mcp_server.projects.oneforma.form_executor import build_oneforma_form_executor_sample_code
        assert callable(build_oneforma_form_executor_sample_code)

    def test_flow_form_executor_import(self):
        from src.mcp_server.projects.flow.form_executor import build_flow_form_executor_sample_code
        assert callable(build_flow_form_executor_sample_code)

    def test_all_projects_have_init_py(self):
        """每个项目目录都应有 __init__.py（包结构完整）。"""
        projects_dir = PROJECT_ROOT / "src" / "mcp_server" / "projects"
        for project_name in ("intune", "oneforma", "flow", "wcx", "ups"):
            init_file = projects_dir / project_name / "__init__.py"
            assert init_file.exists(), f"{project_name} 项目缺少 __init__.py"


# ============================================================
# Test 5: get_semantic_snapshot 配置加载
# ============================================================

class TestGetSemanticSnapshot:
    """验证 get_semantic_snapshot 函数正确加载 .gen.yaml + .yaml 合并的 snapshot。"""

    def test_intune_snapshot_empty(self):
        """intune 项目未定义 semantic_snapshot → 返回 {}。"""
        snapshot = get_semantic_snapshot("intune")
        assert snapshot == {}, f"intune snapshot 应为空: {snapshot}"

    def test_wcx_snapshot_has_form(self):
        """wcx 项目在 wcx.yaml 中定义了 semantic_snapshot.form。"""
        snapshot = get_semantic_snapshot("wcx")
        assert 'form' in snapshot, "wcx snapshot 应包含 form"
        assert 'blade_form' in snapshot['form'], "wcx form 应包含 blade_form"
        assert 'container' in snapshot['form'], "wcx form 应包含 container"

    def test_wcx_snapshot_has_table(self):
        """wcx 项目在 wcx.yaml 中定义了 semantic_snapshot.table。"""
        snapshot = get_semantic_snapshot("wcx")
        assert 'table' in snapshot, "wcx snapshot 应包含 table"

    def test_wcx_snapshot_has_icon(self):
        """wcx 项目在 wcx.yaml 中定义了 semantic_snapshot.icon。"""
        snapshot = get_semantic_snapshot("wcx")
        assert 'icon' in snapshot, "wcx snapshot 应包含 icon"
        assert snapshot['icon']['impl'] == 'i', "wcx icon impl 应为 'i' (Fluent UI)"

    def test_default_snapshot_empty(self):
        """default 项目未定义 semantic_snapshot → 返回 {}。"""
        snapshot = get_semantic_snapshot("default")
        assert snapshot == {}

    def test_nonexistent_project_snapshot_empty(self):
        """不存在的项目 → 返回 {}（不抛异常）。"""
        snapshot = get_semantic_snapshot("nonexistent_project_xyz")
        assert snapshot == {}


# ============================================================
# Test 6: 向后兼容性 — locked testscript 不受影响
# ============================================================

class TestBackwardCompatibility:
    """验证 fast-path 不影响 locked testscript（历史脚本直接通过 execute_script 执行）。

    fast-path 只在 structured_intent_executor 工具路径中触发，
    locked testscript 通过 execute_script 工具直接执行，不经过 form_executor。
    """

    def test_locked_script_does_not_use_structured_intent_executor(self):
        """locked testscript 不经过 structured_intent_executor → 不受 fast-path 影响。

        structured_intent_executor 是 MCP 工具（闭包），locked testscript 是历史脚本，
        两者通过不同的 MCP 工具调用，互不干扰。这里验证注册函数和 execute_script 都存在。
        """
        from src.mcp_server.nl_tools_registry import register_nl_tools
        from src.mcp_server.playwright_tools import execute_script
        # 注册函数和 execute_script 都存在且可调用
        assert callable(register_nl_tools)
        assert callable(execute_script)

    def test_fast_path_safe_when_snapshot_empty(self):
        """即使经过 structured_intent_executor，snapshot 为空时 fast-path 不触发。

        intune 项目无 snapshot 定义 → _semantic_snapshot = {} → _snap_form = {}
        → if _snap_form: False → 跳过 fast-path → 回退到原始 6 层 cascade
        """
        sample = build_intune_form_executor_sample_code(INTENT_FORM_FILL_NO_PROJECT)
        # 验证 fast-path 条件检查存在
        assert 'if _snap_form:' in sample
        # 验证 _semantic_snapshot 是空 dict（intune 无 snapshot）
        snapshot_line = [l.strip() for l in sample.split('\n')
                         if '_semantic_snapshot = _json.loads' in l][0]
        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        assert namespace['_semantic_snapshot'] == {}


# ============================================================
# Test 7: table_executor 也支持 fast-path（P2 预留）
# ============================================================

class TestTableExecutorCompatibility:
    """验证 table_executor 的导入路径和基本功能正确（P2 将扩展 table fast-path）。"""

    def test_table_executor_import_ok(self):
        """intune table_executor 导入路径正确。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        assert callable(build_intune_table_executor_sample_code)

    def test_table_executor_generates_valid_syntax(self):
        """table_executor 生成的 sample_code 语法正确。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        sample = build_intune_table_executor_sample_code(INTENT_TABLE_CLICK)
        # ast.parse 验证语法
        encoded = encode_custom_code(sample)
        full_code = base64.b64decode(encoded).decode('utf-8')
        tree = ast.parse(full_code)
        assert tree is not None


# ============================================================
# Test 8: Table Executor P2 Fast-Path（新增）
# ============================================================

INTENT_TABLE_CLICK_WCX = json.dumps({
    "action": "click",
    "target": {
        "type": "link",
        "semantic_locator": {"context": "table", "column": "Name", "row": "first"}
    },
    "value": "test_link",
    "project": "wcx"
})


class TestTableExecutorFastPath:
    """验证 table_executor 的 P2 fast-path 逻辑（与 form_executor P1 对称）。"""

    def test_table_snapshot_json_placeholder_replaced(self):
        """__SEMANTIC_SNAPSHOT_JSON__ 占位符应被替换。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        sample = build_intune_table_executor_sample_code(INTENT_TABLE_CLICK_WCX)
        assert "__SEMANTIC_SNAPSHOT_JSON__" not in sample

    def test_table_snapshot_loads_succeeds_nonempty(self):
        """wcx 项目的 table snapshot 应包含 container/row/cell 选择器。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        sample = build_intune_table_executor_sample_code(INTENT_TABLE_CLICK_WCX)
        snapshot_line = None
        for line in sample.split('\n'):
            if '_semantic_snapshot = _json.loads' in line:
                snapshot_line = line.strip()
                break
        assert snapshot_line is not None

        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        snapshot = namespace['_semantic_snapshot']
        assert 'table' in snapshot, "wcx snapshot 应包含 table 选择器"
        assert 'container' in snapshot['table'], "table snapshot 应包含 container"
        assert 'row' in snapshot['table'], "table snapshot 应包含 row"
        assert 'cell' in snapshot['table'], "table snapshot 应包含 cell"

    def test_table_fast_path_skipped_when_snapshot_empty(self):
        """snapshot 为空时（intune），table fast-path 不触发，回退到原始 cascade。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        # intune 项目无 table snapshot
        sample = build_intune_table_executor_sample_code(INTENT_TABLE_CLICK)
        assert '_snap_table = _semantic_snapshot.get("table", {})' in sample
        assert 'if _snap_table:' in sample

        # 验证 _semantic_snapshot 是空 dict
        snapshot_line = [l.strip() for l in sample.split('\n')
                         if '_semantic_snapshot = _json.loads' in l][0]
        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        assert namespace['_semantic_snapshot'] == {}

    def test_table_fast_path_triggered_when_snapshot_nonempty(self):
        """snapshot 非空时（wcx），_snap_table 包含 container → fast-path 会触发。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        sample = build_intune_table_executor_sample_code(INTENT_TABLE_CLICK_WCX)
        snapshot_line = [l.strip() for l in sample.split('\n')
                         if '_semantic_snapshot = _json.loads' in l][0]
        namespace = {'_json': json, 'json': json}
        exec(snapshot_line, namespace)
        snapshot = namespace['_semantic_snapshot']
        assert snapshot.get('table', {}).get('container') == '.ms-DetailsList'

    def test_table_fallback_cascade_present(self):
        """原始 3 层 cascade 应保留作为 fallback。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        sample = build_intune_table_executor_sample_code(INTENT_TABLE_CLICK)
        assert '.ms-DetailsList' in sample, "fallback cascade 应包含 ms-DetailsList"
        assert '.azc-listView' in sample, "fallback cascade 应包含 azc-listView"
        assert '.azc-grid' in sample, "fallback cascade 应包含 azc-grid"

    def test_table_snapshot_table_type_mapping(self):
        """snapshot-table 类型在 _intune_wait_table_data 和 _intune_locate_cell 中映射到 ms-DetailsList。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        sample = build_intune_table_executor_sample_code(INTENT_TABLE_CLICK_WCX)
        # 验证 snapshot-table 映射逻辑存在
        assert 'if table_type == "snapshot-table":' in sample
        assert 'table_type = "ms-DetailsList"' in sample

    def test_table_syntax_valid_after_encode_wcx(self):
        """wcx table snapshot 经 encode_custom_code 后语法正确。"""
        from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
        sample = build_intune_table_executor_sample_code(INTENT_TABLE_CLICK_WCX)
        encoded = encode_custom_code(sample)
        full_code = base64.b64decode(encoded).decode('utf-8')
        tree = ast.parse(full_code)
        assert tree is not None


if __name__ == '__main__':
    pytest.main([__file__, '-v', '--tb=short'])
