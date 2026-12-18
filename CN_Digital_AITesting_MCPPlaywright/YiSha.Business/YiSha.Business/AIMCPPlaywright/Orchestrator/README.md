# Orchestrator Engine — Core Execution Engine

## 1. Overview

The Orchestrator Engine is the heart of the AI-powered test automation platform. It replaces the Dify workflow layer with a native C# pipeline that drives test case execution end-to-end: from route decision and variable substitution, through browser login and step-by-step script execution, to result persistence and lock-table maintenance.

**Design Goals:**
- **Stability First** — Locked scripts execute deterministically; fallback mechanisms guarantee a second chance on failure.
- **Speed** — Locked scripts skip LLM routing (~3s/step vs ~8s/step); two-layer prefetch pipeline hides LLM latency.
- **Self-Healing** — When a locked script fails, the engine falls back to MCP tool → LLM generation, and *writes the successful fallback script back to the Lock table* so the next run succeeds directly.
- **Full Observability** — Every decision, route, variable substitution, and script execution is traced via `ExecutionTrace` and `DebugInfo`.

---

## 2. Execution Modes & Route Decision

### 2.1 Three Run Modes

| Mode | UI Label | Description |
|------|----------|-------------|
| `start` | Run From Start | Full AI pipeline: standardize → login → execute each step via MCP tool or LLM. Results are auto-locked progressively. |
| `standard` | Run Standard | Uses previously locked scripts for locked steps, AI pipeline for remaining steps. Fastest for repeated runs. |
| `lock` | Run Lock | Forces all steps through the Lock table. Fails if any step has no locked script. |

### 2.2 Three Route Types

The `ResolveRouteAsync` method determines which route to take based on `runMode` and database state:

```
┌─────────────────────────────────────────────────────────────────┐
│  Route Decision Logic                                           │
│                                                                 │
│  runMode == "lock"  →  LockRoute (forced)                       │
│  IsLockQuery == true  →  LockRoute                              │
│  AutoStepLock == true && locked steps exist  →  AIWithLockedRoute│
│  otherwise  →  AIRoute                                          │
└─────────────────────────────────────────────────────────────────┘
```

| Route Type | Phase 1 | Variable Substitution | Step Execution |
|---|---|---|---|
| **LockRoute** | Parse locked JSON directly (no AI) | Lock-variable-only replacement + validation | All steps use locked scripts |
| **AIRoute** | AI standardization (OpenAI) | Unified variable replacement | All steps via MCP tool → LLM fallback |
| **AIWithLockedRoute** | AI standardization | Unified + lock-variable replacement + script injection | Locked steps use locked scripts; others via MCP/LLM |

### 2.3 Route Decision Flow

```mermaid
flowchart TD
    A[ResolveRouteAsync] --> B{runMode == lock?}
    B -->|Yes| C[LockRoute]
    B -->|No| D{IsLockQuery == true?}
    D -->|Yes| C
    D -->|No| E{AutoStepLock == true?}
    E -->|No| F[AIRoute]
    E -->|Yes| G{Locked steps exist?}
    G -->|No| F
    G -->|Yes| H[AIWithLockedRoute]
```

---

## 3. Four-Phase Execution Pipeline

Every test case execution follows four sequential phases:

```
┌──────────────┐   ┌──────────────┐   ┌──────────────────────┐   ┌──────────────┐
│  Phase 1     │   │  Phase 2     │   │  Phase 3             │   │  Phase 4     │
│  Standardize │ → │  Login       │ → │  Step-by-Step Exec   │ → │  Close       │
│  & Parse     │   │  (MCP)       │   │  (MCP Tool / LLM)    │   │  Browser     │
└──────────────┘   └──────────────┘   └──────────────────────┘   └──────────────┘
```

### Phase 1: Standardization & Parsing

- **AIRoute / AIWithLockedRoute**: Calls OpenAI to convert natural-language test steps into structured JSON (`[{step_no, action, expectation}, ...]`).
- **LockRoute**: Skips AI. Directly parses the Base64-encoded JSON from the Lock table, which already contains `lockedStepScript` fields.
- **Validation**: If `testStepComplete` is not valid JSON, execution fails early with a clear error message.

### Phase 2: Login

- Calls `playwright_mcp.login_Oneforma` via the MCP server.
- Supports project-specific login strategies (routed by `projectName`).
- Login can be skipped (`requiresLogin=false`) for monitor-only sessions.

### Phase 3: Step-by-Step Execution

This is the core loop. See [Section 4](#4-step-execution-engine-phase-3) for the detailed execution strategy.

### Phase 4: Close Browser

- Calls `playwright_mcp.close_browser` to release the browser session.
- Captures the video URL for the run record.
- Finalizes run status (passed/failed) and writes the end-of-run marker.

---

## 4. Step Execution Engine (Phase 3)

### 4.1 Execution Priority per Step

Each step follows a strict priority chain:

```
┌─────────────────────────────────────────────────────────────────────┐
│  Priority 1: LOCKED SCRIPT                                          │
│  If step.LockedStepScript is present → execute directly (~3s)       │
│  No LLM call, no MCP tool call, no network overhead                 │
│                                                                     │
│  Priority 2: MCP TOOL (via LLM Agent Router)                       │
│  OrchestratorToolRouter.RouteViaLlmAsync → oneforma_mcp tool        │
│  Tool generates deterministic Playwright code → download → execute  │
│                                                                     │
│  Priority 3: LLM SCRIPT GENERATION                                  │
│  McpGetPageHtml → OpenAI.GeneratePlaywrightScript → execute         │
│  Used when no MCP tool matches or tool call fails                   │
│                                                                     │
│  Priority 4: STRICT MODE RETRY (LLM only)                           │
│  If LLM script fails with "strict mode violation" → retry once     │
│  with error context injected into the prompt                        │
└─────────────────────────────────────────────────────────────────────┘
```

### 4.2 Locked Script Fallback (Self-Healing)

When a locked script fails (`executionSource == "locked"` and `resultStatus != "success"`), the engine activates a **three-tier fallback** to guarantee execution resilience:

```
┌──────────────────────────────────────────────────────────────────────┐
│  LOCKED SCRIPT FAILS                                                 │
│       │                                                              │
│       ▼                                                              │
│  Tier 1: MCP Tool Re-Route                                           │
│  Re-invoke OrchestratorToolRouter with real-time page context        │
│  → Call oneforma_mcp tool → download fresh script → execute          │
│       │                                                              │
│       ├── Success → Update Lock table with new script → DONE         │
│       │                                                              │
│       ▼ (MCP tool also failed)                                       │
│  Tier 2: LLM Script Generation                                       │
│  McpGetPageHtml (current DOM) → OpenAI generates new script          │
│  → Execute with failure context injected                             │
│       │                                                              │
│       ├── Success → Update Lock table with new script → DONE         │
│       │                                                              │
│       ▼ (LLM also failed)                                            │
│  Tier 3: Step Failed (no more fallback)                              │
│  Remaining steps are marked "skipped"                                │
└──────────────────────────────────────────────────────────────────────┘
```

**Critical: Lock Table Self-Update**

When a fallback succeeds, the engine immediately updates the Lock table record for that step:
- `TestScript` ← fallback script (decoded from Base64)
- `MCPToolCallName` ← re-routed tool name (if MCP fallback)
- `MCPToolCallInput` ← re-routed tool arguments
- `LockVersion` ← incremented (optimistic concurrency)

This ensures the **next run uses the corrected script directly**, eliminating repeated fallbacks. The update is wrapped in `try-catch` so a Lock table write failure never blocks the main execution flow.

### 4.3 Execution Source Tracking

Every step execution is tagged with an `executionSource` field for observability:

| Source | Meaning |
|--------|---------|
| `locked` | Locked script executed directly |
| `mcp:{toolName}` | MCP tool routed and executed |
| `llm` | LLM-generated script executed |
| `llm_retry` | LLM strict-mode retry executed |
| `llm_prefetch` | LLM script from prefetch pipeline |
| `prefetch_mcp:{toolName}` | MCP tool script from prefetch pipeline |
| `locked_fallback_mcp:{toolName}` | Locked script failed, MCP tool fallback succeeded |
| `locked_fallback_llm` | Locked script failed, LLM fallback succeeded |

### 4.4 Pipeline Prefetch (Two-Layer)

While step N executes, the engine can **prefetch** the script for step N+1 in parallel:

| Layer | Trigger | What It Does | Time Saved |
|-------|---------|-------------|------------|
| **Layer 1** | Any step | Tool Router + MCP tool call (no HTML needed) | ~3-5s |
| **Layer 2** | Current step is read-only | Get HTML + LLM script generation | ~5-15s |

**Layer 2 Safety**: Only triggered when the current step is a read-only operation (`verify`, `check`, `wait`, etc.), because only then is the page DOM guaranteed to remain valid for the next step.

**Prefetch Invalidation**: If step N+1 has a `LockedStepScript` or the page has changed, the prefetched result is discarded and the step falls back to normal execution.

### 4.5 Step Failure Propagation

When any step fails (including after all fallbacks), the engine:
1. Writes the failure to `TestCaseRunResult` with error details.
2. Writes `DebugInfo` at the step level (error message, execution source, action).
3. Marks all remaining steps as `skipped`.
4. Aborts the Phase 3 loop — no further steps execute.
5. Phase 4 (close browser) still runs to clean up resources.

---

## 5. Variable Substitution System

### 5.1 Two-Phase Variable Architecture

Variables are managed in two distinct phases:

| Phase | When | What |
|-------|------|------|
| **GenPhase** | Script generation / locking | Variables stored as placeholders (`{{variableName}}`) in `GenPhase_TestScript` |
| **ExecPhase** | Before execution | Placeholders replaced with actual values from `TestCaseVariable` table |

### 5.2 Substitution by Route Type

| Route Type | Substitution Strategy |
|---|---|
| **LockRoute** | `LockVariableReplacementService` replaces variables in Lock table scripts directly + validates unresolved placeholders |
| **AIRoute** | `UnifiedExecutionVariableReplacer` replaces `{{var}}` in `testStepComplete` JSON |
| **AIWithLockedRoute** | Both: unified replacement for AI steps + lock-variable replacement for locked steps + script injection |

### 5.3 Built-in Variables

The `BuiltinVariableManager` provides system variables that are always available:
- `{{timestamp}}` — current Unix timestamp
- `{{date}}` — current date (yyyy-MM-dd)
- `{{datetime}}` — current datetime (yyyy-MM-dd HH:mm:ss)
- `{{randomInt}}` — random integer
- Custom built-ins registered via `IBuiltinVariableProvider`

### 5.4 Lock Script Variable Replacement

The `LockVariableReplacementService`:
1. Reads all Lock records for the `TestCaseId + SuiteId`.
2. For each record, replaces `{{varName}}` placeholders in `TestScript` with values from `TestCaseVariable`.
3. Writes the replaced script back to the Lock table (in-place update).
4. Validates that no unresolved `{{...}}` patterns remain (warns but does not abort).

---

## 6. Lock Table & Auto-Lock Mechanism

### 6.1 Lock Table Structure

The `LockTestCaseQueryEntity` table stores verified, replayable scripts:

| Field | Description |
|-------|-------------|
| `TestCaseId` | Test case identifier |
| `SuiteId` | Test suite identifier |
| `StepNo` | Step number within the test case |
| `IsStepLock` | `true` = step-level lock; `false` = auxiliary (start/end) |
| `TestScript` | The Playwright Python script (plain text or Base64) |
| `GenPhase_TestScript` | Script with variable placeholders preserved |
| `MCPToolCallName` | MCP tool that generated this script |
| `MCPToolCallInput` | MCP tool input arguments (JSON) |
| `UseMCPToolCall` | 1 = MCP tool, 0 = Playwright script |
| `LockVersion` | Optimistic concurrency version |

### 6.2 Progressive Auto-Lock

After each successful run, `AutoLockPassedStepsAsync`:
1. Reads all `TestCaseRunResult` records for the `runGuid`.
2. For each passed step that is **not yet locked**, writes a new Lock record.
3. For steps that are **already locked**, skips them (the existing lock is preserved).
4. When all test steps are locked, automatically upgrades to a full `IsLockQuery` lock.

### 6.3 Lock Table Self-Update on Fallback

When a locked script fails and the fallback succeeds, the engine **immediately updates** the Lock table record for that step with the fallback script. This is the key self-healing mechanism:

- **Before**: Locked script fails → fallback succeeds → Lock table unchanged → next run fails again → infinite fallback loop.
- **After**: Locked script fails → fallback succeeds → Lock table updated → next run succeeds directly.

---

## 7. MCP Tool Integration

### 7.1 Dual MCP Server Architecture

The engine communicates with two MCP servers:

| Server | Purpose | Endpoints |
|--------|---------|-----------|
| `playwright_mcp` | Browser control (login, execute script, close, get HTML) | `/api/mcp` |
| `oneforma_mcp` | Business-specific tools (navigate menu, fill form, click button, etc.) | `/oneforma/mcp` |

### 7.2 Tool Router

`OrchestratorToolRouter` determines which `oneforma_mcp` tool to invoke for a given step:

1. **Fast-path check** (`CouldMatchTool`): Regex-based quick filter to skip obviously non-matching steps (verify, wait, screenshot).
2. **LLM Agent Router** (`RouteViaLlmAsync`): Uses OpenAI Function Calling to select the best tool and extract arguments from the step's natural language description.
3. **Tool execution**: Calls the selected tool via `oneforma_mcp`, which returns a URL to a generated Playwright script.
4. **Script download**: Downloads the script from the URL, Base64-encodes it, and passes it to `playwright_mcp.execute_script`.

### 7.3 MCP Tool Script Templates

Each `oneforma_mcp` tool has a Python script template that generates deterministic Playwright code. All operation-type tools include `await page.wait_for_load_state("domcontentloaded")` at the beginning to ensure the page is ready before interaction.

Available tools include:
- `navigate_hierarchical_menu` — Navigate multi-level menus
- `click_button_or_text_or_breadcrumb` — Click buttons, text, breadcrumbs
- `fill_input_by_label_or_placeholder` — Fill input fields
- `select_option_from_dropdown_or_radio` — Select dropdown/radio options
- `table_navigation_click_by_label` — Click table tab pages
- `table_first_row_action_click` — Click first-row action buttons
- `click_icon_async` — Click icons by class name
- `keyboard_input_async` — Simulate keyboard input
- `upload_file` — Upload files
- `check_option` — Check checkboxes
- Various `verify_*` tools for assertion steps

---

## 8. Error Handling & Resilience

### 8.1 Multi-Layer Fallback Chain

```
Step Execution Request
    │
    ├── Locked Script ──→ Success ✓
    │       │
    │       └── Failed ──→ MCP Tool Re-Route ──→ Success ✓ (Lock table updated)
    │                           │
    │                           └── Failed ──→ LLM Generation ──→ Success ✓ (Lock table updated)
    │                                               │
    │                                               └── Failed ──→ Step Failed ✗
    │
    ├── MCP Tool ──→ Success ✓
    │       │
    │       └── Failed / Not Supported ──→ LLM Generation ──→ Success ✓
    │                                               │
    │                                               └── Strict Mode Violation ──→ LLM Retry ──→ Success ✓
    │                                                                            │
    │                                                                            └── Failed ──→ Step Failed ✗
    │
    └── LLM Generation ──→ Success ✓
            │
            └── Strict Mode Violation ──→ LLM Retry ──→ Success ✓ / Failed ✗
```

### 8.2 Strict Mode Retry

When an LLM-generated script fails with a Playwright "strict mode violation" (locator resolved to multiple elements), the engine:
1. Gets the current page HTML.
2. Re-invokes `GeneratePlaywrightScript` with the error context and the failed script as `previousFailedSteps`.
3. Executes the retry script.
4. This happens **once only** — no infinite retry loops.

### 8.3 Graceful Degradation

- Lock table update failure → Warning log only, execution continues.
- Variable replacement failure → Original `testStepComplete` used, execution continues.
- Prefetch failure → Step falls back to normal generation, execution continues.
- Browser close failure → Warning log only, run result already persisted.

---

## 9. Observability

### 9.1 Execution Trace

Every phase and decision point writes to `ExecutionTrace`:

| Trace Point | What It Records |
|---|---|
| `CaseExecutionOrchestrator` | Route decision, testCaseId, locked step count |
| `Phase1_Decision` | Whether testStepComplete was standardized JSON |
| `Phase1_LockRoute` | Step count, note about skipped AI |
| `Phase2_Login` | Login success/failure, project name |
| `Phase3_Step{N}` | Step result, execution source, MCP tool name/args |
| `Phase3_AllSteps` | Total/passed/failed/skipped counts |

### 9.2 Debug Info

Step-level debug info is written for failures:

| Scenario | Debug Info Content |
|---|---|
| Step execution failed | Error message, execution source, action description |
| Orchestrator exception | Full exception, context, suggestion |

### 9.3 Logging Conventions

All log messages follow the pattern:
```
[ComponentName] runGuid={runGuid}, Step{N}: descriptive message
```

Key log prefixes:
- `[StepExecutor]` — Step execution decisions and results
- `[Prefetch]` — Prefetch pipeline activity
- [PhaseExecutor]` — Phase-level operations
- `[Orchestrator]` — Top-level orchestration
- `[PopulateLockedStepScripts]` — Lock script injection
- `[AutoLockPassedStepsAsync]` — Progressive auto-locking

---

## 10. Performance Characteristics

### 10.1 Per-Step Timing

| Path | Typical Time | Breakdown |
|------|-------------|-----------|
| Locked Script | ~3s | Execute only |
| MCP Tool (fresh) | ~7-8s | LLM Route (~2s) + Tool Call (~2s) + Download (~0.5s) + Execute (~3s) |
| MCP Tool (prefetched) | ~3s | Execute only (routing done in parallel) |
| LLM Generation | ~10-15s | Get HTML (~1s) + LLM Generate (~8-12s) + Execute (~3s) |
| LLM (prefetched) | ~3s | Execute only |

### 10.2 Full Run Timing (37-step test case)

| Mode | Estimated Time | Notes |
|------|---------------|-------|
| Run From Start (all AI) | ~5 min | Every step goes through LLM routing + MCP tool |
| Run Standard (all locked) | ~2 min | Every step uses locked script directly |
| Run Standard (mixed) | ~3 min | Locked steps ~3s, AI steps ~8s |

---

## 11. File Structure

| File | Responsibility |
|------|---------------|
| `OrchestratorEngine.cs` | Entry point. Receives testCaseId/suiteId, orchestrates the full pipeline. |
| `CaseExecutionOrchestrator.cs` | Core orchestrator. Route decision, variable substitution dispatch, 4-phase execution. |
| `OrchestratorPhaseExecutor.cs` | Phase executor. Login, step execution loop, variable replacement, lock script injection. |
| `OrchestratorStepExecutor.cs` | Step executor. Locked script → MCP tool → LLM → fallback chain, prefetch pipeline, Lock table self-update. |
| `OrchestratorToolRouter.cs` | Tool router. LLM Function Calling to select oneforma_mcp tools. |
| `OrchestratorOpenAiService.cs` | OpenAI API wrapper. Standardization, script generation, tool routing. |
| `OrchestratorMcpService.cs` | MCP server communication. Login, execute script, get HTML, close browser. |
| `OrchestratorResultService.cs` | Result persistence. SaveRunResult, FinalizeRunStatus, WriteFailedEndAndCleanup. |
| `OrchestratorKnowledgeBase.cs` | Knowledge base management. Project-specific documentation injection. |
| `OrchestratorPrompts.cs` | System prompts for standardization and script generation. |
| `OrchestratorScriptGenPrompt.cs` | Script generation prompt templates. |
| `OrchestratorConstants.cs` | Constants (timeouts, API versions). |
| `OrchestratorModels.cs` | Data models (TestStep, StepExecutionResult, CaseExecutionResult, McpToolResult). |
| `OrchestratorStepParser.cs` | Step parser. Converts standardized JSON to TestStep list. |

---

## 12. Configuration

```json
{
  "Orchestrator": {
    "OpenAI": {
      "BaseUrl": "https://api.openai.com/v1",
      "ApiKey": "sk-your-api-key",
      "Model": "gpt-4o",
      "ApiType": "azure",
      "ApiVersion": "2024-12-01-preview",
      "DeploymentName": "gpt-4.1"
    },
    "MCP": {
      "BaseUrl": "http://localhost:8002",
      "PlaywrightMcpEndpoint": "http://localhost:8002/api/mcp",
      "OneformaMcpEndpoint": "http://localhost:8002/oneforma/mcp",
      "TimeoutSeconds": 300
    },
    "WebApiBaseUrl": "http://localhost:5001"
  }
}
```

---

## 13. Usage

### Direct Invocation

```csharp
var engine = new OrchestratorEngine(configuration);
var result = await engine.ExecuteAsync(testCaseId: 1001, suiteId: 500, environmentId: 10);
```

### Dependency Injection

```csharp
services.AddSingleton<OrchestratorEngine>(sp =>
{
    var config = sp.GetRequiredService<IConfiguration>();
    return new OrchestratorEngine(config);
});
```

### Background Job

The engine is designed for background execution via `PostTestCaseToAIAgentJob`, which constructs the input dictionary and calls `CaseExecutionOrchestrator.ExecuteCaseAsync`.

---

## 14. Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| Locked script is highest priority | Stability first: verified scripts should always win over AI-generated ones |
| Three-tier fallback on locked script failure | Guarantees a "second chance" while maintaining stability as the primary path |
| Lock table self-update on fallback success | Prevents infinite fallback loops; the system self-heals |
| Two-layer prefetch pipeline | Hides LLM latency without risking stale HTML for mutating steps |
| Strict mode retry (once only) | Handles Playwright locator ambiguity without infinite loops |
| Variable replacement failure is non-blocking | Execution continues with original values; better to attempt than to abort |
| Step failure aborts remaining steps | Prevents cascading errors; remaining steps would operate on unexpected page state |

---

# Orchestrator Engine 使用文档

## 概述

Orchestrator Engine 是用于替代 Dify 工作流执行测试用例的核心组件。它实现了测试用例的标准化处理、Playwright 脚本生成、MCP Server 执行以及结果回写的完整流程。

## 架构流程图

```mermaid
flowchart TD
    A[外部调用入口] --> B[OrchestratorEngine.ExecuteAsync]
    B --> C{参数校验}
    C -->|失败| D[返回错误结果]
    C -->|成功| E[查询测试用例]
    E --> F[创建运行历史记录]
    F --> G[获取 Agent 账户密钥]
    G --> H[获取环境配置]
    H --> I[构建输入参数]
    I --> J[CaseExecutionOrchestrator.ExecuteCaseAsync]
    
    J --> K[Phase 1: 测试用例标准化]
    K --> L[调用 OpenAI API]
    L --> M[生成标准化测试步骤]
    
    M --> N[Phase 2: Playwright 脚本生成]
    N --> O[调用 OpenAI API]
    O --> P[生成 Python 脚本]
    
    P --> Q[Phase 3: MCP 工具编排]
    Q --> R[MCP Server 登录]
    R --> S[执行脚本]
    S --> T[获取 HTML 结果]
    T --> U[关闭浏览器]
    
    U --> V[结果处理]
    V --> W[回写数据库]
    W --> X[更新运行状态]
    X --> Y[返回执行结果]
    
    style A fill:#f9f,stroke:#333,stroke-width:2px
    style Y fill:#9f9,stroke:#333,stroke-width:2px
```

## 文件结构

| 文件 | 职责 |
|------|------|
| `OrchestratorEngine.cs` | 入口类，接收 testCaseId/suiteId，协调整个执行流程 |
| `CaseExecutionOrchestrator.cs` | 核心编排器，管理三个执行阶段 |
| `OrchestratorPhaseExecutor.cs` | 阶段执行器，控制执行顺序和错误处理 |
| `OrchestratorOpenAiService.cs` | OpenAI API 封装，处理 LLM 调用 |
| `OrchestratorMcpService.cs` | MCP Server 通信封装 |
| `OrchestratorResultService.cs` | 结果处理和数据库回写 |
| `OrchestratorKnowledgeBase.cs` | 知识库管理，注入平台文档 |
| `OrchestratorPrompts.cs` | 系统提示词定义 |
| `OrchestratorScriptGenPrompt.cs` | 脚本生成提示词 |
| `OrchestratorConstants.cs` | 常量定义 |
| `OrchestratorModels.cs` | 数据模型 |
| `OrchestratorStepExecutor.cs` | 步骤执行器 |
| `OrchestratorStepParser.cs` | 步骤解析器 |
| `Demo.cs` | 使用示例 |

## 使用方式

### 方式一：直接调用（推荐）

```csharp
var engine = new OrchestratorEngine(configuration);

var result = await engine.ExecuteAsync(
    testCaseId: 1001,
    suiteId: 500,
    environmentId: 10);

if (result.Success)
{
    Console.WriteLine($"执行成功! RunGuid={result.RunGuid}");
}
else
{
    Console.WriteLine($"执行失败: {result.ErrorMessage}");
}
```

### 方式二：依赖注入模式

```csharp
// 在 Startup.cs 中注册
services.AddSingleton<OrchestratorEngine>(sp => 
{
    var config = sp.GetRequiredService<IConfiguration>();
    return new OrchestratorEngine(config);
});

// 在 Controller 中使用
public class TestCaseController : Controller
{
    private readonly OrchestratorEngine _engine;
    
    public TestCaseController(OrchestratorEngine engine)
    {
        _engine = engine;
    }
    
    [HttpPost("execute")]
    public async Task<IActionResult> Execute(ExecuteRequest request)
    {
        var result = await _engine.ExecuteAsync(
            request.TestCaseId,
            request.SuiteId,
            request.EnvironmentId);
        
        return Ok(result);
    }
}
```

### 方式三：后台任务模式

```csharp
public async Task RunTestCaseInBackground(long testCaseId, long suiteId)
{
    using var engine = new OrchestratorEngine(_configuration);
    
    try
    {
        var result = await engine.ExecuteAsync(testCaseId, suiteId);
        
        if (result.Success)
        {
            LogHelper.Info($"TestCase {testCaseId} 执行成功");
        }
        else
        {
            LogHelper.Error($"TestCase {testCaseId} 执行失败: {result.ErrorMessage}");
        }
    }
    catch (Exception ex)
    {
        LogHelper.Error($"TestCase {testCaseId} 异常: {ex.Message}");
    }
}
```

## 配置说明

在 `appsettings.json` 中配置：

```json
{
  "Orchestrator": {
    "OpenAI": {
      "BaseUrl": "https://api.openai.com/v1",
      "ApiKey": "sk-your-api-key",
      "Model": "gpt-4o"
    },
    "MCP": {
      "BaseUrl": "http://mcp-server:8080",
      "TimeoutSeconds": 300
    },
    "KnowledgeBase": {
      "Enabled": true,
      "FilePath": "./KnowledgeBase/oneforma_docs.txt"
    }
  }
}
```

## 执行流程详解

### Phase 1: 测试用例标准化

将原始测试用例转换为标准化格式，包含：
- 步骤描述
- 操作类型（click/input/select 等）
- 目标元素定位器
- 预期结果

### Phase 2: Playwright 脚本生成

根据标准化测试步骤生成可执行的 Python 脚本：
- 自动生成元素定位策略
- 添加等待和重试机制
- 集成错误处理

### Phase 3: MCP 工具编排

与 MCP Server 交互执行脚本：
1. 登录认证
2. 启动浏览器会话
3. 执行脚本
4. 获取执行结果和截图
5. 关闭会话

## 返回结果结构

```csharp
public class OrchestratorEngineResult
{
    public long TestCaseId { get; set; }      // 测试用例ID
    public long SuiteId { get; set; }         // 套件ID
    public long RunHistoryId { get; set; }    // 运行历史记录ID
    public string RunGuid { get; set; }       // 运行唯一标识
    public bool Success { get; set; }         // 是否成功
    public string ErrorMessage { get; set; }  // 错误信息
}
```

## 错误处理

| 错误场景 | 返回信息 |
|---------|---------|
| 测试用例不存在 | `TestCase not found: {testCaseId}` |
| Agent 账户密钥缺失 | `No AgentAccountSecret found for EnvironmentId={id}` |
| 环境配置不存在 | `Environment not found: {id}` |
| MCP Server 超时 | `MCP server timeout` |
| 执行被取消 | `Execution cancelled` |

## 与 PostTestCaseToAIAgentJob 的集成

Orchestrator Engine 可以替代原有的 Dify 工作流调用：

```csharp
// 原有方式（通过 Dify）
await _difyService.SubmitWorkflow("post-to-ai", inputs);

// 新方式（直接调用）
var engine = new OrchestratorEngine(_configuration);
await engine.ExecuteAsync(testCaseId, suiteId, environmentId);
```

## 测试验证

运行单元测试：

```bash
dotnet test YiSha.Test/YiSha.BusinessTest/YiSha.BusinessTest.csproj \
  --filter "FullyQualifiedName~OrchestratorEngineTests"
```

测试覆盖：
- 正常执行流程
- 参数校验
- 错误处理
- 取消操作
- 状态流转

## 注意事项

1. **环境ID必填**：如果不传入 environmentId，系统会尝试从历史记录中解析
2. **Agent 账户**：需要提前配置好 AgentAccountSecret
3. **超时配置**：建议根据实际场景调整 MCP 超时时间
4. **日志记录**：执行过程会自动记录到 ExecutionTrace
