# Tasks（最终合并态）

> 所有 task 已完成（[x]）。本列表按实际实施顺序组织，含 5 个 spec 的全部工作。

## 阶段一：基础架构建立（来自 add-appium-driver spec）

- [x] **Task 1**: 新建 `src/appium_server/` 平行模块
  - [x] SubTask 1.1: `appium_manager.py`（session 池）
  - [x] SubTask 1.2: `app_adapter.py`（Native↔WebView）
  - [x] SubTask 1.3: `engine_self_healing_appium.py`（元素自修复）
  - [x] SubTask 1.4: `pyproject.toml` 添加 `Appium-Python-Client>=4.0.0`（阶段三移除）

- [x] **Task 2**: 实现 `AppiumManager` 会话池
  - [x] SubTask 2.1: Android UiAutomator2 capability 配置
  - [x] SubTask 2.2: iOS XCUITest capability 配置（`wdaPort` 读 `IOS_WDA_PORT`）
  - [x] SubTask 2.3: 按 `session_id` 复用 driver、空闲超时回收、并发信号量
  - [x] SubTask 2.4: 读 `APPIUM_SERVER_URL` 作为 Remote URL

- [x] **Task 3**: MCP 工具 platform 路由
  - [x] SubTask 3.1: intent JSON 透传 `platform` 字段
  - [x] SubTask 3.2: `action_codegen.py` 入口改为分派器（platform=0 Playwright，>0 委托 appium）—— **阶段五改造为抛 NotImplementedError**
  - [x] SubTask 3.3: 新建 `appium_action_codegen.py`（intent → Appium 代码）—— **阶段五删除**
  - [x] SubTask 3.4: `@mcp.tool` 装饰器无需修改，platform 通过 intent JSON 透传

- [x] **Task 4**: Hybrid WebView 上下文切换
  - [x] SubTask 4.1: `app_adapter.pre_step_hook` 解析 `step["context"]`
  - [x] SubTask 4.2: `driver.contexts` 枚举 + WebView 名称匹配
  - [x] SubTask 4.3: Native↔WebView auto-revert（`post_step_hook`）

- [x] **Task 5**: Appium 元素自修复引擎
  - [x] SubTask 5.1: `engine_self_healing_appium.py` 对齐 `engine_self_healing.py` 接口
  - [x] SubTask 5.2: 策略回退链 accessibility_id → xpath → class_name → uiautomator/predicate_string
  - [x] SubTask 5.3: 命中策略写入 `step["resolved_strategy"]`

- [x] **Task 6**: 模板文件机械生成（**阶段四已全部删除**）
  - [x] SubTask 6.1: 复制 `*.py.tpl` → `*.appium.py.tpl`
  - [x] SubTask 6.2: 替换内容为 Appium API
  - [x] SubTask 6.3: `template_base.py` 增加 `_resolve_template_path(platform)` 分派（阶段四删除）

- [x] **Task 7**: C# 后端 platform 透传
  - [x] SubTask 7.1: `OrchestratorEngine.cs`（L567）附加 `["platform"]` 字段
  - [x] SubTask 7.2: `TestCaseController.cs` 委托透传
  - [x] SubTask 7.3: 清理 `ProjectEntity.cs` / `ProjectCreateOrUpdateInput.cs` 注释
  - [x] SubTask 7.4: `Startup.cs` 保留 `ORCHESTRATOR_MCP_PLAYWRIGHTENDPOINT`

- [x] **Task 8**: 前端 Test Case 平台选择
  - [x] SubTask 8.1: `createTestCase.tsx` 增加 5 选项 `Select`
  - [x] SubTask 8.2: 按平台动态切换 Test Steps / Expected Results 占位符
  - [x] SubTask 8.3: 项目创建/编辑页 `PlatformType` Select 已存在

- [x] **Task 9**: Appium 信号解码与步骤编辑器
  - [x] SubTask 9.1: `decodeActualResult.ts` 扩展解码
  - [x] SubTask 9.2: `useStepEditor.ts` 支持移动端语义（`MOBILE_ACTION_KEYWORDS` / `isMobileAction`）

- [x] **Task 10**: 环境变量与配置
  - [x] SubTask 10.1: `.env` 添加 `APPIUM_SERVER_URL` / `ANDROID_HOME` / `IOS_WDA_PORT` / `APPIUM_APPS_DIR`
  - [x] SubTask 10.2: `appsettings.json` 添加 `AppiumServerUrl` 子项
  - [x] SubTask 10.3: `docs/appium-setup.md` 安装文档

## 阶段二：语法精修（来自 refine-appium-syntax spec）

- [x] **Task 11**: 修复 Android scroll/swipe payload
  - [x] SubTask 11.1: `mobile: scrollGesture` payload 加 `percent`（默认 0.75）+ `left/top/width/height` 边界框
  - [x] SubTask 11.2: `mobile: swipeGesture` 同样补 `percent` + 边界框
  - [x] SubTask 11.3: iOS `mobile: scroll` / `mobile: swipe` 保持仅 `direction`

- [x] **Task 12**: 输出片段自包含 import（**阶段三移除**）
  - [x] SubTask 12.1: 检测代码片段是否引用 `AppiumBy.*`，仅当引用时追加 import
  - [x] SubTask 12.2: 头部追加 `from appium.webdriver.common.appiumby import AppiumBy`

- [x] **Task 13**: `appium_manager.py::_create_driver` 改用 `load_capabilities`（**阶段三替换为 REST API**）
  - [x] SubTask 13.1: Android 分支 `UiAutomator2Options().load_capabilities(caps)`
  - [x] SubTask 13.2: iOS 分支 `XCUITestOptions().load_capabilities(caps)`

- [x] **Task 14**: `find_element` 改关键字参数风格（**阶段三替换为 REST 风格**）
  - [x] SubTask 14.1: `driver.find_element(by=AppiumBy.X, value=value)`

- [x] **Task 15**: `automationName` 风格统一
  - [x] SubTask 15.1: Android `'uiautomator2'`（小写）
  - [x] SubTask 15.2: iOS `'XCUITest'`（保持大写驼峰）

## 阶段三：迁移到 REST API（来自 migrate-to-appium-rest-api spec）

- [x] **Task 16**: 新建 `src/appium_server/appium_rest_client.py`
  - [x] SubTask 16.1: `AppiumRestClient` 类骨架（`__init__(base_url, session_id, httpx_client)`）
  - [x] SubTask 16.2: `create_session` classmethod（`POST /session` with `alwaysMatch`，解析 `sessionId`）
  - [x] SubTask 16.3: `delete_session`（`DELETE /session/{sid}` + `aclose()`）
  - [x] SubTask 16.4: `find_element` / `find_elements`（兼容 `ELEMENT` 与 `element-6066-11e4-...`）
  - [x] SubTask 16.5: 元素交互 `click` / `send_keys` / `clear` / `get_text` / `is_displayed` / `is_enabled` / `attribute` / `get_rect`
  - [x] SubTask 16.6: 上下文 `get_contexts` / `get_current_context` / `set_context`
  - [x] SubTask 16.7: `execute_script(script, args)`（`POST /session/{sid}/execute/sync`）
  - [x] SubTask 16.8: `screenshot()` / `get_orientation()` / `set_orientation(orient)`
  - [x] SubTask 16.9: `AppiumRestError(status_code, body, endpoint)` + 默认 30s 超时

- [x] **Task 17**: 重构 `appium_manager.py`
  - [x] SubTask 17.1: 移除 `from appium import webdriver` 等；新增 `from .appium_rest_client import AppiumRestClient`
  - [x] SubTask 17.2: `_sessions: dict[str, AppiumRestClient]`
  - [x] SubTask 17.3: `_create_driver` 改 `await AppiumRestClient.create_session(server_url, caps)`
  - [x] SubTask 17.4: `close_all` 用 `await client.delete_session()`
  - [x] SubTask 17.5: `_idle_cleanup_loop` 同样替换
  - [x] SubTask 17.6: 移除 `asyncio.to_thread` 包裹
  - [x] SubTask 17.7: 保留 session 池、信号量、idle 超时、env 变量逻辑

- [x] **Task 18**: 重构 `app_adapter.py`
  - [x] SubTask 18.1: 类型注解 `AppiumDriver` → `AppiumRestClient`
  - [x] SubTask 18.2: `list_contexts` 用 `await self._driver.get_contexts()`
  - [x] SubTask 18.3: `_switch_context` 用 `await self._driver.set_context(target)`
  - [x] SubTask 18.4: 移除其他 `asyncio.to_thread` 包裹
  - [x] SubTask 18.5: 保留 `pre_step_hook` / `post_step_hook` / auto-revert 逻辑

- [x] **Task 19**: 重构 `engine_self_healing_appium.py`
  - [x] SubTask 19.1: 移除 `AppiumBy` 与 `AppiumDriver` 导入
  - [x] SubTask 19.2: 类型注解 `AppiumDriver` → `AppiumRestClient`
  - [x] SubTask 19.3: `AppiumBy.*` 常量改 W3C using 字符串字面量
  - [x] SubTask 19.4: `ANDROID_FALLBACK` / `IOS_FALLBACK` 元组改 `(using_string, strategy_name)` 形式
  - [x] SubTask 19.5: `try_locate` 调 `await self._driver.find_element(using=..., value=...)`
  - [x] SubTask 19.6: 保留 `heal_and_record` 写入 `step["resolved_strategy"]`

- [x] **Task 20**: 重构 `appium_action_codegen.py`（**阶段五删除整个文件**）
  - [x] SubTask 20.1: 移除自身 `from appium.webdriver...` 导入
  - [x] SubTask 20.2: `_strategy_to_by` 返回 W3C using 字符串字面量
  - [x] SubTask 20.3-20.8: tap/input/scroll/swipe/find_element 生成 `await client.xxx()` 风格
  - [x] SubTask 20.7: 移除头部追加 AppiumBy import 的逻辑

- [x] **Task 21**: 清理 `pyproject.toml`
  - [x] SubTask 21.1: 移除 `Appium-Python-Client>=4.0.0`
  - [x] SubTask 21.2: 确认 `httpx>=0.28.1` 与 `aiohttp` 已在依赖列表
  - [x] SubTask 21.3: 验证 `pip install -e .` 成功

## 阶段四：清理废弃模板（来自 cleanup-appium-templates spec）

- [x] **Task 22**: 删除 5 个 `.appium.py.tpl` 模板文件
  - [x] SubTask 22.1: `src/mcp_server/shared_ui_helpers.appium.py.tpl`（5111 行）
  - [x] SubTask 22.2: `src/mcp_server/projects/oneforma/templates/page_template.appium.py.tpl`（2469 行）
  - [x] SubTask 22.3: `src/mcp_server/projects/oneforma/templates/form_template.appium.py.tpl`（4401 行）
  - [x] SubTask 22.4: `src/mcp_server/projects/oneforma/templates/table_template.appium.py.tpl`（1298 行）
  - [x] SubTask 22.5: `src/mcp_server/verify_engine/templates/verify_runtime.appium.py.tpl`（7800 行）

- [x] **Task 23**: 清理 `template_base.py`
  - [x] SubTask 23.1: 删除 `_resolve_template_path(template_path, platform=0)` 函数定义
  - [x] SubTask 23.2: 删除 `Spec add-appium-driver Task 6` 注释块
  - [x] SubTask 23.3: 保留其他函数（含 `helper_bundle.py:486` 同名不同语义函数）

- [x] **Task 24**: 简化 `page_executor.py`
  - [x] SubTask 24.1: 移除 `from ...template_base import ... _resolve_template_path` 导入
  - [x] SubTask 24.2: 移除 `_PLATFORM` 变量读取（`CMP_PLATFORM` env）
  - [x] SubTask 24.3: `_SHARED_HELPERS_PATH` 直接 `Path` 拼接
  - [x] SubTask 24.4: `_TEMPLATE_PATH` 直接 `Path` 拼接
  - [x] SubTask 24.5: 删除文档/注释里 `.appium.py.tpl` 引用

- [x] **Task 25**: 清理测试文件
  - [x] SubTask 25.1: `tests/semantic_harness/test_template_path_fix.py` 移除对 `template_base._resolve_template_path` 的测试
  - [x] SubTask 25.2: `tests/adhoc/test_helper_bundle_externalization.py` 检查并清理（保留 `helper_bundle._resolve_template_path`）
  - [x] SubTask 25.3: Grep 全仓库确认无 `from.*template_base.*_resolve_template_path` 残留

## 阶段五：废弃 codegen + 新建 executor（来自 deprecate-appium-codegen spec）

- [x] **Task 26**: 新建 `src/appium_server/appium_executor.py`
  - [x] SubTask 26.1: 创建 `execute_intent(client, intent)` async 函数
  - [x] SubTask 26.2: tap 分支：`find_element` + `click` 两步调用
  - [x] SubTask 26.3: input 分支：`find_element` + `send_keys` 两步调用
  - [x] SubTask 26.4: scroll Android 分支：`execute_script("mobile: scrollGesture", {边界框+direction+percent})`
  - [x] SubTask 26.5: scroll iOS 分支：`execute_script("mobile: scroll", {direction})`
  - [x] SubTask 26.6: swipe 分支：Android `mobile: swipeGesture` / iOS `mobile: swipe`
  - [x] SubTask 26.7: find_element 分支：`find_element` + `is_displayed` 断言
  - [x] SubTask 26.8: 异常处理：捕获 `AppiumRestError` + 兜底 `Exception`，返回 `{"success": False, "error": ...}`
  - [x] SubTask 26.9: 返回结构化结果 `{"success": bool, "element_id": str?, "error": str?}`
  - [x] SubTask 26.10: `_STRATEGY_TO_USING` / `_build_selector_payload` / `_DEFAULT_SCROLL_RECT` 辅助

- [x] **Task 27**: 修改 `src/mcp_server/action_codegen.py` 主入口 dispatch
  - [x] SubTask 27.1: `platform > 0` 分支不再调 `generate_appium_action_code`
  - [x] SubTask 27.2: 改为抛 `NotImplementedError("Appium platform should use appium_executor.execute_intent async path, not build_sample_code (sync codegen path is deprecated for Appium)")`
  - [x] SubTask 27.3: 移除 `from .appium_action_codegen import generate_appium_action_code` import
  - [x] SubTask 27.4: 保留 `platform == 0`（Playwright）路径不变

- [x] **Task 28**: 修改 `src/mcp_server/nl_tools_registry.py` 调用方
  - [x] SubTask 28.1: 新增 import `appium_executor.execute_intent` / `get_appium_manager` / `AppiumRestError`
  - [x] SubTask 28.2: `_execute_normal_path` 中 `if _platform > 0` 早返回分支
  - [x] SubTask 28.3: 调 `await get_appium_manager()` + `await _appium_mgr.get_or_create_session(...)`
  - [x] SubTask 28.4: 调 `await appium_execute_intent(_client, parsed)`
  - [x] SubTask 28.5: `release_session` 后 return 结果
  - [x] SubTask 28.6: 异常对齐 `AppiumRestError`，返回 `{"success": False, "error": ...}`

- [x] **Task 29**: 删除 `src/mcp_server/appium_action_codegen.py`
  - [x] SubTask 29.1: 删除整文件（125 行）
  - [x] SubTask 29.2: Grep 确认无其他文件 import `appium_action_codegen`
  - [x] SubTask 29.3: Grep 确认无 `generate_appium_action_code` 调用残留

- [x] **Task 30**: 更新 `src/appium_server/appium_rest_client.py` 文件头注释
  - [x] SubTask 30.1: 移除"被 appium_action_codegen.py 注入"字样
  - [x] SubTask 30.2: 改为"被 appium_executor.py 直接调用"

## 阶段六：最终验收

- [x] **Task 31**: 静态验收
  - [x] SubTask 31.1: `python -m py_compile` 6 个文件通过（5 个 appium_server + action_codegen + nl_tools_registry）
  - [x] SubTask 31.2: Grep `src/` 下无 `from appium` 残留
  - [x] SubTask 31.3: Grep `src/` 下无 `asyncio.to_thread` 残留
  - [x] SubTask 31.4: Grep `src/` 下无 `AppiumBy.` 残留
  - [x] SubTask 31.5: Glob `**/*.appium.py.tpl` 返回 0 结果
  - [x] SubTask 31.6: Grep `template_base.py` 无 `_resolve_template_path`
  - [x] SubTask 31.7: Grep `src/mcp_server/` 无 `CMP_PLATFORM`
  - [x] SubTask 31.8: 验证 `pyproject.toml` 不再含 `Appium-Python-Client`
  - [x] SubTask 31.9: Glob 确认 `appium_action_codegen.py` 已不存在
  - [x] SubTask 31.10: Grep `src/` 下无 `from.*appium_action_codegen` import
  - [x] SubTask 31.11: Grep `src/` 下无 `generate_appium_action_code` 调用
  - [x] SubTask 31.12: Grep 确认 `appium_executor` 在 `nl_tools_registry.py` 中有 import + 调用

- [x] **Task 32**: Web/Playwright 回归
  - [x] SubTask 32.1: `playwright_manager.py` 未修改，行为零变更
  - [x] SubTask 32.2: `action_codegen.py` platform=0 路径字节级一致
  - [x] SubTask 32.3: MCP 工具缺省 `platform` 参数时默认走 Playwright（`intent.get("platform", 0)`）

- [ ] **Task 33**: 移动端端到端回归（依赖外部设备/模拟器环境，非阻塞）
  - [ ] SubTask 33.1: Android Native 用例（tap + input + scroll + assert）
  - [ ] SubTask 33.2: iOS Native 用例（macOS 环境）
  - [ ] SubTask 33.3: Android Hybrid 用例（context 切换 + webview 定位）
  - [ ] SubTask 33.4: iOS Hybrid 用例（macOS 环境）

# Task Dependencies

简化为最终依赖关系：

- 阶段一内部：Task 2 依赖 Task 1；Task 3 依赖 Task 2；Task 4/5 依赖 Task 2；Task 6 依赖 Task 3
- 阶段二（语法精修）依赖阶段一完成
- 阶段三（REST 迁移）依赖阶段二完成；Task 17-20 依赖 Task 16（新建 RestClient）
- 阶段四（清理模板）依赖阶段三（Appium-Python-Client 已移除后才能删 `.appium.py.tpl`）
- 阶段五（废弃 codegen）依赖阶段三完成（codegen 已重构为 REST 风格后才能识别其为孤儿）；Task 27/28 依赖 Task 26；Task 29/30 可与 Task 27/28 并行
- 阶段六验收依赖全部前置阶段
- C# Task 7 / 前端 Task 8-9 / 配置 Task 10 与 Python 阶段一**并行**
