# Checklist（最终态验收）

> 本清单验收 Appium 集成的最终代码状态，合并自 5 个 spec。所有项基于实际代码当前状态（不是过程）。

## AppiumRestClient 实现
- [x] 新建 `src/appium_server/appium_rest_client.py`
- [x] `AppiumRestClient` 类含 `__init__(base_url, session_id, http_client)`（存为 `self._http`）
- [x] `AppiumRestError(status_code, body, endpoint)` 异常类实现
- [x] `DEFAULT_TIMEOUT = 30.0` 常量
- [x] `create_session` classmethod：`POST /session` body `{"capabilities": {"alwaysMatch": {...}, "firstMatch": [{}]}}`，兼容 `data.sessionId` 与 `data.value.sessionId`
- [x] `delete_session`：`DELETE /session/{sid}` + `aclose()`
- [x] `find_element(using, value)`：`POST /session/{sid}/element`，兼容 `ELEMENT` 与 `element-6066-11e4-...` 响应 key
- [x] `find_elements(using, value)`：`POST /session/{sid}/elements`，返回 list
- [x] `click(eid)` / `send_keys(eid, text)` / `clear(eid)` / `get_text(eid)` / `is_displayed(eid)` / `is_enabled(eid)` / `attribute(eid, name)` / `get_rect(eid)` 实现完整
- [x] `get_contexts()` / `get_current_context()` / `set_context(name)` Appium 扩展端点
- [x] `execute_script(script, args)`：`POST /session/{sid}/execute/sync` body `{"script": ..., "args": [args]}`
- [x] `screenshot()`：base64 解码返回 `bytes`
- [x] `get_orientation()` / `set_orientation(orient)` 实现
- [x] `_request(method, path, *, json=None)` 内部统一请求函数
- [x] HTTP status >= 400 抛 `AppiumRestError`
- [x] 文件头注释："被 appium_executor.py 直接调用"

## AppiumManager 重构
- [x] `from .appium_rest_client import AppiumRestClient, AppiumRestError` 导入
- [x] `_sessions: dict[str, AppiumRestClient]`
- [x] `_idle_times: dict[str, float]`
- [x] `_semaphore = asyncio.Semaphore(APPIUM_MAX_SESSIONS)` 默认 4
- [x] `_create_driver` 调 `await AppiumRestClient.create_session(server_url, caps)`
- [x] caps 含 `platformName` / `automationName`（Android `uiautomator2`，iOS `XCUITest`）/ `app` / `wdaPort`
- [x] `get_or_create_session(session_id, platform, capabilities=None)` 拒绝 `platform=0` 抛 `ValueError`
- [x] `release_session(session_id)` 刷新 idle timestamp
- [x] `close_all()` 调 `await driver.delete_session()`
- [x] `_idle_cleanup_loop()` 读 `APPIUM_IDLE_TIMEOUT`（默认 600s）后 `await driver.delete_session()`
- [x] 模块单例 `appium_manager` + `get_appium_manager()` 双重检查锁
- [x] env 变量：`APPIUM_SERVER_URL` / `ANDROID_HOME` / `IOS_WDA_PORT` / `APPIUM_APPS_DIR` / `APPIUM_MAX_SESSIONS` / `APPIUM_IDLE_TIMEOUT`

## AppiumExecutor 高层执行器
- [x] 新建 `src/appium_server/appium_executor.py`
- [x] `execute_intent(client, intent)` async 函数（顶层分派 + try/except 兜底）
- [x] `_do_tap` 分支：`find_element(using, value)` + `click(element_id)`
- [x] `_do_input` 分支：`find_element` + `send_keys(element_id, text)`
- [x] `_do_scroll` 分支：Android `mobile: scrollGesture` + 边界框 + direction + percent=0.75；iOS `mobile: scroll` + direction
- [x] `_do_swipe` 分支：Android `mobile: swipeGesture` + 边界框 + direction + percent=0.75；iOS `mobile: swipe` + direction
- [x] `_do_find_element` 分支：`find_element` + `is_displayed` 断言
- [x] `_STRATEGY_TO_USING` 映射表（accessibility_id→"accessibility id" / class_name→"class name" 等 W3C using 字符串）
- [x] `_build_selector_payload(intent)` 提取 (using, value)
- [x] `_DEFAULT_SCROLL_RECT = {"left": 0, "top": 0, "width": 1080, "height": 1920}`
- [x] 未知 action 返回 `{"success": False, "error": "unknown action: ..."}`
- [x] 捕获 `AppiumRestError` 返回 `{"success": False, "error": "..."}`
- [x] 兜底 `Exception` 也捕获（logger.exception）
- [x] 返回 `{"success": bool, "element_id": str?, "error": str?}` 结构化结果
- [x] 不生成代码字符串、不 exec
- [x] `python -m py_compile appium_executor.py` 通过

## AppAdapter 重构
- [x] 类型注解 `driver: AppiumRestClient`
- [x] `list_contexts()` 调 `await self._driver.get_contexts()`
- [x] `_switch_context(target)` 调 `await self._driver.set_context(...)`
- [x] `pre_step_hook` 解析 `step["context"]`（"webview" / "native" / 具体 context name）
- [x] `post_step_hook` auto-revert（除非 `step["keep_context"]` 为 True）
- [x] `DEFAULT_WEBVIEW_PATTERN = "WEBVIEW"` / `NATIVE_CONTEXT = "NATIVE_APP"` 常量
- [x] 无 `asyncio.to_thread` 包裹

## AppiumSelfHealingEngine 重构
- [x] 移除 `from appium.webdriver...` 导入
- [x] 类型注解 `driver: AppiumRestClient`
- [x] `DEFAULT_TIMEOUT: float = 10.0`
- [x] `ANDROID_FALLBACK` 用 W3C using 字符串字面量：`("accessibility id", "accessibility_id")` / `("xpath", "xpath")` / `("class name", "class_name")` / `("-android uiautomator", "uiautomator")`
- [x] `IOS_FALLBACK`：前 3 项同 Android，第 4 项为 `("-ios predicate string", "predicate_string")`
- [x] `try_locate(value, preferred_strategy=None)` 调 `await asyncio.wait_for(self._driver.find_element(using=by_const, value=value), timeout=self._timeout)`
- [x] `heal_and_record` 写入 `step["resolved_strategy"]`
- [x] `_reorder_chain` 把 preferred 策略移到链首（case-insensitive）

## action_codegen.py dispatch 改造
- [x] `platform > 0` 分支不再调 `generate_appium_action_code`
- [x] 改为抛 `NotImplementedError("Appium platform should use appium_executor.execute_intent async path, not build_sample_code (sync codegen path is deprecated for Appium)")`
- [x] 移除 `from .appium_action_codegen import generate_appium_action_code` import
- [x] `platform == 0`（Playwright）路径保留不变
- [x] `python -m py_compile action_codegen.py` 通过

## nl_tools_registry.py 分流
- [x] 新增 import：`appium_executor.execute_intent` / `get_appium_manager` / `AppiumRestError`
- [x] `_execute_normal_path` 中 `if _platform > 0` 早返回分支
- [x] `await get_appium_manager()` + `await _appium_mgr.get_or_create_session(session_id, platform, capabilities)`
- [x] 调用 `await appium_execute_intent(_client, parsed)`
- [x] `release_session` 后 return 结果
- [x] 异常对齐 `AppiumRestError`，返回 `{"success": False, "error": ...}`
- [x] platform=0 codegen+exec 路径保留（`build_sample_code` 调用点不变）
- [x] `python -m py_compile nl_tools_registry.py` 通过

## 删除孤儿 codegen
- [x] `src/mcp_server/appium_action_codegen.py` 已删除（Glob 返回 0 结果）
- [x] `src/` 下无 `from.*appium_action_codegen` import（Grep 验证）
- [x] `src/` 下无 `generate_appium_action_code` 调用（Grep 验证）

## 模板清理
- [x] 5 个 `.appium.py.tpl` 已删除：`shared_ui_helpers` / `page_template` / `form_template` / `table_template` / `verify_runtime`
- [x] `template_base._resolve_template_path` 函数已删
- [x] `template_base.py` 中 `Spec add-appium-driver Task 6` 注释块已删
- [x] `page_executor.py` 直接 `Path` 拼接：`_TEMPLATE_PATH = Path(__file__).parent / "templates" / "page_template.py.tpl"`
- [x] `page_executor.py` `_SHARED_HELPERS_PATH` 直接 `Path` 拼接
- [x] `page_executor.py` 移除 `_PLATFORM` 与 `CMP_PLATFORM` env 读取
- [x] `tests/semantic_harness/test_template_path_fix.py` 清理 `template_base._resolve_template_path` 测试
- [x] `tests/adhoc/test_helper_bundle_externalization.py` 检查并清理（`helper_bundle._resolve_template_path` 同名不同语义保留）
- [x] `helper_bundle.py:486` 的 `_resolve_template_path`（不同语义）保留
- [x] 其他 executor（form / table / modal / verify）的硬编码 `.py.tpl` 路径保持不变

## 依赖
- [x] `pyproject.toml` 移除 `Appium-Python-Client>=4.0.0`
- [x] `httpx>=0.28.1` 保留
- [x] `aiohttp` 保留
- [x] `playwright` 保留
- [x] `pip install -e .` 成功（无 appium 包依赖）

## 跨项目集成
- [x] C# `OrchestratorEngine.cs`（L567）`["platform"] = ((int)projectPlatform).ToString()`
- [x] C# `TestCaseController.cs` 委托透传
- [x] C# `ProjectEntity.cs` / `ProjectCreateOrUpdateInput.cs` 注释清理
- [x] C# `Startup.cs` 保留 `ORCHESTRATOR_MCP_PLAYWRIGHTENDPOINT` 统一端点名
- [x] Web `createTestCase.tsx` 5 选项 `Select`（0=Web / 1=Android Native / 2=Android Hybrid / 3=iOS Native / 4=iOS Hybrid）
- [x] Web `createTestCase.tsx` `getStepsPlaceholder(platform)` 按平台动态切换
- [x] Web `createTestCase.tsx` `getExpectedPlaceholder(platform)` 按平台动态切换
- [x] Web `decodeActualResult.ts` 扩展 Appium 信号（activity_changed / context_switched / element_found / scroll_completed / app_crashed）
- [x] Web `useStepEditor.ts` 支持移动端语义（导出 `MOBILE_ACTION_KEYWORDS` 与 `isMobileAction`）
- [x] `docs/appium-setup.md` Appium 2.x Server + driver 安装文档

## 配置与环境
- [x] `.env` 含 `APPIUM_SERVER_URL` / `ANDROID_HOME` / `IOS_WDA_PORT` / `APPIUM_APPS_DIR`
- [x] `appsettings.json` 的 `Orchestrator:MCP` 节下含 `AppiumServerUrl` 子项
- [x] `docs/appium-setup.md` 说明 Appium 2.x Server 安装（Node.js >= 18, `npm install -g appium`）
- [x] `docs/appium-setup.md` 说明 driver 安装（`appium driver install uiautomator2` / `appium driver install xcuitest`）

## 静态验收
- [x] `python -m py_compile` 5 个 appium_server 文件 + action_codegen + nl_tools_registry 通过
- [x] Grep `src/` 下无 `from appium` 残留
- [x] Grep 4 个 appium_server 文件无 `asyncio.to_thread` 残留
- [x] Grep `src/` 下无 `AppiumBy.` 残留
- [x] Glob `**/*.appium.py.tpl` 在 CMP 项目根返回 0 结果
- [x] Grep `template_base.py` 无 `_resolve_template_path` 匹配
- [x] Grep `src/mcp_server/` 无 `CMP_PLATFORM` 匹配
- [x] Grep `template_base.py` 无 `.appium.py.tpl` 引用
- [x] Grep `from.*template_base.*_resolve_template_path` 在 `tests/` 下无残留
- [x] Glob 确认 `appium_action_codegen.py` 在 `src/mcp_server/` 下不存在
- [x] Grep `from.*appium_action_codegen` 在 `src/` 下无 import 残留
- [x] Grep `generate_appium_action_code` 在 `src/` 下无调用残留
- [x] Grep `appium_executor` 在 `nl_tools_registry.py` 中有 import + 调用

## Playwright 回归
- [x] `playwright_manager.py` 未修改
- [x] `action_codegen.py` `platform=0` 路径字节级一致
- [x] `intent.get("platform", 0)` 默认 0 走 Playwright（向后兼容）
- [x] 三层架构未破坏（React ↔ C# ↔ Python MCP）
- [x] C# 解决方案结构、`McpTest.Cli` 命令清单、`VariableReplacement` 未变更
- [x] 数据库核心 schema 无字段新增（`PlatformType` 已存在）
- [x] CI/CD pipeline 结构未变更

## 移动端端到端回归（依赖外部环境，非阻塞）
- [ ] Android Native 用例通过（tap + input + scroll + assert）  <!-- SKIP: 需 Android 设备/模拟器 -->
- [ ] iOS Native 用例通过（macOS 环境）  <!-- SKIP: 需 macOS + iOS 设备 -->
- [ ] Android Hybrid 用例通过（context 切换 + webview 定位）  <!-- SKIP: 需 Android 设备 -->
- [ ] iOS Hybrid 用例通过（macOS 环境）  <!-- SKIP: 需 macOS + iOS 设备 -->
