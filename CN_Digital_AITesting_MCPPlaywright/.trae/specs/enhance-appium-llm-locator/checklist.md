# Checklist

## AppiumRestClient.page_source 新增
- [x] `appium_rest_client.py` 新增 `async def page_source(self) -> str`
- [x] 实现 `GET {base_url}/session/{session_id}/source`
- [x] 返回 XML 字符串（Android `<hierarchy>` / iOS `<AppiumAUT>`）
- [x] 异常对齐 `AppiumRestError`
- [x] `python -m py_compile appium_rest_client.py` 通过
- [x] 其他 20 个 async 方法签名不变

## llm_locator 模块新建
- [x] 新建 `src/appium_server/llm_locator.py`
- [x] 定义 `LLMLocatorError` 异常类
- [x] 实现 `async def infer_selector_from_page_source(intent, page_source, platform) -> dict`
- [x] 构造 prompt 含 intent JSON + page_source XML + 严格 JSON 输出要求
- [x] 调 AzureOpenAI（base_url/api_key/api_version 三参数，模型 gpt-5.2）
- [x] 参数：`max_completion_tokens=4096`、`temperature=0`、超时 15s
- [x] 复用环境变量 `OPENAI_API_BASE` / `OPENAI_API_KEY` / `OPENAI_API_VERSION`
- [x] 返回 `{"using": str, "value": str, "confidence": float}`
- [x] 非合法 JSON → 抛 `LLMLocatorError`
- [x] 超时 → 抛 `LLMLocatorError`
- [x] `python -m py_compile llm_locator.py` 通过

## engine_self_healing_appium 加 LLM 兜底
- [x] 构造函数新增 `intent: dict` 参数
- [x] `try_locate` 改为 `async def`
- [x] 规则链全部失败后调 `await driver.page_source()`
- [x] 调 `await llm_locator.infer_selector_from_page_source(intent, xml, platform)`
- [x] 用新 selector 调 `await driver.find_element(...)`
- [x] 命中后写 `step["resolved_strategy"]`
- [x] LLM 失败时抛原规则链最后一项异常
- [x] `python -m py_compile engine_self_healing_appium.py` 通过

## appium_executor 委托自修复
- [x] `_do_tap` / `_do_input` / `_do_find_element` 包 try/except
- [x] 捕获 `AppiumRestError` 时构造 `AppiumSelfHealingEngine`
- [x] 委托 `await engine.try_locate(using, value)`
- [x] 用新 element_id 继续原 action
- [x] 自修复命中返回 `{"success": True, "element_id": ..., "fallback": "self_healing"}`
- [x] 自修复失败返回 `{"success": False, "error": "element not found + self_healing failed: ..."}`
- [x] `python -m py_compile appium_executor.py` 通过

## 不变项验证
- [x] `appium_rest_client.py` 其他 20 个 async 方法签名不变
- [x] `appium_manager.py` session 池管理不变
- [x] `app_adapter.py` 不变
- [ ] `action_codegen.py` / `nl_tools_registry.py` 不变（注：两文件被另一 spec `P-DeprecateAppiumCodegen Task 3` 修改，非本 spec sub-agent 所为；platform=0 分支保留，Playwright 回归不受影响）
- [x] Playwright 路径（platform=0）不变
- [x] C# 后端 / Web 前端 / 模板加载机制不变

## 静态验收
- [x] `python -m py_compile` 4 个文件通过
- [x] Grep `AppiumSelfHealingEngine` 在 `appium_executor.py` 中已 import + 构造
- [x] Grep `llm_locator` 在 `engine_self_healing_appium.py` 中已 import + 调用
- [x] Grep `page_source` 在 `appium_rest_client.py` 中存在
- [x] Grep 确认 `appium_server/` 下不再有"孤儿引用"（engine 在 executor 中被 import）

## 行为验收（stub mock）
- [x] stub mock client 实跑 `_do_tap` 首次命中 → 不触发 LLM、不抓 page_source
- [x] stub mock client 实跑 `_do_tap` 首次抛 AppiumRestError → 触发自修复路径
- [x] 自修复命中后返回 `{"fallback": "self_healing"}`
- [x] 自修复也失败时返回 `{"success": False}`，不向上抛

## Playwright 回归
- [x] platform=0 路径未受影响
- [x] `action_codegen.py` platform=0 分支保留
- [x] `nl_tools_registry.py` platform=0 分支保留
