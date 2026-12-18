# Tasks

## 阶段一：基础设施

- [x] **Task 1**: 新增 `AppiumRestClient.page_source()` async 方法
  - [x] SubTask 1.1: 在 `appium_rest_client.py` 中参照 `screenshot()` 模式新增 `async def page_source(self) -> str`
  - [x] SubTask 1.2: 实现 `GET {base_url}/session/{session_id}/source`，返回 response.text
  - [x] SubTask 1.3: 异常处理对齐 `AppiumRestError`
  - [x] SubTask 1.4: 验证 `python -m py_compile` 通过

- [x] **Task 2**: 新建 `src/appium_server/llm_locator.py`
  - [x] SubTask 2.1: 创建模块骨架 + 导入 `AzureOpenAI`（参照 `nl_converter.py:1716-1734`）
  - [x] SubTask 2.2: 定义 `LLMLocatorError` 异常类
  - [x] SubTask 2.3: 实现 `async def infer_selector_from_page_source(intent, page_source, platform) -> dict`
  - [x] SubTask 2.4: 构造 prompt：intent JSON + page_source XML + 要求严格 JSON 输出
  - [x] SubTask 2.5: 调 AzureOpenAI（base_url/api_key/api_version 三参数，模型 gpt-5.2，max_completion_tokens=4096, temperature=0, 超时 15s）
  - [x] SubTask 2.6: 解析 LLM 返回 JSON `{"using": str, "value": str, "confidence": float}`
  - [x] SubTask 2.7: 非合法 JSON / 超时 → 抛 `LLMLocatorError`
  - [x] SubTask 2.8: 复用环境变量 `OPENAI_API_BASE` / `OPENAI_API_KEY` / `OPENAI_API_VERSION`
  - [x] SubTask 2.9: 验证 `python -m py_compile` 通过

## 阶段二：启用 SelfHealingEngine + LLM 兜底

- [x] **Task 3**: 修改 `engine_self_healing_appium.py` 加 LLM 兜底
  - [x] SubTask 3.1: 构造函数新增 `intent: dict` 参数（用于 LLM prompt）
  - [x] SubTask 3.2: `try_locate` 改为 `async def`（当前若为同步需改）
  - [x] SubTask 3.3: 规则链全部失败后调 `await driver.page_source()` 抓 XML
  - [x] SubTask 3.4: 调 `await llm_locator.infer_selector_from_page_source(intent, xml, platform)` 获取新 selector
  - [x] SubTask 3.5: 用新 selector 调 `await driver.find_element(using=..., value=...)`
  - [x] SubTask 3.6: 命中后写 `step["resolved_strategy"]`（已有机制 L149）
  - [x] SubTask 3.7: LLM 失败时抛原规则链最后一项异常（不吞）
  - [x] SubTask 3.8: 验证 `python -m py_compile` 通过

- [x] **Task 4**: 修改 `appium_executor.py` 委托自修复
  - [x] SubTask 4.1: 在 `_do_tap` / `_do_input` / `_do_find_element` 中把 `client.find_element` 包 try/except
  - [x] SubTask 4.2: 捕获 `AppiumRestError` 时构造 `AppiumSelfHealingEngine(client, platform, intent=intent)`
  - [x] SubTask 4.3: 委托 `element_id = await engine.try_locate(using, value)`
  - [x] SubTask 4.4: 用新 element_id 继续执行原 action（click / send_keys / is_displayed）
  - [x] SubTask 4.5: 自修复命中返回 `{"success": True, "element_id": ..., "fallback": "self_healing"}`
  - [x] SubTask 4.6: 自修复失败返回 `{"success": False, "error": "element not found + self_healing failed: ..."}`
  - [x] SubTask 4.7: 验证 `python -m py_compile` 通过

## 阶段三：集成与验收

- [x] **Task 5**: 验收
  - [x] SubTask 5.1: `python -m py_compile` 4 个文件通过（rest_client / llm_locator / engine_self_healing / executor）
  - [x] SubTask 5.2: Grep 确认 `appium_executor.py` 中 `AppiumSelfHealingEngine` 已 import + 构造
  - [x] SubTask 5.3: Grep 确认 `engine_self_healing_appium.py` 中 `llm_locator` 已 import + 调用
  - [x] SubTask 5.4: Grep 确认 `appium_rest_client.py` 中 `page_source` async 方法存在
  - [x] SubTask 5.5: Grep 确认 `appium_server/` 下不再有"孤儿引用"（engine 在 executor 中被 import）
  - [x] SubTask 5.6: stub mock client 实跑 `_do_tap` 验证快路径（首次命中）不触发 LLM
  - [x] SubTask 5.7: stub mock client 实跑 `_do_tap` 首次抛 AppiumRestError → 验证触发自修复路径
  - [x] SubTask 5.8: 验证 Playwright 路径（platform=0）未受影响

# Task Dependencies

- Task 1 独立（新增 page_source 方法）
- Task 2 独立（新建 llm_locator 模块）
- Task 3 依赖 Task 1 + Task 2（engine 调 page_source 与 llm_locator）
- Task 4 依赖 Task 3（executor 委托 engine）
- Task 5 依赖 Task 1-4 全部完成

# 并行化建议

- **Wave 1（并行）**：Task 1 + Task 2（独立基础建设）
- **Wave 2**：Task 3（engine 依赖 Wave 1）
- **Wave 3**：Task 4（executor 依赖 Wave 2）
- **Wave 4**：Task 5 验收

# 验收备注（Task 5）

- 49 个 checkpoint 中 48 项通过、1 项未通过
- 未通过项：`action_codegen.py` / `nl_tools_registry.py` 不变
  - 两文件被另一 spec `P-DeprecateAppiumCodegen Task 3` 修改（注释中显式标注），非本 spec sub-agent 所为
  - 本 spec sub-agent 仅修改：`appium_rest_client.py` / `llm_locator.py` / `engine_self_healing_appium.py` / `appium_executor.py`
  - 两文件的 platform=0（Playwright）分支保留，回归不受影响
  - 无需追加 Task 6 补救——该偏离不属于本 spec 作用域
- 核心目标全部达成：page_source 方法新增、llm_locator 模块建立、engine LLM 兜底接入、executor 委托自修复、Playwright 路径不变
