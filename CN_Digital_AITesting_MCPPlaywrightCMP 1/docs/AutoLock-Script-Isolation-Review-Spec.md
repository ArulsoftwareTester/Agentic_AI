# AutoLock Step Script Isolation Review Spec

> Version: 1.0 | Date: 2026-06-21 | Status: Review

---

## 1. Context & Problem

### 1.1 Current State

用户提出核心问题：当 `isStepLock=true`（AutoLock step）时，直接执行锁定脚本，脚本内部是否受 `page_executor.py` helper 函数影响？

**锁定脚本执行链路**：
```
OrchestratorStepExecutor.cs (L370-393)
  → scriptBase64 = step.LockedStepScript
  → _mcpService.McpExecuteScript(runGuid, scriptBase64, isMonitor)
    → OrchestratorMcpService.cs (L239)
      → MCP execute_script tool
        → playwright_tools.py (L18): base64 decode → playwright_controller.execute_script()
          → playwright_manager.py (L249): _execute_script_on_page()
            → L473: loc = {page, browser, context, playwright}
            → L483: exec(wrapped_code, loc)  ← 脚本在此命名空间内执行
            → L484: result = await loc['__exec__']()
```

**关键代码证据**：

1. [playwright_manager.py L473-474](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/playwright_server/playwright_manager.py#L473-L474):
```python
# 脚本必须是纯原生 Playwright 代码，不依赖任何注入函数
loc = {
    'page': page,
    'browser': browser,
    'context': context,
    'playwright': self.playwright
}
```
`loc` 命名空间仅包含 `page/browser/context/playwright`，**不包含** `_search_all_frames`、`_locate_page_button` 等 helper 函数。

2. [OrchestratorStepExecutor.cs L370-393](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs#L370-L393):
```csharp
if (!string.IsNullOrEmpty(step.LockedStepScript))
{
    if (runMode == "start")
    {
        // RunFromStart: 忽略锁定脚本，降级到 MCP/LLM 路径
    }
    else
    {
        scriptBase64 = step.LockedStepScript;  // 直接使用锁定脚本
        executionSource = "locked";
    }
}
```

3. [page_executor.py L42](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/page_executor.py#L42): `_SAMPLE_CODE_TEMPLATE` 是一个三引号字符串，helper 函数（`_search_all_frames`、`_locate_page_button`、`_locate_page_icon`）定义在模板字符串**内部**。当 `build_page_executor_sample_code()` 被调用时，helper 函数被嵌入到生成的脚本中。

### 1.2 Script Source Taxonomy

| 脚本来源 | 是否包含 helper | 锁定后是否受 page_executor.py 变更影响 |
|----------|----------------|--------------------------------------|
| LLM 直接生成 (`GeneratePlaywrightScript`) | ❌ 否 | ❌ 否 |
| `structured_intent_executor` 生成 | ✅ 是（嵌入模板内） | ❌ 否（已固化为快照） |
| MCP 工具生成 (如 `click_button`) | ❌ 否 | ❌ 否 |

### 1.3 Target State

确认：**锁定脚本完全隔离于 `page_executor.py` helper 函数变更**。helper 函数修改仅影响新生成的脚本（AI route），不影响已锁定的脚本。

---

## 2. Architecture Review — 5 Playwright Expert Perspectives

### Expert 1: Script Execution Namespace Isolation

**结论**：✅ 隔离正确

`_execute_script_on_page()` 的 `loc` 字典是脚本的唯一全局命名空间。锁定脚本执行时：
- 只有 `page`、`browser`、`context`、`playwright` 可用
- `_search_all_frames`、`_locate_page_button` 等 helper 不在命名空间中
- 如果锁定脚本尝试调用这些 helper，会立即 `NameError`

**验证方法**：
```python
# 在锁定脚本中尝试调用 helper（预期 NameError）
try:
    _el = await _search_all_frames(lambda x: None)  # NameError!
except NameError as e:
    return json.dumps({"status": "failed", "error": f"NameError: {e}"})
```

### Expert 2: Locked Script Immutability

**结论**：✅ 不可变性正确

锁定脚本存储在 `LockTestCaseQueryEntity.TestScript` 字段中（Base64 编码）。一旦写入：
- `BatchLockProcessor.WriteLockRecordAsync()` 保存脚本快照
- 后续执行直接读取该字段，不经过 `page_executor.py`
- `ScriptHelper.StripDebugLogs()` 仅清理 `logger.info/warning/error` 调用，不修改脚本逻辑

**风险点**：`OrchestratorStepExecutor.cs` L630-660 的 fallback 自更新逻辑会在锁定脚本失败后用新脚本覆盖 Lock 表。但这是**降级路径**（locked script failed → fallback），不是正常执行路径。

### Expert 3: structured_intent_executor Script Embedding

**结论**：✅ 嵌入正确

`page_executor.py` 的 `_SAMPLE_CODE_TEMPLATE` 是一个字符串模板：
```python
_SAMPLE_CODE_TEMPLATE = '''import json as _json
import asyncio as _asyncio

# ... helper 函数定义在字符串内 ...
async def _search_all_frames(search_fn):
    ...
async def _locate_page_button(button_text):
    ...

# 主逻辑
_intent = _json.loads(__INTENT_JSON__)
...
'''
```

当 `structured_intent_executor` 生成脚本时：
1. `build_page_executor_sample_code(intent_json)` 替换 `__INTENT_JSON__` 占位符
2. `encode_custom_code()` 处理 `{FAST_TIMEOUT}` 等占位符，嵌入 `try/except` 模板
3. 最终脚本是一个**自包含**的 Python 文件，helper 函数已固化在脚本内

**关键洞察**：helper 函数不是"运行时依赖"，而是"生成时嵌入"。锁定脚本 = 生成时的快照。

### Expert 4: RunFromStart Defense-in-Depth

**结论**：✅ 三层防护正确

RunFromStart 模式下，确保不执行锁定脚本的三层防护：

| 层 | 位置 | 机制 |
|----|------|------|
| L1 | `CaseExecutionOrchestrator.cs` L433 | `runMode == "start"` → `RouteType.AIRoute`，不调用 `PopulateLockedStepScriptsAsync` |
| L2 | `OrchestratorStepParser.cs` L22 | `stripLockedScript=true` → `LockedStepScript = ""` |
| L3 | `OrchestratorStepExecutor.cs` L370 | `runMode == "start"` → 忽略 `step.LockedStepScript`，降级到 MCP/LLM |

### Expert 5: Engine Self-Healing Layer

**结论**：⚠️ 需关注

[playwright_manager.py L287-310](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/playwright_server/playwright_manager.py#L287-L310): `execute_script` 在脚本失败后会调用 `engine_self_healing.heal_and_retry()`。

**自愈逻辑不依赖 `page_executor.py` helper**：
- `heal_and_retry()` 接收原始脚本字符串，通过正则/AST 分析失败原因
- 重试策略（`detect_async_nav`、`wait_for_nav`、`force_click`、`extended_timeout`）是引擎层逻辑
- 不调用 `_search_all_frames` 等 helper

**但需注意**：`sanitize_legacy_script()` 会在执行前修改脚本（替换 `click_with_self_heal` 调用）。这是**引擎层 sanitizer**，不是 `page_executor.py` 的 helper。

---

## 3. Architecture Review — 2 Architect Perspectives

### Architect 1: Dependency Graph

```
┌─────────────────────────────────────────────────────────┐
│                    Script Generation                     │
│                                                          │
│  ┌─────────────┐    ┌──────────────┐    ┌────────────┐  │
│  │ LLM Direct  │    │ structured_  │    │ MCP Tool   │  │
│  │ Generation  │    │ intent_exec  │    │ (click_btn)│  │
│  └──────┬──────┘    └──────┬───────┘    └─────┬──────┘  │
│         │                  │                   │        │
│         │     embeds       │    embeds         │        │
│         │   _SAMPLE_CODE   │   sample_code    │        │
│         │   _TEMPLATE      │                  │        │
│         ▼                  ▼                   ▼        │
│  ┌─────────────────────────────────────────────────┐    │
│  │            Base64 Script (standalone)           │    │
│  │  Contains: __exec__() + embedded helpers (if any)│   │
│  └──────────────────────┬──────────────────────────┘    │
│                         │                               │
└─────────────────────────┼───────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────┐
│                    Script Locking                        │
│                                                          │
│  LockTestCaseQueryEntity.TestScript = Base64(standalone) │
│  ← Immutable snapshot, no runtime dependency on source   │
└─────────────────────────┬───────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────┐
│                  Script Execution                        │
│                                                          │
│  execute_script(code=base64)                             │
│    → decode → exec(code, loc={page,browser,context,...}) │
│    → await loc['__exec__']()                             │
│                                                          │
│  loc namespace: NO _search_all_frames, NO _locate_page_* │
│  Script runs with whatever was embedded at generation    │
└─────────────────────────────────────────────────────────┘
```

**架构评估**：✅ 正确

- 生成时嵌入 vs 运行时依赖：helper 函数是"生成时嵌入"，不是"运行时依赖"
- 锁定 = 快照：锁定脚本是不可变快照，与源代码变更解耦
- 执行命名空间隔离：`loc` 字典不包含 helper，脚本只能使用嵌入的代码

### Architect 2: Change Impact Analysis

**问题**：修改 `page_executor.py` 中的 helper 函数（如 `_search_all_frames`），影响范围是什么？

| 场景 | 影响 | 说明 |
|------|------|------|
| RunFromStart 新生成脚本 | ✅ 受影响 | `structured_intent_executor` 调用 `build_page_executor_sample_code()`，使用最新 helper |
| RunStandard 锁定脚本执行 | ❌ 不受影响 | 锁定脚本已固化，不经过 `page_executor.py` |
| RunStandard 降级路径（locked failed → fallback） | ✅ 受影响 | fallback 生成新脚本时使用最新 helper |
| LockRoute 全部锁定 | ❌ 不受影响 | 所有步骤使用锁定脚本 |

**回滚安全性**：✅ 修改 helper 函数不会破坏已锁定的脚本。如果新 helper 有 bug，只影响新生成的脚本，锁定脚本不受影响。

---

## 4. Verification Checklist

### 4.1 Locked Script Isolation
- [x] `loc` 命名空间不包含 helper 函数（`_search_all_frames`、`_locate_page_button`、`_locate_page_icon`）
- [x] 锁定脚本是自包含的 Python 代码，不 `import` 任何外部模块（除标准库）
- [x] `exec(wrapped_code, loc)` 执行时，脚本只能访问 `page/browser/context/playwright`
- [x] RunFromStart 三层防护确保不执行锁定脚本

### 4.2 Helper Function Embedding
- [x] `_search_all_frames` 定义在 `_SAMPLE_CODE_TEMPLATE` 字符串内部
- [x] `_locate_page_button` 定义在 `_SAMPLE_CODE_TEMPLATE` 字符串内部
- [x] `_locate_page_icon` 定义在 `_SAMPLE_CODE_TEMPLATE` 字符串内部
- [x] `build_page_executor_sample_code()` 通过字符串替换嵌入 intent JSON

### 4.3 Change Impact
- [x] 修改 `page_executor.py` helper 不影响已锁定脚本
- [x] 修改 `page_executor.py` helper 影响 RunFromStart 新生成脚本
- [x] 修改 `page_executor.py` helper 影响 RunStandard 降级路径

---

## 5. Conclusion

**用户期望正确**：当 `isStepLock=true` 时，锁定脚本直接执行，不依赖 `page_executor.py` 的 helper 函数。

**根因**：
1. 锁定脚本是生成时的快照，helper 函数（如果有）已嵌入脚本内部
2. 执行时的 `loc` 命名空间仅包含 `page/browser/context/playwright`
3. `page_executor.py` 的 helper 函数修改只影响新生成的脚本

**无需修改**：当前架构正确，无需任何代码变更。

---

*End of Document — Status: Review*
