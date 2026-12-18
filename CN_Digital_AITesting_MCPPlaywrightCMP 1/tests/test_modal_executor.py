"""Unit tests for modal_executor (flow/oneforma/intune) — P5-ModalExecutor.

Tests cover:
  1. Template 加载与结构完整性（6 个 action 分支存在）
  2. Executor 类注册与常量定义
  3. sample_code 生成（build_*_modal_executor_sample_code）
  4. AST 语法验证（生成的 sample_code 是合法 Python）
  5. 占位符替换（__INTENT_JSON__ / {FAST_TIMEOUT} 等）
  6. ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 契约一致性
"""
import ast
import json
import re
from pathlib import Path

import pytest

# ============================================================
# 测试目标：3 个项目的 modal_executor
# ============================================================

PROJECTS = [
    {
        "name": "flow",
        "executor_path": "src/mcp_server/projects/flow/modal_executor.py",
        "template_path": "src/mcp_server/projects/flow/templates/modal_template.py.tpl",
        "context": "flow_modal",
        "build_fn": "build_flow_modal_executor_sample_code",
        "class_name": "FlowModalExecutor",
    },
    {
        "name": "oneforma",
        "executor_path": "src/mcp_server/projects/oneforma/modal_executor.py",
        "template_path": "src/mcp_server/projects/oneforma/templates/modal_template.py.tpl",
        "context": "oneforma_modal",
        "build_fn": "build_oneforma_modal_executor_sample_code",
        "class_name": "OneFormaModalExecutor",
    },
    {
        "name": "intune",
        "executor_path": "src/mcp_server/projects/intune/modal_executor.py",
        "template_path": "src/mcp_server/projects/intune/templates/modal_template.py.tpl",
        "context": "intune_modal",
        "build_fn": "build_intune_modal_executor_sample_code",
        "class_name": "IntuneModalExecutor",
    },
]

ROOT = Path(__file__).parent.parent


def _load_template(project: dict) -> str:
    """加载项目 template 内容。"""
    return (ROOT / project["template_path"]).read_text(encoding="utf-8")


def _load_executor_source(project: dict) -> str:
    """加载项目 executor.py 源码。"""
    return (ROOT / project["executor_path"]).read_text(encoding="utf-8")


def _load_shared_helpers() -> str:
    """Load shared_ui_helpers.py.tpl content (P1-Cluster5 v8 dedup base)."""
    return (ROOT / "src/mcp_server/shared_ui_helpers.py.tpl").read_text(encoding="utf-8")


def _build_sample_code(project: dict, intent: dict) -> str:
    """模拟 build_*_modal_executor_sample_code()。

    P1-Cluster5 (v8): mirrors executor's _SAMPLE_CODE_TEMPLATE = shared + project
    pattern so tests verify the runtime sample_code (which includes shared
    helpers like _locate_modal / _locate_modal_button / _collect_modal_tags).
    """
    shared_code = _load_shared_helpers()
    template = _load_template(project)
    combined = shared_code + "\n" + template
    intent_json = json.dumps(intent)
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = combined.replace("__INTENT_JSON__", safe_intent)
    # 替换超时常量占位符（由 encode_custom_code 在运行时替换）
    code = code.replace("{FAST_TIMEOUT}", "5000")
    code = code.replace("{LOAD_TIMEOUT}", "10000")
    code = code.replace("{NAV_TIMEOUT}", "15000")
    return code


# ============================================================
# 1. Template 结构完整性测试
# ============================================================

class TestTemplateStructure:
    """验证 modal template 的结构完整性。"""

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_intent_placeholder(self, project):
        """template 必须包含 __INTENT_JSON__ 占位符。"""
        template = _load_template(project)
        assert "__INTENT_JSON__" in template

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_six_actions(self, project):
        """template 必须包含 6 个 action 分支：click/submit/verify/fill/close/wait。"""
        template = _load_template(project)
        for action in ["click", "submit", "verify", "fill", "close", "wait"]:
            marker = f'_action == "{action}"'
            assert marker in template, f"Action '{action}' not found in {project['name']} template"

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_else_fallback(self, project):
        """template 必须有 else 分支作为 fallback。"""
        template = _load_template(project)
        assert "else:" in template
        assert "Unsupported action" in template

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_timeout_placeholders(self, project):
        """template 必须包含 3 个超时常量占位符。"""
        template = _load_template(project)
        assert "{FAST_TIMEOUT}" in template
        assert "{LOAD_TIMEOUT}" in template
        assert "{NAV_TIMEOUT}" in template

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_diag_dict(self, project):
        """template 必须包含 _diag 诊断字典（P5-ModalDiag）。"""
        template = _load_template(project)
        assert "_diag = {" in template
        assert "modal_found" in template
        assert "button_found" in template

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_locate_modal_helper(self, project):
        """sample_code (shared + project) must include _locate_modal helper.

        P1-Cluster5 (v8): _locate_modal deduped to shared_ui_helpers.py.tpl for
        flow/intune/ups (byte-identical). oneforma keeps OVERRIDDEN local version
        with semantic_snapshot fast-path. Verify the runtime sample_code (which
        includes shared) has the helper available.
        """
        sample_code = _build_sample_code(project, {"action": "click"})
        assert "async def _locate_modal(" in sample_code

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_locate_modal_button_helper(self, project):
        """sample_code (shared + project) must include _locate_modal_button helper.

        P1-Cluster5 (v8): _locate_modal_button deduped to shared_ui_helpers.py.tpl
        for all 4 projects (byte-identical).
        """
        sample_code = _build_sample_code(project, {"action": "click"})
        assert "async def _locate_modal_button(" in sample_code

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_modal_selectors(self, project):
        """sample_code (shared + project) must cover 5 modal selectors.

        P1-Cluster5 (v8): _locate_modal (containing selectors) deduped to shared.
        """
        sample_code = _build_sample_code(project, {"action": "click"})
        for selector in [
            ".ant-modal-wrap:visible",
            ".el-dialog:visible",
            ".ant-modal-confirm:visible",
            "[role='dialog']:visible",
            ".el-message-box:visible",
        ]:
            assert selector in sample_code, f"Selector '{selector}' not found in {project['name']} sample_code"

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_template_has_footer_selectors(self, project):
        """sample_code (shared + project) _locate_modal_button covers footer selectors.

        P1-Cluster5 (v8): _locate_modal_button deduped to shared.
        """
        sample_code = _build_sample_code(project, {"action": "click"})
        assert ".ant-modal-footer" in sample_code
        assert ".el-dialog-footer" in sample_code


# ============================================================
# 2. Executor 类结构测试
# ============================================================

class TestExecutorClass:
    """验证 executor 类的常量定义与注册。"""

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_executor_has_correct_context(self, project):
        """executor CONTEXT 必须正确。"""
        source = _load_executor_source(project)
        assert f'CONTEXT = \'{project["context"]}\'' in source

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_executor_has_six_action_blocks(self, project):
        """executor ACTION_BLOCKS 必须包含 6 个 action。"""
        source = _load_executor_source(project)
        for action in ["click", "submit", "verify", "fill", "close", "wait"]:
            assert f"'{action}': _MODAL_ACTION_{action.upper()}" in source

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_executor_has_six_helpers(self, project):
        """executor HELPER_NAMES 必须包含 6 个 helper（5 async + 1 sync）。"""
        source = _load_executor_source(project)
        for helper in [
            '_wait_for_content_ready',
            '_locate_modal',
            '_locate_modal_button',
            '_normalize_text',
            '_click_with_spa_wait',
            '_collect_modal_tags',
        ]:
            assert f"'{helper}'" in source, f"Helper '{helper}' not in {project['name']} HELPER_NAMES"

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_executor_has_action_helpers_mapping(self, project):
        """executor ACTION_HELPERS 必须为 6 个 action 定义依赖。"""
        source = _load_executor_source(project)
        for action in ["click", "submit", "verify", "fill", "close", "wait"]:
            assert f"'{action}':" in source, f"Action '{action}' not in {project['name']} ACTION_HELPERS"

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_executor_register_called(self, project):
        """executor 必须调用 register() 注册。"""
        source = _load_executor_source(project)
        assert f'{project["class_name"]}.register()' in source

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_executor_has_build_fn(self, project):
        """executor 必须定义 build_*_modal_executor_sample_code 函数。"""
        source = _load_executor_source(project)
        assert f'def {project["build_fn"]}(' in source

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_executor_extends_executor_base(self, project):
        """executor 类必须直接继承 ExecutorBase。"""
        source = _load_executor_source(project)
        assert f'class {project["class_name"]}(ExecutorBase):' in source
        # 确保不是继承 FormExecutor / PageExecutor
        assert 'FormExecutor' not in source.split('class ')[-1].split(':')[0]
        assert 'PageExecutor' not in source.split('class ')[-1].split(':')[0]


# ============================================================
# 3. sample_code 生成与语法验证
# ============================================================

class TestSampleCodeGeneration:
    """验证生成的 sample_code 语法正确。"""

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_click_intent_syntax(self, project):
        """click intent 生成的 sample_code 必须通过 AST 解析。"""
        intent = {
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"context": "modal", "label": "Confirm"}
            }
        }
        code = _build_sample_code(project, intent)
        ast.parse(code)  # Raises SyntaxError if invalid
        assert "__INTENT_JSON__" not in code
        assert "Confirm" in code

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_submit_intent_syntax(self, project):
        """submit intent 生成的 sample_code 必须通过 AST 解析。"""
        intent = {
            "action": "submit",
            "target": {
                "type": "button",
                "semantic_locator": {"context": "modal", "label": "OK"}
            }
        }
        code = _build_sample_code(project, intent)
        ast.parse(code)

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_verify_intent_syntax(self, project):
        """verify intent 生成的 sample_code 必须通过 AST 解析。"""
        intent = {
            "action": "verify",
            "target": {
                "type": "button",
                "semantic_locator": {"context": "modal", "label": "Languages"}
            },
            "expected": "true"
        }
        code = _build_sample_code(project, intent)
        ast.parse(code)

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_fill_intent_syntax(self, project):
        """fill intent 生成的 sample_code 必须通过 AST 解析。"""
        intent = {
            "action": "fill",
            "target": {
                "type": "input",
                "value": "test value",
                "semantic_locator": {"context": "modal", "label": "Name"}
            }
        }
        code = _build_sample_code(project, intent)
        ast.parse(code)

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_close_intent_syntax(self, project):
        """close intent 生成的 sample_code 必须通过 AST 解析。"""
        intent = {
            "action": "close",
            "target": {
                "type": "button",
                "semantic_locator": {"context": "modal"}
            }
        }
        code = _build_sample_code(project, intent)
        ast.parse(code)

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_wait_intent_syntax(self, project):
        """wait intent 生成的 sample_code 必须通过 AST 解析。"""
        intent = {
            "action": "wait",
            "target": {"type": "modal", "semantic_locator": {"context": "modal"}},
            "post_action": {"state": "visible"}
        }
        code = _build_sample_code(project, intent)
        ast.parse(code)

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_timeout_placeholders_replaced(self, project):
        """生成的 sample_code 不应包含未替换的超时占位符。"""
        intent = {"action": "click", "target": {"type": "button"}}
        code = _build_sample_code(project, intent)
        assert "{FAST_TIMEOUT}" not in code
        assert "{LOAD_TIMEOUT}" not in code
        assert "{NAV_TIMEOUT}" not in code

    @pytest.mark.parametrize("project", PROJECTS, ids=[p["name"] for p in PROJECTS])
    def test_intent_with_special_chars(self, project):
        """含单引号的 intent_json 应被正确转义。"""
        intent = {
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"context": "modal", "label": "it's a test"}
            }
        }
        code = _build_sample_code(project, intent)
        ast.parse(code)  # 转义后应能解析


# ============================================================
# 4. 路由集成测试（nl_tools_registry）
# ============================================================

class TestRoutingIntegration:
    """验证 nl_tools_registry.py 的 modal 路由配置。"""

    @pytest.mark.parametrize("project_name,expected_build_fn", [
        ("flow", "build_flow_modal_executor_sample_code"),
        ("oneforma", "build_oneforma_modal_executor_sample_code"),
        ("intune", "build_intune_modal_executor_sample_code"),
    ])
    def test_registry_routes_modal_to_correct_executor(self, project_name, expected_build_fn):
        """nl_tools_registry.py 必须把 modal context 路由到正确的 executor。"""
        registry_path = ROOT / "src" / "mcp_server" / "nl_tools_registry.py"
        source = registry_path.read_text(encoding="utf-8")

        # 验证 import 语句存在
        if project_name == "intune":
            # intune 和 wcx 共用
            assert 'effective_project in ("intune", "wcx")' in source
            assert f'from .projects.intune.modal_executor import {expected_build_fn}' in source
        else:
            assert f'elif effective_project == "{project_name}"' in source
            assert f'from .projects.{project_name}.modal_executor import {expected_build_fn}' in source

    def test_registry_modal_context_branch_exists(self):
        """nl_tools_registry.py 必须有 context == 'modal' 分支。"""
        registry_path = ROOT / "src" / "mcp_server" / "nl_tools_registry.py"
        source = registry_path.read_text(encoding="utf-8")
        assert 'elif context == "modal":' in source

    def test_registry_no_longer_routes_modal_to_form(self):
        """nl_tools_registry.py 不应再把 modal 路由到 form_executor（注释除外）。"""
        registry_path = ROOT / "src" / "mcp_server" / "nl_tools_registry.py"
        source = registry_path.read_text(encoding="utf-8")
        # 找到 modal 分支
        modal_match = re.search(r'elif context == "modal":.*?(?=\n        elif|\n        else)', source, re.DOTALL)
        assert modal_match is not None
        modal_block = modal_match.group(0)
        # 剔除注释行后，modal 分支内不应再引用 form_executor 的 import/build 调用
        code_lines = [ln for ln in modal_block.split('\n') if not ln.strip().startswith('#')]
        code_only = '\n'.join(code_lines)
        assert 'from .projects' in code_only and 'form_executor import' not in code_only
        assert 'build_*_form_executor_sample_code' not in code_only
        assert 'action_codegen_build("flow_form"' not in code_only
        assert 'action_codegen_build("oneforma_form"' not in code_only
        assert 'action_codegen_build("intune_form"' not in code_only


# ============================================================
# 5. 三项目一致性测试
# ============================================================

class TestProjectConsistency:
    """验证 3 个项目的 modal_executor 保持结构一致。"""

    def test_three_projects_have_consistent_actions(self):
        """3 个项目的 template 必须支持相同的 6 个 action。"""
        templates = [_load_template(p) for p in PROJECTS]
        for action in ["click", "submit", "verify", "fill", "close", "wait"]:
            for i, tpl in enumerate(templates):
                assert f'_action == "{action}"' in tpl, \
                    f"Project {PROJECTS[i]['name']} missing action '{action}'"

    def test_three_projects_have_consistent_helpers(self):
        """P6 (v6 Spec) + P1-Cluster5 (v8): modal helper dedup verification.

        Shared helpers (deduped to shared_ui_helpers.py.tpl, NOT in project templates):
          - _normalize_text (P6 v6)
          - _locate_modal (P1-Cluster5 v8 — flow/intune/ups only)
          - _locate_modal_button (P1-Cluster5 v8 — all 4 projects)
          - _collect_modal_tags (P1-Cluster5 v8 — all 4 projects)

        OVERRIDDEN helpers (kept in project templates with marker):
          - _click_with_spa_wait (returns dict/None/JSON, framework-specific)
          - _locate_modal in oneforma (semantic_snapshot fast-path variant)
          - _wait_for_content_ready (small behavioral differences across projects)
        """
        shared_helpers = _load_shared_helpers()
        templates = [_load_template(p) for p in PROJECTS]
        sample_codes = [_build_sample_code(p, {"action": "click"}) for p in PROJECTS]

        # Helpers that should be DEDUPED to shared (not in any project template)
        deduped_helpers = [
            '_normalize_text',
            '_collect_modal_tags',
            '_locate_modal_button',
        ]
        for helper in deduped_helpers:
            # Must be in shared
            assert f'def {helper}(' in shared_helpers or f'async def {helper}(' in shared_helpers, \
                f"Shared helper '{helper}' missing from shared_ui_helpers.py.tpl"
            # Must NOT be in project templates (deduped)
            for i, tpl in enumerate(templates):
                assert f'async def {helper}(' not in tpl and f'def {helper}(' not in tpl, \
                    f"Project {PROJECTS[i]['name']} still has duplicate '{helper}' " \
                    f"(should be deduped to shared_ui_helpers.py.tpl)"

        # _locate_modal: deduped for flow/intune/ups; OVERRIDDEN in oneforma
        assert 'async def _locate_modal(' in shared_helpers, \
            "Shared _locate_modal missing from shared_ui_helpers.py.tpl"
        for i, p in enumerate(PROJECTS):
            if p['name'] == 'oneforma':
                # oneforma keeps OVERRIDDEN local version
                assert 'async def _locate_modal(' in templates[i], \
                    f"Project {p['name']} should have OVERRIDDEN _locate_modal (semantic_snapshot fast-path)"
            else:
                # flow/intune/ups should NOT have it (deduped)
                assert 'async def _locate_modal(' not in templates[i], \
                    f"Project {p['name']} still has duplicate _locate_modal (should be deduped to shared)"

        # OVERRIDDEN helpers — must be in project templates
        overridden_helpers = ['_click_with_spa_wait', '_wait_for_content_ready']
        for helper in overridden_helpers:
            for i, tpl in enumerate(templates):
                assert f'async def {helper}(' in tpl, \
                    f"Project {PROJECTS[i]['name']} missing OVERRIDDEN helper '{helper}'"

        # All helpers must be available in the runtime sample_code (shared + project)
        all_helpers = deduped_helpers + ['_locate_modal'] + overridden_helpers
        for helper in all_helpers:
            for i, sc in enumerate(sample_codes):
                # Check for either async def or def
                assert (f'async def {helper}(' in sc or f'def {helper}(' in sc), \
                    f"Project {PROJECTS[i]['name']} runtime sample_code missing helper '{helper}'"

    def test_three_projects_have_consistent_selectors(self):
        """3 个项目的 sample_code (shared + project) 必须覆盖相同的 modal selector 集合。

        P1-Cluster5 (v8): selectors are in _locate_modal body, which is deduped
        to shared for flow/intune/ups. oneforma has OVERRIDDEN _locate_modal
        but uses the same selectors (only adds semantic_snapshot fast-path).
        """
        sample_codes = [_build_sample_code(p, {"action": "click"}) for p in PROJECTS]
        expected_selectors = [
            ".ant-modal-wrap:visible",
            ".el-dialog:visible",
            ".ant-modal-confirm:visible",
            "[role='dialog']:visible",
            ".el-message-box:visible",
        ]
        for selector in expected_selectors:
            for i, sc in enumerate(sample_codes):
                assert selector in sc, \
                    f"Project {PROJECTS[i]['name']} sample_code missing selector '{selector}'"
