# Tasks

## 阶段一：编写参考文档

- [x] **Task 1**: 创建 `docs/appium-test-flow-reference.md` 文档骨架
  - [x] SubTask 1.1: 在 `CN_Digital_AITesting_MCPPlaywrightCMP/docs/` 下新建文件
  - [x] SubTask 1.2: 添加文档头（标题、目的、适用范围、依赖模块）
  - [x] SubTask 1.3: 添加端到端调用链流程图（Mermaid）

- [x] **Task 2**: 列出 6 个模块的公开方法清单
  - [x] SubTask 2.1: `appium_rest_client.py` 的 `AppiumRestClient` 类方法（19 个 async method + `AppiumRestError` 异常）
  - [x] SubTask 2.2: `appium_manager.py` 的 `AppiumManager` 类方法 + `get_appium_manager` 单例
  - [x] SubTask 2.3: `appium_executor.py` 的 `execute_intent` 入口 + 5 个 `_do_*` 分支 + 3 个辅助函数
  - [x] SubTask 2.4: `app_adapter.py` 的 `AppAdapter` 类方法（switch_context / list_contexts / pre_step_hook / post_step_hook）
  - [x] SubTask 2.5: `engine_self_healing_appium.py` 的 `AppiumSelfHealingEngine` 类方法 + fallback 链常量
  - [x] SubTask 2.6: `llm_locator.py` 的 `infer_selector_from_page_source` 函数 + `_build_prompt` 辅助 + `LLMLocatorError`

- [x] **Task 3**: 列出 intent action 与执行分支映射
  - [x] SubTask 3.1: 列出 5 个 action（tap/input/scroll/swipe/find_element）对应的 `_do_*` 函数
  - [x] SubTask 3.2: 列出每个 action 的 intent 字段需求（selector/text/direction/platform）
  - [x] SubTask 3.3: 列出返回结构 `{"success", "element_id?", "fallback?", "error?"}`

- [x] **Task 4**: 列出元素定位策略链与 LLM 兜底路径
  - [x] SubTask 4.1: Android fallback 链（accessibility_id → xpath → class_name → uiautomator）
  - [x] SubTask 4.2: iOS fallback 链（accessibility_id → xpath → class_name → predicate_string）
  - [x] SubTask 4.3: LLM 兜底触发条件（规则链全失败后调 page_source + LLM 推断）
  - [x] SubTask 4.4: 异常传递规则（LLM 失败时抛原规则链最后一项异常，不吞）

- [x] **Task 5**: 列出 Native↔WebView 上下文切换流程
  - [x] SubTask 5.1: `pre_step_hook` 解析 step["context"] 的取值（NATIVE_APP / WEBVIEW / 具名）
  - [x] SubTask 5.2: `_switch_context` 自动选首个 WEBVIEW_* 的策略
  - [x] SubTask 5.3: `post_step_hook` 的 auto-revert 规则与 `keep_context: True` 例外

- [x] **Task 6**: 列出环境变量与异常类型清单
  - [x] SubTask 6.1: 9 个环境变量（APPIUM_SERVER_URL / ANDROID_HOME / IOS_WDA_PORT / APPIUM_APPS_DIR / APPIUM_MAX_SESSIONS / APPIUM_IDLE_TIMEOUT / OPENAI_API_BASE / OPENAI_API_KEY / OPENAI_API_VERSION）
  - [x] SubTask 6.2: 3 个异常类型（AppiumRestError / LLMLocatorError / NotImplementedError for platform>0 codegen）

## 阶段二：验收

- [x] **Task 7**: 自检
  - [x] SubTask 7.1: 文档中每个方法名能在源码中 grep 到
  - [x] SubTask 7.2: 文档方法清单无遗漏（对照源码 6 个文件的 `async def` / `def` 行数）
  - [x] SubTask 7.3: 调用链流程图与 `nl_tools_registry._execute_normal_path` 的实际路径一致

# Task Dependencies

- Task 2-6 可并行（每个独立章节，不互相依赖）
- Task 1 是 Task 2-6 的容器（必须先创建文件骨架）
- Task 7 依赖 Task 1-6 全部完成

# 并行化建议

- **Wave 1**：Task 1（创建骨架）
- **Wave 2（并行）**：Task 2 / Task 3 / Task 4 / Task 5 / Task 6（5 个独立章节）
- **Wave 3**：Task 7 验收
