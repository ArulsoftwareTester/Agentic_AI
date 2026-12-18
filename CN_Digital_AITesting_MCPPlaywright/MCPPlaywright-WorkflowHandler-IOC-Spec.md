# MCPPlaywright WorkflowHandler IOC 架构设计 Spec

> Version: 4.2 | Date: 2026-05-26 | Status: Specification — 全决策确认版 ✅
> 
> V4.0 核心修正：路由提前 → Classify→Prepare→(StandardizeWebSteps)→Execute 管线重塑

---

## 0. 执行摘要

### 业务背景

Testing Copilot 平台当前专注 Web 浏览器自动化测试（Dify → MCP Playwright）。平台正在走向**横向兼容**——新增对 Intune 策略合规测试、Flow 音视频翻译测试等多目标系统的支持。

### V4.0 架构核心洞察

V3.0 犯了一个关键错误：把 `ExecutionStrategy` 绑在 `ITargetHandler.Strategy` 上，然后在整个管线中到处 `if (Strategy == SelfContainedExecution)`。这导致了三条并行的逻辑线，每条都做不同的判断——这是你提醒过的"几条线在走，最后很难统一"。

**V4.0 的修正**：路由提前，分类先行。整个管线从 `Classify` 开始做唯一一次决策，之后每条线只看这个决策结果。

```
Run From Start = Classify → PrepareContext(XXX) → (StandardizeWebSteps if Web) → Execute
                     ↑              ↑                         ↑
               唯一的决策点      Web: 凭据+环境          Web专用标准化
                                API: 参数JSON             API: 跳过
```

| V3.0（问题） | V4.0（修正） |
|-------------|------------|
| `ExecutionStrategy` 散落在 4 个 PreExec 方法中各判断一次 | **Classify 一次性分类**，`TestClassification` 传递到下游 |
| `StandardizeSteps` 跳过逻辑绑在 Strategy 枚举上 | `StandardizeWebSteps` 本身就是 Web 专用的，只在 `Classify == WebBrowser` 时调用 |
| `TargetHandler` 同时负责路由+策略+Payload | 职责拆分：`Classify` 负责路由，`TargetHandler` 负责 Payload 构建 |
| "Run Standard" 是通用名字 | **"Standardize Web Steps"**——语义精确，一看就知道是 Web 用的 |

### 本次交付物

| # | 交付物 | V4.0 变化 |
|---|--------|----------|
| 1 | **IOC TargetHandler 架构** | 新增 `TestClassification` 枚举，`ITargetHandler` 职责收敛为 Payload 构建 + 输出解析 |
| 2 | **Dify 工作流节点设计** | 🆕 新增清理型 MCP Tool（`intune_delete_policy` 等），用户通过自然语言步骤驱动 |
| 3 | **前端 Testing Copilot UI 扩展** | ProForm schema 驱动的 FormEditor，动态表单生成 |
| 4 | **数据库迁移** | `TestCaseEntity.TargetName`，默认 `'General'` |
| 5 | **管线重塑** 🆕 | `Classify → PrepareContext → (StandardizeWebSteps) → Execute → PostProcess` |
| 6 | **命名修正** 🆕 | "Run Standard" → "Standardize Web Steps"，语义精确化 |

### 架构原则

- **不改现有执行路径**：`General` TargetName 走原 `GenerateAndRunTestCase_MCPTool` 工作流，行为完全不变
- **路由提前，一处决策**：`Classify` 是唯一的分支点，下游只读取 `TestClassification`，不重复判断
- **自然语言驱动**：清理策略、质量阈值等不在代码中硬编码，由用户在测试步骤中用自然语言声明，Dify LLM 解释执行
- **关注点分离**：MCP 工具清单属于 Dify 工作流配置，C# 代码不维护工具映射表
- **前端延续现有模式**：不推翻 testCasePage，在现有 UI 上增量扩展

---

## 1. 概念模型

### 1.1 核心概念

```
┌──────────────────────────────────────────────────────────────────────┐
│                        TargetName 概念分层                           │
│                                                                       │
│  TargetName       目标系统            测试内容          MCP工具域     │
│  ─────────        ────────            ────────          ─────────     │
│  "General"        Web浏览器           页面交互测试      浏览器自动化   │
│  "Intune"         Microsoft Intune    策略合规测试      Intune API    │
│  "Flow"           Flow 音视频平台     翻译处理测试      Flow API      │
│                                                                       │
│  关键认知：TargetName 决定"用哪个Dify工作流"，而Dify工作流内部决定    │
│  "调用哪些MCP工具"。C# 代码只做路由，不做工具映射。                    │
└──────────────────────────────────────────────────────────────────────┘
```

### 1.1.1 🆕 V4.0 管线总览：Classify → Prepare → StandardizeWebSteps → Execute

V4.0 最大修正：**路由提前。分类在最前面发生一次，下游只看分类结果。**

```
┌──────────────────────────────────────────────────────────────────────────┐
│              Run From Start 管线 V4.0（一次分类，全线贯通）                │
│                                                                           │
│  Phase 1: CLASSIFY（路由提前——唯一决策点）                                  │
│  ─────────────────────────────────────────                                  │
│  Input:  TestCase.TargetName + TestCase.TestSteps (自然语言)               │
│  Output: TestClassification { WebBrowser | ApiParameter }                  │
│                                                                           │
│  规则：                                                                    │
│    IF TargetName == "General"                         → WebBrowser        │
│    IF TargetName == "Intune" OR "Flow"                → ApiParameter      │
│    （未来：步骤中存在浏览器操作关键词 → WebBrowser）                        │
│                                                                           │
│  Phase 2: PREPARE CONTEXT（the "XXX"——准备测试上下文）                      │
│  ────────────────────────────────────────────────────                       │
│  ┌─ WebBrowser path ──────────────────────────────────────────────────┐  │
│  │  PrepareWebContext:                                                 │  │
│  │    → Resolve TargetHandler (General)                                │  │
│  │    → 拉取 UserCredentials (url/username/password)                   │  │
│  │    → BuildInputPayload: { userCredentials, testStepComplete }       │  │
│  └────────────────────────────────────────────────────────────────────┘  │
│  ┌─ ApiParameter path ───────────────────────────────────────────────┐  │
│  │  PrepareApiContext:                                                 │  │
│  │    → Resolve TargetHandler (Intune/Flow)                            │  │
│  │    → Parse TestCase.TestCaseDetail → JSON parameters                │  │
│  │    → BuildInputPayload: { os, policyType, severity, ... } (Intune)  │  │
│  │                       { fileUrl, targetLangs, qualityThreshold } (Flow)│
│  └────────────────────────────────────────────────────────────────────┘  │
│                                                                           │
│  Phase 3: STANDARDIZE WEB STEPS（仅 WebBrowser 路径）                      │
│  ────────────────────────────────────────────────                           │
│  ┌─ WebBrowser: ✓ 执行 ───────────────────────────────────────────────┐  │
│  │  StandardizeWebSteps:                                               │  │
│  │    → 调用 Dify StandardTestCase 工作流                               │  │
│  │    → 目的：解构自然语言步骤 → 更精准命中 MCP 浏览器工具               │  │
│  │    → 输出：标准化后的 StepJson / ExpectedResult                      │  │
│  │    → 说明：通用名 "Run Standard" → 精确名 "Standardize Web Steps"    │  │
│  └────────────────────────────────────────────────────────────────────┘  │
│  ┌─ ApiParameter: ✗ 跳过 ─────────────────────────────────────────────┐  │
│  │  API 测试没有"浏览器步骤"，标准化不适用                               │  │
│  │  参数已在 PrepareApiContext 中构建为结构化 JSON                       │  │
│  └────────────────────────────────────────────────────────────────────┘  │
│                                                                           │
│  Phase 4: EXECUTE                                                         │
│  ────────────────                                                         │
│  ┌─ WebBrowser: ──────────────────────────────────────────────────────┐  │
│  │  SubmitWorkflow → streaming 模式 (1200s)                             │  │
│  │  → Dify GenerateAndRunTestCase_MCPTool                               │  │
│  │  → Dify: LLM生成脚本 → MCP login → get_page_html → execute × N      │  │
│  └────────────────────────────────────────────────────────────────────┘  │
│  ┌─ ApiParameter: ────────────────────────────────────────────────────┐  │
│  │  SubmitWorkflow → blocking 模式 (900-1500s，长时任务)                │  │
│  │  → Intune Dify: login → create_policy → poll_compliance → logout    │  │
│  │  → Flow Dify: login → upload → trigger → poll → verify → logout     │  │
│  │  → 用户可通过自然语言步骤追加清理操作（如"删除创建的policy"）        │  │
│  └────────────────────────────────────────────────────────────────────┘  │
│                                                                           │
│  Phase 5: POST-PROCESS                                                    │
│  ─────────────────────                                                    │
│  ┌─ WebBrowser: OrchestratorResultService.ProcessResult (步骤级判定)     │  │
│  └─ ApiParameter: ParseDifyOutput → IntermediateExtraction → WriteBack    │  │
│                                                                           │
└──────────────────────────────────────────────────────────────────────────┘
```

**关键设计决策**：

| 维度 | WebBrowser (General) | ApiParameter (Intune/Flow) |
|------|---------------------|--------------------------|
| 标准化 | ✓ `StandardizeWebSteps` | ✗ 跳过 |
| 提交模式 | streaming | blocking |
| 超时 | 1200s | 900-1500s（Dify 侧可更大） |
| 步骤概念 | ✓ 有步骤（StepJson） | ✗ 无步骤（参数JSON） |
| LockRoute | ✓ 支持 | ✗ 不支持 |
| WriteBack | TestStepComplete | PolicyId / TranslationQuality |
| 清理 | N/A | 自然语言步骤驱动 `intune_delete_policy` 等 |

### 1.2 变量Contract 概念

变量 Contract 是测试用例中声明式变量约束，描述测试用例输入/输出/中间变量的类型和来源：

| ContractType | 含义 | 示例 | 赋值时机 |
|-------------|------|------|---------|
| `In` | 输入变量，执行前需解析 | `{Windows}`, `{BitLocker}` | PreExec_PrepareContext |
| `Intermediate` | 中间变量，执行中产生 | `{response.id}` (PolicyId) | Exec (Dify提取) |
| `Out` | 输出变量，预期结果 | `{Compliant}` | PostExec 校验 |

| OutType | 含义 | 示例 |
|---------|------|------|
| `Static` | 静态值，直接比对 | `Compliant` |
| `Dynamic` | 动态值，每轮执行不同 | `response.id` |

**🆕 V4.0 自然语言驱动扩展**：

ApiParameter 类型的测试，其变量值来源于用户在步骤中的自然语言声明：

```
步骤示例（Intune）：
  "为 {Windows} 创建 BitLocker 策略，严重级别为 High，30分钟后检查合规状态。
   测试结束后删除该策略。"

Dify LLM 解析：
  - In: os=Windows, policyType=BitLocker, severity=High
  - Exec: create_policy → wait 30min → check_compliance
  - 清理: intune_delete_policy(policyId)
  - Intermediate: policyId (从 create_policy 返回值提取)
  - Out: complianceStatus (从 check_compliance 返回值提取)
```

**这意味着 C# 代码不需要硬编码清理逻辑或阈值——全部由自然语言步骤 + Dify LLM + MCP Tool 驱动。**

---

## 2. 后端 IOC 架构设计

### 2.1 接口体系

```csharp
// ============================================================
// File: YiSha.Business/YiSha.Business/AIMCPPlaywright/TargetSystem/
//       ITargetHandler.cs
// ============================================================
namespace YiSha.Business.AIMCPPlaywright.TargetSystem
{
    /// <summary>
    /// 🆕 V4.0 管线分类 — 在 Classify 阶段确定，整个管线只做这一次判断。
    /// 下游方法读取此枚举，不再重复判断 TargetName 或 ExecutionStrategy。
    /// </summary>
    public enum TestClassification
    {
        /// <summary>Web 浏览器测试 — 需要 StandardizeWebSteps + streaming 提交</summary>
        WebBrowser,

        /// <summary>API 参数测试 — 跳过 StandardizeWebSteps + blocking 提交</summary>
        ApiParameter
    }

    /// <summary>
    /// 执行策略 — ITargetHandler 声明其执行模式，用于 Classify 阶段判定 TestClassification。
    /// V4.0: 此枚举不再被管线各处重复判断，仅作为 TargetHandler 的自描述元数据。
    /// </summary>
    public enum ExecutionStrategy
    {
        /// <summary>浏览器执行模式 — Classify→WebBrowser</summary>
        BrowserExecution,

        /// <summary>自包含执行模式 — Classify→ApiParameter</summary>
        SelfContainedExecution
    }

    /// <summary>
    /// TargetHandler — 目标系统处理器。
    /// 每种 TargetName 对应一个实现。
    /// 决定：用哪个 Dify 工作流、超时多久、输入校验规则、执行策略。
    /// </summary>
    public interface ITargetHandler
    {
        /// <summary>目标系统标识，对应 TestCaseEntity.TargetName</summary>
        string TargetName { get; }

        /// <summary>使用的 Dify 工作流枚举</summary>
        WorkFlowEnum WorkFlowEnum { get; }

        /// <summary>Dify 工作流超时秒数</summary>
        int DifyTimeoutSeconds { get; }

        /// <summary>
        /// 🆕 执行策略。
        /// BrowserExecution: 走 StandardizeSteps → streaming Submit → 步骤级 PostExec
        /// SelfContainedExecution: 跳过 StandardizeSteps → blocking Submit → JSON Parse PostExec
        /// </summary>
        ExecutionStrategy Strategy { get; }

        /// <summary>
        /// 🆕 Dify 提交模式。
        /// true = blocking (CallWorkFlowWithNoTimeLimit)
        /// false = streaming (CallWorkFlow)
        /// 长时任务（Intune policy sync 30min, Flow video 60min）必须 blocking。
        /// </summary>
        bool PreferBlockingMode { get; }

        /// <summary>
        /// 输入变量清单 — Dify 工作流 Start 节点声明的 inputs。
        /// Key = 变量名, Value = 变量描述。
        /// 用于：PreExec 阶段校验输入完整性 + 前端渲染变量 Contract 面板。
        /// </summary>
        IReadOnlyDictionary<string, string> InputVariableSchema { get; }

        /// <summary>
        /// 输出变量清单 — Dify 工作流 End 节点声明的 outputs。
        /// Key = 变量名, Value = 变量描述。
        /// 用于：PostExec 阶段校验输出完整性 + 前端渲染预期结果。
        /// </summary>
        IReadOnlyDictionary<string, string> OutputVariableSchema { get; }

        /// <summary>
        /// 中间变量提取规则。
        /// Key = JSONPath 表达式, Value = 变量名。
        /// 用于：PostExec 阶段从 Dify 返回 JSON 中提取中间变量（如 PolicyId）。
        /// </summary>
        IReadOnlyDictionary<string, string> IntermediateExtractionRules { get; }

        /// <summary>
        /// 🆕 WriteBack 字段清单。
        /// 执行成功后，从 Dify 输出中提取这些字段回写到 TestCase。
        /// General: TestStepComplete
        /// Intune: PolicyId, ComplianceDetails
        /// Flow: TranslationQuality, ProcessingDuration
        /// </summary>
        IReadOnlyList<string> WriteBackFields { get; }

        /// <summary>
        /// 校验测试用例输入是否满足此目标系统的要求。
        /// 在 PreExec_StandardizeSteps 之前调用。
        /// </summary>
        ValidationResult ValidateInputs(TestCaseEntity testCase, TestCaseRunHistoryEntity runHistory);

        /// <summary>
        /// 🆕 构建 Dify 工作流输入 payload。
        /// BrowserExecution: userCredentials, testStepComplete 等
        /// SelfContainedExecution: os/policyType/severity 或 fileType/chunkSize 等
        /// </summary>
        Dictionary<string, string> BuildInputPayload(PreExecContext context);

        /// <summary>
        /// 🆕 解析 Dify 工作流输出，判定 Pass/Fail。
        /// BrowserExecution: 走现有的 OrchestratorResultService.ProcessResult
        /// SelfContainedExecution: 解析 JSON outputs，比对 expectedResult
        /// </summary>
        TargetExecutionResult ParseDifyOutput(string difyResponseStr, string expectedResult);
    }

    /// <summary>输入校验结果</summary>
    public class ValidationResult
    {
        public bool IsValid { get; set; }
        public List<string> Errors { get; set; } = new();
        public List<string> Warnings { get; set; } = new();
    }

    /// <summary>🆕 目标系统执行结果</summary>
    public class TargetExecutionResult
    {
        public bool IsSuccess { get; set; }
        public string Summary { get; set; }
        public Dictionary<string, string> ExtractedVariables { get; set; } = new();
        public string ErrorMessage { get; set; }
    }
}
```

### 2.2 实现清单

```csharp
// ============================================================
// File: YiSha.Business/YiSha.Business/AIMCPPlaywright/TargetSystem/
//       GeneralTargetHandler.cs
// ============================================================
namespace YiSha.Business.AIMCPPlaywright.TargetSystem
{
    /// <summary>
    /// General 目标系统 — Web 浏览器自动化测试。
    /// 对应 WorkFlowEnum.GenerateAndRunTestCase_MCPTool (32)。
    /// 这是现有系统的默认行为，不改变任何逻辑。
    /// </summary>
    public class GeneralTargetHandler : ITargetHandler
    {
        public string TargetName => "General";
        public WorkFlowEnum WorkFlowEnum => WorkFlowEnum.GenerateAndRunTestCase_MCPTool;
        public int DifyTimeoutSeconds => 1200;
        public ExecutionStrategy Strategy => ExecutionStrategy.BrowserExecution;
        public bool PreferBlockingMode => false;

        public IReadOnlyList<string> WriteBackFields => new[] { "TestStepComplete" };

        public IReadOnlyDictionary<string, string> InputVariableSchema => new Dictionary<string, string>
        {
            ["runGuid"] = "Execution run GUID",
            ["module"] = "Test module name",
            ["testCase"] = "Test case name",
            ["userCredentials"] = "Account credentials JSON",
            ["isMonitor"] = "Monitor mode flag",
            ["testStepComplete"] = "Standardized test steps",
            ["environmentId"] = "Environment ID",
            ["testCaseId"] = "Test case ID",
            ["screenName"] = "Screen/site name",
            ["projectId"] = "Project ID",
        };

        public IReadOnlyDictionary<string, string> OutputVariableSchema => new Dictionary<string, string>
        {
            ["expectedResult"] = "Expected test result (Pass/Fail/Error)",
        };

        public IReadOnlyDictionary<string, string> IntermediateExtractionRules => new()
        {
            // General 没有需要提取的中间变量
        };

        public Dictionary<string, string> BuildInputPayload(PreExecContext context)
        {
            var runHistory = context.RunHistory;
            var userCredentials = new
            {
                url = context.Environment?.TargetServerURL,
                name = context.AgentSecret?.AccountName,
                password = context.AgentSecret?.Secret,
                extensionSecret = context.AgentSecret?.ExtensionSecret
            };

            return new Dictionary<string, string>
            {
                ["runGuid"] = runHistory.RunGuid,
                ["module"] = runHistory.Module ?? "",
                ["testCase"] = runHistory.TestName ?? "",
                ["userCredentials"] = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(userCredentials)),
                ["isMonitor"] = "1",
                ["testStepComplete"] = context.TestStepComplete ?? "",
                ["environmentId"] = runHistory.EnvironmentId.ToString(),
                ["testCaseId"] = runHistory.TestCaseId.ToString(),
                ["screenName"] = context.InputDIC?.GetValueOrDefault("screenName", "") ?? "",
                ["projectId"] = runHistory.ProjectId.ToString()
            };
        }

        public TargetExecutionResult ParseDifyOutput(string difyResponseStr, string expectedResult)
        {
            // BrowserExecution 走现有的 OrchestratorResultService，不在此解析
            return new TargetExecutionResult
            {
                IsSuccess = true,
                Summary = "BrowserExecution: result handled by OrchestratorResultService"
            };
        }

        public ValidationResult ValidateInputs(TestCaseEntity testCase, TestCaseRunHistoryEntity runHistory)
        {
            var result = new ValidationResult();

            if (string.IsNullOrWhiteSpace(runHistory.TestName))
                result.Errors.Add("TestName is required for General target");

            if (string.IsNullOrWhiteSpace(runHistory.TestCaseDetail))
                result.Errors.Add("TestCaseDetail is required for General target");

            if (string.IsNullOrWhiteSpace(runHistory.ExpectedResult))
                result.Warnings.Add("ExpectedResult is recommended for General target");

            result.IsValid = result.Errors.Count == 0;
            return result;
        }
    }
}
```

```csharp
// ============================================================
// File: YiSha.Business/YiSha.Business/AIMCPPlaywright/TargetSystem/
//       IntuneTargetHandler.cs
// ============================================================
namespace YiSha.Business.AIMCPPlaywright.TargetSystem
{
    /// <summary>
    /// Intune 目标系统 — Microsoft Intune 策略合规测试。
    /// 对应新的 WorkFlowEnum.Intune = 2048（建议值）。
    /// 测试流程：创建策略 → 等待策略同步 → 验证合规状态。
    /// MCP 工具由 Dify 工作流内部调用，不在 C# 代码中维护。
    /// </summary>
    public class IntuneTargetHandler : ITargetHandler
    {
        public string TargetName => "Intune";
        public WorkFlowEnum WorkFlowEnum => (WorkFlowEnum)2048; // new WorkFlowEnum.Intune
        public int DifyTimeoutSeconds => 900;
        public ExecutionStrategy Strategy => ExecutionStrategy.SelfContainedExecution;
        public bool PreferBlockingMode => true;  // policy sync 需要 10-30 分钟

        public IReadOnlyList<string> WriteBackFields => new[] { "PolicyId", "ComplianceDetails" };

        public IReadOnlyDictionary<string, string> InputVariableSchema => new Dictionary<string, string>
        {
            ["runGuid"] = "Execution run GUID",
            ["testCaseId"] = "Test case ID",
            ["projectId"] = "Project ID",
            ["os"] = "Operating system (Windows/macOS/iOS/Android)",
            ["policyType"] = "Policy type (BitLocker/FileVault/Defender/etc.)",
            ["severity"] = "Policy severity (High/Medium/Low)",
            ["timeout"] = "Policy sync wait timeout in seconds",
        };

        public IReadOnlyDictionary<string, string> OutputVariableSchema => new Dictionary<string, string>
        {
            ["expectedResult"] = "Expected compliance result (Compliant/NonCompliant/Error)",
            ["policyId"] = "Created policy ID (intermediate variable, extracted for WriteBack)",
            ["complianceDetails"] = "Detailed compliance check result JSON",
        };

        public IReadOnlyDictionary<string, string> IntermediateExtractionRules => new()
        {
            ["$.outputs.policyId"] = "PolicyId",
            ["$.outputs.complianceDetails"] = "ComplianceDetails",
        };

        public Dictionary<string, string> BuildInputPayload(PreExecContext context)
        {
            var runHistory = context.RunHistory;

            // 从 TestCaseDetail 解析 Intune 专属变量 (JSON 格式)
            string os = "Windows", policyType = "DeviceCompliance", severity = "High", timeout = "1800";
            try
            {
                var detail = JsonConvert.DeserializeObject<JObject>(runHistory.TestCaseDetail ?? "{}");
                os = detail?["os"]?.ToString() ?? os;
                policyType = detail?["policyType"]?.ToString() ?? policyType;
                severity = detail?["severity"]?.ToString() ?? severity;
                timeout = detail?["timeout"]?.ToString() ?? timeout;
            }
            catch { /* fallback to defaults */ }

            return new Dictionary<string, string>
            {
                ["runGuid"] = runHistory.RunGuid,
                ["testCaseId"] = runHistory.TestCaseId.ToString(),
                ["projectId"] = runHistory.ProjectId.ToString(),
                ["os"] = os,
                ["policyType"] = policyType,
                ["severity"] = severity,
                ["timeout"] = timeout,
                ["expectedResult"] = runHistory.ExpectedResult ?? "Compliant",
                ["targetName"] = TargetName,
            };
        }

        public TargetExecutionResult ParseDifyOutput(string difyResponseStr, string expectedResult)
        {
            try
            {
                var json = JObject.Parse(difyResponseStr);
                var outputs = json.SelectToken("data.outputs");
                if (outputs == null)
                    return new TargetExecutionResult { IsSuccess = false, ErrorMessage = "Dify response missing data.outputs" };

                var finalResult = outputs["finalResult"]?.ToString();
                var complianceState = outputs["complianceState"]?.ToString();
                var policyId = outputs["policyId"]?.ToString();

                var extracted = new Dictionary<string, string>();
                foreach (var rule in IntermediateExtractionRules)
                {
                    var token = json.SelectToken(rule.Key);
                    if (token != null)
                        extracted[rule.Value] = token.ToString();
                }

                return new TargetExecutionResult
                {
                    IsSuccess = string.Equals(finalResult, expectedResult, StringComparison.OrdinalIgnoreCase)
                             || string.Equals(complianceState, expectedResult, StringComparison.OrdinalIgnoreCase),
                    Summary = $"Intune: complianceState={complianceState}, policyId={policyId}",
                    ExtractedVariables = extracted,
                };
            }
            catch (Exception ex)
            {
                return new TargetExecutionResult { IsSuccess = false, ErrorMessage = $"Parse error: {ex.Message}" };
            }
        }

        public ValidationResult ValidateInputs(TestCaseEntity testCase, TestCaseRunHistoryEntity runHistory)
        {
            var result = new ValidationResult();
            var validOs = new[] { "Windows", "macOS", "iOS", "Android" };
            var validSeverity = new[] { "High", "Medium", "Low" };

            // 从 TestCaseDetail 解析结构化变量 (实际场景用 JSON 解析)
            // 当前 Demo 阶段从 ExpectedResult 等字段中提取

            if (string.IsNullOrWhiteSpace(runHistory.TestCaseDetail))
                result.Errors.Add("TestCaseDetail is required for Intune target (contains OS, PolicyType, Severity)");

            if (string.IsNullOrWhiteSpace(runHistory.ExpectedResult))
                result.Errors.Add("ExpectedResult is required for Intune target (Compliant/NonCompliant)");

            result.IsValid = result.Errors.Count == 0;
            return result;
        }
    }
}
```

```csharp
// ============================================================
// File: YiSha.Business/YiSha.Business/AIMCPPlaywright/TargetSystem/
//       FlowTargetHandler.cs
// ============================================================
namespace YiSha.Business.AIMCPPlaywright.TargetSystem
{
    /// <summary>
    /// Flow 目标系统 — 公司内部音视频翻译平台。
    /// 对应新的 WorkFlowEnum.Flow = 2049（建议值）。
    /// 测试流程：上传文件 → 触发翻译 → 等待完成 → 验证输出质量。
    /// </summary>
    public class FlowTargetHandler : ITargetHandler
    {
        public string TargetName => "Flow";
        public WorkFlowEnum WorkFlowEnum => (WorkFlowEnum)2049; // new WorkFlowEnum.Flow
        public int DifyTimeoutSeconds => 1500;
        public ExecutionStrategy Strategy => ExecutionStrategy.SelfContainedExecution;
        public bool PreferBlockingMode => true;  // 视频翻译 10-60 分钟

        public IReadOnlyList<string> WriteBackFields => new[] { "TranslationQuality", "ProcessingDuration" };

        public IReadOnlyDictionary<string, string> InputVariableSchema => new Dictionary<string, string>
        {
            ["runGuid"] = "Execution run GUID",
            ["testCaseId"] = "Test case ID",
            ["projectId"] = "Project ID",
            ["fileType"] = "File type (mp4/mp3/wav/pdf)",
            ["chunkSize"] = "Processing chunk size (e.g., 1MB, 10MB)",
            ["timeout"] = "Translation processing timeout in seconds",
        };

        public IReadOnlyDictionary<string, string> OutputVariableSchema => new Dictionary<string, string>
        {
            ["expectedResult"] = "Expected processing result (success/processing/error)",
            ["translationQuality"] = "Translation quality score (intermediate variable)",
            ["processingDuration"] = "Actual processing duration in seconds",
        };

        public IReadOnlyDictionary<string, string> IntermediateExtractionRules => new()
        {
            ["$.outputs.translationQuality"] = "TranslationQuality",
            ["$.outputs.processingDuration"] = "ProcessingDuration",
        };

        public Dictionary<string, string> BuildInputPayload(PreExecContext context)
        {
            var runHistory = context.RunHistory;

            string fileType = "video", chunkSize = "300", sourceLanguage = "zh-CN", targetLanguage = "en-US", timeout = "3600";
            try
            {
                var detail = JsonConvert.DeserializeObject<JObject>(runHistory.TestCaseDetail ?? "{}");
                fileType = detail?["fileType"]?.ToString() ?? fileType;
                chunkSize = detail?["chunkSize"]?.ToString() ?? chunkSize;
                sourceLanguage = detail?["sourceLanguage"]?.ToString() ?? sourceLanguage;
                targetLanguage = detail?["targetLanguage"]?.ToString() ?? targetLanguage;
                timeout = detail?["timeout"]?.ToString() ?? timeout;
            }
            catch { }

            return new Dictionary<string, string>
            {
                ["runGuid"] = runHistory.RunGuid,
                ["testCaseId"] = runHistory.TestCaseId.ToString(),
                ["projectId"] = runHistory.ProjectId.ToString(),
                ["fileType"] = fileType,
                ["chunkSize"] = chunkSize,
                ["sourceLanguage"] = sourceLanguage,
                ["targetLanguage"] = targetLanguage,
                ["timeout"] = timeout,
                ["expectedResult"] = runHistory.ExpectedResult ?? "Success",
                ["targetName"] = TargetName,
            };
        }

        public TargetExecutionResult ParseDifyOutput(string difyResponseStr, string expectedResult)
        {
            try
            {
                var json = JObject.Parse(difyResponseStr);
                var outputs = json.SelectToken("data.outputs");
                if (outputs == null)
                    return new TargetExecutionResult { IsSuccess = false, ErrorMessage = "Dify response missing data.outputs" };

                var finalResult = outputs["finalResult"]?.ToString();
                var translationStatus = outputs["translationStatus"]?.ToString();

                var extracted = new Dictionary<string, string>();
                foreach (var rule in IntermediateExtractionRules)
                {
                    var token = json.SelectToken(rule.Key);
                    if (token != null)
                        extracted[rule.Value] = token.ToString();
                }

                return new TargetExecutionResult
                {
                    IsSuccess = string.Equals(finalResult, expectedResult, StringComparison.OrdinalIgnoreCase)
                             || string.Equals(translationStatus, expectedResult, StringComparison.OrdinalIgnoreCase),
                    Summary = $"Flow: translationStatus={translationStatus}, quality={extracted.GetValueOrDefault("TranslationQuality")}",
                    ExtractedVariables = extracted,
                };
            }
            catch (Exception ex)
            {
                return new TargetExecutionResult { IsSuccess = false, ErrorMessage = $"Parse error: {ex.Message}" };
            }
        }

        public ValidationResult ValidateInputs(TestCaseEntity testCase, TestCaseRunHistoryEntity runHistory)
        {
            var result = new ValidationResult();

            if (string.IsNullOrWhiteSpace(runHistory.TestCaseDetail))
                result.Errors.Add("TestCaseDetail is required for Flow target (contains FileType, ChunkSize, SourceLanguage, TargetLanguage)");

            result.IsValid = result.Errors.Count == 0;
            return result;
        }
    }
}
```

### 2.3 Registry + DI

```csharp
// ============================================================
// File: YiSha.Business/YiSha.Business/AIMCPPlaywright/TargetSystem/
//       TargetHandlerRegistry.cs
// ============================================================
namespace YiSha.Business.AIMCPPlaywright.TargetSystem
{
    /// <summary>
    /// TargetHandler 注册表。
    /// 启动时注册所有 ITargetHandler 实现，运行时按 TargetName 查找。
    /// </summary>
    public interface ITargetHandlerRegistry
    {
        /// <summary>按 TargetName 查找处理器。未注册的 TargetName 返回 GeneralTargetHandler。</summary>
        ITargetHandler Resolve(string targetName);

        /// <summary>获取所有已注册处理器（用于前端渲染 TargetName 下拉列表）</summary>
        IReadOnlyList<ITargetHandler> ListAll();
    }

    public class TargetHandlerRegistry : ITargetHandlerRegistry
    {
        private readonly Dictionary<string, ITargetHandler> _handlers = new(StringComparer.OrdinalIgnoreCase);
        private readonly ITargetHandler _fallback;

        public TargetHandlerRegistry(IEnumerable<ITargetHandler> handlers, GeneralTargetHandler fallback)
        {
            _fallback = fallback;
            foreach (var h in handlers)
            {
                _handlers[h.TargetName] = h;
            }
            // 确保 fallback 始终可解析
            _handlers[fallback.TargetName] = fallback;
        }

        public ITargetHandler Resolve(string targetName)
        {
            if (string.IsNullOrWhiteSpace(targetName))
                return _fallback;
            return _handlers.TryGetValue(targetName, out var handler) ? handler : _fallback;
        }

        public IReadOnlyList<ITargetHandler> ListAll() => _handlers.Values.Distinct().ToList();
    }
}
```

### 2.4 Startup.cs DI 注册

```csharp
// 在 Startup.cs ConfigureServices 中添加：
services.AddSingleton<GeneralTargetHandler>();
services.AddSingleton<IntuneTargetHandler>();
services.AddSingleton<FlowTargetHandler>();
services.AddSingleton<ITargetHandlerRegistry>(sp =>
{
    var general = sp.GetRequiredService<GeneralTargetHandler>();
    var handlers = new ITargetHandler[]
    {
        general,
        sp.GetRequiredService<IntuneTargetHandler>(),
        sp.GetRequiredService<FlowTargetHandler>(),
    };
    return new TargetHandlerRegistry(handlers, general);
});
```

### 2.5 RouteDecision 扩展

```csharp
// PipelineContext.cs — RouteDecision 增加 TargetName + ExecutionStrategy 字段：
public class RouteDecision
{
    public RouteType Type { get; set; }

    /// <summary>
    /// 🆕 V4.0: Classify 阶段确定的管线分类，整个管线只看这一个值。
    /// WebBrowser → StandardizeWebSteps + streaming
    /// ApiParameter → skip StandardizeWebSteps + blocking
    /// </summary>
    public TestClassification Classification { get; set; } = TestClassification.WebBrowser;

    public HashSet<int> LockedStepNos { get; set; }
    public string TargetName { get; set; } = "General";

    public bool HasLockedSteps => LockedStepNos != null && LockedStepNos.Count > 0;

    /// <summary>
    /// 🆕 V4.0: LockRoute 仅对 WebBrowser 有效。
    /// ApiParameter 不走步骤概念，LockRoute 应被忽略。
    /// </summary>
    public bool IsLockRouteApplicable => Classification == TestClassification.WebBrowser && HasLockedSteps;
}
```

### 2.6 PreExec_Classify 改造点（V4.0: 路由提前）

> V4.0 核心变化：`PreExec_ResolveRoute` 更名为 `PreExec_Classify`。
> Classify 是管线中**唯一的分支决策点**，下游方法只读取 `RouteDecision.Classification`。

```csharp
// PostTestCaseToAIAgentJob.cs — PreExec_Classify（原 PreExec_ResolveRoute）

// 第一步：解析 TargetName + TargetHandler
var targetName = testCaseEntity?.Data?.TargetName ?? "General";
route.TargetName = targetName;
var targetHandler = _targetHandlerRegistry.Resolve(targetName);
context.TargetHandler = targetHandler;

// 第二步：Classify —— 唯一且一次性的分类决策
route.Classification = targetHandler.Strategy switch
{
    ExecutionStrategy.BrowserExecution => TestClassification.WebBrowser,
    ExecutionStrategy.SelfContainedExecution => TestClassification.ApiParameter,
    _ => TestClassification.WebBrowser
};

// 第三步：使用 TargetHandler 指定的 WorkFlowEnum 查找对应工作流
context.WorkFlow = workFlowEntityList.Data
    .Where(entity => entity.ProjectId == runHistory.ProjectId
        && entity.WorkFlowEnum == targetHandler.WorkFlowEnum)
    .FirstOrDefault();

if (context.WorkFlow == null)
{
    throw new BusinessException(
        $"No AIWorkFlowEntity found for TargetName={targetName}, " +
        $"WorkFlowEnum={targetHandler.WorkFlowEnum}. " +
        "Please configure the Dify workflow before running tests for this target.");
}

LogHelper.Info($"Classified: TargetName={targetName}, " +
    $"Classification={route.Classification}, " +
    $"WorkFlowEnum={targetHandler.WorkFlowEnum}, " +
    $"Timeout={targetHandler.DifyTimeoutSeconds}s");
```

### 2.7 PreExec_PrepareContext（the "XXX"）

> V4.0 新增。Classify 之后，根据 `TestClassification` 构建不同的测试上下文。
> 这就是用户说的 "XXX"——Run From Start = XXX + StandardizeWebSteps。

```csharp
// PostTestCaseToAIAgentJob.cs — PreExec_PrepareContext

var classification = route.Classification;
var targetHandler = context.TargetHandler;

if (classification == TestClassification.WebBrowser)
{
    // ============================================================
    // WebBrowser 准备：拉取凭据 + 构建浏览器测试上下文
    // ============================================================
    
    // 拉取 AgentSecret（浏览器登录凭据）
    var agentSecretEntity = await _agentSecretService.GetEntity(runHistory.TestCaseId ?? 0);
    if (agentSecretEntity?.Data != null)
    {
        context.AgentSecret = agentSecretEntity.Data;
        // TestCaseDetail 中包含屏幕名等信息...
    }
    else
    {
        LogHelper.Warn($"No AgentSecret found for TestCaseId={runHistory.TestCaseId}");
    }

    // 拉取环境信息
    var environmentEntity = await _environmentService.GetEntity(runHistory.EnvironmentId);
    context.Environment = environmentEntity?.Data;

    // 构建浏览器测试 payload
    var userCredentials = new
    {
        url = context.Environment?.TargetServerURL,
        name = context.AgentSecret?.AccountName,
        password = context.AgentSecret?.Secret,
        extensionSecret = context.AgentSecret?.ExtensionSecret
    };

    context.InputDIC = new Dictionary<string, string>
    {
        ["runGuid"] = runHistory.RunGuid,
        ["module"] = runHistory.Module ?? "",
        ["testCase"] = runHistory.TestName ?? "",
        ["userCredentials"] = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(userCredentials)),
        ["isMonitor"] = "1",
        ["testStepComplete"] = context.TestStepComplete ?? "",
        ["environmentId"] = runHistory.EnvironmentId.ToString(),
        ["testCaseId"] = runHistory.TestCaseId.ToString(),
        ["screenName"] = context.InputDIC?.GetValueOrDefault("screenName", "") ?? "",
        ["projectId"] = runHistory.ProjectId.ToString()
    };
}
else // ApiParameter
{
    // ============================================================
    // ApiParameter 准备：解析 TestCaseDetail JSON → 目标系统参数
    // ============================================================
    
    context.InputDIC = targetHandler.BuildInputPayload(context);
    // Intune: { os, policyType, severity, timeout, ... }
    // Flow:   { fileType, chunkSize, sourceLanguage, targetLanguage, timeout, ... }
}

LogHelper.Info($"PrepareContext done: Classification={classification}, InputKeys=[{string.Join(",", context.InputDIC.Keys)}]");
```

### 2.8 PreExec_StandardizeWebSteps（原 "Run Standard"）

> V4.0 核心变化：`PreExec_StandardizeSteps` 更名为 `PreExec_StandardizeWebSteps`。
> 语义精确化：这是 Web 浏览器步骤专用的标准化，不是通用步骤标准化。

```csharp
// PostTestCaseToAIAgentJob.cs — PreExec_StandardizeWebSteps（重命名自 PreExec_StandardizeSteps）

// 仅 TestClassification.WebBrowser 需要标准化 Web 步骤
// 这是唯一的判断条件，不再判断 TargetName 或 ExecutionStrategy
if (route.Classification != TestClassification.WebBrowser)
{
    LogHelper.Info($"Skipping StandardizeWebSteps: Classification={route.Classification}");
    return;
}
}

// === 以下为原有 StandardizeSteps 逻辑，不变 ===
// 当 TestStepComplete 为空时，调用 Dify StandardTestCase 工作流...
// （Dify 工作流内部对自然语言步骤进行"解构"，生成 StepJson。
//  如果个别步骤不涉及浏览器操作，Dify LLM 会将其标记为非浏览器步骤。
//  如果某个步骤没有截图或信息断裂，StandardTestCase 仍尽力标准化。）
```

### 2.9 PreExec_SubmitWorkflow（V4.0: Classification 驱动）

> V4.0: 不再重复判断 Strategy。根据 `route.Classification` 直接分支。

```csharp
// PostTestCaseToAIAgentJob.cs — PreExec_SubmitWorkflow V4.0

var classification = route.Classification;
var targetHandler = context.TargetHandler;

// ============================================================
// WebBrowser: streaming 模式（现有逻辑，不变）
// ============================================================
if (classification == TestClassification.WebBrowser)
{
    var streamResult = difyWorkFlowHelper.CallWorkFlow(new DefyTestCaseWorkFlowRequest()
    {
        response_mode = "streaming",
        user = context.WorkFlow.Name,
        inputs = context.InputDIC,
    }, targetHandler.DifyTimeoutSeconds);

    context.RunHistory.DifyStreamResponse = streamResult;
}
// ============================================================
// ApiParameter: blocking 模式（长时任务）
// ============================================================
else
{
    var blockResult = difyWorkFlowHelper.CallBlockingWorkFlow(new DefyTestCaseWorkFlowRequest()
    {
        response_mode = "blocking",
        user = context.WorkFlow.Name,
        inputs = context.InputDIC,
    }, targetHandler.DifyTimeoutSeconds);

    context.RunHistory.DifyBlockResponse = blockResult;
}
```

注意：
- `DifyWorkFlowHelper.CallBlockingWorkFlow` 为新增方法，调用 Dify blocking API
- `DifyBlockResponse` 为 `TestCaseRunHistoryEntity` 新增字段（或 PipelineContext 中临时存放）
- 原有 streaming 路径一行不改

### 2.10 🆕 混合 Suite 处理

**场景**：用户在一个 Test Suite 中混合了 General 浏览器测试、Intune 策略测试、Flow 翻译测试。

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Suite: "平台全链路测试"                                                  │
│                                                                           │
│  Case 1: TargetName=General  → 浏览器步骤: Pass                          │
│  Case 2: TargetName=Intune   → 策略合规: Pass                            │
│  Case 3: TargetName=General  → 浏览器步骤: Fail                          │
│  Case 4: TargetName=Flow     → 翻译验证: Pass                            │
│  Case 5: TargetName=Intune   → 策略合规: Fail                            │
│                                                                           │
│  Suite 级别 Pass/Fail 判定: ANY Fail → Suite Fail                        │
│  不因 TargetName 不同而区分，统一聚合                                      │
└──────────────────────────────────────────────────────────────────────────┘
```

#### 2.10.1 异构 Result 聚合规则

当前 `UpdateBatchRunStatusToBatchDetailJob` 的工作方式：
```
batchDetail.LastRunStatus = allPassed ? "Pass" : "Fail"
batchDetail.FailCount = count of RunHistory with FiStatus != 1
```

**V3.0 不做任何修改。** 这个逻辑对异构 TargetName 仍然适用：

| Case | TargetName | 判定来源 | 结果 | FiStatus |
|------|-----------|----------|------|----------|
| C1 | General | OrchestratorResultService.ProcessResult (步骤级) | Pass | 1 |
| C2 | Intune | ITargetHandler.ParseDifyOutput (JSON) | Pass | 1 |
| C3 | General | OrchestratorResultService.ProcessResult (步骤级) | Fail | 0 |
| C4 | Flow | ITargetHandler.ParseDifyOutput (JSON) | Pass | 1 |
| C5 | Intune | ITargetHandler.ParseDifyOutput (JSON) | Fail | 0 |

- Suite 级 FiStatus = `!allPassed` → Fail = false → **结果为 Fail** ✅
- 不需要为异构 TargetName 修改聚合逻辑

#### 2.10.2 异构 RunHistory 展示

在 Suite Detail 页面（目前已有）的 RunHistory 列表中：

- General 记录：显示步骤级结果（StepName, StepStatus, ChatHistory）
- Intune 记录：显示 JSON 结果（PolicyId, ComplianceState, Summary）
- Flow 记录：显示 JSON 结果（TranslationQuality, ProcessingDuration, Summary）

**改造方式**：在 RunHistory 列表行组件中，根据 RunHistory.TargetName 或 RunHistory.ExecutionStrategy 切换渲染模式：
```
{targetName === 'General' && <StepResultView run={run} />}
{targetName !== 'General' && <JsonResultView run={run} />}
```

### 2.11 🆕 PostExec WriteBack 改造点

```csharp
// PostTestCaseToAIAgentJob.cs — PostExec_WriteBack 改造：

var targetHandler = context.TargetHandler ?? _targetHandlerRegistry.Resolve("General");
var result = context.RunResult; // TestCaseRunResultEntity

if (result.FiStatus == 1 && result.RunStatus == TestCaseRunStatusEnum.Pass)
{
    var writeBackFields = targetHandler.WriteBackFields;

    if (writeBackFields.Contains("TestStepComplete"))
    {
        // BrowserExecution: 现有 WriteBack 逻辑，不变
        testCaseService.WriteBackTestStepComplete(runHistory);
    }

    foreach (var field in writeBackFields.Where(f => f != "TestStepComplete"))
    {
        // SelfContainedExecution: 从 ParseDifyOutput 结果写回
        var value = context.ExtractedVariables?.GetValueOrDefault(field);
        if (!string.IsNullOrEmpty(value))
        {
            testCaseService.WriteBackField(runHistory.TestCaseId, field, value);
        }
    }
}
```

---

## 3. Dify 工作流节点设计

### 3.1 总览

```
┌─────────────────────────────────────────────────────────────────┐
│                    Dify 工作流设计规范                            │
│                                                                  │
│  General (现有): 已存在，不需要改动                                │
│    → 提交模式: streaming（不变）                                  │
│    → 超时: 1200s（不变）                                          │
│                                                                  │
│  Intune (新增):  4 个 Dify 节点                                  │
│    → 提交模式: 🆕 blocking（长时任务 10-30min）                   │
│    → 超时: 900s → Dify 侧建议 1800s                              │
│                                                                  │
│  Flow (新增):    3 个 Dify 节点                                  │
│    → 提交模式: 🆕 blocking（长时任务 10-60min）                   │
│    → 超时: 1500s → Dify 侧建议 3600s                             │
│                                                                  │
│  ⚠️ Dify 程序员须知：Intune 和 Flow 工作流必须配置 blocking 模式    │
│  C# 代码通过 DifyWorkFlowHelper.CallBlockingWorkFlow 调用。       │
│                                                                  │
│  🆕 V4.0 自然语言驱动原则：                                        │
│  清理操作、质量阈值等不由 C# 代码硬编码，由用户在测试步骤中声明。     │
│  Dify LLM 解析自然语言步骤中的指令，决定是否调用清理 MCP Tool。      │
│  例：步骤含"删除创建的策略" → Dify 调用 intune_delete_policy        │
│  例：步骤含"质量阈值80%" → Dify 以 0.8 作为验证标准                 │
│                                                                  │
│  ⚠️ 以下设计给 Dify 平台程序员实施，C# 代码不感知节点内部逻辑      │
└─────────────────────────────────────────────────────────────────┘
```

### 3.2 Intune 工作流 (WorkFlowEnum = 2048)

```
┌──────────────────────────────────────────────────────────────────────┐
│  Dify Workflow: Intune Policy Compliance Test                        │
│                                                                       │
│  ┌──────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────┐│
│  │  Start   │───→│  Node 1      │───→│  Node 2      │───→│  End     ││
│  │          │    │  CreatePolicy │    │  VerifyCompl  │    │          ││
│  │ inputs:  │    │              │    │              │    │ outputs: ││
│  │ • os     │    │ MCP tools:   │    │ MCP tools:   │    │ • policyId││
│  │ • type   │    │ • login_intune│   │ • get_compl   │    │ • result  ││
│  │ • sever  │    │ • create_     │    │ • wait_for_   │    │ • details ││
│  │ • timeout│    │   policy      │    │   sync        │    │          ││
│  │ • runGuid│    │              │    │              │    │          ││
│  └──────────┘    └──────────────┘    └──────┬───────┘    └──────────┘│
│                                              │                        │
│                                       ┌──────┴───────┐               │
│                                       │  Node 3      │               │
│                                       │  ReportResult │               │
│                                       │              │               │
│                                       │ MCP tools:   │               │
│                                       │ • logout_intu │              │
│                                       │ • intune_     │              │
│                                       │   delete_     │              │
│                                       │   policy (NL) │              │
│                                       └──────────────┘               │
└──────────────────────────────────────────────────────────────────────┘
```

#### Node 1: CreatePolicy

| 属性 | 值 |
|------|-----|
| **职责** | 调用 Intune Graph API 创建合规策略 |
| **输入** | `os` (string), `policyType` (string), `severity` (string) |
| **LLM 决策** | 根据输入参数生成正确的 Graph API 调用 |
| **MCP 工具** | `intune_login` → 获取 access token; `intune_create_policy` → POST /deviceManagement/deviceCompliancePolicies |
| **输出** | `policyId` (string) — 创建成功后 Intune 返回的策略 ID |
| **错误处理** | 若创建失败 → 直接跳转 End 节点，result=Error, reason=创建失败原因 |

#### Node 2: VerifyCompliance

| 属性 | 值 |
|------|-----|
| **职责** | 等待策略同步并验证合规状态 |
| **输入** | `policyId` (string), `timeout` (int), `expectedResult` (string) |
| **LLM 决策** | 轮询合规状态，超时逻辑判断 |
| **MCP 工具** | `intune_wait_for_sync` → 等待策略在设备上生效; `intune_get_compliance_state` → GET /deviceManagement/deviceCompliancePolicyDeviceStateSummary |
| **输出** | `complianceState` (Compliant/NonCompliant/Error), `complianceDetails` (JSON) |
| **超时** | 轮询最大 `timeout` 秒，每 15 秒检查一次 |

#### Node 3: ReportResult

| 属性 | 值 |
|------|-----|
| **职责** | 汇总结果 + 根据自然语言步骤决定是否清理 |
| **输入** | `complianceState` (string), `complianceDetails` (JSON), `policyId` (string), `testStep` (string, 自然语言步骤原文) |
| **LLM 决策** | 判断最终 Pass/Fail；解析 testStep 中是否有清理指令 |
| **MCP 工具** | `intune_logout` → 清理 session |
| **🆕 MCP 工具（自然语言驱动）** | `intune_delete_policy` → 删除指定策略（仅当 testStep 中包含"删除""清理""移除"等关键词时调用） |
| **输出** | `finalResult` (Pass/Fail), `summary` (string), `cleanupPerformed` (bool) |

🆕 V4.0 自然语言驱动清理示例：

```
用户 testStep: "为 Windows 创建 BitLocker 策略，严重级别为 High，
               30分钟后检查合规状态。测试结束后删除该策略。"

Dify LLM 行为:
  1. 解析参数 → create_policy(os=Windows, type=BitLocker, severity=High)
  2. 等待30min → check_compliance
  3. 识别"删除该策略" → 调用 intune_delete_policy(policyId)
  4. 输出: finalResult=Pass/Compliant, cleanupPerformed=true
```

#### End Node 输出变量

| 变量名 | 类型 | 来源 |
|--------|------|------|
| `policyId` | string | Node 1 输出 |
| `complianceState` | string | Node 2 输出 |
| `complianceDetails` | JSON | Node 2 输出 |
| `finalResult` | string | Node 3 输出 |
| `summary` | string | Node 3 输出 |

### 3.3 Flow 工作流 (WorkFlowEnum = 4096)

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Dify Workflow: Flow Translation Processing Test                         │
│                                                                           │
│  ┌──────────┐    ┌──────────────────┐    ┌──────────────────┐    ┌──────┐│
│  │  Start   │───→│  Node 1          │───→│  Node 2          │───→│ End  ││
│  │          │    │  UploadAndProcess │    │  VerifyOutput     │    │      ││
│  │ inputs:  │    │                  │    │                  │    │outputs││
│  │ • fileType│   │ MCP tools:       │    │ MCP tools:       │    │• score││
│  │ • chunkSz │   │ • flow_login     │    │ • flow_get_output │    │• durat││
│  │ • timeout │   │ • flow_upload    │    │ • flow_verify     │    │• reslt││
│  │ • runGuid │   │ • flow_trigger   │    │                  │    │      ││
│  └──────────┘    └──────────────────┘    └──────────────────┘    └──────┘│
└──────────────────────────────────────────────────────────────────────────┘
```

#### Node 1: UploadAndProcess

| 属性 | 值 |
|------|-----|
| **职责** | 上传音视频文件并触发翻译处理 |
| **输入** | `fileType` (string), `chunkSize` (string), `sourceLanguage` (string), `targetLanguage` (string) |
| **LLM 决策** | 根据文件类型选择上传端点，处理分块上传 |
| **MCP 工具** | `flow_login` → 获取认证; `flow_upload_file` → 上传文件; `flow_trigger_translation` → 触发翻译任务; `flow_poll_status` → 轮询处理状态 |
| **输出** | `taskId` (string), `processingStatus` (processing/completed/error) |
| **超时** | 轮询最大 `timeout` 秒，每 30 秒检查一次 |

#### Node 2: VerifyOutput

| 属性 | 值 |
|------|-----|
| **职责** | 验证翻译输出质量 + 根据自然语言步骤决定阈值 |
| **输入** | `taskId` (string), `expectedResult` (string), `testStep` (string, 自然语言步骤原文) |
| **LLM 决策** | 从 testStep 中解析质量阈值（如"质量≥80"→ 阈值0.8），对比翻译结果与预期 |
| **MCP 工具** | `flow_get_output` → 获取翻译结果文件; `flow_verify_quality` → 使用解析出的阈值进行评分; `flow_logout` → 清理 |
| **输出** | `translationQuality` (float), `processingDuration` (int), `finalResult` (success/error) |

🆕 V4.0 自然语言驱动阈值示例：

```
用户 testStep: "上传 mp4 到 Flow 平台，翻译为 en-US，质量阈值80%以上为通过。"

Dify LLM 行为:
  1. 解析参数 → fileType=mp4, targetLang=en-US
  2. Upload & trigger → 等待处理完成
  3. 识别"质量阈值80%" → 以 0.8 作为 flow_verify_quality 的 threshold 参数
  4. 输出: translationQuality=87.5, finalResult=success (87.5 > 80)
```

#### End Node 输出变量

| 变量名 | 类型 | 来源 |
|--------|------|------|
| `taskId` | string | Node 1 输出 |
| `translationQuality` | float | Node 2 输出 |
| `processingDuration` | int | Node 2 输出 |
| `finalResult` | string | Node 2 输出 |

### 3.4 General 工作流 (现有，不变)

当前 `WorkFlowEnum.GenerateAndRunTestCase_MCPTool` (32) 的工作流不变。不做任何修改。

### 3.5 🆕 V4.0 MCP Tool 全景图（独立 MCP Server）

| MCP Server | MCP Tool | 调用者 | 说明 |
|---|---|---|---|
| **MCP Playwright Server** (现有) | 浏览器自动化系列 | Dify General 工作流 | 不变 |
| **Intune MCP Server** 🆕 (独立部署) | `intune_login` | Dify Intune 工作流 | 获取 Intune Graph API access token |
| | `intune_create_policy` | Dify Intune 工作流 | POST /deviceManagement/deviceCompliancePolicies |
| | `intune_wait_for_sync` | Dify Intune 工作流 | 轮询策略同步状态 |
| | `intune_get_compliance_state` | Dify Intune 工作流 | 获取设备合规状态 |
| | `intune_logout` | Dify Intune 工作流 | 清理 session |
| | `intune_delete_policy` 🆕 | Dify Intune 工作流 (自然语言驱动) | 删除指定策略。仅当 testStep 含"删除/清理/移除"时调用 |
| **Flow MCP Server** 🆕 (独立部署) | `flow_login` | Dify Flow 工作流 | 获取 Flow 平台认证 |
| | `flow_upload_file` | Dify Flow 工作流 | 上传音视频文件 |
| | `flow_trigger_translation` | Dify Flow 工作流 | 触发翻译任务 |
| | `flow_poll_status` | Dify Flow 工作流 | 轮询任务状态 |
| | `flow_get_output` | Dify Flow 工作流 | 获取翻译结果 |
| | `flow_verify_quality` 🆕 | Dify Flow 工作流 (自然语言驱动) | 以 testStep 中声明的阈值为标准评分 |
| | `flow_logout` | Dify Flow 工作流 | 清理 |

**MCP Tool 命名规范**：`{targetSystem}_{action}_{object}`，例 `intune_delete_policy`、`flow_verify_quality`

---

## 4. WorkFlowEnum 扩展

```csharp
// YiSha.Entity/YiSha.Enum/AIMCPPlaywright/WorkFlowEnum.cs
public enum WorkFlowEnum
{
    AnalyzeCaseRunIssueSummary = 1,
    AnalyzeCaseProblemCategory = 2,
    RunLockedTestCase = 4,
    StandardTestCase = 8,
    GenerateTestCaseFromPRDFile = 16,
    GenerateAndRunTestCase_MCPTool = 32,
    KnowledgeBase = 64,
    IdentifyEffectOnBreakingChange = 128,
    Crawler = 256,
    OptimizeCaseArchive = 512,
    ParameterCommentsProcessing = 1024,
    // === 新增 ===
    Intune = 2048,
    Flow = 2049,
}
```

---

## 5. 前端 UI 扩展设计

### 5.1 总览

现有 `testCasePage.tsx` 已经具备：步骤编辑器（Edit/Run 视图切换）、Run Monitor、Variable Panel、WriteBack 按钮。本次扩展**不推翻**现有 UI，只做增量。

### 5.2 🆕 V3.0 关键改动：FormEditor（表单模式）

**V2.0 设计问题**：Intune/Flow 测试没有"步骤"概念——强行用 3-step 模板去展示 `CreatePolicy→Verify→Report` 是**信息架构错误**。Dify 程序员看到的是 Dify 节点，C# 代码看到的是 TargetHandler，用户应该看到的是**参数表单 + 提交按钮 + 结果面板**。

**V3.0 修正**：

```
┌──────────────────────────────────────────────────────────────────────────┐
│  TargetName: [▼ Intune]  ← 切换即切换编辑模式                             │
│                                                                           │
│  BrowserExecution (General):              SelfContainedExecution (Intune/Flow):
│  ─────────────────────────               ──────────────────────────────
│                                                                           │
│  ┌─ StepEditor ──────────────────┐       ┌─ FormEditor ─────────────────┐ │
│  │ Step 1: Login to site        │       │                               │ │
│  │   [url] [name] [password]    │       │   OS:        [▼ Windows]      │ │
│  │ Step 2: Click "Report"       │       │   PolicyType:[▼ DvcCompliance]│ │
│  │   [element selector]         │       │   Severity:  [▼ High]         │ │
│  │ Step 3: Verify table loaded  │       │   Timeout(秒):[1800        ]  │ │
│  │   [expected text]            │       │   Expected:  [Compliant    ]  │ │
│  │ [Add Step] [Delete Step]     │       │                               │ │
│  └──────────────────────────────┘       │   ┌─────────────────────────┐ │ │
│                                          │   │ Variable Contracts      │ │ │
│  ┌─ RunMonitor ─────────────────┐       │   │ OS(IN) PolicyType(IN)   │ │ │
│  │ (streaming logs from Dify)   │       │   │ PolicyId(INTERMEDIATE)  │ │ │
│  └──────────────────────────────┘       │   │ ExpectedResult(OUT)     │ │ │
│                                          │   └─────────────────────────┘ │ │
│                                          │                               │ │
│                                          │   [Save] [Execute] [Cancel]  │ │
│                                          └───────────────────────────────┘ │
│                                                                           │
│  ┌─ RunMonitor (blocking) ───────────────────────────────────────────────┐│
│  │  Status: Waiting for Dify response...                                  ││
│  │  Elapsed: 12m 34s                                                      ││
│  │  (blocking mode — 不需要聊天历史流)                                     ││
│  └────────────────────────────────────────────────────────────────────────┘│
└──────────────────────────────────────────────────────────────────────────┘
```

**FormEditor 核心逻辑**：

```typescript
// testCasePage.tsx
const targetName = form.getFieldValue('targetName') || 'General';
const isBrowser = targetName === 'General';

{isBrowser ? (
  <StepEditor testCase={testCase} onSave={handleStepSave} />
) : (
  <FormEditor targetName={targetName} schema={targetSchema} onSave={handleFormSave} />
)}
```

### 5.3 FormEditor 动态表单渲染（ProForm schema 驱动）

**ProForm 是什么？**

Ant Design ProForm（`@ant-design/pro-components` 中的 `BetaSchemaForm`）是 Ant Design Pro 的高级表单组件。核心能力：
- **Schema 驱动**：定义 JSON schema，ProForm 自动生成对应的表单字段（Select、Number、Text 等）
- **一行 JSON = 一个字段**：不需要手写 `<Form.Item><Input /></Form.Item>`，只需 `{ dataIndex: 'os', valueType: 'select', fieldProps: { options: [...] } }`
- **与现有技术栈一致**：当前项目已用 Ant Design，ProComponents 是上层封装，可直接引入

**对比：手写 vs ProForm schema 驱动**

| | 手写 JSX | ProForm schema 驱动 |
|---|---|---|
| 新增 Intune（5字段） | ~50 行 JSX | ~20 行 JSON |
| 新增 Flow（5字段） | ~50 行 JSX | ~20 行 JSON |
| 新增第 N 个 TargetSystem | 再写 ~50 行 JSX | 后端返回 schema，前端**零代码**改动 |
| 字段联动（如 policyType 影响 severity） | 手写 onChange | `dependencies` 配置 |

**推荐方案：ProForm `BetaSchemaForm`**

后端 API `GET /api/TargetSystem/{targetName}/schema` 返回 JSON schema，前端 FormEditor 直接用 `BetaSchemaForm` 渲染。

```csharp
// 后端 TargetSchema API
// GET /api/TargetSystem/{targetName}/schema → JSON

public class TargetSchemaResult
{
    public string TargetName { get; set; }
    public string Description { get; set; }
    public Dictionary<string, FieldMetadata> InputVariables { get; set; }
}

public class FieldMetadata
{
    public string Description { get; set; }          // 字段 label
    public string ValueType { get; set; }            // ProForm valueType: select|digit|text
    public Dictionary<string, object> FieldProps { get; set; } // select 的 options 等
    public bool Required { get; set; }
}
```

```typescript
// FormEditor.tsx — ProForm schema 驱动版
import { BetaSchemaForm } from '@ant-design/pro-components';
import type { ProFormColumnsType } from '@ant-design/pro-components';

interface FormEditorProps {
  schema: TargetSchema;        // GET /api/TargetSystem/{name}/schema
  testCaseDetail?: string;     // 已保存的 JSON
  onSave: (detail: string) => void;
}

const FormEditor: React.FC<FormEditorProps> = ({ schema, testCaseDetail, onSave }) => {
  const initialValues = useMemo(() => {
    try { return JSON.parse(testCaseDetail || '{}'); }
    catch { return {}; }
  }, [testCaseDetail]);

  // 将 schema.inputVariables 转为 ProForm columns
  const columns: ProFormColumnsType[] = Object.entries(schema.inputVariables).map(
    ([name, meta]) => ({
      title: meta.description,
      dataIndex: name,
      valueType: meta.valueType as any,       // select | digit | text
      fieldProps: meta.fieldProps as any,      // select options 等
      formItemProps: {
        rules: meta.required ? [{ required: true, message: `${meta.description} is required` }] : [],
      },
    })
  );

  return (
    <BetaSchemaForm
      layoutType="Form"
      columns={columns}
      initialValues={initialValues}
      onFinish={async (values) => onSave(JSON.stringify(values))}
    />
  );
};
```

**Intune schema 示例**（后端返回给前端的 JSON）：

```json
{
  "targetName": "Intune",
  "inputVariables": {
    "os": {
      "description": "Operating System",
      "valueType": "select",
      "fieldProps": { "options": [
        { "label": "Windows", "value": "Windows" },
        { "label": "macOS", "value": "macOS" }
      ]},
      "required": true
    },
    "policyType": {
      "description": "Policy Type",
      "valueType": "select",
      "fieldProps": { "options": [
        { "label": "BitLocker", "value": "BitLocker" },
        { "label": "DeviceCompliance", "value": "DeviceCompliance" }
      ]},
      "required": true
    },
    "timeout": {
      "description": "Timeout (seconds)",
      "valueType": "digit",
      "fieldProps": { "min": 60, "max": 7200 },
      "required": false
    }
  }
}
```

**核心优势**：未来新增任何 TargetSystem，后端只需新增一个 `ITargetHandler` 实现 + 返回新的 `TargetSchema` JSON。前端 `FormEditor.tsx` **一行不改**。这就是 schema 驱动的价值。

### 5.4 RunMonitor 双模式

| 模式 | 触发条件 | 展示内容 |
|------|---------|----------|
| Streaming | `TargetName === 'General'` | 现有 ChatHistory 流 + StepProgress |
| Blocking | `TargetName !== 'General'` | 简单状态（"等待中"→"完成"）+ Elapsed Timer + 完成后 JSON 结果展示 |

```typescript
// RunMonitor.tsx
const isStreaming = targetName === 'General';

if (!isStreaming) {
  return <BlockingMonitor run={run} />;
}
// else: 现有 streaming monitor 逻辑不变

const BlockingMonitor: React.FC<{ run: RunHistory }> = ({ run }) => {
  const elapsed = useElapsed(run.startTime);
  const isCompleted = run.runStatus === 'Completed';
  return (
    <div>
      <StatusBadge status={isCompleted ? 'completed' : 'running'} />
      <span>Elapsed: {elapsed}</span>
      {isCompleted && <DifyOutputJson run={run} />}
    </div>
  );
};
```

### 5.5 修改点汇总

| 组件 | 位置 | 改动方式 |
|------|------|---------|
| `TargetNameSelect` | testCasePage 顶部工具栏 | 新增 `<Select>`，选项从 API `GET /api/TargetSystem/list` 获取 |
| `FormEditor` 🆕 | testCasePage 中央 | **新增组件**，Intune/Flow 模式显示，替代 StepEditor |
| `StepEditor` | 原有位置 | 仅在 TargetName=General 时渲染（条件渲染） |
| `VariableContractsPanel` | 原有区域 | 增强：按 TargetName 动态渲染变量列表 |
| `RunMonitor` | 原有区域 | 增强：Blocking 模式（无流）vs Streaming 模式（有流） |
| `DifyOutputJson` 🆕 | RunMonitor 内 | 新增：展示 SelfContainedExecution 完成后的 JSON 结果 |

### 5.6 API 接口设计

```
GET /api/TargetSystem/list
→ Response: { Tag: 1, Data: [{ targetName: "General", label: "Web Browser" }, ...] }

GET /api/TargetSystem/{targetName}/schema
→ Response: { Tag: 1, Data: { inputVariables: {...}, outputVariables: {...}, intermediateRules: {...} } }
```

### 5.7 步骤模板（仅 General）

```
General (现有):
  Step 1: Login to site
  Step 2: Execute test actions
  Step 3: Verify expected results

Intune (表单模式，非步骤模式):
  表单字段: OS, PolicyType, Severity, Timeout, ExpectedResult
  提交 → Dify 工作流处理 → JSON 结果返回
  不需要步骤模板

Flow (表单模式，非步骤模式):
  表单字段: FileType, ChunkSize, SourceLanguage, TargetLanguage, Timeout, ExpectedResult
  提交 → Dify 工作流处理 → JSON 结果返回
  不需要步骤模板
```

---

## 6. 数据库迁移

### 6.1 SQL

```sql
-- Phase 1: Add column with default
ALTER TABLE [dbo].[TestCaseEntity]
ADD TargetName NVARCHAR(50) NULL
CONSTRAINT DF_TestCaseEntity_TargetName DEFAULT 'General';

-- Phase 2: Backfill existing records
UPDATE [dbo].[TestCaseEntity]
SET TargetName = 'General'
WHERE TargetName IS NULL;

-- Phase 3: Add index (after data is stable)
CREATE NONCLUSTERED INDEX IX_TestCaseEntity_TargetName
ON [dbo].[TestCaseEntity](TargetName)
INCLUDE (Id, ProjectId);
```

### 6.2 C# Entity

```csharp
// TestCaseEntity.cs — 在现有属性区域末尾添加：

/// <summary>
/// 目标系统标识。决定使用哪个 Dify 工作流执行测试。
/// "General" = Web 浏览器自动化 (默认)
/// "Intune"  = Microsoft Intune 策略合规
/// "Flow"    = Flow 音视频翻译平台
/// </summary>
[MaxLength(50)]
public string TargetName { get; set; } = "General";
```

---

## 7. 实施计划（🆕 V3.0 修订版）

### Phase P0: TargetHandler 抽象层（🟢 无风险，纯增量）

| File | Action |
|------|--------|
| `YiSha.Business/.../TargetSystem/ITargetHandler.cs` | 新建 — 含 ExecutionStrategy, BuildInputPayload, ParseDifyOutput, WriteBackFields |
| `YiSha.Business/.../TargetSystem/TargetHandlerRegistry.cs` | 新建 |
| `YiSha.Business/.../TargetSystem/GeneralTargetHandler.cs` | 新建 |
| `YiSha.Business/.../TargetSystem/IntuneTargetHandler.cs` | 新建 |
| `YiSha.Business/.../TargetSystem/FlowTargetHandler.cs` | 新建 |
| `YiSha.Web/.../Startup.cs` | 修改：DI 注册 |

### Phase P1: 数据库 + Entity（🟡 需要 DBA 审核）

| File | Action |
|------|--------|
| SQL 迁移脚本 | 新建 + 执行 |
| `YiSha.Entity/.../TestCaseEntity.cs` | 修改：新增 TargetName |
| `YiSha.Entity/.../WorkFlowEnum.cs` | 修改：新增 Intune=2048, Flow=4096 |

### Phase P2: RouteDecision + PreExec Pipeline 改造（🟡 影响执行路径）

| File | Action |
|------|--------|
| `YiSha.Model/.../PipelineContext.cs` | 修改：RouteDecision + TargetName + Strategy + IsLockRouteApplicable |
| `YiSha.Business.AutoJob/.../PostTestCaseToAIAgentJob.cs` | 修改：PreExec_ResolveRoute + StandardizeSteps bypass + BuildPayload delegation + SubmitWorkflow branching + WriteBack per-target |
| `YiSha.Util/.../DifyWorkFlowHelper.cs` | 修改：新增 CallBlockingWorkFlow 方法 |

### Phase P2.5 🆕: PostExec 扩展（🟡 影响结果处理）

| File | Action |
|------|--------|
| `YiSha.Business/.../OrchestratorResultService.cs` | 修改：ProcessResult 中增加 Strategy 分支（SelfContainedExecution 走 ParseDifyOutput） |
| `YiSha.Business.AutoJob/.../UpdateTestCaseRunResultToBatchDetailJob.cs` | 验证：异构 Result 聚合逻辑无需改动（但需添加单元测试） |

### Phase P3: Dify 工作流配置 + MCP 工具开发（🔵 Dify 程序员 + MCP 团队负责）

| 工作流 | 节点数 | 提交模式 | 依赖 MCP 工具 |
|--------|--------|---------|--------------|
| Intune | 4 | **blocking** | intune_login, intune_create_policy, intune_wait_for_sync, intune_get_compliance, intune_logout |
| Flow | 3 | **blocking** | flow_login, flow_upload_file, flow_trigger_translation, flow_poll_status, flow_get_output, flow_verify_quality |

**⚠️ Intune 和 Flow 工作流必须使用 Dify blocking 模式**（C# 侧通过 `CallBlockingWorkFlow` 调用）。

### Phase P4: 前端扩展（🟡 影响 UI）

| File | Action |
|------|--------|
| `testCasePage.tsx` | 修改：顶部 TargetNameSelect + `isBrowser` 条件渲染 StepEditor vs FormEditor |
| `FormEditor.tsx` 🆕 | 新建：动态表单渲染（从 TargetSchema 生成字段） |
| `RunMonitor.tsx` | 修改：Blocking 模式（BlockingMonitor）+ Streaming 模式分支 |
| `DifyOutputJson.tsx` 🆕 | 新建：SelfContainedExecution 完成后的 JSON 结果展示 |
| `VariableContractsPanel.tsx` | 修改：按 TargetName 动态渲染变量列表 |
| `services/TargetSystem.ts` | 新建：API 调用 `/api/TargetSystem/list` + `/api/TargetSystem/{targetName}/schema` |

### Phase P5 🆕: 混合 Suite 端到端测试（🟢 QA 负责）

| 测试场景 | 验证点 |
|---------|--------|
| Suite 含 General+Intune 混合 | 聚合 FiStatus 正确 |
| Suite 含 General+Flow 混合 | 聚合 FiStatus 正确 |
| Suite 含 General+Intune+Flow 全混合 | 聚合 FiStatus 正确 |
| Suite Detail RunHistory 列表 | General 显示步骤、Intune 显示 JSON、Flow 显示 JSON |
| 切换 TargetName 编辑 | StepEditor ↔ FormEditor 正确切换，数据不丢失 |

---

## 8. 验证清单（🆕 V3.0 扩展版）

### P0 验证
- [ ] `dotnet build` 0 错误
- [ ] `ITargetHandlerRegistry.Resolve("Intune")` 返回 `IntuneTargetHandler`
- [ ] `ITargetHandlerRegistry.Resolve("UnknownTarget")` 返回 `GeneralTargetHandler`（fallback）
- [ ] 现有 General 测试执行行为完全不变
- [ ] `GeneralTargetHandler.Strategy` == `BrowserExecution`, `IntuneTargetHandler.Strategy` == `SelfContainedExecution`

### P1 验证
- [ ] 迁移脚本在 staging 执行成功
- [ ] 新建 TestCase，TargetName 默认为 'General'
- [ ] API GET TestCase 返回含 TargetName 字段

### P2 验证
- [ ] TargetName="General" → 使用 `GenerateAndRunTestCase_MCPTool` (32) 工作流
- [ ] TargetName="Intune" → 使用 `Intune` (2048) 工作流，SelfContainedExecution 分支
- [ ] TargetName="Intune" 但 Intune 工作流未配置 → 抛出 BusinessException（非静默 fallback）
- [ ] SelfContainedExecution → StandardizeSteps 被绕过（日志确认 skip）
- [ ] SelfContainedExecution + PreferBlockingMode=true → `CallBlockingWorkFlow` 被调用
- [ ] BrowserExecution → 走原有 streaming + StandardizeSteps 逻辑，不改一行

### P3 验证
- [ ] Intune 工作流 4 个节点正常流转，blocking 模式
- [ ] Flow 工作流 3 个节点正常流转，blocking 模式
- [ ] 中间变量提取正确（PolicyId, TranslationQuality）
- [ ] ITargetHandler.ParseDifyOutput 正确判定 Pass/Fail

### P4 验证
- [ ] 切换 TargetName = General → StepEditor 渲染，FormEditor 不渲染
- [ ] 切换 TargetName = Intune/Flow → FormEditor 渲染，StepEditor 不渲染
- [ ] FormEditor 字段从 TargetSchema 动态生成
- [ ] RunMonitor 在 Intune/Flow 模式下显示 BlockingMonitor（Elapsed Timer + JSON 结果）
- [ ] WriteBack：Intune 回写 PolicyId，Flow 回写 TranslationQuality

---

## 9. 文件变更汇总

### 新建 (9 个文件)

| # | File | Phase |
|---|------|-------|
| 1 | `YiSha.Business/.../TargetSystem/ITargetHandler.cs` | P0 |
| 2 | `YiSha.Business/.../TargetSystem/TargetHandlerRegistry.cs` | P0 |
| 3 | `YiSha.Business/.../TargetSystem/GeneralTargetHandler.cs` | P0 |
| 4 | `YiSha.Business/.../TargetSystem/IntuneTargetHandler.cs` | P0 |
| 5 | `YiSha.Business/.../TargetSystem/FlowTargetHandler.cs` | P0 |
| 6 | `CN_Digital_AITesting_MCPPlaywrightWeb/src/services/TargetSystem.ts` | P4 |
| 7 | `CN_Digital_AITesting_MCPPlaywrightWeb/src/.../FormEditor/FormEditor.tsx` 🆕 | P4 |
| 8 | `CN_Digital_AITesting_MCPPlaywrightWeb/src/.../DifyOutputJson/DifyOutputJson.tsx` 🆕 | P4 |
| 9 | SQL 迁移脚本 `.sql` | P1 |

### 修改 (9 个文件)

| # | File | Phase |
|---|------|-------|
| 1 | `YiSha.Web/.../Startup.cs` | P0 |
| 2 | `YiSha.Entity/.../TestCaseEntity.cs` | P1 |
| 3 | `YiSha.Entity/.../WorkFlowEnum.cs` | P1 |
| 4 | `YiSha.Model/.../PipelineContext.cs` | P2 |
| 5 | `YiSha.Business.AutoJob/.../PostTestCaseToAIAgentJob.cs` | P2 |
| 6 | `YiSha.Util/.../DifyWorkFlowHelper.cs` 🆕 | P2 |
| 7 | `YiSha.Business/.../OrchestratorResultService.cs` 🆕 | P2.5 |
| 8 | `testCasePage.tsx` | P4 |
| 9 | `RunMonitor.tsx` | P4 |

---

## 10. 团队讨论决策记录（V4.0 用户决策版）

### 已决策项 ✅

| # | 问题 | 决策 |
|---|------|------|
| **A1** | WorkFlowEnum 未配置时：硬失败 vs 静默 fallback？ | ✅ **硬失败**（`throw BusinessException`），防止 undefined behavior |
| **A2** | Dify 工作流未配置 blocking 模式怎么办？ | ✅ **发布 checklist 强制要求**（Dify 工程师部署前必须确认 Intune/Flow 工作流为 blocking 模式） |
| **A3** | Intune/Flow 的 MCP Server 是独立服务还是扩展？ | ✅ **独立 MCP Server**：`Intune MCP Server` + `Flow MCP Server` 各自独立部署，与现有 `MCP Playwright Server` 解耦。Dify 通过不同的 MCP tool endpoint 调用 |
| **C1** | Intune policy 创建后清理还是保留？ | ✅ **用户决定**：通过自然语言在测试步骤中声明。如"测试结束后删除该策略"→ Dify LLM 调用 `intune_delete_policy`。不声明则不清理。 |
| **C2** | Flow 翻译质量阈值由谁定？ | ✅ **用户决定**：通过自然语言在测试步骤中声明。如"质量阈值80%以上为通过"→ Dify LLM 解析阈值参数。同时提供 MCP tool 让 Dify 调用 |
| **D2** | 前端 FormEditor 用 ProForm 还是手写？ | ✅ **ProForm schema 驱动**：已更新 5.3 节详细方案。后端 API 返回 JSON schema，前端 `BetaSchemaForm` 渲染，实现新增 TargetSystem 时前端零代码改动 |

### 待讨论项 ⚠️

> 全部已决策完毕，无待讨论项。

| # | 问题 | 决策 |
|---|------|------|
| **B1** | FormEditor 保存后能否切回 General？ | ✅ **锁死**：创建后 TargetName 不可更改。前端创建时选 TargetName 后 disabled，后端 UpdateTestCase 校验 TargetName 不可变 |
| **B2** | Blocking 模式 30min 等待体验 | ✅ **分阶段状态**：RunMonitor Blocking 模式显示 Uploading→Processing→Verifying 三阶段 + 心跳检测 + Elapsed Timer |
| **B3** | 混合 Suite 概览页是否显示 TargetName Tag？ | ✅ **显示**：彩色 Tag（General=蓝 Intune=绿 Flow=紫） |
| **D1** | 首期只支持 Intune？ | ✅ **Intune+Flow 同步上线**：基本逻辑相似，同步开发 |

---

## 11. 变更日志

| 版本 | 日期 | 变更内容 |
|------|------|---------|
| **V4.2** | 2026-05-26 | （本次）B1 锁死 TargetName / B2 分阶段状态 BlockingMonitor / B3 彩色 Tag / D1 Intune+Flow 同步上线。全部决策确认完毕。 |
| V4.1 | 2026-05-26 | 用户决策确认：A1 硬失败、A2 发布checklist、A3 独立MCP Server；C1/C2 自然语言驱动；D2 ProForm schema 驱动；MCP Tool 全景图 |
| V4.0 | 2026-05-26 | 路由提前：Classify→Prepare→StandardizeWebSteps→Execute 管线重塑；TestClassification 枚举统一决策 |
| V3.0 | 2026-05-26 | 12人跨职能团队深度Review；ExecutionStrategy；streaming/blocking；混合Suite；FormEditor；StandardizeSteps绕过；WriteBack语义 |
| V2.0 | 2026-05-26 | ITargetHandler接口；TargetHandlerRegistry；Dify节点设计；前端UI扩展；数据库迁移 |
| V1.0 | 2026-05-26 | 初始版本：IOC架构；WorkflowHandler概念；Intune+Flow需求分析 |

---

*End of Document — Version 4.2*