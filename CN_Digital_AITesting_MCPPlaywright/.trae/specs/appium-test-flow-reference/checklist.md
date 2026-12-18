# Checklist

## 文档完整性

- [x] `docs/appium-test-flow-reference.md` 文件已创建
- [x] 文档头含目的、适用范围、依赖模块说明
- [x] 端到端调用链 Mermaid 流程图包含 C# Orchestrator → MCP → nl_tools_registry → AppiumManager → AppiumExecutor → AppiumRestClient 全链路

## 方法清单完整性

- [x] `AppiumRestClient` 19 个 async 方法全部列出（create_session / delete_session / find_element / find_elements / click / send_keys / clear / get_text / is_displayed / is_enabled / attribute / get_rect / get_contexts / get_current_context / set_context / execute_script / screenshot / page_source / get_orientation / set_orientation）
- [x] `AppiumRestError` 异常类已列出（含 status_code / body / endpoint 字段）
- [x] `AppiumManager` 公开方法全部列出（start / stop / get_or_create_session / release_session / close_all）
- [x] `get_appium_manager` 模块级单例已列出
- [x] `execute_intent` 入口函数签名已列出（含 intent 参数 schema 说明）
- [x] 5 个 `_do_*` 分支函数全部列出（_do_tap / _do_input / _do_scroll / _do_swipe / _do_find_element）
- [x] 3 个辅助函数已列出（_strategy_to_using / _build_selector_payload / _locate_with_self_healing）
- [x] `AppAdapter` 公开方法全部列出（switch_context / get_current_context / list_contexts / pre_step_hook / post_step_hook）
- [x] `AppiumSelfHealingEngine` 公开方法全部列出（try_locate / heal_and_record）
- [x] Android / iOS fallback 链常量（ANDROID_FALLBACK / IOS_FALLBACK）已列出
- [x] `infer_selector_from_page_source` 函数签名已列出
- [x] `_build_prompt` 辅助函数已列出
- [x] `LLMLocatorError` 异常已列出

## intent action 映射表

- [x] 5 个 action 与 `_do_*` 函数映射表已列出
- [x] 每个 action 的 intent 必需字段已列出（selector / text / direction / platform）
- [x] 返回结构 `{"success", "element_id?", "fallback?", "error?"}` 已说明

## 定位策略与兜底路径

- [x] Android fallback 链顺序已列出（4 个策略）
- [x] iOS fallback 链顺序已列出（4 个策略）
- [x] LLM 兜底触发条件已说明（规则链全失败后抓 page_source）
- [x] LLM 返回 schema 已列出（using / value / confidence）
- [x] 异常传递规则已说明（LLM 失败抛原规则链最后一项异常）

## 上下文切换流程

- [x] `pre_step_hook` 的 step["context"] 取值已列出（NATIVE_APP / WEBVIEW / 具名 webview）
- [x] 自动选首个 WEBVIEW_* 的策略已说明
- [x] `post_step_hook` auto-revert 规则已说明
- [x] `keep_context: True` 例外已说明

## 环境变量与异常清单

- [x] 6 个 Appium 相关环境变量已列出（APPIUM_SERVER_URL / ANDROID_HOME / IOS_WDA_PORT / APPIUM_APPS_DIR / APPIUM_MAX_SESSIONS / APPIUM_IDLE_TIMEOUT）
- [x] 3 个 LLM 相关环境变量已列出（OPENAI_API_BASE / OPENAI_API_KEY / OPENAI_API_VERSION）
- [x] `AppiumRestError` 异常已列出
- [x] `LLMLocatorError` 异常已列出
- [x] `action_codegen.py` 的 `NotImplementedError`（platform>0 抛错提示走 executor 异步路径）已列出

## 自检

- [x] 文档中每个方法名能在源码中 grep 到（无拼写错误）
- [x] 文档方法清单无遗漏（对照 6 个源文件的 `async def` / `def` 行数）
- [x] 调用链流程图与 `nl_tools_registry._execute_normal_path` 实际路径一致
- [x] 未修改任何源码文件（仅新增文档）
