"""
AST 白名单验证测试（静态解析版，不依赖运行时 import）。

验证 _AST_ALLOWED_NAMES 是否覆盖所有 probe 函数，防止未来新增 probe 函数
又漏加白名单导致 "AST_WARNING: Potentially undefined variable" 警告。

运行方式：
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest tests.common.test_ast_whitelist -v
"""

import ast
import re
import unittest
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _extract_whitelist_from_source(source: str) -> set:
    """静态解析 nl_tools_registry.py，提取 _AST_ALLOWED_NAMES 集合内容。

    避免触发 mcp_server 包的相对导入链。
    """
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "_AST_ALLOWED_NAMES":
                    # 期望右侧是 set(...) | {...} 表达式
                    # 我们递归收集所有字符串字面量
                    strings = set()
                    for sub in ast.walk(node.value):
                        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                            strings.add(sub.value)
                    return strings
    return set()


def _extract_probe_func_names(source: str) -> set:
    """静态解析 probes.py，提取所有 _ 开头的函数名。"""
    tree = ast.parse(source)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_"):
                names.add(node.name)
    return names


class TestAstWhitelist(unittest.TestCase):
    """验证 _AST_ALLOWED_NAMES 白名单完整性（静态解析，不 import 运行时模块）。"""

    @classmethod
    def setUpClass(cls):
        cls.registry_path = _PROJECT_ROOT / "src" / "mcp_server" / "nl_tools_registry.py"
        cls.probes_path = _PROJECT_ROOT / "src" / "mcp_server" / "probes.py"
        cls.registry_source = cls.registry_path.read_text(encoding="utf-8")
        cls.probes_source = cls.probes_path.read_text(encoding="utf-8")
        cls.whitelist = _extract_whitelist_from_source(cls.registry_source)
        # Helper names in the whitelist may be defined in per-project template
        # files (.py.tpl) or runtime-injected by playwright_manager.py rather
        # than in probes.py. Collect those auxiliary sources so the
        # "no unused probe" check does not flag legitimate template/runtime
        # helpers as dead names.
        cls.aux_helper_sources = []
        templates_glob = (_PROJECT_ROOT / "src" / "mcp_server" / "projects").rglob("*.py.tpl")
        for tpl in templates_glob:
            try:
                cls.aux_helper_sources.append(tpl.read_text(encoding="utf-8"))
            except OSError:
                pass
        playwright_manager_path = _PROJECT_ROOT / "src" / "playwright_server" / "playwright_manager.py"
        if playwright_manager_path.exists():
            cls.aux_helper_sources.append(playwright_manager_path.read_text(encoding="utf-8"))

    def test_whitelist_extracted(self):
        """白名单能被静态解析提取。"""
        self.assertTrue(len(self.whitelist) > 10,
                        f"白名单提取失败，得到空集合。源文件: {self.registry_path}")

    def test_probe_functions_all_in_whitelist(self):
        """probes.py 中所有 _ 开头的函数定义必须在 _AST_ALLOWED_NAMES 中。

        根因：AST 校验在 encode_custom_code 中进行（probe 函数尚未注入），
        若 probe 函数未加白名单，模板中调用会产生 "未定义变量" 警告。
        """
        probe_func_names = _extract_probe_func_names(self.probes_source)
        # _asyncio 是 probe 内部 `import asyncio as _asyncio`，不算函数
        missing = probe_func_names - self.whitelist - {"_asyncio"}
        self.assertFalse(
            missing,
            f"Probe 函数未加入 _AST_ALLOWED_NAMES: {sorted(missing)}. "
            f"请在 nl_tools_registry.py 的 _AST_ALLOWED_NAMES 中补全。",
        )

    def test_screaming_snake_detection_logic_exists(self):
        """验证 _validate_generated_script 中存在 SCREAMING_SNAKE 检测逻辑。"""
        # 静态检查源码中包含 SCREAMING_SNAKE 正则与 raise 逻辑
        self.assertIn("_SCREAMING_SNAKE", self.registry_source,
                      "TrimSafety P3 SCREAMING_SNAKE 检测逻辑缺失")
        self.assertIn("placeholder residue detected", self.registry_source,
                      "TrimSafety P3 raise 逻辑缺失")

    def test_known_probes_in_whitelist(self):
        """已知 probe 函数必须在白名单中（防止误删）。"""
        known_probes = {
            "_click_blank_to_dismiss", "_is_element_disabled", "_find_icon",
            "_probe_actual_label", "_levenshtein", "_attach_probe_meta",
            "_extract_actual_label_from_trail", "_extract_dom_signature",
            "_probes_click_menu_item", "_probes_normalize_icon",
            "_attach_lightweight_verify",  # P2.3-ProbeVerify
        }
        missing = known_probes - self.whitelist
        self.assertFalse(missing, f"已知 probe 函数未在白名单: {sorted(missing)}")

    def test_builtins_keyword_in_whitelist(self):
        """验证白名单包含 builtins 关键字标记（说明 set(dir(builtins)) 存在）。"""
        # 静态检查：源码中应包含 set(dir(builtins))
        self.assertIn("set(dir(builtins))", self.registry_source,
                      "白名单未包含 set(dir(builtins))，builtins 不会被加入")

    def test_template_globals_in_whitelist(self):
        """脚本模板注入的全局名必须在白名单中。

        The set below must mirror encode_custom_code's template imports
        (nl_tools_registry.py) — it does NOT import os. "os" was previously
        listed here by mistake (no template injects it).
        """
        template_globals = {
            "page", "json", "asyncio", "re", "uuid",
            "datetime", "timezone", "timedelta", "logger",
            "FAST_TIMEOUT", "LOAD_TIMEOUT", "NAV_TIMEOUT",
        }
        missing = template_globals - self.whitelist
        self.assertFalse(missing, f"模板全局名未在白名单: {sorted(missing)}")

    def test_timeout_placeholders_pattern(self):
        """验证超时常量占位符替换逻辑存在。"""
        for placeholder in ("{FAST_TIMEOUT}", "{LOAD_TIMEOUT}", "{NAV_TIMEOUT}"):
            self.assertIn(placeholder, self.registry_source,
                          f"占位符 {placeholder} 替换逻辑缺失")

    def test_no_unused_probe_in_whitelist(self):
        """Whitelist probe-like names must be defined in probes.py, a template file, or playwright_manager.

        Note: probe functions in probes.py are defined inside the PROBES_CODE
              string constant and cannot be extracted via top-level AST, so we
              match against source text instead. Template helpers (e.g.
              _click_with_spa_wait, _locate_page_button) live in the per-project
              .py.tpl files, and runtime helpers (e.g. _dismiss_popups) are
              injected by playwright_manager.py — all are legitimate whitelist
              members.
        """
        # Names in the whitelist starting with _ (exclude builtins / module globals)
        whitelist_probe_like = {n for n in self.whitelist
                                if n.startswith("_") and not n.startswith("__")}
        # Known non-probe whitelist entries (internal aliases used by the module)
        known_non_probe = {"_asyncio", "_re_for_ast", "_stdjson"}
        suspicious = whitelist_probe_like - known_non_probe
        # Check each name against probes.py, then fall back to the auxiliary
        # template / runtime helper sources.
        truly_missing = []
        for name in suspicious:
            # Match a function definition pattern: async def name( or def name(
            pattern = rf"(async\s+def|def)\s+{re.escape(name)}\s*\("
            if re.search(pattern, self.probes_source):
                continue
            if any(re.search(pattern, src) for src in self.aux_helper_sources):
                continue
            truly_missing.append(name)
        # Allow 0 genuinely missing names
        self.assertEqual(len(truly_missing), 0,
                         f"{len(truly_missing)} names in whitelist are not defined in "
                         f"probes.py, template files, or playwright_manager.py: "
                         f"{sorted(truly_missing)}")


if __name__ == "__main__":
    unittest.main()
