using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright.VariableReplacement;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 步骤执行器 - Phase3 核心组件
    ///
    /// 执行策略 (与 Dify 工作流对齐):
    ///   ┌─────────────────────────────────────────────────────────────────┐
    ///   │  优先路径: MCP 工具 (确定性代码，<1s)                           │
    ///   │  1. OrchestratorToolRouter.Route(step) → 匹配 oneforma_mcp 工具 │
    ///   │  2. CallOneFormaToolAsync(tool, args) → 生成代码 → 返回 URL     │
    ///   │  3. 下载 URL → 得到 Base64 编码脚本                              │
    ///   │  4. McpExecuteScript(script) → 执行脚本                         │
    ///   │                                                                 │
    ///   │  降级路径: LLM 生成脚本 (5-15s)                                  │
    ///   │  1. 路由不匹配 / 工具返回 "暂不支持" / 工具调用失败              │
    ///   │  2. McpGetPageHtml → 获取当前页面 DOM                           │
    ///   │  3. OpenAI.GeneratePlaywrightScript → LLM 生成脚本              │
    ///   │  4. McpExecuteScript(script) → 执行脚本                         │
    ///   └─────────────────────────────────────────────────────────────────┘
    ///
    /// 对比 Dify 工作流:
    ///   Dify: Agent(gpt-4.1) → 选择工具 → 生成代码 URL → 下载 → execute_script
    ///         (Agent 本身需要 5-15s 推理)
    ///   C#:   ToolRouter(正则) → 选择工具 → 生成代码 URL → 下载 → execute_script
    ///         (正则匹配 <1ms，省掉 Agent 推理时间)
    /// </summary>
    internal class OrchestratorStepExecutor
    {
        private readonly OrchestratorMcpService _mcpService;
        private readonly OrchestratorOpenAiService _openAiService;
        private readonly OrchestratorResultService _resultService;
        private readonly ExecutionTraceBLL _executionTraceBll;
        private readonly DebugInfoBLL _debugBll;

        /* P1: ElementAliasDictionary (EAD) 服务 — auto-healing 硬覆盖 */
        private readonly ElementAliasDictionaryBLL _elementAliasBll = new ElementAliasDictionaryBLL();

        /* P2: CapabilityGapBLL — 注入 Gap 上下文到 AutoHeal/DefaultRetry。
         * 默认 new()，测试时可通过 internal 构造函数注入 mock */
        private readonly CapabilityGapBLL _capabilityGapBll;

        /* Phase 3 Task 14: FailureAnalysisBLL — auto-invoke View AI Analysis on step failure.
         * Default new(), injectable via internal constructor for unit tests.
         * Spec: harness-business-driven-pipeline Phase 3 Task 14 */
        private readonly FailureAnalysisBLL _failureAnalysisBll;

        /* P1-ActualResultIntelligence: MCP 返回的执行情况字段，透传到 actualResult 供前端生成事实描述。
         * 前端 decodeActualResult.ts 会消费这些字段生成 "filled input 'X' with 'Y'" 等人类可读描述。
         * 缺失这些字段时前端只能 fallback 到 stepAction 过去式（如 "clicked"），无法反映真实执行情况。 */
        private static readonly string[] ActualResultExecutionFields =
        {
            "filled",      /* fill 场景：{label/placeholder/field, value} → "filled input '<label>' with '<value>'" */
            "clicked",     /* click 场景：{type/button/text/row/tab/link} → "clicked button '<button>'" 等 */
            "selected",    /* select 场景：{value} → "selected '<value>' from dropdown" */
            "navigated",   /* 菜单导航场景：{menu_path/text/url} → "navigated to '<menu_path>'" */
            "nav_transition", /* URL 跳转：{url_before, url_after, changed} → "URL → <path>" */
            "via"          /* 执行路径（如 fallback / auto-heal 标记） */
        };

        /* P1: 当前 case 的 projectId，用于 EAD 查询隔离 */
        private long _projectId = 0;

        /* P-Appium-PlatformRoute: 当前 case 的执行平台 (0=Web/Playwright, 1=Android/Appium,
         * 2=iOS/Appium)。由 ExecuteAllStepsAsync 从 inputs["platform"] 接收（与 _projectId
         * 同一 field 模式），供 intent 注入点与 StartUrl 导航守卫消费。
         * Web 行为字节级不变：0 → 不注入 platform、不跳过 StartUrl 导航。 */
        private int _testPlatform = 0;

        /* P-Role-DeviceRoute: 当前 case 的设备路由 profile（base64(JSON, camelCase)）。
         * 由 ExecuteAllStepsAsync 从 inputs["deviceProfile"] 接收（与 _testPlatform 同一
         * field 模式），供 intent 注入点消费。null = 无 Role 路由配置 → 注入零改动；
         * Web 平台（_testPlatform<=0）零注入。 */
        private string _deviceProfileBase64;

        /* P1b-CapGap: projectId → normalized project key 缓存（"flow"/"oneforma"/"intune"）。
         * 避免每次失败上报都查 DB。case 失败是低频事件，但同一 case 可能多步失败，缓存仍有价值。
         * static 保证跨 StepExecutor 实例共享（同一进程内 projectId 映射不变）。 */
        private static readonly System.Collections.Concurrent.ConcurrentDictionary<long, string> _projectKeyCache =
            new System.Collections.Concurrent.ConcurrentDictionary<long, string>();

        /* Task 10 B4: Static script security check patterns.
         * The MCP execute_script tool runs scripts via Python exec() with NO sandbox
         * (see CN_Digital_AITesting_MCPPlaywrightCMP/.../playwright_manager.py L1657).
         * To prevent code injection from LLM-generated / locked / prefetched scripts,
         * we statically inspect the decoded script for these forbidden patterns
         * BEFORE handing it to McpExecuteScript. A blocked script is rerouted to
         * ExecuteViaIntentHintDirectAsync (structured_intent_executor MCP path),
         * which produces a constrained, intent-driven script instead.
         * Patterns are intentionally narrow to avoid false positives on legitimate
         * Playwright automation code (which uses page.click / page.fill, not os.*).
         *
         * P-Fix-B4-ImportOs (2026-08-23): Removed "import os" from the forbidden
         * list. Root cause: the MCP encode_custom_code template (nl_tools_registry.py
         * L134-L146) includes "import os" in every generated script — both DNA
         * strategy scripts and page executor scripts. This caused 100% of cases to
         * fail at Step 1 with "Script blocked by B4 static security check". The
         * template was also fixed to remove "import os", but removing it from B4
         * too ensures defense-in-depth: even if a script has "import os" but never
         * calls os.system/os.popen/os.exec*, it is safe. The dangerous os.* calls
         * are still blocked by the os.system pattern below.
         *
         * P-Fix-B4-OpenFalsePositive (2026-08-23): Changed "open(" to " open("
         * (with leading space). Root cause: the substring "open(" matched
         * legitimate function names like _modal_is_open(), _is_dropdown_menu_open(),
         * _is_form_context_open() — all used extensively in form/table templates.
         * This caused Step 3+ scripts to be blocked by B4, rerouting to
         * IntentDirect which couldn't handle the action. The leading space ensures
         * we only block bare open() calls (e.g., "with open(", "= open(") while
         * allowing method/function names containing "open". */
        /* P-Fix-GenExecConsistency (2026-09-01): the list moved to
         * OrchestratorConstants.ForbiddenScriptPatterns (single source) so the
         * script-generation prompts (OrchestratorPromptProvider) can inject the
         * SAME list into the LLM system prompt — generation and execution can no
         * longer disagree about what is allowed. See that constant for the full
         * rationale and the DB evidence (6/10 failures = B4-blocked os.remove). */
        private static readonly string[] _forbiddenScriptPatterns =
            OrchestratorConstants.ForbiddenScriptPatterns;

        /* P1: 当前 step 的 EAD 记录（硬覆盖命中时缓存，供执行结果回写计数） */
        private long? _currentEadId = null;
        /* P1-Fix-EAD-PostRoute: EAD 硬覆盖命中时的 ActualLabel，供 InjectEadAliasOverride 后处理 LLM args */
        private string _currentEadActualLabel = null;
        private string _currentEadOriginalAlias = null;

        /* 用于下载 oneforma_mcp 工具生成的代码文件 */
        private readonly HttpClient _downloadClient;

        /* ── 流水线预生成缓存 ──
         * 两层预取策略：
         *   Layer 1: Tool Router 预取（不需要 HTML，省 ~3-5s）— 任何步骤都可安全预取
         *   Layer 2: LLM 脚本预取（需要 HTML，省 ~5-15s）— 仅当前步骤是"只读操作"时才预取
         * 预取结果存入 _prefetched* 字段，ExecuteSingleStepAsync 中优先取用 */
        private string _prefetchedScriptBase64;
        private string _prefetchedExecutionSource;
        private string _prefetchedRoutedToolName;
        private string _prefetchedRoutedToolArgs;
        private int _prefetchedStepNo = -1;

        /* ── Interactive Case Recorder (v3.0) ──
         * Recording infrastructure lives in RecordingCoordinatorPhase (Phase 2 of
         * Wave 3 Task 9 refactor). The executor holds a single reference to the
         * phase and delegates all recording operations to it.
         *
         * Moved to RecordingCoordinatorPhase.cs:
         *   _enableRecording / _isRecordingCompleted / _recordingWaiter / _recordingCoordinator
         *   EnterRecordingAndWaitAsync / ParseRecordedStepsFromMcpResponse
         *   ConvertToTestSteps / UpsertRecordedStepsToCapabilityLearnedAsync
         *
         * Spec: interactive-case-recorder/spec.md §3.1 / §5 MODIFIED Requirements
         * Refactor spec: arch-debt-paydown-from-phase4-audit Wave 3 Task 9 */
        private readonly RecordingCoordinatorPhase _recordingPhase;

        /* ── Step 级超时保护（Spec: step-timeout-and-closed-loop-linkage Task 1）──
         * 单个 step 执行（含 MCP 调用、LLM 路由、retry）受超时限制，防止无限期卡住。
         * - 普通模式：120s（2 分钟），覆盖正常 MCP 调用 + LLM 路由 + 1 次 retry
         * - 录制模式：2100s（35 分钟 = 2min step + 30min recording wait），为录制等待预留时间
         * 超时后：
         *   - 录制启用 → 构造 failed result → 现有 recording 检查触发 Recording 状态
         *   - 录制未启用 → 构造 failed result → 走现有 failed 分支（标记后续 skipped + break） */
        private const int STEP_TIMEOUT_SECONDS = 120; // 2 minutes per step (user preference: 2-minute timeout)
        private const int RECORDING_STEP_TIMEOUT_SECONDS = 2100; // 35 分钟（2min step + 30min recording wait）

        /* ── P3-TimeoutAwareRetry: Time-budget-aware retry ──
         * Prevents 429 backoff from cascading into step timeout failure.
         * Before retry, compute remaining = stepTimeout - elapsed.
         * If remaining < MIN_RETRY_TIME, skip retry and fail fast.
         * The same threshold is used in OrchestratorOpenAiService.ComputeCappedBackoff.
         * Spec: harness-pipeline-gap-closure Phase P3 */
        private const double MIN_RETRY_TIME = 15.0; // Minimum remaining seconds to attempt a retry

        /* P3-TimeoutAwareRetry: Actual step timeout for the current step (seconds).
         * Set in ExecuteAllStepsAsync before calling ExecuteSingleStepAsync,
         * so the retry block inside ExecuteSingleStepAsync can compute remainingSeconds.
         * Default = STEP_TIMEOUT_SECONDS (non-recording mode). */
        private double _currentStepTimeoutSeconds = STEP_TIMEOUT_SECONDS;

        /* ── P5-AdaptiveStepTimeout: per-step-type timeout table ──
         * Replaces the blanket 120s step timeout with per-type values.
         * Spec: harness-pipeline-gap-closure Phase P5.
         *   navigate  = 60s   (page load + SPA render budget; was 30s — P3-NavigateRetry
         *                      raised it because batch-run-zero-pass-rate-fix evidence
         *                      showed navigate steps hitting "Step timeout (30s)" with
         *                      no chance to recover before the 30s budget elapsed)
         *   click     = 60s   (moderate, includes SPA wait)
         *   fill      = 120s  (form input + validation)
         *   verify    = 120s  (table scan + assertion)
         *   recording = 2100s (35min = 2min step + 30min recording wait)
         * Each value may be overridden by STEP_TIMEOUT_{TYPE} env var
         * (e.g., STEP_TIMEOUT_NAVIGATE=45). Unknown action types fall back
         * to STEP_TIMEOUT_DEFAULT env var, then STEP_TIMEOUT_SECONDS (120). */
        private static readonly Dictionary<string, double> STEP_TIMEOUTS =
            new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase)
            {
                { "navigate", 60.0 },
                { "click", 60.0 },
                { "fill", 120.0 },
                { "verify", 120.0 },
                { "recording", 2100.0 }
            };

        /// <summary>
        /// P5-AdaptiveStepTimeout: Resolve the per-step timeout (seconds) from
        /// the step's action text and recording mode. Recording mode always
        /// uses the "recording" entry (2100s). Otherwise the action type is
        /// parsed from the action text (or intent_hint.action passed in as
        /// stepAction). Env var STEP_TIMEOUT_{TYPE} overrides the table value;
        /// STEP_TIMEOUT_DEFAULT overrides the fallback for unknown action types.
        /// Spec: harness-pipeline-gap-closure Phase P5.
        /// </summary>
        /// <param name="stepAction">Action text or intent_hint.action (preferred when available)</param>
        /// <param name="isRecording">True when the case is in recording mode (uses 2100s budget)</param>
        /// <returns>Timeout in seconds</returns>
        internal static double ResolveStepTimeout(string stepAction, bool isRecording = false)
        {
            string actionType = isRecording ? "recording" : ParseStepActionType(stepAction);

            if (STEP_TIMEOUTS.TryGetValue(actionType, out double timeout))
            {
                string envVar = $"STEP_TIMEOUT_{actionType.ToUpperInvariant()}";
                string envValue = Environment.GetEnvironmentVariable(envVar);
                if (double.TryParse(envValue, out double envTimeout) && envTimeout > 0)
                {
                    return envTimeout;
                }
                return timeout;
            }

            // Unknown action type: check STEP_TIMEOUT_DEFAULT env var, then fall back to 120s
            string defaultEnv = Environment.GetEnvironmentVariable("STEP_TIMEOUT_DEFAULT");
            if (double.TryParse(defaultEnv, out double defaultTimeout) && defaultTimeout > 0)
            {
                return defaultTimeout;
            }
            return STEP_TIMEOUT_SECONDS;
        }

        /// <summary>
        /// Resolve the longer bounded deadline used by Android Copilot steps.
        /// Copilot needs time to inspect the live native UI, act through Mobile/Appium
        /// MCP, and verify the result. This is separate from the per-action web timeout.
        /// </summary>
        internal static double ResolveMobileCopilotStepTimeout()
        {
            string configured = Environment.GetEnvironmentVariable("STEP_TIMEOUT_MOBILE_COPILOT");
            if (double.TryParse(configured, out double timeout) && timeout > 0)
                return timeout;
            return 600.0;
        }

        /// <summary>One bounded deadline for the Copilot-owned Android case conversation.</summary>
        internal static double ResolveMobileCopilotCaseTimeout()
        {
            string configured = Environment.GetEnvironmentVariable("CASE_TIMEOUT_MOBILE_COPILOT");
            if (double.TryParse(configured, out double timeout) && timeout > 0)
                return Math.Min(timeout, 3600.0);
            return 3600.0;
        }

        /// <summary>
        /// P5-AdaptiveStepTimeout: Parse the action type from action text or
        /// intent_hint.action. Recognized prefixes:
        ///   navigate / go to / open        -> "navigate"
        ///   click                          -> "click"
        ///   fill / type / enter / select   -> "fill"
        ///   verify / check / assert        -> "verify"
        /// Anything else (toggle/scroll/upload/wait/keyboard/unknown) -> "default".
        /// Spec: harness-pipeline-gap-closure Phase P5.
        /// </summary>
        /// <param name="action">Action text or intent_hint.action string</param>
        /// <returns>Normalized action type key (lowercase) for STEP_TIMEOUTS lookup</returns>
        internal static string ParseStepActionType(string action)
        {
            if (string.IsNullOrEmpty(action))
                return "default";

            string lower = action.Trim().ToLowerInvariant();
            if (lower.StartsWith("navigate") || lower.StartsWith("go to") || lower.StartsWith("open"))
                return "navigate";
            if (lower.StartsWith("click"))
                return "click";
            if (lower.StartsWith("fill") || lower.StartsWith("type")
                || lower.StartsWith("enter") || lower.StartsWith("select"))
                return "fill";
            if (lower.StartsWith("verify") || lower.StartsWith("check") || lower.StartsWith("assert"))
                return "verify";

            return "default";
        }

        /* ── Prefetch Layer1 提前并行（方案 B） ──
         * _layer1Router: 独立路由器，通过 IToolDefinitionProvider 窄接口隔离 MCP 执行类方法
         * _prefetchedLayer1Result: Layer1 预取结果（仅 toolName + args，不含脚本）
         * _layer1Task: 后台 Layer1 Task（与 Step N 执行并行）
         * _layer1Cts: 取消令牌（Step N 失败时取消 Layer1）
         *
         * 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md */
        private readonly PrefetchLayer1Router _layer1Router;
        private PrefetchLayer1Result _prefetchedLayer1Result;
        private Task _layer1Task;
        private CancellationTokenSource _layer1Cts;

        /* ── 上下文追踪 ──
         * 记录最近执行成功的步骤描述，供路由时推断上下文（如当前下拉框名称）。
         * P0-A: 升级为 CaseExecutionContext，结构化持有页面状态/打开的下拉框/表格列名等，
         * 供 LLM Router 消费，避免从一行文本"占卜"上下文。
         * _lastPassedStepAction 保留作为向后兼容字段（部分旧代码仍引用）。 */
        private string _lastPassedStepAction = "";
        private CaseExecutionContext _caseContext = new CaseExecutionContext();

        /* ── P0-HealRouter: 上一步执行后的 DOM 信号（内存传递，不写 DB）──
         * 来源：Step N 成功后的 McpVerifyPage audit_dom summary（== Step N+1 的前置状态）
         * 用途：Step N+1 失败时，HealRouter 读取此信号判断走 AutoHeal / LMSL-ReRoute / Default
         * 边界：Step 1 无前置 verify → 执行前快速采集一次（< 300ms） */
        private HealSignal _lastStepHealSignal = null;

        /// <summary>
        /// 当前 case 的全部 steps，供 ResolveInheritedLabel 查找历史 step 的 label。
        /// 在 ExecuteAllStepsAsync 入口设置。
        /// </summary>
        private List<TestStep> _allStepsForContext = new List<TestStep>();

        // Immutable snapshots keep parallel async runs and prefetch isolated.
        private readonly AsyncLocal<JArray> _mobileStepHistory = new AsyncLocal<JArray>();
        private readonly AsyncLocal<JObject> _mobileCaseContext = new AsyncLocal<JObject>();

        /* ── Phase 2: CapabilityLearned fast-path ──
         * When a step hits CapabilityLearned (learned capability), we store the learnedId
         * so that after execution we can call StrengthenAsync (success) or DegradeAsync (failure).
         * _currentStepLearnedId = 0 means no fast-path hit (normal LLM/locked path). */
        private long _currentStepLearnedId = 0;
        private readonly CapabilityLearnedBLL _capabilityLearnedBll = new CapabilityLearnedBLL();

        /* ── P-Fix-Lazy-Invalidation (Task 4): FastPath hash-mismatch lazy invalidation ──
         * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
         *       MODIFIED Requirement: FastPath 缓存失效策略
         *
         * Old behavior: query filters out hash-mismatch records → fallback to LLM
         *               for every step → 429 avalanche under parallel case load.
         * New behavior: query returns all candidates (no hash filter); when a hit's
         *               stored hash differs from current hash, mark _currentStepHashMismatch
         *               and still attempt the cached script. On success → migrate hash;
         *               on failure → existing closed-loop DeleteAsync removes the record.
         *
         * _currentStepHashMismatch = false means hash matched (or wildcard/empty stored hash).
         * _currentStepOldTemplateHash records the stored hash before migration, for logging. */
        private bool _currentStepHashMismatch = false;
        private string _currentStepOldTemplateHash = null;

        /* ── P5 (v6 Spec): Template hash for FastPath stale-cache detection ──
         * Lazily fetched from MCP on first FastPath hit per case execution.
         * Cached for the duration of the case so we don't hit MCP every step.
         * Empty string ("") = wildcard match (MCP unreachable / pre-P5 records).
         * Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354) */
        private string _templateHash = null;
        private bool _templateHashFetched = false;

        /// <summary>
        /// Fetch the current MCP-side template hash, caching the result for the
        /// remainder of the case execution (P5 stale-cache detection).
        ///
        /// Returns "" (wildcard) if MCP is unreachable or the call fails — this
        /// is non-fatal. FastPath will treat all records as wildcards (pre-P5
        /// behavior) until MCP is reachable again.
        ///
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
        /// </summary>
        private async Task<string> EnsureTemplateHashAsync()
        {
            if (_templateHashFetched) return _templateHash ?? "";
            try
            {
                _templateHash = await _mcpService.GetTemplateHashAsync();
                if (string.IsNullOrEmpty(_templateHash))
                {
                    /* Wildcard fallback — log once so we know MCP was unreachable. */
                    LogHelper.Info(
                        $"[StepExecutor-P5] template_hash=WILDCARD (MCP unreachable or returned empty). " +
                        $"FastPath will treat all records as wildcards until next successful re-sediment.");
                }
                else
                {
                    LogHelper.Info(
                        $"[StepExecutor-P5] template_hash={_templateHash.Substring(0, 8)}... " +
                        $"(64-char SHA-256, cached for case execution).");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[StepExecutor-P5] EnsureTemplateHashAsync failed (non-fatal, wildcard fallback): {ex.Message}");
                _templateHash = "";
            }
            finally
            {
                _templateHashFetched = true;
            }
            return _templateHash ?? "";
        }

        /* ── 只读步骤判断 ──
         * 只读步骤不会改变页面状态（导航、点击、输入等会改变），
         * 只有只读步骤执行期间预取的 HTML 对下一步骤才是有效的 */
        private static readonly string[] ReadOnlyStepPatterns = new[]
        {
            @"^verify\b", @"^check\b", @"^validate\b", @"^assert\b", @"^confirm\b",
            @"^wait\b", @"^等待", @"^验证", @"^检查", @"^确认", @"^截图", @"^screenshot",
            @"^should\b", @"^expect\b", @"^ensure\b", @"^observe\b",
            // P-Fix-CJKKeywords: should/expect/ensure/observe/memorize 中文双语
            @"^应该", @"^期望", @"^预期", @"^确保", @"^观察", @"^核实",
            // P-VarMemory: note/remember/record/extract 动作 → 走 VerifyEngine 捕获值
            @"^note\b", @"^remember\b", @"^record\b", @"^extract\b", @"^capture\b", @"^memorize\b",
            @"^记录\b", @"^记住\b", @"^留意\b", @"^提取\b", @"^捕获\b", @"^记忆\b"
        };

        internal static bool IsReadOnlyStep(string action, string expectation = null)
        {
            // Form checkbox/radio selection is NOT verify.
            if (StepActionSemantics.IsFormControlSelection(action))
                return false;

            // Check action first (existing behavior)
            if (!string.IsNullOrWhiteSpace(action))
            {
                var desc = action.Trim().ToLowerInvariant();
                foreach (var pattern in ReadOnlyStepPatterns)
                {
                    if (Regex.IsMatch(desc, pattern, RegexOptions.IgnoreCase))
                        return true;
                }
            }

            // If action didn't match, also inspect expectation semantics to detect verification intent
            if (!string.IsNullOrWhiteSpace(expectation))
            {
                var exp = expectation.Trim().ToLowerInvariant();
                // keywords that indicate verification/assertion intent
                string[] expectPatterns = new[] {
                    "\bverify\b", "\bshould\b", "\bexpect\b", "\bassert\b", "\bdoes not\b", "\bdoesn't\b",
                    "\bnot visible\b", "\bnot present\b", "\bnot shown\b", "\bdoes not contain\b",
                    // P-Fix-CJKKeywords: 中英文双语 — 补充 不包含/未包含/不应 等中文否定断言
                    "验证", "检查", "不可见", "未显示", "不存在", "存在", "应显示", "应可见", "应包含", "不应显示",
                    "不包含", "未包含", "不应", "不应存在", "不应可见", "未出现", "不出现"
                };
                foreach (var p in expectPatterns)
                {
                    if (Regex.IsMatch(exp, p, RegexOptions.IgnoreCase))
                        return true;
                }
            }

            return false;
        }

        /// <summary>
        /// P3 (v6 Spec): Schema-driven verify routing trigger.
        /// Returns true when the step's parsed IntentHint.action == "verify".
        /// This complements the NL heuristic IsReadOnlyStep — together they ensure
        /// verify routing works whether the IntentHint was emitted by the LLM
        /// standardizer (action="verify") or by the legacy NL-only flow.
        /// Safe to call when step.IntentHint is null/empty (returns false).
        /// </summary>
        internal static bool IsIntentHintVerifyAction(TestStep step)
        {
            if (step == null) return false;
            var hint = step.ParsedIntentHint;
            if (hint == null) return false;
            return string.Equals(hint.Action, "verify", StringComparison.OrdinalIgnoreCase);
        }

        /// <summary>
        /// Form checkbox/radio operations must bypass VerifyEngine and route to structured_intent_executor.
        /// Covers mis-standardized intent_hint (action=verify/dropdown) and NL-only form option patterns.
        /// </summary>
        private static bool ShouldBypassVerifyEngine(TestStep step) =>
            StepActionSemantics.ShouldBypassVerifyEngine(step);

        /// <summary>
        /// P0-A: 解析 step 的 IntentHint，处理 inherits_label_from（多选下拉框场景）。
        /// 返回 resolved 后的 IntentHint（label 已继承），供 _caseContext.UpdateOnStepPassed 消费。
        /// </summary>
        private IntentHint ResolveStepIntentHint(TestStep step)
        {
            var hint = StepActionSemantics.ApplyOperationCorrections(step?.Action, step?.ParsedIntentHint);
            if (hint == null)
            {
                /* P-Fix-NullIntentHint: When ParsedIntentHint is null (e.g., Standard Run
                 * LLM didn't output intent_hint), infer basic IntentHint from Action text.
                 * Prevents total routing failure (e.g., "click navigation menu" → "click text"
                 * → "Text not found"). */
                hint = StepActionSemantics.InferIntentHintFromAction(step?.Action);
                if (hint != null)
                {
                    LogHelper.Info(
                        $"[StepExecutor-IntentHintFallback] Action='{step?.Action}' → " +
                        $"inferred ctx={hint.Context}/act={hint.Action}/tt={hint.TargetType}/" +
                        $"label={hint.Label}/value={hint.Value}/col={hint.Column}/row={hint.Row}");
                }
                if (hint == null) return null;
            }
            // 处理 inherits_label_from：从历史 step 继承 label
            var resolvedLabel = _caseContext.ResolveInheritedLabel(hint, _allStepsForContext);
            if (!string.IsNullOrEmpty(resolvedLabel) && string.IsNullOrEmpty(hint.Label))
            {
                hint.Label = resolvedLabel;
            }
            // 若 hint.Label 为空但 case context 有 open_dropdown_label，继承之
            if (string.IsNullOrEmpty(hint.Label)
                && !string.IsNullOrEmpty(_caseContext.OpenDropdownLabel)
                && hint.Action == "select")
            {
                hint.Label = _caseContext.OpenDropdownLabel;
            }
            return hint;
        }

        /// <summary>
        /// Task 2: STRICT mode NO_REFRESH exemption check for SPA refresh buttons.
        /// Returns true when the step's target is a button whose label matches
        /// /refresh|reload/i (case-insensitive). Uses the parsed IntentHint
        /// (target_type + label) and falls back to inferring the label from the
        /// action text when IntentHint is unavailable (Standard Run LLM did not
        /// output intent_hint). Mirrors Python VerdictEngine.is_strict_refresh_exempt.
        /// </summary>
        private static bool IsStrictRefreshExempt(TestStep step)
        {
            if (step == null) return false;
            string label = null;
            string targetType = null;

            var hint = step.ParsedIntentHint;
            if (hint != null)
            {
                targetType = hint.TargetType;
                label = hint.Label;
            }

            // Fallback: infer label/target_type from action text when IntentHint
            // is unavailable (e.g., Standard Run LLM did not output intent_hint).
            if (string.IsNullOrEmpty(targetType) || string.IsNullOrEmpty(label))
            {
                var inferred = StepActionSemantics.InferIntentHintFromAction(step.Action);
                if (inferred != null)
                {
                    if (string.IsNullOrEmpty(targetType)) targetType = inferred.TargetType;
                    if (string.IsNullOrEmpty(label)) label = inferred.Label;
                }
            }

            if (string.IsNullOrEmpty(label) || string.IsNullOrEmpty(targetType))
                return false;
            if (!string.Equals(targetType, "button", StringComparison.OrdinalIgnoreCase))
                return false;
            return Regex.IsMatch(label, @"refresh|reload", RegexOptions.IgnoreCase);
        }

        /// <summary>
        /// P0-A: 获取 step 的 IntentHint JSON 字符串（已 resolve inherits_label_from）。
        /// 供 RouteViaLlmAsync 的 intentHint 参数消费。
        /// 返回 null 表示无 hint（Router 走旧路径）。
        /// </summary>
        private string GetIntentHintJson(TestStep step)
        {
            if (_testPlatform == 1)
            {
                var mobileStep = new JObject
                {
                    ["step_text"] = step.Action,
                    ["expectation"] = step.Expectation,
                    ["step_no"] = step.StepNo,
                    ["step_history"] = (_mobileStepHistory.Value ?? new JArray()).DeepClone(),
                    ["copilot_required"] = true,
                    ["copilot_case"] = true
                };
                if (_mobileCaseContext.Value != null)
                    mobileStep["case_context"] = _mobileCaseContext.Value.DeepClone();
                return mobileStep.ToString(Formatting.None);
            }
            var hint = ResolveStepIntentHint(step);
            if (hint == null) return null;
            // P-DNA-DEBUG: log DnaId to verify DNA fields are parsed correctly
            LogHelper.Info($"[GetIntentHintJson] StepNo={step.StepNo}, Action={hint.Action}, DnaId={hint.DnaId ?? "(null)"}, DnaSuggestedId={hint.DnaSuggestedId ?? "(null)"}");
            var jo = new JObject();
            if (_testPlatform > 0)
            {
                jo["step_text"] = step.Action;
                jo["expectation"] = step.Expectation;
                jo["step_no"] = step.StepNo;
                jo["copilot_case"] = true;
                if (_mobileCaseContext.Value != null)
                    jo["case_context"] = _mobileCaseContext.Value.DeepClone();
                jo["step_history"] = (_mobileStepHistory.Value ?? new JArray()).DeepClone();
            }
            if (!string.IsNullOrEmpty(hint.Context)) jo["context"] = hint.Context;
            if (!string.IsNullOrEmpty(hint.Action)) jo["action"] = hint.Action;
            if (!string.IsNullOrEmpty(hint.TargetType)) jo["target_type"] = hint.TargetType;
            if (!string.IsNullOrEmpty(hint.Label)) jo["label"] = hint.Label;
            if (hint.ValueLocator != null) jo["value"] = hint.ValueLocator.DeepClone();
            else if (!string.IsNullOrEmpty(hint.Value)) jo["value"] = hint.Value;
            // P-Fix-IntentHintCountSync: keyboard repeat count round-trip —
            // whole_case_validator Check D flags hint fields missing here.
            if (hint.Count.HasValue) jo["count"] = hint.Count.Value;
            if (hint.Keycode.HasValue) jo["keycode"] = hint.Keycode.Value;
            if (hint.Metastate.HasValue) jo["metastate"] = hint.Metastate.Value;
            if (!string.IsNullOrEmpty(hint.Column)) jo["column"] = hint.Column;
            if (!string.IsNullOrEmpty(hint.Row)) jo["row"] = hint.Row;
            // P-Fix-ExecutabilityContractGate: serialize positional descriptor
            // fields (row_spec / column_spec) as flat top-level fields. MCP
            // normalize_flat_to_nested moves them to target.semantic_locator
            // where the table executor (_locate_row) reads them to locate the
            // row/column by index instead of by synthetic label text.
            // Spec: harness-executability-contract-gate/spec.md
            if (!string.IsNullOrEmpty(hint.RowSpec)) jo["row_spec"] = hint.RowSpec;
            if (!string.IsNullOrEmpty(hint.ColumnSpec)) jo["column_spec"] = hint.ColumnSpec;
            if (hint.InheritsLabelFrom.HasValue) jo["inherits_label_from"] = hint.InheritsLabelFrom.Value;
            if (hint.WaitNavigation.HasValue) jo["wait_navigation"] = hint.WaitNavigation.Value;
            if (hint.Expected.HasValue) jo["expected"] = hint.Expected.Value;
            // P-Fix-ContainerAnchor: pass container_anchor as top-level field.
            // MCP structured_intent_executor moves it to target.semantic_locator.
            if (!string.IsNullOrEmpty(hint.ContainerAnchor))
            {
                jo["container_anchor"] = JToken.Parse(hint.ContainerAnchor);
            }
            // P3-RecordedLocator: pass recorded_locator as top-level field (mirrors
            // container_anchor pattern). MCP structured_intent_executor moves it to
            // target.semantic_locator.recorded_locator, where execution templates
            // read it as the first-priority location strategy.
            if (!string.IsNullOrEmpty(hint.RecordedLocator))
            {
                jo["recorded_locator"] = JToken.Parse(hint.RecordedLocator);
            }
            // P-AssertPreserve: serialize ref_step and assertion back to JSON so
            // VerifyIntentBuilder's verbatim passthrough (L74-78 for ref_step,
            // L127-128 for assertion) can pick them up. Without this, the LLM-emitted
            // assertion block (e.g., {"type":"state_changed","attribute":"checked"})
            // and target.ref_step are dropped during IntentHint → JSON → IntentHint
            // round-trip serialization, causing MCP to receive an intent without
            // an assertion → normalize_verify_intent falls back to a generic visible
            // assertion → Step 4 verify fails with "Visibility mismatch for: toggle status".
            if (hint.RefStep.HasValue)
            {
                jo["ref_step"] = hint.RefStep.Value;
            }
            if (hint.Assertion != null)
            {
                jo["assertion"] = hint.Assertion;
            }
            // P-DNA: serialize dna_id / dna_suggested_id / dna_params so MCP
            // structured_intent_executor can trigger DNA execution (5a/5b path).
            // Without this, DNA fields are lost during IntentHint -> JSON
            // serialization, MCP never sees dna_id -> DNA execution not triggered
            // -> fallback to label lookup -> "Select not found" error.
            // Evidence: runGuid=bb5cee8f Step1 "Select 'Testing Coworker' in
            // project navigator" — intent_hint had dna_id="project_selector"
            // in DB but MCP received no dna_id -> DNA skipped -> label lookup
            // failed.
            if (!string.IsNullOrEmpty(hint.DnaId)) jo["dna_id"] = hint.DnaId;
            if (!string.IsNullOrEmpty(hint.DnaSuggestedId)) jo["dna_suggested_id"] = hint.DnaSuggestedId;
            if (hint.DnaParams != null) jo["dna_params"] = hint.DnaParams;
            // P5-IntentResolver: serialize resolved_menu_path / resolved_url so
            // page_template.py.tpl can use them directly instead of constructing
            // menu_path from label+value (which produces wrong "Test Suite->Test Case Library"
            // when dna_id injects a stale value field from element_dna_registry).
            // Without this, the resolver-injected canonical menu_path is lost during
            // IntentHint → JSON → MCP round-trip.
            if (!string.IsNullOrEmpty(hint.ResolvedMenuPath)) jo["resolved_menu_path"] = hint.ResolvedMenuPath;
            if (!string.IsNullOrEmpty(hint.ResolvedUrl)) jo["resolved_url"] = hint.ResolvedUrl;
            // P-Fix-IntentHintSchemaSync: serialize the standardizer's raw
            // text / title / menu_path fields (declared in MCP
            // intent_hint.schema.json under target.semantic_locator) so MCP
            // normalize_flat_to_nested moves them back into the nested shape
            // templates consume. Without this, the fields are lost during the
            // IntentHint → POCO → JSON round-trip (1301 D-class warnings in
            // the 2026-09-21 flow_tms run). menu_path (standardizer's raw
            // value) intentionally coexists with resolved_menu_path
            // (resolver-injected canonical value) — do not merge or rename.
            // Spec: repair-cases-only-pipeline-drop-gates/spec.md (Evidence #1).
            if (!string.IsNullOrEmpty(hint.Text)) jo["text"] = hint.Text;
            if (!string.IsNullOrEmpty(hint.Title)) jo["title"] = hint.Title;
            if (!string.IsNullOrEmpty(hint.MenuPath)) jo["menu_path"] = hint.MenuPath;
            /* P-Fix-IntentProjectBinding: serialize the case's project key so the
             * MCP structured_intent_executor can bind the step to the correct
             * project template. Without this, MCP resolves effective_project by
             * scanning the ENTIRE browser session pool — a stale session (e.g. a
             * Testing Coworker page on localhost:5173) hijacks the routing and
             * the step is built with the wrong template (DealForce navigate step
             * executed by testing_coworker template → _NAV_MENU_TO_URL fallback →
             * /rfpanalyzer 404). MCP side: P-Fix-IntentProjectPriority in
             * nl_tools_registry.py gives the intent-declared project priority. */
            var hintProjectKey = ResolveProjectKey(_projectId);
            if (!string.IsNullOrEmpty(hintProjectKey) && hintProjectKey != "unknown")
            {
                jo["project"] = hintProjectKey;
            }
            return jo.HasValues ? jo.ToString(Formatting.None) : null;
        }

        /// <summary>
        /// P-Fix-RoutedArgsFlatten: 将 LLM 路由的 routedToolArgs 从嵌套格式转换为扁平格式。
        ///
        /// routedToolArgs 原始格式（嵌套）：
        /// {"intent":"{\"action\":\"click\",\"target\":{\"type\":\"link\",\"semantic_locator\":{\"context\":\"table\",\"column\":\"Project Name\",\"row\":\"first\"}}}"}
        ///
        /// 转换后的扁平格式（与 GetIntentHintJson 一致，FastPath merge 期望）：
        /// {"context":"table","action":"click","target_type":"link","column":"Project Name","row":"first"}
        ///
        /// 不修复则 sediment 保存的嵌套格式无法被 FastPath merge 正确读取 column/row 等字段，
        /// 导致下次 FastPath 命中时 column=empty，table click 步骤必然失败。
        /// 案例：Case 2 Step 3 — LLM 路由 column="Project Name" 成功，但 sediment 保存嵌套格式，
        ///   下次 FastPath 命中时 learnedJo["column"] 返回 null（column 在 intent.target.semantic_locator 嵌套层级中）。
        /// </summary>
        private async Task WriteCopilotProgressAsync(string runGuid, int stepNo, string eventName, string status)
        {
            if (_testPlatform != 1 || _mobileCaseContext.Value == null) return;
            try
            {
                var context = _mobileCaseContext.Value;
                long.TryParse(context["suite_id"]?.ToString(), out var suiteId);
                long.TryParse(context["test_case_id"]?.ToString(), out var testCaseId);
                var trace = new ExecutionTraceBLL();
                await trace.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "CopilotProgress", status,
                    startTime: DateTime.Now, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        @event = eventName,
                        step_no = stepNo,
                        tool = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL
                    }));
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[CopilotProgress] runGuid={runGuid}, Step{stepNo}: trace write failed: {ex.Message}");
            }
        }

        private string NormalizeRoutedToolArgsForSediment(string routedToolArgs)
        {
            if (string.IsNullOrEmpty(routedToolArgs)) return null;
            try
            {
                var outer = JObject.Parse(routedToolArgs);
                /* 如果没有 intent 字段，可能是已扁平化的格式或其他格式，直接返回原始值 */
                var intentToken = outer["intent"];
                if (intentToken == null) return routedToolArgs;

                /* intent 字段可能是字符串（需要再次解析）或对象 */
                JObject inner;
                if (intentToken.Type == JTokenType.String)
                {
                    inner = JObject.Parse(intentToken.Value<string>());
                }
                else if (intentToken.Type == JTokenType.Object)
                {
                    inner = (JObject)intentToken;
                }
                else
                {
                    return routedToolArgs;
                }

                var flat = new JObject();

                /* action */
                var action = inner["action"]?.Value<string>();
                if (!string.IsNullOrEmpty(action)) flat["action"] = action;

                /* target.type → target_type */
                var targetType = inner["target"]?["type"]?.Value<string>();
                if (!string.IsNullOrEmpty(targetType)) flat["target_type"] = targetType;

                /* target.semantic_locator.* → 扁平字段 */
                var sem = inner["target"]?["semantic_locator"];
                if (sem != null)
                {
                    var context = sem["context"]?.Value<string>();
                    if (!string.IsNullOrEmpty(context)) flat["context"] = context;

                    var column = sem["column"]?.Value<string>();
                    if (!string.IsNullOrEmpty(column)) flat["column"] = column;

                    var row = sem["row"]?.Value<string>();
                    if (!string.IsNullOrEmpty(row)) flat["row"] = row;

                    var label = sem["label"]?.Value<string>();
                    if (!string.IsNullOrEmpty(label)) flat["label"] = label;

                    /* semantic_locator.value（部分路由如 tab/range 会放在这里） */
                    var semValue = sem["value"]?.Value<string>();
                    if (!string.IsNullOrEmpty(semValue)) flat["value"] = semValue;
                }

                /* intent 顶层 value（常见位置） */
                var topValue = inner["value"]?.Value<string>();
                if (!string.IsNullOrEmpty(topValue)) flat["value"] = topValue;

                /* wait_navigation / expected（可能在 intent 顶层） */
                var waitNav = inner["wait_navigation"];
                if (waitNav != null) flat["wait_navigation"] = waitNav.Value<bool>();

                var expected = inner["expected"];
                if (expected != null) flat["expected"] = expected.Value<bool>();

                return flat.HasValues ? flat.ToString(Formatting.None) : routedToolArgs;
            }
            catch
            {
                /* 解析失败，返回原始值（不阻塞 sediment 流程） */
                return routedToolArgs;
            }
        }

        /// <summary>
        /// P-DefSed-ScopeReduction: Build the sediment IntentHintJson preserving business
        /// fields from the DB hint and only supplementing execution-related fields from
        /// the LLM-routed JSON.
        ///
        /// Background (Spec: enforce-intent-driven-execution-no-llm-redundancy):
        ///   P-DefSed previously sedimented the LLM-routed hintJson verbatim, which
        ///   overwrote the Standardize stage's IntentHint business fields
        ///   (action/target_type/context/label/value) with LLM non-deterministic output
        ///   → IntentHint drifted across 13 cases into 4 different shapes. Log evidence
        ///   (2026-08-12 12:46:51) shows LLM-routed output is statistically identical
        ///   to Standardize output, so overwriting is pure noise.
        ///
        /// New behavior:
        ///   1. Business fields (action/target_type/context/label/value) — always from
        ///      DB hint. If DB hint is missing any of these, flag as supplemented
        ///      (caller logs [P-DefSed-Supplement] + reports CapabilityGap with
        ///      RootCauseCode=standardize_incomplete).
        ///   2. Execution-related fields (dna_id/dna_suggested_id/dna_params) —
        ///      supplemented from LLM-routed JSON ONLY when DB hint doesn't have them.
        ///   3. Other fields (column/row/row_spec/column_spec/recorded_locator/
        ///      container_anchor/assertion/ref_step/wait_navigation/expected/
        ///      inherits_label_from) — preserved verbatim from DB hint (these are
        ///      harness-time facts, not LLM-rediscoverable).
        ///
        /// Marked internal for testability (InternalsVisibleTo YiSha.BusinessTest).
        ///
        /// Returns:
        ///   - sedimentJson: the merged JSON to persist
        ///   - supplementedFields: list of field names supplemented from LLM (for logging)
        ///   - businessFieldsIncomplete: true if DB hint was missing any business field
        ///     (for CapabilityGap reporting)
        /// </summary>
        internal static (string sedimentJson, List<string> supplementedFields, bool businessFieldsIncomplete)
            BuildSedimentIntentHintJson(string dbHintJson, string llmRoutedJson)
        {
            var supplemented = new List<string>();

            /* Parse DB hint (authoritative source for business fields) */
            JObject dbHint = null;
            if (!string.IsNullOrEmpty(dbHintJson))
            {
                try { dbHint = JObject.Parse(dbHintJson); }
                catch { /* malformed JSON — fall through to empty */ }
            }
            if (dbHint == null) dbHint = new JObject();

            /* Parse LLM-routed hint (supplement source for execution fields) */
            JObject llmHint = null;
            if (!string.IsNullOrEmpty(llmRoutedJson))
            {
                try { llmHint = JObject.Parse(llmRoutedJson); }
                catch { /* malformed JSON — no supplementation possible */ }
            }
            if (llmHint == null) llmHint = new JObject();

            /* 1. Business fields — check completeness in DB hint.
             *    If any are empty, supplement from LLM (best-effort) and flag for
             *    CapabilityGap reporting. Standardize stage should have filled these;
             *    missing fields indicate a Standardize prompt/schema gap. */
            string[] businessFields = { "action", "target_type", "context", "label", "value" };
            bool businessFieldsIncomplete = false;
            foreach (var field in businessFields)
            {
                var dbVal = dbHint[field]?.Type == JTokenType.String
                    ? dbHint[field].Value<string>()
                    : null;
                if (string.IsNullOrEmpty(dbVal))
                {
                    businessFieldsIncomplete = true;
                    var llmVal = llmHint[field];
                    if (llmVal != null && llmVal.Type == JTokenType.String
                        && !string.IsNullOrEmpty(llmVal.Value<string>()))
                    {
                        dbHint[field] = llmVal;
                        supplemented.Add(field);
                    }
                }
            }

            /* 2. Execution-related fields — supplement from LLM ONLY when missing in DB hint.
             *    dna_id / dna_suggested_id: DNA registry identifier (set by harness
             *    case_importer, occasionally suggested by LLM Router).
             *    dna_params: variable substitution map for DNA strategy. */
            string[] dnaStringFields = { "dna_id", "dna_suggested_id" };
            foreach (var field in dnaStringFields)
            {
                var dbVal = dbHint[field]?.Type == JTokenType.String
                    ? dbHint[field].Value<string>()
                    : null;
                if (string.IsNullOrEmpty(dbVal))
                {
                    var llmVal = llmHint[field];
                    if (llmVal != null && llmVal.Type == JTokenType.String
                        && !string.IsNullOrEmpty(llmVal.Value<string>()))
                    {
                        dbHint[field] = llmVal;
                        supplemented.Add(field);
                    }
                }
            }

            /* dna_params is an object field, supplement when missing/null */
            var dbParams = dbHint["dna_params"];
            if (dbParams == null || dbParams.Type == JTokenType.Null)
            {
                var llmParams = llmHint["dna_params"];
                if (llmParams != null && llmParams.Type == JTokenType.Object)
                {
                    dbHint["dna_params"] = llmParams;
                    supplemented.Add("dna_params");
                }
            }

            return (dbHint.ToString(Formatting.None), supplemented, businessFieldsIncomplete);
        }

        /// <summary>
        /// P0-CapGap: 当 step.IntentHint 为空或解析失败时，从 step 本身反推 (Context, Action, TargetType)。
        /// 用于 CapabilityGap 上报，避免 gapHint 为 null 时落入 unknown 噪音桶。
        ///
        /// 推断顺序（高置信度优先）：
        ///   1. McpToolCallName → 工具名直接映射（如 "fill_form_input" → context=form, action=fill, targetType=input）
        ///   2. scriptError 关键词 → 错误特征反推（如 "Select not found" → context=form, action=select, targetType=select）
        ///   3. step.Action 文本 → 自然语言动作描述匹配（如 "verify table cell" → context=table, action=verify）
        ///   4. 兜底 → ("unknown", step.Action ?? "unknown", "unknown")
        /// </summary>
        internal static GapInference InferGapFromStep(TestStep step, string scriptError)
        {
            var result = new GapInference();
            string toolName = (step.McpToolCallName ?? "").ToLowerInvariant();
            string actionText = (step.Action ?? "").ToLowerInvariant();
            string errorText = (scriptError ?? "").ToLowerInvariant();

            /* 1. McpToolCallName 映射（最可靠 — 工具名是结构化的） */
            if (!string.IsNullOrEmpty(toolName))
            {
                if (toolName.Contains("fill") || toolName.Contains("input") || toolName.Contains("form"))
                {
                    result.Context = "form"; result.Action = "fill"; result.TargetType = "input";
                    if (toolName.Contains("select") || toolName.Contains("dropdown"))
                    { result.Action = "select"; result.TargetType = "select"; }
                    if (toolName.Contains("textarea")) result.TargetType = "textarea";
                    return result;
                }
                /* P0-Fix: select/dropdown 工具名独立分支（select_dropdown_option 不含 fill/input/form） */
                if (toolName.Contains("select") || toolName.Contains("dropdown"))
                { result.Context = "form"; result.Action = "select"; result.TargetType = "select"; return result; }
                if (toolName.Contains("click") || toolName.Contains("button"))
                { result.Context = "page"; result.Action = "click"; result.TargetType = "button"; return result; }
                if (toolName.Contains("menu") || toolName.Contains("navigate"))
                { result.Context = "menu"; result.Action = "click"; result.TargetType = "menu_item"; return result; }
                if (toolName.Contains("table"))
                {
                    result.Context = "table";
                    result.Action = toolName.Contains("verify") || toolName.Contains("check") ? "verify" : "click";
                    result.TargetType = "cell";
                    return result;
                }
                if (toolName.Contains("upload") || toolName.Contains("file"))
                { result.Context = "form"; result.Action = "upload"; result.TargetType = "file"; return result; }
                if (toolName.Contains("toggle") || toolName.Contains("switch"))
                { result.Context = "form"; result.Action = "toggle"; result.TargetType = "switch"; return result; }
                if (toolName.Contains("verify") || toolName.Contains("assert"))
                { result.Context = "page"; result.Action = "verify"; result.TargetType = "text"; return result; }
                if (toolName.Contains("modal") || toolName.Contains("dialog"))
                { result.Context = "modal"; result.Action = "click"; result.TargetType = "button"; return result; }
            }

            /* 2. scriptError 关键词反推（错误特征往往能暴露真实场景） */
            if (!string.IsNullOrEmpty(errorText))
            {
                if (errorText.Contains("select not found") || errorText.Contains("option") && errorText.Contains("not found"))
                { result.Context = "form"; result.Action = "select"; result.TargetType = "select"; return result; }
                if (errorText.Contains("table is empty") || errorText.Contains("no table found")
                    || errorText.Contains("no data rows"))
                { result.Context = "table"; result.Action = "verify"; result.TargetType = "cell"; return result; }
                if (errorText.Contains("dropdown") || errorText.Contains("el-select"))
                { result.Context = "form"; result.Action = "select"; result.TargetType = "select"; return result; }
                if (errorText.Contains("menu") || errorText.Contains("submenu"))
                { result.Context = "menu"; result.Action = "click"; result.TargetType = "menu_item"; return result; }
                if (errorText.Contains("modal") || errorText.Contains("dialog") || errorText.Contains("drawer"))
                { result.Context = "modal"; result.Action = "click"; result.TargetType = "button"; return result; }
                if (errorText.Contains("upload") || errorText.Contains("file input"))
                { result.Context = "form"; result.Action = "upload"; result.TargetType = "file"; return result; }
                if (errorText.Contains("checkbox") || errorText.Contains("radio"))
                { result.Context = "form"; result.Action = "click"; result.TargetType = errorText.Contains("checkbox") ? "checkbox" : "radio"; return result; }
            }

            /* 3. step.Action 文本匹配（自然语言动作描述，置信度较低但优于 unknown） */
            if (!string.IsNullOrEmpty(actionText))
            {
                // P-Fix-CJKKeywords: 中英文双语 — context/targetType 推断
                if (actionText.Contains("table") || actionText.Contains("grid")
                    || actionText.Contains("表格") || actionText.Contains("网格"))
                { result.Context = "table"; result.TargetType = "cell"; }
                else if (actionText.Contains("form") || actionText.Contains("input") || actionText.Contains("fill")
                    || actionText.Contains("表单") || actionText.Contains("输入") || actionText.Contains("填写"))
                { result.Context = "form"; result.TargetType = "input"; }
                else if (actionText.Contains("menu") || actionText.Contains("navigate")
                    || actionText.Contains("菜单") || actionText.Contains("导航") || actionText.Contains("跳转"))
                { result.Context = "menu"; result.TargetType = "menu_item"; }
                else if (actionText.Contains("modal") || actionText.Contains("dialog")
                    || actionText.Contains("弹窗") || actionText.Contains("对话框") || actionText.Contains("窗口"))
                { result.Context = "modal"; result.TargetType = "button"; }
                else if (actionText.Contains("upload") || actionText.Contains("上传"))
                { result.Context = "form"; result.TargetType = "file"; }
                else
                { result.Context = "page"; result.TargetType = "text"; }

                // P-Fix-CJKKeywords: 中英文双语 — action 推断
                if (actionText.Contains("verify") || actionText.Contains("check") || actionText.Contains("assert")
                    || actionText.Contains("验证") || actionText.Contains("检查") || actionText.Contains("断言"))
                    result.Action = "verify";
                else if (actionText.Contains("click") || actionText.Contains("select") || actionText.Contains("toggle")
                    || actionText.Contains("点击") || actionText.Contains("选择") || actionText.Contains("切换") || actionText.Contains("勾选"))
                    result.Action = actionText.Contains("select") || actionText.Contains("选择") ? "select" : (actionText.Contains("toggle") || actionText.Contains("切换") ? "toggle" : "click");
                else if (actionText.Contains("fill") || actionText.Contains("input") || actionText.Contains("enter")
                    || actionText.Contains("填写") || actionText.Contains("输入") || actionText.Contains("录入"))
                    result.Action = "fill";
                else if (actionText.Contains("upload") || actionText.Contains("上传"))
                    result.Action = "upload";
                else
                    result.Action = step.Action ?? "unknown";
                return result;
            }

            /* 4. 兜底 */
            result.Context = "unknown";
            result.Action = string.IsNullOrEmpty(step.Action) ? "unknown" : step.Action;
            result.TargetType = "unknown";
            return result;
        }

        /// <summary>P0-CapGap: 反推结果容器（可测试）</summary>
        internal class GapInference
        {
            public string Context { get; set; } = "unknown";
            public string Action { get; set; } = "unknown";
            public string TargetType { get; set; } = "unknown";
        }

        /// <summary>
        /// P1b-CapGap: 根据 projectId 查询 ProjectEntity.Name 并 normalize 为 project key。
        /// 结果缓存到 _projectKeyCache，避免重复查 DB。
        /// 返回值与 MCP 端 _detect_project 对齐：flow/oneforma/intune/wcx。
        /// projectId <= 0 或查询失败时返回 "unknown"。
        /// </summary>
        private string ResolveProjectKey(long projectId)
        {
            if (projectId <= 0) return "unknown";
            return _projectKeyCache.GetOrAdd(projectId, id =>
            {
                try
                {
                    var projectBll = new ProjectBLL();
                    var entity = projectBll.GetEntity(id).GetAwaiter().GetResult();
                    if (entity?.Data == null || string.IsNullOrEmpty(entity.Data.Name))
                        return "unknown";
                    return NormalizeProjectName(entity.Data.Name);
                }
                catch
                {
                    return "unknown";
                }
            });
        }

        /// <summary>
        /// P2: 构造 Gap 上下文 auditClue，供 AutoHealScript / DefaultRetry 注入 LLM prompt。
        ///
        /// 数据源：CapabilityGap 表（GapType=0 AutoHealPattern 或 GapType=2 BuilderFailure）
        /// 查询条件：同 Project（必填），topN=3
        /// 截断：整体 500 字符，超长加 ...(truncated)
        /// 返回空字符串表示无 Gap 数据（不注入）。
        /// </summary>
        internal async Task<string> BuildGapAuditClueAsync()
        {
            try
            {
                if (_projectId <= 0)
                    return string.Empty;

                string projectKey = $"pid_{_projectId}";
                string gapClue = await _capabilityGapBll.GetAuditClueForPromptAsync(
                    projectKey, context: null, errorPattern: null, topN: 3);

                if (string.IsNullOrWhiteSpace(gapClue))
                    return string.Empty;

                /* 包装为 auditClue 格式，让 LLM 知道这是历史教训 */
                string wrapped = $"[KnownGaps] Avoid these known failure patterns:\n{gapClue}";

                /* 500 字符截断，超长加 ...(truncated) */
                const int MaxLen = 500;
                if (wrapped.Length > MaxLen)
                    wrapped = wrapped.Substring(0, MaxLen - 14) + "...(truncated)";

                return wrapped;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[BuildGapAuditClue] failed: {ex.Message}");
                return string.Empty;
            }
        }

        /// <summary>
        /// P1b-CapGap: 将 ProjectEntity.Name normalize 为 project key。
        /// P-Fix-MultiWordProjectName: 委托到 CapabilityGapBLL.NormalizeProjectName
        /// （canonical hybrid 规则），消除两处副本规则漂移。
        /// 规则概要：
        ///   "Testing Coworker" → "testing_coworker"（underscore slug，命中已知 MCP key）
        ///   "Flow TMS-prod" / "Flow MM" → "flow"（首词 + 去后缀，命中已知 MCP key）
        ///   "OneForma" → "oneforma"、"SokoSolve" → "sokosolve"
        /// 与前端 PROJECT_COLOR 映射 + MCP 端 projects/ 目录对齐。
        /// Bug evidence: 旧首词截断把 "Testing Coworker" 截成 "testing"，
        /// MCP 加载空快照 → CSS 前缀回退 .ant- → modal 定位失败。
        /// </summary>
        internal static string NormalizeProjectName(string name)
            => CapabilityGapBLL.NormalizeProjectName(name);

        /// <summary>
        /// LMSL 闭环：生成跨 run 稳定的 step pageKey。
        /// 去掉 StepNo（跨 run 可能变化），用 step.Action 的 MD5 前 8 位，
        /// 保证同一操作描述跨 run 查到同一份 AuditDom 语义记忆。
        /// </summary>
        private static string BuildStableStepPageKey(string stepAction)
        {
            if (string.IsNullOrEmpty(stepAction)) return "step_empty";
            var normalized = stepAction.Trim().ToLowerInvariant();
            using (var md5 = System.Security.Cryptography.MD5.Create())
            {
                var bytes = System.Text.Encoding.UTF8.GetBytes(normalized);
                var hash = md5.ComputeHash(bytes);
                var sb = new System.Text.StringBuilder(8);
                for (int i = 0; i < 4; i++) sb.Append(hash[i].ToString("x2"));
                return "step_" + sb.ToString();
            }
        }

        /// <summary>
        /// NVR-Inject: 从 step.IntentHint 读取 wait_navigation hint，注入到 LLM 输出的 intent。
        /// LLM 经常不为导航型 button 生成 wait_navigation=true（即使 prompt 要求）。
        /// 项目级配置通过 ProjectIntentHintOverride 表（OverrideWaitNavigation 字段）写入 step.IntentHint，
        /// 这里在 LLM 输出后做后处理，保证项目配置的 wait_navigation 必须生效。
        ///
        /// 设计原则：
        /// - 不硬编码项目特性关键词（OneForma 的 CREATE NEW 不该写在共通代码里）
        /// - 关键词匹配由 ProjectIntentHintOverride 表的 Pattern 字段项目级配置
        /// - 此方法只负责"读取 hint → 注入 intent"，不做业务判断
        /// </summary>
        private void InjectWaitNavigationFromHint(Dictionary<string, object> arguments, TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;
                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                /* 读取 step.IntentHint 的 wait_navigation 字段 */
                var hint = ResolveStepIntentHint(step);
                if (hint == null || !hint.WaitNavigation.HasValue) return;

                var intent = JsonConvert.DeserializeObject<JObject>(intentStr);
                if (intent == null) return;

                /* 仅对 click action 注入（fill/select/verify 等不需要导航验证） */
                var action = intent.Value<string>("action");
                if (action != "click") return;

                /* 注入 post_action.wait_navigation */
                var postAction = intent["post_action"] as JObject ?? new JObject();
                var currentWaitNav = postAction.Value<bool?>("wait_navigation");
                if (currentWaitNav == hint.WaitNavigation.Value) return;  /* LLM 已正确生成，无需注入 */

                postAction["wait_navigation"] = hint.WaitNavigation.Value;
                /* wait_load 与 wait_navigation=true 互斥，清除 wait_load */
                if (hint.WaitNavigation.Value && postAction["wait_load"] != null
                    && postAction.Value<bool?>("wait_load") == true)
                {
                    postAction["wait_load"] = false;
                }
                intent["post_action"] = postAction;

                arguments["intent"] = intent.ToString(Formatting.None);
                LogHelper.Info(
                    $"[NVR-Inject] Injected wait_navigation={hint.WaitNavigation.Value} from IntentHint | " +
                    $"stepAction=\"{step.Action}\"");
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[NVR-Inject] Failed to inject wait_navigation: {ex.Message}");
            }
        }

        /// <summary>
        /// P-Fix-DropdownType: force target.type=dropdown for select steps when
        /// IntentHint / step text says dropdown, but LLM routed type=input.
        /// Without this, form executor may take the wrong path; combined with
        /// PreVerify false rejects it caused Step21 LLM-script combobox timeout.
        /// </summary>
        internal static void InjectDropdownTargetType(Dictionary<string, object> arguments, TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;
                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                var intent = JsonConvert.DeserializeObject<JObject>(intentStr);
                if (intent == null) return;

                var action = (intent.Value<string>("action") ?? "").ToLowerInvariant();
                if (action != "select") return;

                var hint = step.ParsedIntentHint;
                var stepAction = step.Action ?? "";
                bool hintSaysDropdown = string.Equals(hint?.TargetType, "dropdown", StringComparison.OrdinalIgnoreCase);
                bool stepSaysDropdown = stepAction.IndexOf("dropdown", StringComparison.OrdinalIgnoreCase) >= 0
                    || stepAction.IndexOf("下拉", StringComparison.OrdinalIgnoreCase) >= 0
                    || stepAction.IndexOf("combo", StringComparison.OrdinalIgnoreCase) >= 0;
                if (!hintSaysDropdown && !stepSaysDropdown) return;

                var target = intent["target"] as JObject ?? new JObject();
                var currentType = target.Value<string>("type") ?? "";
                if (string.Equals(currentType, "dropdown", StringComparison.OrdinalIgnoreCase))
                    return;

                target["type"] = "dropdown";
                intent["target"] = target;
                arguments["intent"] = intent.ToString(Formatting.None);
                LogHelper.Info(
                    $"[DropdownType-Inject] Forced target.type=dropdown (was '{currentType}') | " +
                    $"stepAction=\"{step.Action}\"");
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[DropdownType-Inject] Failed: {ex.Message}");
            }
        }

        /// <summary>
        /// P-Fix-SurveyRadioVsSelect: force target.type=radio for Select-for-Question
        /// steps that have no dropdown keyword (OneForma "Is Survey Required?" etc.).
        /// LLM often routes these as dropdown; sibling hidden surveys-select then fails
        /// with "Element is not visible".
        /// </summary>
        internal static void InjectRadioTargetType(Dictionary<string, object> arguments, TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;
                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                var intent = JsonConvert.DeserializeObject<JObject>(intentStr);
                if (intent == null) return;

                var action = (intent.Value<string>("action") ?? "").ToLowerInvariant();
                if (action != "select") return;

                var hint = step.ParsedIntentHint;
                var stepAction = step.Action ?? "";
                bool stepSaysDropdown = stepAction.IndexOf("dropdown", StringComparison.OrdinalIgnoreCase) >= 0
                    || stepAction.IndexOf("下拉", StringComparison.OrdinalIgnoreCase) >= 0
                    || stepAction.IndexOf("combo", StringComparison.OrdinalIgnoreCase) >= 0;
                if (stepSaysDropdown) return;

                bool hintSaysRadio = string.Equals(hint?.TargetType, "radio", StringComparison.OrdinalIgnoreCase);
                /* "Select 'X' for 'Is Survey Required?'" / "Select Yes for Question?" */
                bool stepLooksLikeRadioQuestion =
                    System.Text.RegularExpressions.Regex.IsMatch(
                        stepAction,
                        @"\bselect\b.+\bfor\b\s+['""].+['""]",
                        System.Text.RegularExpressions.RegexOptions.IgnoreCase)
                    || System.Text.RegularExpressions.Regex.IsMatch(
                        stepAction,
                        @"\bselect\b.+\bfor\b\s+is\s+.+\??",
                        System.Text.RegularExpressions.RegexOptions.IgnoreCase);
                if (!hintSaysRadio && !stepLooksLikeRadioQuestion) return;

                var target = intent["target"] as JObject ?? new JObject();
                var currentType = target.Value<string>("type") ?? "";
                if (string.Equals(currentType, "radio", StringComparison.OrdinalIgnoreCase))
                    return;

                target["type"] = "radio";
                intent["target"] = target;
                arguments["intent"] = intent.ToString(Formatting.None);
                LogHelper.Info(
                    $"[RadioType-Inject] Forced target.type=radio (was '{currentType}') | " +
                    $"stepAction=\"{step.Action}\"");
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[RadioType-Inject] Failed: {ex.Message}");
            }
        }

        /// <summary>
        /// P-Fix-SectionContentOrdinal: inject semantic_locator.row from step text
        /// "Fill X in first/second/third 'Section - Content' text box".
        /// LLM often omits row for Step34 (first) causing wrong field index.
        /// </summary>
        internal static void InjectFieldIndexFromStepAction(Dictionary<string, object> arguments, TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;
                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                var intent = JsonConvert.DeserializeObject<JObject>(intentStr);
                if (intent == null) return;

                var action = (intent.Value<string>("action") ?? "").ToLowerInvariant();
                if (action != "fill") return;

                var target = intent["target"] as JObject;
                var sem = target?["semantic_locator"] as JObject;
                if (sem == null) return;

                if (sem["index"] != null || sem["ordinal"] != null || sem["nth"] != null || sem["row"] != null)
                    return;

                var stepAction = step.Action ?? "";
                var m = System.Text.RegularExpressions.Regex.Match(
                    stepAction,
                    @"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|1st|2nd|3rd|4th|5th|6th|7th|8th|9th|10th)\b",
                    System.Text.RegularExpressions.RegexOptions.IgnoreCase);
                if (!m.Success) return;

                var ordMap = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase)
                {
                    ["first"] = 1,
                    ["1st"] = 1,
                    ["second"] = 2,
                    ["2nd"] = 2,
                    ["third"] = 3,
                    ["3rd"] = 3,
                    ["fourth"] = 4,
                    ["4th"] = 4,
                    ["fifth"] = 5,
                    ["5th"] = 5,
                    ["sixth"] = 6,
                    ["6th"] = 6,
                    ["seventh"] = 7,
                    ["7th"] = 7,
                    ["eighth"] = 8,
                    ["8th"] = 8,
                    ["ninth"] = 9,
                    ["9th"] = 9,
                    ["tenth"] = 10,
                    ["10th"] = 10,
                };
                if (!ordMap.TryGetValue(m.Groups[1].Value, out var rowNum)) return;

                sem["row"] = rowNum;
                target["semantic_locator"] = sem;
                intent["target"] = target;
                arguments["intent"] = intent.ToString(Formatting.None);
                LogHelper.Info(
                    $"[FieldIndex-Inject] Injected semantic_locator.row={rowNum} from step ordinal | " +
                    $"stepAction=\"{step.Action}\"");
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[FieldIndex-Inject] Failed: {ex.Message}");
            }
        }

        /// <summary>
        /// P-Fix-LLMRecordedLocator: inject recorder-captured recorded_locator and
        /// container_anchor into LLM-generated intent JSON.
        /// Mirrors FastPath's record_intenthint merge (see L2167-2213) so that the
        /// LLM route also benefits from recorder-captured selectors when the step
        /// was originally recorded. Without this, LLM-generated IntentHint lacks
        /// recorded_locator/container_anchor, causing _locate_by_recorded_locator
        /// in page_template.py.tpl to receive an empty dict and return None.
        /// Symptom: "Button 'X' not found on page" for icon-only buttons where the
        /// recorder captured the selector but LLM only generated label-based intent.
        /// </summary>
        private void InjectRecordedLocatorFromHint(Dictionary<string, object> arguments, TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;
                if (string.IsNullOrEmpty(step.RecordIntentHint)) return;

                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                var recordJo = JObject.Parse(step.RecordIntentHint);
                var intent = JObject.Parse(intentStr);
                if (intent == null) return;

                bool injected = false;

                /* Extract recorded_locator from recorder output (top-level or nested path) */
                var recRl = recordJo["recorded_locator"]
                    ?? recordJo["target"]?["semantic_locator"]?["recorded_locator"];
                if (recRl != null)
                {
                    /* Only inject if LLM output does not already carry recorded_locator
                     * (LLM may include it when GetIntentHintJson hint was consumed). */
                    var existingRl = intent["recorded_locator"]
                        ?? intent["target"]?["semantic_locator"]?["recorded_locator"];
                    if (existingRl == null)
                    {
                        intent["recorded_locator"] = recRl.DeepClone();
                        injected = true;
                    }
                }

                /* Extract container_anchor from recorder output (top-level or nested path) */
                var recAnchor = recordJo["container_anchor"]
                    ?? recordJo["target"]?["semantic_locator"]?["container_anchor"];
                if (recAnchor != null)
                {
                    var existingAnchor = intent["container_anchor"]
                        ?? intent["target"]?["semantic_locator"]?["container_anchor"];
                    if (existingAnchor == null)
                    {
                        intent["container_anchor"] = recAnchor.DeepClone();
                        injected = true;
                    }
                }

                if (injected)
                {
                    arguments["intent"] = intent.ToString(Formatting.None);
                    LogHelper.Info(
                        $"[LLMRecordedLocator-Inject] Injected recorded_locator/container_anchor " +
                        $"from record_intenthint | stepAction=\"{step.Action}\"");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[LLMRecordedLocator-Inject] Failed to inject recorded_locator: {ex.Message}");
            }
        }

        /// <summary>
        /// P-DNA-Inject: inject dna_id / dna_suggested_id / dna_params from step's IntentHint
        /// into LLM-generated structured_intent_executor arguments.
        ///
        /// Root cause: GetIntentHintJson correctly serializes dna_id (verified by backend log
        /// "[GetIntentHintJson] DnaId=project_selector"), and RouteViaLlmAsync receives it as
        /// intentHint parameter. BUT the LLM generates a FRESH intent JSON as the tool argument
        /// — it does NOT preserve dna_id because:
        ///   1. The LLM Router system prompt may not document dna_id field
        ///   2. Even if documented, LLMs strip fields they don't recognize as relevant
        ///   3. The dna_id is a registry pointer, not a semantic field LLM understands
        ///
        /// Without this injection, MCP structured_intent_executor reads parsed["dna_id"]=null
        /// → skips 5a DNA checkpoint → falls through to label lookup → "Select not found"
        /// for hard-to-locate controls like project navigator.
        ///
        /// Evidence: runGuid=6365ebde Step1 "Select 'Testing Coworker' in project navigator"
        /// — backend log shows DnaId=project_selector, but MCP returns "Select not found
        /// (label='project navigator')" because LLM-generated intent JSON omitted dna_id.
        ///
        /// This mirrors InjectWaitNavigationFromHint / InjectRecordedLocatorFromHint pattern:
        /// post-process LLM output to preserve IntentHint fields the LLM may drop.
        /// </summary>
        private void InjectDnaFieldsFromHint(Dictionary<string, object> arguments, TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;
                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                var hint = ResolveStepIntentHint(step);
                if (hint == null) return;
                /* Skip injection when step has no DNA fields */
                if (string.IsNullOrEmpty(hint.DnaId)
                    && string.IsNullOrEmpty(hint.DnaSuggestedId)) return;

                var intent = JObject.Parse(intentStr);
                if (intent == null) return;

                bool injected = false;

                /* Inject dna_id (high-confidence DNA — 5a path) */
                if (!string.IsNullOrEmpty(hint.DnaId))
                {
                    var existingDnaId = intent["dna_id"] ?? intent["intent_hint"]?["dna_id"];
                    if (existingDnaId == null)
                    {
                        intent["dna_id"] = hint.DnaId;
                        injected = true;
                    }
                }

                /* Inject dna_suggested_id (low-confidence DNA — 5b path) */
                if (!string.IsNullOrEmpty(hint.DnaSuggestedId))
                {
                    var existingDnaSugg = intent["dna_suggested_id"]
                        ?? intent["intent_hint"]?["dna_suggested_id"];
                    if (existingDnaSugg == null)
                    {
                        intent["dna_suggested_id"] = hint.DnaSuggestedId;
                        injected = true;
                    }
                }

                /* Inject dna_params (variable substitution for DNA strategies) */
                if (hint.DnaParams != null && hint.DnaParams.HasValues)
                {
                    var existingDnaParams = intent["dna_params"]
                        ?? intent["intent_hint"]?["dna_params"];
                    if (existingDnaParams == null)
                    {
                        intent["dna_params"] = hint.DnaParams.DeepClone();
                        injected = true;
                    }
                }

                if (injected)
                {
                    arguments["intent"] = intent.ToString(Formatting.None);
                    LogHelper.Info(
                        $"[Dna-Inject] Injected dna_id=\"{hint.DnaId}\" " +
                        $"dna_suggested_id=\"{hint.DnaSuggestedId}\" " +
                        $"from IntentHint | stepAction=\"{step.Action}\"");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[Dna-Inject] Failed to inject DNA fields: {ex.Message}");
            }
        }

        /// <summary>
        /// P-Fix-ExecutabilityContractGate: Inject positional descriptor fields
        /// (row_spec / column_spec / target_type) from step's IntentHint into
        /// LLM-generated OR cached structured_intent_executor arguments.
        ///
        /// Background: The LLM Router prompt (03-McpToolRouter-Agent-System.txt)
        /// uses the OLD intent format (target.semantic_locator.row="first") and
        /// does NOT document row_spec/column_spec. So the LLM (or cached args from
        /// a prior LLM call / cache hit) generates target.type="cell",
        /// label="first row", row="first" — a synthetic label that won't match
        /// any DOM text → table executor (_locate_row) fails with
        /// "Element is outside of the viewport" or "No row found".
        ///
        /// harness (element_case_builder) and C# IntentHint correctly extract
        /// row_spec="first", target_type="row", label=null (DB verified). But the
        /// ToolRouter cache stores stale args keyed by step description; the cache
        /// is NOT invalidated when IntentHint is patched in DB. So even after DB
        /// fix, cache hit returns the OLD args with target.type="cell".
        ///
        /// This method overrides the LLM-generated (or cached) args with the
        /// correct structured fields, mirroring:
        ///   - PreservePositionalDescriptorsThroughStandardization (Standardize phase)
        ///   - normalize_positional_descriptor in intent_models.py (MCP runtime)
        ///
        /// Mirrors InjectWaitNavigationFromHint / InjectRecordedLocatorFromHint /
        /// InjectDnaFieldsFromHint pattern: post-process LLM/cache output to
        /// preserve IntentHint fields the LLM may drop or revert to a synthetic label.
        ///
        /// Spec: harness-executability-contract-gate/spec.md
        /// Evidence: runGuid=35837250-5196-468b-8df1-48fd582621d5 Step3
        /// "Click 'first row' in the table to select it" — DB IntentHint correctly
        /// has target_type="row", row_spec="first", label=null, but ToolRouter
        /// cache hit returned stale args with target.type="cell", label="first row",
        /// row="first" → cell click on first td → "Element is outside of the viewport".
        ///
        /// Marked internal for testability (InternalsVisibleTo YiSha.BusinessTest).
        /// </summary>
        internal void InjectPositionalDescriptorFromHint(Dictionary<string, object> arguments, TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;

                var hint = ResolveStepIntentHint(step);
                if (hint == null) return;

                /* Skip injection when hint has no positional descriptor fields */
                bool hasRowSpec = !string.IsNullOrEmpty(hint.RowSpec);
                bool hasColumnSpec = !string.IsNullOrEmpty(hint.ColumnSpec);
                if (!hasRowSpec && !hasColumnSpec) return;

                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                var intent = JObject.Parse(intentStr);
                if (intent == null) return;

                /* Resolve target.semantic_locator (create if missing) */
                var target = intent["target"] as JObject;
                if (target == null)
                {
                    target = new JObject();
                    intent["target"] = target;
                }
                var semLoc = target["semantic_locator"] as JObject;
                if (semLoc == null)
                {
                    semLoc = new JObject();
                    target["semantic_locator"] = semLoc;
                }

                bool injected = false;
                var label = semLoc["label"]?.Value<string>();
                bool labelIsPositional = !string.IsNullOrEmpty(label)
                    && OrchestratorEngine.PositionalDescriptorPattern.IsMatch(label.Trim());

                /* Determine noun from positional label (used to set target.type) */
                string noun = null;
                if (labelIsPositional)
                {
                    var m = OrchestratorEngine.PositionalDescriptorPattern.Match(label.Trim());
                    if (m.Success) noun = m.Groups[3].Value.ToLowerInvariant();
                }

                /* Inject row_spec from hint (when missing OR when label is positional
                 * — the LLM reverted structured intent back to a synthetic label). */
                if (hasRowSpec)
                {
                    if (semLoc["row_spec"] == null || labelIsPositional)
                    {
                        semLoc["row_spec"] = hint.RowSpec;
                        injected = true;
                    }
                }

                /* Inject column_spec from hint (same logic as row_spec) */
                if (hasColumnSpec)
                {
                    if (semLoc["column_spec"] == null || labelIsPositional)
                    {
                        semLoc["column_spec"] = hint.ColumnSpec;
                        injected = true;
                    }
                }

                /* Clear positional label and override target.type="cell" → correct type.
                 * DOM has no element whose text is literally "first row" / "last column".
                 * The cell click path uses label to locate td text, so leaving the
                 * positional label would cause "No cell found with text: first row".
                 * target.type="cell" routes to _locate_cell which clicks first td
                 * of first tr — fails with "Element is outside of the viewport" when
                 * the row has horizontal scroll. Override to "row" / "column" so the
                 * table executor routes to _locate_row which uses row_spec by index. */
                if (labelIsPositional)
                {
                    semLoc["label"] = null;
                    injected = true;

                    /* Set target.type based on noun (override "cell" or missing) */
                    string desiredType = OrchestratorEngine.PositionalNounToTargetTypeMap.TryGetValue(
                        noun, out var tt) ? tt : "row";
                    var currentType = target["type"]?.Value<string>();
                    /* Only override when current type is "cell" (the wrong type) OR missing.
                     * Don't override when LLM correctly set type=row/column already. */
                    if (string.IsNullOrEmpty(currentType) || currentType == "cell")
                    {
                        target["type"] = desiredType;
                    }
                }

                if (injected)
                {
                    arguments["intent"] = intent.ToString(Formatting.None);
                    LogHelper.Info(
                        $"[PositionalDescriptor-Inject] Injected row_spec/column_spec/target_type " +
                        $"from IntentHint | stepAction=\"{step.Action}\" " +
                        $"| rowSpec={hint.RowSpec ?? "null"} | columnSpec={hint.ColumnSpec ?? "null"} " +
                        $"| labelCleared={labelIsPositional}");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[PositionalDescriptor-Inject] Failed to inject positional descriptor: {ex.Message}");
            }
        }

        /// <summary>
        /// P1-Fix-EAD-PostRoute: EAD 硬覆盖 IntentHint 后，LLM Router 可能不采纳 IntentHint 的 value/label，
        /// 仍按原始 step.Action 文本生成 args（如 "点击'Today'文本" → value="Today"，忽略 EAD 覆盖的 "Now"）。
        /// 此函数在 LLM Router 输出后做后处理：直接用 _currentEadActualLabel 强制覆盖 args.intent 的 value 和 label。
        /// 不依赖 hint.Value/hint.Label 是否为空 —— EAD 硬覆盖命中即代表 ActualLabel 是权威值。
        /// 场景：Today→Now, Video Translation Projects→Video Translation 等 EAD mapping。
        /// </summary>
        private void InjectEadAliasOverride(Dictionary<string, object> arguments, TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;
                if (string.IsNullOrEmpty(_currentEadActualLabel)) return;
                /* P2-Guard: 必须有原始 alias 才能判断哪些字段需要覆盖
                 * 没有原始 alias 时盲目覆盖会把 fill 步骤的输入值错误替换 */
                if (string.IsNullOrEmpty(_currentEadOriginalAlias)) return;

                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                var intent = JObject.Parse(intentStr);
                if (intent == null) return;

                bool injected = false;
                string eadActual = _currentEadActualLabel;
                string eadAlias = _currentEadOriginalAlias;

                /* guard: 只覆盖与原始 alias 匹配的字段（case-insensitive）
                 * 避免把 fill 输入值等非 alias 字段错误地替换成 ActualLabel */
                bool ShouldOverride(string val) =>
                    !string.IsNullOrEmpty(val) &&
                    string.Equals(val, eadAlias, StringComparison.OrdinalIgnoreCase);

                var target = intent["target"];
                var semLoc = target?["semantic_locator"];

                /* value 字段：只有当 value == alias 时才覆盖（如 click text 场景）
                 * LLM 可能把 value 放在 intent.value / target.value / target.semantic_locator.value
                 * 三个位置都要检查，避免漏覆盖 */
                if (ShouldOverride((string)intent["value"]))
                {
                    intent["value"] = eadActual;
                    injected = true;
                }
                if (target != null && ShouldOverride((string)target["value"]))
                {
                    target["value"] = eadActual;
                    injected = true;
                }
                if (semLoc != null && ShouldOverride((string)semLoc["value"]))
                {
                    semLoc["value"] = eadActual;
                    injected = true;
                }

                /* label 字段：只有当 label == alias 时才覆盖（同上三个位置） */
                if (ShouldOverride((string)intent["label"]))
                {
                    intent["label"] = eadActual;
                    injected = true;
                }
                if (target != null && ShouldOverride((string)target["label"]))
                {
                    target["label"] = eadActual;
                    injected = true;
                }
                if (semLoc != null && ShouldOverride((string)semLoc["label"]))
                {
                    semLoc["label"] = eadActual;
                    injected = true;
                }

                if (injected)
                {
                    arguments["intent"] = intent.ToString(Formatting.None);
                    LogHelper.Info(
                        $"[EAD-PostRoute-Inject] Guarded EAD override | " +
                        $"stepAction=\"{step.Action}\" | alias=\"{eadAlias}\" | actualLabel=\"{eadActual}\"");
                }
                else
                {
                    LogHelper.Info(
                        $"[EAD-PostRoute-Inject] Skipped (no alias-matching field) | " +
                        $"stepAction=\"{step.Action}\" | alias=\"{eadAlias}\" | actualLabel=\"{eadActual}\"");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[EAD-PostRoute-Inject] Failed to inject EAD override: {ex.Message}");
            }
        }

        /// <summary>
        /// P-DeleteRowAutoLink: Auto-inject StepVariables (step_N values) as
        /// row_match_values for delete/remove actions on table context.
        ///
        /// Scenario: Step 4-6 create a row with values (AD1, test, 100).
        /// Step 11 "Click 'Delete Combination' button" should target THAT specific
        /// row, not just the first matching button on the page. Without this
        /// injection, the template's _locate_shadcn_button returns the first
        /// matching button → wrong row deleted.
        ///
        /// P-StepVarActionMeta enhancement: Only collect values from INPUT-CLASS
        /// steps (fill/select/input/enter/choose/type). This excludes noise from
        /// click steps (toast text), verify steps (captured status), navigate, etc.
        /// Uses _caseContext.StepVariableActions to determine action type per step.
        /// Fallback: if StepVariableActions is empty (old data), use all step_N values.
        ///
        /// Logic:
        ///   - Trigger: step.Action contains "delete" or "remove" (case-insensitive)
        ///   - Collects step_N values from _caseContext.StepVariables
        ///     WHERE action type is input-class (fill/select/input/enter/choose/type)
        ///   - Injects as target.semantic_locator.row_match_values (JArray)
        ///   - MCP template _locate_button_in_row uses this to locate the row
        ///     containing all values, then finds the button inside.
        /// </summary>
        private void InjectRowMatchValuesForDelete(Dictionary<string, object> arguments, TestStep step)
        {
            // Wave 3 Task 9: delegated to CrossStepStateCoordinator (behavior preserved).
            CrossStepStateCoordinator.InjectRowMatchValuesForDelete(_caseContext, arguments, step);
        }

        /* ── Task 2: IntentHint Direct Execution Path ──
         * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 2
         *
         * When IntentHint from DB has all required fields (action + target_type +
         * context + label), build MCP args directly from IntentHint and call
         * structured_intent_executor WITHOUT invoking LLM Router.
         *
         * This eliminates the redundant LLM routing call that just re-generates
         * the same IntentHint already stored in DB (see spec §0.3-0.4 for proof:
         * the LLM path's output is immediately overwritten by Inject*FromHint
         * calls at L3677-L3717, so the LLM's contribution is effectively zero).
         *
         * Reuses the 9 existing Inject*FromHint functions to enrich the args
         * with the same IntentHint fields the LLM path injects post-route.
         *
         * Priority chain: FastPath → IntentHintDirect → LLM Fallback
         *   - FastPath miss → try IntentHintDirect (this method)
         *   - IntentHintDirect success → skip LLM (scriptBase64 populated)
         *   - IntentHintDirect fail/missing-field → fall back to LLM routing
         *
         * Marked internal for testability (InternalsVisibleTo YiSha.BusinessTest). */

        /// <summary>
        /// Result of ExecuteViaIntentHintDirectAsync. Null return signals
        /// "could not execute via IntentHint direct — fall back to LLM".
        ///
        /// P-Appium-ResultContract: AppiumVerdict 非 null（"passed"/"failed"）表示
        /// platform>0 下 STRUCTURED_INTENT_TOOL 已直接执行动作并返回结构化裁决 —
        /// 调用方必须采信裁决（不下载脚本、不 execute_script、不 LLM fallback）。
        /// AppiumVerdict == null 表示 Web 语义（ScriptBase64 待下载/执行）。
        /// </summary>
        internal class IntentDirectResult
        {
            public string ScriptBase64 { get; set; }
            public string RoutedToolName { get; set; }
            public string RoutedToolArgs { get; set; }
            public string ExecutionSource { get; set; }

            /* P-Appium-ResultContract: "passed" / "failed"；null = Web 语义 */
            public string AppiumVerdict { get; set; }
            public string AppiumError { get; set; }
            public string AppiumElementId { get; set; }
            public string AppiumScreenshotB64 { get; set; }
            public string AppiumScreenshotUrl { get; set; }
            public string AppiumPageSource { get; set; }
            public JObject AppiumEvidence { get; set; }
            public string AppiumVerifiedBy { get; set; }
            public string AppiumVerificationMode { get; set; }
            public string AppiumReason { get; set; }
            public JArray AppiumActionReceipts { get; set; }
            public JArray AppiumCaseStepResults { get; set; }
        }

        /// <summary>
        /// Task 2: Build MCP args directly from DB IntentHint and call
        /// structured_intent_executor, skipping LLM Router entirely.
        ///
        /// Returns null (→ fall back to LLM) when:
        ///   - IntentHint is missing or lacks required fields
        ///     (action / target_type / context / label must all be non-empty)
        ///   - MCP tool call fails (Playwright timeout / element not found)
        ///   - Script download returns empty
        ///
        /// On success, returns IntentDirectResult with the downloaded script
        /// and tool args ready for execution.
        ///
        /// Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 2
        /// </summary>
        internal async Task<IntentDirectResult> ExecuteViaIntentHintDirectAsync(
            TestStep step, string runGuid, string stepLabel)
        {
            try
            {
                /* Step 1: Read IntentHint from DB (via ResolveStepIntentHint which
                 * applies operation corrections + inherits_label_from resolution). */
                var hint = _testPlatform == 1 ? null : ResolveStepIntentHint(step);
                if (_testPlatform != 1 && hint == null)
                {
                    LogHelper.Info(
                        $"[StepExecutor-LLM-Fallback] runGuid={runGuid}, {stepLabel}: " +
                        $"reason=missing_field (IntentHint is null)");
                    return null;
                }

                /* Step 2: Required-fields gate — action/target_type/context required.
                 * Spec §IntentHint 完整性驱动的脚本生成: when any core field is missing,
                 * mark step failed (don't error — MCP may still infer from action text).
                 *
                 * P-LabelOptional (Spec: enforce-intent-driven-execution-no-llm-redundancy):
                 * label is NOT required for IntentDirect execution. MCP structured_intent_executor
                 * can route navigate/click/select actions using action+target_type+context+value
                 * alone. Requiring label caused false failures for navigate steps where
                 * Standardize left label empty (e.g., "Select 'X' in project navigator" →
                 * action=navigate, target_type=menu_item, context=menu, label=(null)).
                 * With LLM fallback disabled per user requirement, false-missing-field
                 * failures would abort the case without retry.
                 *
                 * P-Fix-DnaBypass (B18): DNA handshake steps carry only dna_id +
                 * dna_params + fallback_ead_alias (no target_type / context / label).
                 * The DNA handshake contract: IntentHints column stores dna_id;
                 * execution layer (structured_intent_executor path 5a) queries
                 * Element DNA Registry to get actual selectors. Bypass the
                 * required-fields gate when dna_id is present — target_type/context
                 * are irrelevant for DNA path.
                 *
                 * Evidence: runGuid=0ab462a2 Step1 "Select 'Testing Coworker' in
                 * project navigator" — IntentHints had dna_id=project_selector, but
                 * required-fields gate rejected (target_type/context empty) → LLM
                 * fallback → "Select not found (label='project navigator')". */
                var hasDnaId = hint != null && !string.IsNullOrEmpty(hint.DnaId);
                if (hasDnaId)
                {
                    LogHelper.Info(
                        $"[StepExecutor-DnaPath] runGuid={runGuid}, {stepLabel}: " +
                        $"bypassing required-fields gate (dna_id='{hint.DnaId}', " +
                        $"action='{hint.Action}', target_type='{hint.TargetType ?? "(null)"}')");
                }
                /* P-Fix-CommonButtonBypass (L14-A, 2026-08-19):
                 * Cross-project fix to reduce LLM fallback trigger rate.
                 * When action=click and label matches a common button label
                 * (Search/Filter/Save/Cancel/Reset/Refresh/etc.), allow
                 * IntentDirect to proceed even if target_type or context is
                 * empty. The Python structured_intent_executor defaults
                 * context to "page" when missing, and the page executor's
                 * click handler locates buttons by label — so target_type
                 * can be defaulted to "button" safely.
                 *
                 * Without this bypass, harness-generated IntentHints for
                 * common buttons (e.g., "Click 'Search' button" with
                 * target_type="" context="") fall through to LLM fallback,
                 * increasing latency and failure rate. This is especially
                 * common for SPA data-refresh buttons (Search/Filter/Reload)
                 * which are the same buttons that triggered L14-C
                 * NO_REFRESH false failures.
                 *
                 * Cross-project: the label set includes both English and
                 * Chinese common button labels, covering all web apps. */
                else if (hint != null && IsCommonButtonLabel(hint.Action, hint.Label)
                    && (string.IsNullOrEmpty(hint.TargetType)
                        || string.IsNullOrEmpty(hint.Context)))
                {
                    LogHelper.Info(
                        $"[StepExecutor-CommonButtonBypass] runGuid={runGuid}, {stepLabel}: " +
                        $"bypassing required-fields gate (common button label='{hint.Label}', " +
                        $"action='{hint.Action}', target_type='{hint.TargetType ?? "(null)"}', " +
                        $"context='{hint.Context ?? "(null)"}') → will default in MCP");
                }
                else if (hint != null && (string.IsNullOrEmpty(hint.Action)
                    || string.IsNullOrEmpty(hint.TargetType)
                    || string.IsNullOrEmpty(hint.Context)))
                {
                    LogHelper.Info(
                        $"[StepExecutor-LLM-Fallback] runGuid={runGuid}, {stepLabel}: " +
                        $"reason=missing_field (action={hint.Action ?? "(null)"}, " +
                        $"target_type={hint.TargetType ?? "(null)"}, " +
                        $"context={hint.Context ?? "(null)"}, " +
                        $"label={hint.Label ?? "(null)"})");
                    return null;
                }

                /* Step 3: Build MCP args from IntentHint JSON (same format as
                 * FastPath L3520-L3523 and LLM route L3720-L3722). */
                var hintJson = GetIntentHintJson(step);
                if (string.IsNullOrEmpty(hintJson))
                {
                    LogHelper.Info(
                        $"[StepExecutor-LLM-Fallback] runGuid={runGuid}, {stepLabel}: " +
                        $"reason=missing_field (GetIntentHintJson returned null)");
                    return null;
                }

                /* P-Fix-CommonButtonEnrich (L14-A): when the common-button
                 * bypass was triggered (label matches, target_type/context
                 * empty), enrich the hintJson with defaulted fields so the
                 * Python structured_intent_executor receives a complete
                 * intent. Without this, the Python side sees target_type=""
                 * and context="" → page executor can't dispatch correctly. */
                if (_testPlatform != 1 && hasDnaId == false
                    && IsCommonButtonLabel(hint.Action, hint.Label)
                    && (string.IsNullOrEmpty(hint.TargetType)
                        || string.IsNullOrEmpty(hint.Context)))
                {
                    hintJson = EnrichHintJsonForCommonButton(hintJson, hint.Label);
                }

                /* P-Appium-PlatformRoute: platform>0 → inject numeric platform into
                 * intent JSON (Python routes to Appium); 0 → unchanged (web byte-identical).
                 * P-Role-DeviceRoute: 叠加 device_profile 注入（两函数均幂等，顺序无影响）。 */
                var args = new Dictionary<string, object>
                {
                    { "intent", InjectDeviceProfileIntoIntentJson(
                        InjectPlatformIntoIntentJson(hintJson, _testPlatform),
                        _testPlatform, _deviceProfileBase64) }
                };

                /* Step 4: Apply the same 9 Inject*FromHint functions used by the
                 * LLM path (L3677-L3717) to enrich args with IntentHint fields
                 * the LLM path would inject post-route. This ensures IntentHint
                 * direct path produces args equivalent to LLM route output. */
                if (_testPlatform != 1)
                {
                    InjectWaitNavigationFromHint(args, step);
                    InjectDropdownTargetType(args, step);
                    InjectRadioTargetType(args, step);
                    InjectFieldIndexFromStepAction(args, step);
                    InjectRecordedLocatorFromHint(args, step);
                    InjectRowMatchValuesForDelete(args, step);
                    InjectEadAliasOverride(args, step);
                    InjectDnaFieldsFromHint(args, step);
                    InjectPositionalDescriptorFromHint(args, step);
                }

                /* Step 5: Call MCP structured_intent_executor directly (no LLM). */
                if (_testPlatform == 1)
                    await WriteCopilotProgressAsync(runGuid, step.StepNo, "handoff_started", "Running");
                var toolResult = await _mcpService.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL, args);

                if (!toolResult.IsSuccess)
                {
                    if (_testPlatform == 1)
                        await WriteCopilotProgressAsync(runGuid, step.StepNo, "handoff_error", "Failed");
                    LogHelper.Info(
                        $"[StepExecutor-LLM-Fallback] runGuid={runGuid}, {stepLabel}: " +
                        $"reason=intent_direct_failed (MCP tool error: {toolResult.ErrorMessage})");
                    /* P-Appium-ResultContract: 传输层错误（HTTP/超时/网络）— 动作可能
                     * 未执行。保持返回 null，允许恰好一次 fallback 重试（文档化语义：
                     * transport error → 单次重试预算内）。业务失败裁决不走此路径。 */
                    if (_testPlatform > 0)
                        return new IntentDirectResult
                        {
                            RoutedToolName = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                            RoutedToolArgs = args["intent"]?.ToString(),
                            ExecutionSource = "appium",
                            AppiumVerdict = "failed",
                            AppiumError = "Appium MCP outcome unknown; action will not be replayed: "
                                + toolResult.ErrorMessage
                        };
                    return null;
                }

                /* P-Appium-ResultContract (spec fix-appium-runtime-result-contract
                 * Task 2.2): platform>0 → STRUCTURED_INTENT_TOOL 已直接执行动作并返回
                 * 结构化裁决 {"success","element_id","error","failure_artifacts"}（无脚
                 * 本文件）。直接采信裁决：不下载脚本、不 execute_script、不触发 LLM
                 * fallback（第二次执行型调用会在设备上重复执行动作）。
                 * 两种裁决形态都必须返回非 null；仅上方传输错误返回 null。
                 * Web (=0) 走下方原路径，字节不变。 */
                if (_testPlatform > 0)
                {
                    var appiumArgs = args["intent"]?.ToString() ?? hintJson;
                    if (!AppiumIntentExecutionResult.TryParse(toolResult.Content, out var appiumResult))
                    {
                        /* 畸形 JSON / 缺 success 键 → 契约违约。动作可能已执行，因此
                         * 终局失败（返回 failed 裁决而非 null — null 会触发 LLM
                         * fallback 造成二次执行）。 */
                        LogHelper.Warn(
                            $"[StepExecutor-AppiumVerdict] runGuid={runGuid}, {stepLabel}: " +
                            $"appium result contract violation (invalid verdict or completion metadata), " +
                            $"content={TruncateString(toolResult.Content ?? "", 200)} — terminal fail (no retry)");
                        return new IntentDirectResult
                        {
                            RoutedToolName = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                            RoutedToolArgs = appiumArgs,
                            ExecutionSource = "appium",
                            AppiumVerdict = "failed",
                            AppiumError = "appium intent result contract violation: " +
                                TruncateString(toolResult.Content ?? "", 200)
                        };
                    }

                    LogHelper.Info(
                        $"[StepExecutor-AppiumVerdict] runGuid={runGuid}, {stepLabel}: " +
                        $"verdict={(appiumResult.Success ? "passed" : "failed")}" +
                        (appiumResult.Success
                            ? $", element_id={appiumResult.ElementId ?? "(none)"}"
                            : $", error={TruncateString(appiumResult.Error ?? "", 200)}"));

                    return new IntentDirectResult
                    {
                        RoutedToolName = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                        RoutedToolArgs = appiumArgs,
                        ExecutionSource = "appium",
                        AppiumVerdict = appiumResult.Success ? "passed" : "failed",
                        AppiumError = appiumResult.Error,
                        AppiumElementId = appiumResult.ElementId,
                        AppiumScreenshotB64 = appiumResult.ScreenshotB64,
                        AppiumScreenshotUrl = appiumResult.ScreenshotUrl,
                        AppiumPageSource = appiumResult.PageSource,
                        AppiumEvidence = appiumResult.Evidence,
                        AppiumVerifiedBy = appiumResult.VerifiedBy,
                        AppiumVerificationMode = appiumResult.VerificationMode,
                        AppiumReason = appiumResult.Reason,
                        AppiumActionReceipts = appiumResult.ActionReceipts,
                        AppiumCaseStepResults = appiumResult.CaseStepResults
                    };
                }

                var scriptBase64 = await DownloadScriptFromToolResult(toolResult.Content);
                if (string.IsNullOrEmpty(scriptBase64))
                {
                    LogHelper.Info(
                        $"[StepExecutor-LLM-Fallback] runGuid={runGuid}, {stepLabel}: " +
                        $"reason=intent_direct_failed (script download empty)");
                    return null;
                }

                /* Success — return the script and metadata for execution. */
                var routedToolArgs = args["intent"]?.ToString() ?? hintJson;
                LogHelper.Info(
                    $"[StepExecutor-IntentDirect] runGuid={runGuid}, {stepLabel}: " +
                    $"intent_source=db, action={hint.Action}, context={hint.Context}, result=passed");

                return new IntentDirectResult
                {
                    ScriptBase64 = scriptBase64,
                    RoutedToolName = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    RoutedToolArgs = routedToolArgs,
                    ExecutionSource = "intent_direct"
                };
            }
            catch (OperationCanceledException)
            {
                throw;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[StepExecutor-LLM-Fallback] runGuid={runGuid}, {stepLabel}: " +
                    $"reason=intent_direct_failed (exception: {ex.Message})");
                if (_testPlatform > 0)
                    return new IntentDirectResult
                    {
                        RoutedToolName = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                        ExecutionSource = "appium",
                        AppiumVerdict = "failed",
                        AppiumError = "Appium MCP outcome unknown; action will not be replayed: "
                            + ex.Message
                    };
                return null;
            }
        }

        /* P-Fix-CommonButtonBypass (L14-A, 2026-08-19):
         * Cross-project set of common button labels that are safe to
         * default target_type=button + context=page when IntentHint
         * lacks these fields. These are universal action buttons found
         * in virtually all web apps (CRUD, search, navigation).
         *
         * Includes both English and Chinese labels for cross-project
         * coverage. Matching is case-insensitive, trimmed.
         *
         * NOT included: labels that are context-dependent (e.g., "Yes",
         * "No" — these could be modal buttons or form toggles, so
         * defaulting context=page might be wrong). Only truly universal
         * page-level action buttons are included. */
        private static readonly HashSet<string> _commonButtonLabels =
            new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            {
                // English — CRUD actions
                "Save", "Cancel", "Delete", "Edit", "Add", "New", "Create",
                "Update", "Remove", "View", "Detail", "Details",
                // English — search/filter
                "Search", "Filter", "Query", "Reset", "Clear", "Refresh",
                "Reload", "Sort",
                // English — navigation
                "Submit", "Close", "Back", "Next", "Previous", "Prev",
                "OK", "Apply", "Confirm", "Return", "Done", "Finish",
                // English — data operations
                "Export", "Import", "Download", "Upload", "Print",
                "Copy", "Duplicate", "Clone",
            };

        /// <summary>
        /// P-Fix-CommonButtonBypass (L14-A): Check if the action+label
        /// combination is a common button click that can bypass the
        /// required-fields gate. Returns true only when:
        ///   - action is "click" (case-insensitive)
        ///   - label matches a known common button label (case-insensitive)
        /// Cross-project: works for all web apps with standard action buttons.
        /// </summary>
        internal static bool IsCommonButtonLabel(string action, string label)
        {
            if (string.IsNullOrWhiteSpace(action)
                || string.IsNullOrWhiteSpace(label))
                return false;

            // Only "click" action qualifies — fill/select/verify have
            // different target_type expectations.
            if (!string.Equals(action.Trim(), "click", StringComparison.OrdinalIgnoreCase))
                return false;

            var trimmedLabel = label.Trim();
            // Exact match against the common label set (case-insensitive
            // via the HashSet's StringComparer).
            return _commonButtonLabels.Contains(trimmedLabel);
        }

        /// <summary>
        /// P-Fix-CommonButtonEnrich (L14-A): Enrich the hintJson with
        /// defaulted target_type=button and context=page when the
        /// common-button bypass is triggered. This ensures the Python
        /// structured_intent_executor receives a complete intent JSON
        /// and can dispatch correctly to the page executor's click handler.
        ///
        /// Only adds fields that are missing/empty — does NOT overwrite
        /// existing values (e.g., if context=form already set, keeps it).
        /// </summary>
        internal static string EnrichHintJsonForCommonButton(string hintJson, string label)
        {
            try
            {
                var parsed = JObject.Parse(hintJson);

                // Default target_type → "button" if missing/empty
                var targetType = parsed["target_type"]?.ToString();
                if (string.IsNullOrWhiteSpace(targetType))
                {
                    parsed["target_type"] = "button";
                }

                // Also handle nested target.type
                var target = parsed["target"] as JObject;
                if (target != null)
                {
                    var nestedType = target["type"]?.ToString();
                    if (string.IsNullOrWhiteSpace(nestedType))
                    {
                        target["type"] = "button";
                        parsed["target"] = target;
                    }
                }

                // Default context → "page" if missing/empty
                var context = parsed["context"]?.ToString();
                if (string.IsNullOrWhiteSpace(context))
                {
                    parsed["context"] = "page";
                }

                // Also handle nested semantic_locator.context
                var targetObj = parsed["target"] as JObject;
                if (targetObj != null)
                {
                    var semLoc = targetObj["semantic_locator"] as JObject;
                    if (semLoc != null)
                    {
                        var nestedContext = semLoc["context"]?.ToString();
                        if (string.IsNullOrWhiteSpace(nestedContext))
                        {
                            semLoc["context"] = "page";
                            targetObj["semantic_locator"] = semLoc;
                            parsed["target"] = targetObj;
                        }
                    }
                }

                var enriched = parsed.ToString(Formatting.None);
                LogHelper.Info(
                    $"[StepExecutor-CommonButtonEnrich] label='{label}': " +
                    $"enriched hintJson with defaulted target_type/context");
                return enriched;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[StepExecutor-CommonButtonEnrich] label='{label}': " +
                    $"failed to enrich hintJson ({ex.Message}) — using original");
                return hintJson;
            }
        }

        /// <summary>
        /// P-Fix-LlmProjectInjection (L14-B): Inject the project field into
        /// the LLM-routed intent JSON. This ensures the Python side can:
        ///   1. Load the correct semantic_snapshot for the project
        ///   2. Detect the project in extract_project_from_script() and
        ///      inject the correct helper_bundle namespace
        ///
        /// Only adds the project field if it's missing or empty — does NOT
        /// overwrite an existing valid project value (e.g., if the LLM
        /// happened to include the correct project).
        ///
        /// Cross-project: the project value comes from ResolveProjectKey
        /// which resolves the project name from the test case's ProjectId.
        /// </summary>
        internal static string InjectProjectIntoIntentJson(string intentJson, string project)
        {
            if (string.IsNullOrEmpty(intentJson) || string.IsNullOrEmpty(project))
                return intentJson;

            try
            {
                var parsed = JObject.Parse(intentJson);
                var existingProject = parsed["project"]?.ToString();
                if (string.IsNullOrWhiteSpace(existingProject))
                {
                    parsed["project"] = project;
                    return parsed.ToString(Formatting.None);
                }
                // Project already present and non-empty — keep it
                return intentJson;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[StepExecutor-LlmProjectInject] failed to parse intent JSON " +
                    $"for project injection ({ex.Message}) — using original");
                return intentJson;
            }
        }

        /// <summary>
        /// P-Appium-PlatformRoute: inject the numeric "platform" field into the
        /// intent JSON sent to the Python MCP server. Python routes on
        /// parsed.get("platform", 0): 0=Web/Playwright, 1=Android/Appium,
        /// 2=iOS/Appium. Mirrors InjectProjectIntoIntentJson: only adds the
        /// field when missing — never overrides an existing value.
        ///
        /// Web behavior is byte-identical: testPlatform &lt;= 0 returns the input
        /// unchanged (no "platform" key added), so platform=0 cases send the
        /// exact same JSON as before this change.
        /// </summary>
        internal static string InjectPlatformIntoIntentJson(string intentJson, int testPlatform)
        {
            if (testPlatform <= 0)
                return intentJson;

            try
            {
                var parsed = JObject.Parse(intentJson);
                if (parsed["platform"] == null)
                {
                    parsed["platform"] = testPlatform;
                    return parsed.ToString(Formatting.None);
                }
                // Platform already present — keep it (do not override)
                return intentJson;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[StepExecutor-PlatformInject] failed to parse intent JSON " +
                    $"for platform injection ({ex.Message}) — using original");
                return intentJson;
            }
        }

        /* P-Role-DeviceRoute: snake_case 线格式键集闭集（§4.2）——跨仓契约锁对端为
         * CMP 仓 src/appium_server/device_profile.py 的 DEVICE_PROFILE_KEYS（frozenset）。
         * 任一侧增删键即 DeviceProfileContractTests 红。 */
        internal static readonly string[] DeviceProfileWireKeys =
        {
            "server_url", "udid", "device_name",
            "platform_version", "app_package", "extra_capabilities"
        };

        /// <summary>C# 匿名对象属性名 → wire 键（§4.2 键集契约表）。值域必须与
        /// DeviceProfileWireKeys 完全一致（DeviceProfileContractTests 锁定）。</summary>
        private static readonly Dictionary<string, string> DeviceProfileWireKeyMap =
            new Dictionary<string, string>
            {
                ["serverUrl"] = "server_url",
                ["udid"] = "udid",
                ["deviceName"] = "device_name",
                ["platformVersion"] = "platform_version",
                ["appPackage"] = "app_package",
                ["extraCapabilities"] = "extra_capabilities"
            };

        /// <summary>
        /// P-Role-DeviceRoute: inject the Role 级 device routing profile into the intent
        /// JSON sent to the Python MCP server (snake_case "device_profile" dict, §4.2).
        /// Web behavior is byte-identical: testPlatform &lt;= 0 or null/empty
        /// deviceProfileBase64 returns the input unchanged (no key added).
        /// Mirrors InjectPlatformIntoIntentJson: an existing "device_profile" key is
        /// kept — never overridden (both injectors idempotent, stacking order free).
        /// Malformed payload → log + return original (graceful degrade to default chain).
        /// </summary>
        internal static string InjectDeviceProfileIntoIntentJson(
            string intentJson, int testPlatform, string deviceProfileBase64)
        {
            if (testPlatform <= 0)
                return intentJson;      // Web 永不注入（与 InjectPlatformIntoIntentJson 同守卫）
            if (string.IsNullOrWhiteSpace(deviceProfileBase64))
                return intentJson;      // 无配置零改动

            try
            {
                var parsed = JObject.Parse(intentJson);
                if (parsed["device_profile"] != null)
                    return intentJson;  // 已存在不覆盖（:2222 同款）
                // base64 JSON (camelCase) → snake_case 线格式（§4.2 契约映射，唯一映射点）
                var profile = MapToWireFormat(JObject.Parse(
                    Encoding.UTF8.GetString(Convert.FromBase64String(deviceProfileBase64))));
                parsed["device_profile"] = profile;
                return parsed.ToString(Formatting.None);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[StepExecutor-DeviceProfileInject] failed to inject device profile " +
                    $"into intent JSON ({ex.Message}) — using original");
                return intentJson;      // 解析失败回退原样（:2225-2231 同款降级）
            }
        }

        /// <summary>
        /// camelCase profile → snake_case 线格式（§4.2 唯一映射点）。键集闭集：
        /// 白名单外键丢弃（与 Python parse_device_profile 同口径），键序保持不变。
        /// </summary>
        internal static JObject MapToWireFormat(JObject camelProfile)
        {
            var wire = new JObject();
            if (camelProfile == null) return wire;
            foreach (var prop in camelProfile.Properties())
            {
                if (!DeviceProfileWireKeyMap.TryGetValue(prop.Name, out var snakeKey))
                    continue;   // 白名单外键丢弃（键集闭集，§4.2）
                wire[snakeKey] = prop.Value;
            }
            return wire;
        }

        /// <summary>
        /// LMSL 闭环：查询同 project + 同 pageKey 的 AuditDom 语义记忆。
        /// 将上次失败时采集的 DOM 快照注入 LLM 路由 prompt，
        /// 让 LLM 看到"当前页面有哪些 modal/form/table 结构"，从而正确路由 context。
        /// </summary>
        private async Task<string> BuildSemanticMemoryJsonAsync(string stepAction)
        {
            try
            {
                if (_projectId <= 0 || string.IsNullOrEmpty(stepAction)) return null;
                /* P0-CapGap: 源头统一为项目名（与 CapabilityGap/AuditDom 表 project 字段对齐） */
                var project = ResolveProjectKey(_projectId);
                var pageKey = BuildStableStepPageKey(stepAction);
                var bll = new AuditDomRecordBLL();
                var result = await bll.GetLatestAsync(project, pageKey, null);
                if (result?.Data == null || result.Data.Count == 0) return null;

                /* 取最新一条，提取关键语义摘要（避免注入完整 JSON 过长） */
                var latest = result.Data[0];
                if (string.IsNullOrEmpty(latest.SnapshotJson)) return null;

                /* 解析 SnapshotJson，提取 modal/form/table 关键信息 */
                var snapshot = JObject.Parse(latest.SnapshotJson);
                var memory = new JObject();
                memory["captured_at"] = latest.CapturedAt?.ToString("yyyy-MM-dd HH:mm") ?? "";
                memory["page_url"] = snapshot["page_info"]?["url"]?.ToString() ?? "";

                /* 提取 modal 信息（关键：让 LLM 知道页面有 modal） */
                var modals = snapshot["modals"];
                if (modals != null) memory["modals"] = modals;

                /* 提取 form 信息 */
                var forms = snapshot["forms"];
                if (forms != null) memory["forms"] = forms;

                /* 提取 table 信息 */
                var tables = snapshot["tables"];
                if (tables != null) memory["tables"] = tables;

                /* 提取可见按钮（帮助 LLM 判断按钮位置） */
                var buttons = snapshot["buttons"];
                if (buttons != null) memory["buttons"] = buttons;

                return memory.HasValues ? memory.ToString(Formatting.None) : null;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[LMSL] BuildSemanticMemoryJsonAsync failed (non-fatal): {ex.Message}");
                return null;
            }
        }

        /* GenPhase 变量契约缓存: key=testCaseId_suiteId, value=变量列表 */
        private readonly Dictionary<string, List<TestCaseVariableEntity>> _variableContractCache = new();

        /* WebAPI 基础 URL，从 appsettings.json Orchestrator:MCP:BaseUrl 读取，
         * 用于拼接 MCP 工具返回的相对路径（如 /Resource/Import/...）。
         * 不再硬编码 localhost:5001，部署时只需改配置文件即可。 */
        private readonly string _webApiBaseUrl;

        public OrchestratorStepExecutor(
            OrchestratorMcpService mcpService,
            OrchestratorOpenAiService openAiService,
            OrchestratorResultService resultService,
            ExecutionTraceBLL executionTraceBll,
            DebugInfoBLL debugBll = null,
            string webApiBaseUrl = null,
            FailureAnalysisBLL failureAnalysisBll = null)
            : this(mcpService, openAiService, resultService, executionTraceBll,
                   debugBll, webApiBaseUrl, capabilityGapBll: null, failureAnalysisBll)
        {
        }

        /// <summary>测试用：允许注入 CapabilityGapBLL / FailureAnalysisBLL mock</summary>
        internal OrchestratorStepExecutor(
            OrchestratorMcpService mcpService,
            OrchestratorOpenAiService openAiService,
            OrchestratorResultService resultService,
            ExecutionTraceBLL executionTraceBll,
            DebugInfoBLL debugBll,
            string webApiBaseUrl,
            CapabilityGapBLL capabilityGapBll,
            FailureAnalysisBLL failureAnalysisBll = null)
        {
            _mcpService = mcpService;
            _openAiService = openAiService;
            _resultService = resultService;
            _executionTraceBll = executionTraceBll;
            _debugBll = debugBll ?? new DebugInfoBLL();
            _webApiBaseUrl = webApiBaseUrl ?? "http://localhost:5001";
            _capabilityGapBll = capabilityGapBll ?? new CapabilityGapBLL();
            _failureAnalysisBll = failureAnalysisBll ?? new FailureAnalysisBLL();

            /* Wave 3 Task 9 Phase 2: RecordingCoordinatorPhase owns all recording
             * infrastructure. Injected dependencies are passed by reference; the
             * ResolveProjectKey method is passed as a delegate because it is also
             * used by Gap / FastPath / AutoHeal paths that remain in this executor. */
            _recordingPhase = new RecordingCoordinatorPhase(
                _mcpService, _resultService, _capabilityLearnedBll, ResolveProjectKey);

            _downloadClient = new HttpClient
            {
                Timeout = TimeSpan.FromSeconds(30)
            };

            /* Prefetch Layer1 路由器：通过 IToolDefinitionProvider 窄接口隔离 MCP 执行类方法
             * _mcpService 实现 IToolDefinitionProvider（显式接口实现）
             * 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md §3.2 层级 1
             *
             * Null 防御：单元测试可能传 null（如 BuildGapAuditClueTests），此时禁用 Prefetch。
             * 生产环境 DI 必须注入非 null 实例。 */
            _layer1Router = (openAiService != null && mcpService != null)
                ? new PrefetchLayer1Router(openAiService, mcpService)
                : null;
        }

        private static JArray BuildMobileCaseSteps(JObject caseContext, List<TestStep> fallbackSteps)
        {
            static Dictionary<int, string> ParseNumberedText(string text)
            {
                var parsed = new Dictionary<int, string>();
                if (string.IsNullOrWhiteSpace(text)) return parsed;
                var matches = Regex.Matches(text,
                    @"(?s)(?:^|\s)(?<no>\d+)[.)]\s*(?<body>.*?)(?=\s+\d+[.)]\s|\z)");
                foreach (Match match in matches)
                {
                    if (!int.TryParse(match.Groups["no"].Value, out var number)) continue;
                    var body = Regex.Replace(match.Groups["body"].Value, @"\s+", " ").Trim();
                    if (body.Length > 0) parsed[number] = body;
                }
                return parsed;
            }

            var instructionSteps = ParseNumberedText(caseContext?["instructions"]?.ToString());
            if (instructionSteps.Count == 0)
            {
                return new JArray((fallbackSteps ?? new List<TestStep>()).Select(s => new JObject
                {
                    ["step_no"] = s.StepNo,
                    ["step_text"] = s.Action ?? "",
                    ["expectation"] = s.Expectation ?? ""
                }));
            }

            var expectations = ParseNumberedText(caseContext?["expected_result"]?.ToString());
            var fallbackByNo = (fallbackSteps ?? new List<TestStep>()).ToDictionary(s => s.StepNo);
            return new JArray(instructionSteps.OrderBy(pair => pair.Key).Select(pair =>
            {
                fallbackByNo.TryGetValue(pair.Key, out var fallback);
                expectations.TryGetValue(pair.Key, out var expectation);
                return new JObject
                {
                    ["step_no"] = pair.Key,
                    ["step_text"] = pair.Value,
                    ["expectation"] = expectation ?? fallback?.Expectation ?? ""
                };
            }));
        }

        private static string ValidateFrozenMobileCaseSteps(JArray caseSteps)
        {
            var frozenSteps = (caseSteps ?? new JArray()).OfType<JObject>().ToList();
            var numbers = frozenSteps
                .Select(step => int.TryParse(step["step_no"]?.ToString(), out var number) ? number : 0)
                .ToList();
            if (numbers.Count == 0)
                return "No numbered case instructions could be frozen for this Copilot run.";
            if (numbers.Any(number => number <= 0))
                return "Every frozen case instruction must have a positive numeric step number.";
            if (frozenSteps.Any(step => string.IsNullOrWhiteSpace(step["step_text"]?.ToString())))
                return "Every frozen case instruction must include its step text.";
            if (numbers.Count != numbers.Distinct().Count())
                return "Frozen case instructions contain duplicate step numbers.";

            var ordered = numbers.OrderBy(number => number).ToList();
            var missing = Enumerable.Range(ordered[0], ordered[ordered.Count - 1] - ordered[0] + 1)
                .Except(ordered)
                .ToList();
            return missing.Count == 0
                ? null
                : "Frozen case instructions have missing step numbers: " + string.Join(", ", missing);
        }

        public async Task<List<StepExecutionResult>> ExecuteAllStepsAsync(
            string runGuid, List<TestStep> steps,
            string scheme, string testCase, string certificate,
            long testCaseId, long environmentId, long suiteId,
            int isMonitor, CancellationToken cancellationToken,
            ExecutionTraceBLL executionTraceBll,
            string previousFailureSummary = "",
            string previousFailurePhase = "",
            string previousFailureDetails = "",
            string previousFailedSteps = "",
            string runMode = "standard",
            long projectId = 0,
            string startUrl = null,
            string loginConfig = "",
            byte debugMode = 0,
            /* P-Appium-PlatformRoute: 0=Web/Playwright, 1=Android/Appium, 2=iOS/Appium.
               Optional default 0 keeps other callers compiling (web unchanged). */
            int testPlatform = 0,
            /* P-Role-DeviceRoute: base64(JSON camelCase) 设备路由 profile（§4.1）。
               Optional default null keeps other callers compiling（无配置 → 零注入）。 */
            string deviceProfileBase64 = null,
            JObject mobileCaseContext = null)
        {
            var phaseStart = DateTime.Now;
            var allStepResults = new List<StepExecutionResult>();
            var copilotCaseWasHandled = false;
            var copilotAuthoredStepCount = 0;
            var mobileStepHistory = new JArray();
            _mobileStepHistory.Value = mobileStepHistory;
            var fullMobileCaseContext = mobileCaseContext == null
                ? new JObject() : (JObject)mobileCaseContext.DeepClone();
            if (testPlatform > 0 && fullMobileCaseContext["case_steps"] == null)
            {
                var sourceCaseSteps = BuildMobileCaseSteps(fullMobileCaseContext, steps);
                fullMobileCaseContext["case_steps"] = sourceCaseSteps;
                fullMobileCaseContext["case_step_source"] =
                    sourceCaseSteps.Count > 0 &&
                    !string.IsNullOrWhiteSpace(fullMobileCaseContext["instructions"]?.ToString())
                        ? "numbered_test_case_instructions"
                        : "standardized_steps_fallback";
            }
            else if (fullMobileCaseContext["case_steps"] == null)
            {
                fullMobileCaseContext["case_steps"] = new JArray((steps ?? new List<TestStep>())
                    .Select(s => new JObject
                    {
                        ["step_no"] = s.StepNo,
                        ["step_text"] = s.Action ?? "",
                        ["expectation"] = s.Expectation ?? ""
                    }));
            }
            if (testPlatform == 1 && fullMobileCaseContext["case_steps_validation_error"] == null)
            {
                var validationError = ValidateFrozenMobileCaseSteps(
                    fullMobileCaseContext["case_steps"] as JArray);
                if (!string.IsNullOrWhiteSpace(validationError))
                    fullMobileCaseContext["case_steps_validation_error"] = validationError;
            }
            _mobileCaseContext.Value = fullMobileCaseContext;

            /* P-Fix-UnlockCascadeCache: set per-case AsyncLocal context so that
             * OrchestratorToolRouter.SetCache tags route cache entries with TestCaseId.
             * RouteCacheManager.ClearCacheByTestCase(testCaseId) (called by
             * BatchLockProcessor/StepLockProcessor on unlock) uses this tag to evict
             * only this case's stale routes. Cleared below before return.
             *
             * NOTE: no try/finally — if this method throws, the case has failed anyway
             * and the next case's SetCurrentTestCaseContext will overwrite the value.
             * AsyncLocal.Value is per-async-flow, so other concurrent cases are isolated. */
            OrchestratorToolRouter.SetCurrentTestCaseContext(testCaseId);

            /* P1: 缓存 projectId 供 ExecuteSingleStepAsync 的 EAD 硬覆盖使用 */
            _projectId = projectId;
            /* P-Appium-PlatformRoute: 缓存平台供 intent 注入点/StartUrl 守卫使用 */
            _testPlatform = testPlatform;
            /* P-Role-DeviceRoute: 缓存设备路由 profile 供 intent 注入点消费 */
            _deviceProfileBase64 = deviceProfileBase64;
            /* Wave 3 Task 9 Phase 2: sync projectId to RecordingCoordinatorPhase
             * for Plan-B sediment (UpsertRecordedStepsToCapabilityLearnedAsync). */
            _recordingPhase.SetProjectId(projectId);

            /* P0-A: 初始化 case 上下文，记录全部 steps 供 inherits_label_from 解析 */
            _allStepsForContext = steps ?? new List<TestStep>();
            _caseContext = new CaseExecutionContext();

            /* P0-HealRouter: 重置上一步 DOM 信号（每个 case 开始时清空） */
            _lastStepHealSignal = null;

            /* ── 流水线预生成（方案 B：Layer1 提前并行） ──
             * 步骤 N 执行时，并行启动步骤 N+1 的 Layer1 路由（纯 LLM，不碰 browser）。
             * 步骤 N+1 执行前：
             *   - 等 Layer1 完成（2s 兜底，应已完成）
             *   - Layer1 命中 → 下载脚本（0.5s，消费时碰 MCP，无并发竞争）
             *   - Layer1 miss → 调 PrefetchNextStepScriptAsync 做 Layer2（HTML + LLM）
             *
             * 性能收益：每步省 4.5-5s，12 步省 ~60s（总时长从 ~3min 降到 ~2min）
             * 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md */
            Task _prefetchTask = null;

            /* P3.2: prefetch hit rate 统计（case 级别） */
            int layer1HitCount = 0;
            int layer1MissCount = 0;
            int layer1AttemptCount = 0;

            /* P-Fix-StartUrl (harness-runtime-executability-precheck): reset browser to
             * start_url before step 1 executes. Closes the "Select 'Testing Coworker'" hole
             * where the browser was left at the previous case's URL (e.g. /runPass).
             *
             * Unconditional when start_url is non-null (spec: not gated on
             * "current url != start_url" — that comparison is racy on SPAs).
             * NULL/whitespace = legacy behavior (no reset, preserves backward compat). */
            if (!string.IsNullOrWhiteSpace(startUrl))
            {
                /* P-Appium-PlatformRoute: app cases (platform>0) have no Playwright
                 * page to goto — skip the browser navigation to the "app://..." StartUrl.
                 * No Appium session is pre-established here: the Python MCP side lazily
                 * creates it per-step when an app step executes
                 * (nl_tools_registry.py get_appium_manager/get_or_create_session).
                 * Web cases (platform=0) keep the original navigation behavior unchanged. */
                if (_testPlatform > 0)
                {
                    LogHelper.Info(
                        $"[Orchestrator-StartUrl] skipped for app platform runGuid={runGuid}, TestCaseId={testCaseId}, start_url={startUrl}");
                }
                else
                {
                try
                {
                    var navResult = await _mcpService.McpNavigateToUrlAsync(
                        runGuid, startUrl, isMonitor);
                    var previousUrl = navResult?["previous_url"]?.ToString() ?? "";
                    var currentUrl = navResult?["current_url"]?.ToString() ?? "";
                    var navStatus = navResult?["status"]?.ToString() ?? "unknown";
                    var navError = navResult?["error"]?.ToString() ?? "";
                    LogHelper.Info(
                        $"[Orchestrator-StartUrl] runGuid={runGuid}, TestCaseId={testCaseId}, " +
                        $"start_url={startUrl}, previous_url={previousUrl}, " +
                        $"current_url={currentUrl}, status={navStatus}, error={navError}");
                }
                catch (Exception startUrlEx)
                {
                    /* Don't abort the case — log and proceed. Step 1 may still succeed
                     * if the browser happened to be on the right page, or fail with a
                     * normal timeout that the existing failure loop handles. Aborting here
                     * would mask the real "Select Testing Coworker" failure mode. */
                    LogHelper.Warn(
                        $"[Orchestrator-StartUrl] runGuid={runGuid}, TestCaseId={testCaseId}, " +
                        $"start_url={startUrl}, navigation failed: {startUrlEx.Message}");
                }
                } /* P-Appium-PlatformRoute: close else (app-platform skip) */
            }

            for (int i = 0; i < steps.Count; i++)
            {
                if (cancellationToken.IsCancellationRequested) break;

                /* Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
                 * Inter-step signal check. ClosedLoopService.TryCloseLoopAsync detects step
                 * failure and sets _endRunSignal (instead of directly modifying RunStatus).
                 * The step loop checks the signal here, between steps, and breaks cleanly
                 * when set. ExecuteCaseAsync then flows into EndRunAsync which performs the
                 * atomic state transition (session release BEFORE RunStatus=Finished) +
                 * AutoLock. Remaining unexecuted steps are marked skipped.
                 *
                 * Why this is correct: the failing step has already been recorded with
                 * status="failed" by the prior iteration's ExecuteSingleStepAsync. The
                 * signal only prevents executing subsequent steps — it does NOT re-fail
                 * or double-record the failed step. EndRunAsync consumes + clears the
                 * signal after the state transition completes.
                 *
                 * isFailure is reserved for future use (e.g., deciding RunResult=Failure
                 * vs Success); currently EndRunAsync derives success from allStepResults. */
                if (ClosedLoopService.HasEndRunSignal(runGuid, out var endRunIsFailure))
                {
                    LogHelper.Info(
                        $"[StepExecutor-EndRunSignal] runGuid={runGuid}, Step{steps[i].StepNo}: " +
                        $"end-run signal detected (isFailure={endRunIsFailure}), breaking step loop. " +
                        $"{steps.Count - i} step(s) remaining will be marked skipped.");
                    for (int j = i; j < steps.Count; j++)
                    {
                        allStepResults.Add(new StepExecutionResult
                        {
                            StepNo = steps[j].StepNo,
                            Status = "skipped",
                            Reason = $"Previous step triggered end-run signal (ClosedLoop)"
                        });
                    }
                    break;
                }

                var step = steps[i];
                var nextStep = (i + 1 < steps.Count) ? steps[i + 1] : null;

                /* P-VarMemory: 解析 {{var}} 占位符 — 用前序步骤捕获的值替换。
                 * 适用所有步骤类型（verify/fill/click/select 等）。
                 * 场景：步骤3 捕获 log count → 步骤7 "Verify count equals {{step_3}}"
                 *       步骤4 select 选中 'Buy Rates' → 步骤5 "Verify dropdown shows {{last_selected}}"
                 * 仅当存在 {{}} 占位符时才创建替换副本，避免无谓分配。 */
                if (CaseExecutionContext.HasVariableReference(step.Action)
                    || CaseExecutionContext.HasVariableReference(step.Expectation)
                    || CaseExecutionContext.HasVariableReference(step.IntentHint))
                {
                    step = new TestStep
                    {
                        StepNo = step.StepNo,
                        Action = _caseContext.ResolveVariables(step.Action),
                        Expectation = _caseContext.ResolveVariables(step.Expectation),
                        IntentHint = _caseContext.ResolveVariables(step.IntentHint),
                        LockedStepScript = step.LockedStepScript,
                        McpToolCallName = step.McpToolCallName,
                        UseMcpToolCall = step.UseMcpToolCall,
                        McpToolCallInput = step.McpToolCallInput
                    };
                    LogHelper.Info(
                        $"[StepExecutor-VarMemory] runGuid={runGuid}, Step{step.StepNo}: " +
                        $"resolved variables | action='{step.Action}' | expectation='{step.Expectation}'");
                }

                /* ── v3.0: 用户主动暂停检查 ──
                 * 在每个 step 边界检查 _pauseRequested。若为 true：
                 *   1. 清除 _pauseRequested（避免重复触发）
                 *   2. 进入 Recording 状态（与失败触发流程一致）
                 *   3. WaitAsync 阻塞等待前端"完成录制"
                 *   4. 收到信号 → InsertRange 录制步骤 → continue（跳过当前 step，从录制步骤后继续）
                 *   5. 超时 → 走 fail 逻辑（标记后续 skipped）
                 *
                 * 暂停 + 失败同时发生时优先处理失败（失败在下方 if (result.Status == "failed") 分支处理）。
                 * Spec: interactive-case-recorder/spec.md §4 User Pause Action / §5 MODIFIED Requirements
                 *
                 * Wave 3 Task 9 Phase 2: recording logic Moved to RecordingCoordinatorPhase.cs.
                 * The phase returns ShortCircuit + RecordingDecision when it took action;
                 * the executor inspects the decision to insert recorded steps or mark
                 * remaining steps as skipped. */
                var pausePhaseResult = await _recordingPhase.ProcessAsync(new StepPhaseContext
                {
                    PhaseKind = StepPhaseKind.PauseCheck,
                    RunGuid = runGuid,
                    StepNo = step.StepNo,
                    CancellationToken = cancellationToken
                });
                if (pausePhaseResult.Outcome == PhaseOutcome.ShortCircuit
                    && pausePhaseResult.Data is RecordingDecision pauseDecision
                    && pauseDecision.Handled)
                {
                    if (pauseDecision.Completed)
                    {
                        steps.InsertRange(i + 1, pauseDecision.RecordedSteps);
                        // Task 5 (改动 4): Do NOT auto-continue to execute the next step. Recorded steps
                        // are persisted to TestStepComplete by the frontend; the user reviews screenshots,
                        // edits intent nouns, then clicks Run From Start to re-enter the step loop.
                        break;
                    }
                    // 超时 → 走 fail 逻辑（下方 result.Status == "failed" 不触发，因为 step 未执行）
                    allStepResults.Add(new StepExecutionResult
                    {
                        StepNo = step.StepNo,
                        Status = "failed",
                        Reason = pauseDecision.TimeoutReason
                    });
                    foreach (var remaining in steps.SkipWhile(s => s.StepNo != step.StepNo).Skip(1))
                    {
                        allStepResults.Add(new StepExecutionResult
                        {
                            StepNo = remaining.StepNo,
                            Status = "skipped",
                            Reason = $"Previous step {step.StepNo} recording timed out"
                        });
                    }
                    break;
                }

                /* ── 消费 Layer1 预取结果（Step N+1 执行前） ──
                 * Task 3: Layer1 现在走 IntentHint 预构造（不调 LLM），即时返回，
                 * 等待窗口从 2s 降到 100ms（防御性兜底，正常情况 < 1ms 完成）。
                 * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 3 */
                if (_layer1Task != null && !_layer1Task.IsCompleted)
                {
                    try
                    {
                        var waitTask = Task.Delay(100, cancellationToken);
                        var completedTask = await Task.WhenAny(_layer1Task, waitTask);
                        if (completedTask == _layer1Task)
                        {
                            LogHelper.Info(
                                $"[PrefetchLayer1] runGuid={runGuid}, Step{step.StepNo}: layer1 task completed before step execution");
                        }
                        else
                        {
                            LogHelper.Info(
                                $"[PrefetchLayer1] runGuid={runGuid}, Step{step.StepNo}: layer1 wait timeout (100ms), proceeding with normal generation");
                        }
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Warn(
                            $"[PrefetchLayer1] runGuid={runGuid}, Step{step.StepNo}: wait layer1 failed: {ex.Message}");
                    }
                }

                /* 消费 Layer1 结果：如果命中，下载脚本到 _prefetched* 字段 */
                /* P-Appium-NoPrefetch: 防御性消费守卫 — 启动路径已对 App 关闭，此处
                 * 双保险阻止任何残留 Layer1 结果为 App 用例触发执行型 MCP 调用。 */
                if (!AppiumExecutionGuards.ShouldSkipLayer1Prefetch(_testPlatform)
                    && _prefetchedLayer1Result != null
                    && _prefetchedLayer1Result.StepNo == step.StepNo)
                {
                    layer1AttemptCount++;
                    if (_prefetchedLayer1Result.IsHit)
                    {
                        try
                        {
                            /* Task 3: Layer1 现在返回 IntentHint 预构造的 args（{ "intent": hintJson }），
                             * 不再是 LLM 路由输出。为保持与 LLM 路径输出等价（L4133-L4158 在 LLM
                             * 路由后应用 9 个 Inject*FromHint），消费时需要应用相同的 9 个注入函数。
                             * 这与 Task 2 的 ExecuteViaIntentHintDirectAsync L1733-L1741 完全一致，
                             * 确保 Layer1 预取路径和 IntentDirect 主路径产出等价的 args。
                             * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 3 */
                            var layer1Args = _prefetchedLayer1Result.ToolArgs;
                            if (_prefetchedLayer1Result.ToolName == OrchestratorToolRouter.STRUCTURED_INTENT_TOOL
                                && layer1Args != null)
                            {
                                InjectWaitNavigationFromHint(layer1Args, step);
                                InjectDropdownTargetType(layer1Args, step);
                                InjectRadioTargetType(layer1Args, step);
                                InjectFieldIndexFromStepAction(layer1Args, step);
                                InjectRecordedLocatorFromHint(layer1Args, step);
                                InjectRowMatchValuesForDelete(layer1Args, step);
                                InjectEadAliasOverride(layer1Args, step);
                                InjectDnaFieldsFromHint(layer1Args, step);
                                InjectPositionalDescriptorFromHint(layer1Args, step);
                            }
                            var toolResult = await _mcpService.CallOneFormaToolAsync(
                                _prefetchedLayer1Result.ToolName, layer1Args);

                            if (toolResult.IsSuccess)
                            {
                                var scriptBase64 = await DownloadScriptFromToolResult(toolResult.Content);
                                if (!string.IsNullOrEmpty(scriptBase64))
                                {
                                    _prefetchedScriptBase64 = scriptBase64;
                                    _prefetchedExecutionSource = $"prefetch_mcp:{_prefetchedLayer1Result.ToolName}";
                                    _prefetchedRoutedToolName = _prefetchedLayer1Result.ToolName;
                                    /* Serialize the Inject*FromHint-enriched layer1Args (not the
                                     * original _prefetchedLayer1Result.ToolArgs) so retry path also
                                     * carries dna_id / recorded_locator / row_match_values etc. */
                                    _prefetchedRoutedToolArgs = layer1Args != null
                                        ? JsonConvert.SerializeObject(layer1Args) : "";
                                    _prefetchedStepNo = step.StepNo;

                                    layer1HitCount++;
                                    LogHelper.Info(
                                        $"[PrefetchLayer1] runGuid={runGuid}, Step{step.StepNo}: " +
                                        $"consumed layer1 hit, tool={_prefetchedLayer1Result.ToolName}");
                                }
                                else
                                {
                                    layer1MissCount++;
                                    LogHelper.Info(
                                        $"[PrefetchLayer1] runGuid={runGuid}, Step{step.StepNo}: layer1 hit but download empty, miss");
                                }
                            }
                            else
                            {
                                layer1MissCount++;
                                LogHelper.Info(
                                    $"[PrefetchLayer1] runGuid={runGuid}, Step{step.StepNo}: layer1 hit but tool call failed, miss");
                            }
                        }
                        catch (Exception consumeEx)
                        {
                            layer1MissCount++;
                            LogHelper.Warn(
                                $"[PrefetchLayer1] runGuid={runGuid}, Step{step.StepNo}: " +
                                $"consume layer1 hit failed: {consumeEx.Message}");
                        }
                    }
                    else
                    {
                        layer1MissCount++;
                        LogHelper.Info(
                            $"[PrefetchLayer1] runGuid={runGuid}, Step{step.StepNo}: layer1 miss (IntentHint missing or incomplete)");
                    }
                }

                /* Layer1 miss + 没有 prefetched 脚本 → 调原 PrefetchNextStepScriptAsync 做 Layer2
                 * （内部会重做 Layer1 路由，但缓存命中所以快；Layer2 是 HTML + LLM 生成）
                 * 等 5s 兜底（原逻辑，Layer2 可能需要 HTML 下载 + LLM 生成） */
                if (_prefetchedStepNo != step.StepNo
                    && _prefetchTask != null
                    && !_prefetchTask.IsCompleted)
                {
                    try
                    {
                        var waitTask = Task.Delay(5000, cancellationToken);
                        var completedTask = await Task.WhenAny(_prefetchTask, waitTask);
                        if (completedTask == _prefetchTask)
                        {
                            LogHelper.Info(
                                $"[Prefetch] runGuid={runGuid}, Step{step.StepNo}: layer2 prefetch task completed");
                        }
                        else
                        {
                            LogHelper.Info(
                                $"[Prefetch] runGuid={runGuid}, Step{step.StepNo}: layer2 wait timeout (5s), proceeding with normal generation");
                        }
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Warn(
                            $"[Prefetch] runGuid={runGuid}, Step{step.StepNo}: wait layer2 failed: {ex.Message}");
                    }
                }

                /* ── Step 级超时保护（Spec: step-timeout-and-closed-loop-linkage Task 1）──
                 * 用 Task.WhenAny 包裹 ExecuteSingleStepAsync，超时后构造 failed result，
                 * 复用现有下方 failed 分支（含 recording 检查 → EnterRecordingAndWaitAsync）。
                 * 录制模式超时放宽到 35min（2min step + 30min recording wait）。
                 * 注意：超时后原 stepTask 仍在后台运行（MCP 调用可能最终完成），但其结果被忽略。 */
                /* P5-AdaptiveStepTimeout: Resolve per-step-type timeout instead of the
                 * blanket 120s. Prefers intent_hint.action (structured, emitted by the
                 * LLM standardizer) over step.Action (NL text) because the verb is more
                 * reliable. Recording mode always uses the 2100s "recording" budget.
                 * Spec: harness-pipeline-gap-closure Phase P5. */
                string stepActionForTimeout = !string.IsNullOrEmpty(step.ParsedIntentHint?.Action)
                    ? step.ParsedIntentHint.Action
                    : step.Action;
                _currentStepTimeoutSeconds = _recordingPhase.IsEnabled
                    ? ResolveStepTimeout(stepActionForTimeout, isRecording: true)
                    : (_testPlatform == 1
                        ? (i == 0 ? ResolveMobileCopilotCaseTimeout() : ResolveMobileCopilotStepTimeout())
                        : ResolveStepTimeout(stepActionForTimeout));
                var stepTimeout = TimeSpan.FromSeconds(_currentStepTimeoutSeconds);

                LogHelper.Info(
                    $"[StepTimeout] runGuid={runGuid}, Step{step.StepNo}: " +
                    $"action='{stepActionForTimeout}', recording={_recordingPhase.IsEnabled}, " +
                    $"timeout={_currentStepTimeoutSeconds:F0}s");

                /* P3-TimeoutAwareRetry: _currentStepTimeoutSeconds (set above) is consumed
                 * by the retry block inside ExecuteSingleStepAsync to compute remainingSeconds =
                 * _currentStepTimeoutSeconds - elapsed. Handles both adaptive normal timeouts
                 * and the 2100s recording budget. */

                /* P-Fix-SessionTimeoutCancel: use a linked CancellationTokenSource so that
                 * when the step times out, we can explicitly Cancel() the stepTask.
                 *
                 * Root cause (runGuid=5766ee2a / bc221788 Step2 timeout 2026-08-10):
                 * Previously, Task.WhenAny(stepTask, timeoutTask) detected the timeout
                 * but the original stepTask kept running in the background — its MCP
                 * execute_script call was still holding session.page on the Python side.
                 * When the next step called execute_script, it hit the same session.page
                 * concurrently → "Session does not exist" / "Page is closed".
                 *
                 * Fix: create a linked CTS, pass its token to ExecuteSingleStepAsync.
                 * On timeout, Cancel() the CTS so the HTTP request is aborted, the MCP
                 * tool call throws OperationCanceledException, and the Python-side
                 * execute_script coroutine gets cancelled (FastAPI propagates the cancel).
                 * Then await stepTask briefly to observe the cancellation exception. */
                StepExecutionResult result;
                using (var stepCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken))
                {
                var stepTask = ExecuteSingleStepAsync(runGuid, step,
                    scheme, testCase, certificate,
                    testCaseId, environmentId, suiteId,
                    isMonitor, stepCts.Token, executionTraceBll,
                    previousFailureSummary, previousFailurePhase,
                    previousFailureDetails, previousFailedSteps,
                    runMode, startUrl);
                var stepTimedOut = false;
                if (_testPlatform != 1)
                {
                    var timeoutTask = Task.Delay(stepTimeout);
                    stepTimedOut = await Task.WhenAny(stepTask, timeoutTask) == timeoutTask
                        && !stepTask.IsCompleted;
                }

                /* Android is one Copilot-owned case conversation, not a runner-owned
                 * single step. Do not let the runner's per-step timer cancel the MCP
                 * request while Copilot is still acting through its observe/act loop.
                 * The MCP case deadline and explicit run cancellation remain active. */
                if (stepTimedOut)
                {
                    // 超时：构造 failed result，走现有 failed 分支（recording 检查会自动触发 Recording 状态）
                    LogHelper.Warn(
                        $"[StepExecutor-Timeout] runGuid={runGuid}, Step{step.StepNo} timed out after {stepTimeout.TotalSeconds}s");

                    /* P-Fix-SessionTimeoutCancel: explicitly cancel the stepTask so the
                     * background MCP call is aborted and session.page is released. Without
                     * this, the next step's execute_script races with the stale task and
                     * gets "Session does not exist" / "Page is closed". */
                    try
                    {
                        stepCts.Cancel();
                        /* Await the cancelled task briefly (≤5s) to observe the
                         * OperationCanceledException and prevent it from becoming an
                         * unobserved exception. The task should fail fast once cancelled. */
                        var swallowTask = Task.WhenAny(stepTask, Task.Delay(TimeSpan.FromSeconds(5)));
                        await swallowTask;
                        if (stepTask.IsCompleted)
                        {
                            try { await stepTask; }
                            catch (OperationCanceledException) { /* expected — step was cancelled */ }
                            catch (Exception bgEx)
                            {
                                LogHelper.Warn(
                                    $"[StepExecutor-Timeout] runGuid={runGuid}, Step{step.StepNo} " +
                                    $"background task completed with error (non-fatal): {bgEx.Message}");
                            }
                        }
                        else
                        {
                            LogHelper.Warn(
                                $"[StepExecutor-Timeout] runGuid={runGuid}, Step{step.StepNo} " +
                                $"background task did not complete within 5s of cancel " +
                                $"(may still hold session.page — subsequent steps may see stale state)");
                        }
                    }
                    catch (Exception cancelEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-Timeout] runGuid={runGuid}, Step{step.StepNo} " +
                            $"cancel/cleanup failed (non-fatal): {cancelEx.Message}");
                    }

                    /* P3-NavigateRetry: when a navigate-typed step (action="navigate"
                     * OR click with IntentHint.WaitNavigation=true per
                     * StepFlagClassifier.Classify) times out, retry once by:
                     *   1. Navigating to startUrl (reset browser to a known page state)
                     *   2. Re-executing the original step (the "menu click")
                     * If the retry succeeds → use retry result (skip failed construction
                     * AND skip the timeout SaveRunResult — the retry's
                     * ExecuteSingleStepAsync already saved its own success record).
                     * If the retry fails or also times out → fall through to the
                     * failed-result construction with RootCauseCode=NAV_ELEMENT_NOT_FOUND.
                     * Spec: batch-run-zero-pass-rate-fix Task 3. */
                    StepExecutionResult retryResult = null;
                    /* P-Appium-PlatformRoute: app cases (platform>0) have no Playwright
                     * page — the startUrl web-goto reset would target "app://..." and
                     * always fail. Skip the navigate-retry path entirely for app runs. */
                    bool retryEligible = _testPlatform == 0
                        && StepFlagClassifier.Classify(step.ParsedIntentHint) == StepFlag.Navigate
                        && !_recordingPhase.IsEnabled
                        && !string.IsNullOrWhiteSpace(startUrl);
                    if (retryEligible)
                    {
                        LogHelper.Info(
                            $"[P3-NavigateRetry] runGuid={runGuid}, TestCaseId={testCaseId}, Step{step.StepNo}: " +
                            $"navigate step timed out (timeout={_currentStepTimeoutSeconds}s), retrying after reset to start_url={startUrl}");

                        /* Step 1: reset to start URL (best-effort; retry proceeds even
                         * if reset fails — the original step may still succeed on a
                         * partially-loaded page). */
                        try
                        {
                            var navResult = await _mcpService.McpNavigateToUrlAsync(
                                runGuid, startUrl, isMonitor);
                            var navStatus = navResult?["status"]?.ToString() ?? "unknown";
                            LogHelper.Info(
                                $"[P3-NavigateRetry] runGuid={runGuid}, Step{step.StepNo}: " +
                                $"reset navigation status={navStatus}");
                        }
                        catch (Exception resetEx)
                        {
                            LogHelper.Warn(
                                $"[P3-NavigateRetry] runGuid={runGuid}, Step{step.StepNo}: " +
                                $"reset navigation failed (will still attempt retry): {resetEx.Message}");
                        }

                        /* Step 2: re-execute the original step with a fresh CTS and the
                         * same per-step-type timeout budget. */
                        try
                        {
                            using (var retryCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken))
                            {
                                var retryTimeout = TimeSpan.FromSeconds(_currentStepTimeoutSeconds);
                                var retryTask = ExecuteSingleStepAsync(runGuid, step,
                                    scheme, testCase, certificate,
                                    testCaseId, environmentId, suiteId,
                                    isMonitor, retryCts.Token, executionTraceBll,
                                    previousFailureSummary, previousFailurePhase,
                                    previousFailureDetails, previousFailedSteps,
                                    runMode, startUrl);
                                var retryTimeoutTask = Task.Delay(retryTimeout);

                                if (await Task.WhenAny(retryTask, retryTimeoutTask) == retryTask || retryTask.IsCompleted)
                                {
                                    retryResult = await retryTask;
                                    LogHelper.Info(
                                        $"[P3-NavigateRetry] runGuid={runGuid}, Step{step.StepNo}: " +
                                        $"retry completed with status={retryResult?.Status}");
                                }
                                else
                                {
                                    /* Retry also timed out — cancel + observe, mirroring
                                     * the P-Fix-SessionTimeoutCancel pattern above. */
                                    retryCts.Cancel();
                                    var swallowRetry = Task.WhenAny(retryTask, Task.Delay(TimeSpan.FromSeconds(5)));
                                    await swallowRetry;
                                    if (retryTask.IsCompleted)
                                    {
                                        try { await retryTask; }
                                        catch (OperationCanceledException) { /* expected */ }
                                        catch (Exception bgEx)
                                        {
                                            LogHelper.Warn(
                                                $"[P3-NavigateRetry] runGuid={runGuid}, Step{step.StepNo} " +
                                                $"retry background task error: {bgEx.Message}");
                                        }
                                    }
                                    LogHelper.Warn(
                                        $"[P3-NavigateRetry] runGuid={runGuid}, Step{step.StepNo}: " +
                                        $"retry also timed out after {retryTimeout.TotalSeconds}s");
                                }
                            }
                        }
                        catch (Exception retryEx)
                        {
                            LogHelper.Warn(
                                $"[P3-NavigateRetry] runGuid={runGuid}, Step{step.StepNo}: " +
                                $"retry execution failed: {retryEx.Message}");
                        }
                    }

                    if (retryResult != null && retryResult.Status == "passed")
                    {
                        /* Retry succeeded — use retry result. The retry's
                         * ExecuteSingleStepAsync already saved its own success
                         * RunResult via its internal SaveRunResult, so we skip the
                         * P-Fix-TimeoutSaveRunResult block below (it would overwrite
                         * the success record with a timeout-failure record). */
                        result = retryResult;
                        LogHelper.Info(
                            $"[P3-NavigateRetry] runGuid={runGuid}, Step{step.StepNo}: " +
                            $"retry SUCCEEDED — using retry result (skipping timeout failed-result save)");
                    }
                    else
                    {
                        /* Retry didn't run, failed, or timed out — construct the failed
                         * result. When retry was eligible but didn't pass, stamp
                         * RootCauseCode=NAV_ELEMENT_NOT_FOUND so HealRouter / DebugInfo /
                         * CapabilityGap can route the failure correctly. If the retry
                         * returned its own RootCauseCode, prefer that (more specific). */
                        string failReason = $"Step timeout ({stepTimeout.TotalSeconds}s)";
                        string failRootCause = "";
                        if (retryEligible)
                        {
                            failRootCause = RootCauseCode.NavElementNotFound;
                            if (retryResult != null)
                            {
                                if (!string.IsNullOrEmpty(retryResult.Reason))
                                    failReason += $" (retry failed: {retryResult.Reason})";
                                if (!string.IsNullOrEmpty(retryResult.RootCauseCode))
                                    failRootCause = retryResult.RootCauseCode;
                            }
                            else
                            {
                                failReason += " (retry also timed out)";
                            }
                        }
                        result = new StepExecutionResult
                        {
                            StepNo = step.StepNo,
                            Status = "failed",
                            Reason = failReason,
                            RootCauseCode = failRootCause
                        };

                        /* P-Fix-TimeoutSaveRunResult: Step 超时后 ExecuteSingleStepAsync 内部的
                         * SaveRunResult (L4687) 不会被调用（stepTask 未完成），导致超时步骤的
                         * 失败结果没写入 TestCaseRunResultEntity 表 → 前端 StepsDetail 不显示
                         * 该步骤 → 用户反馈"失败步骤没展示出来"。
                         * 修复：超时后主动调用 SaveRunResult 保存 timeout failed result 到 DB。
                         * 注意：stepTask 仍在后台运行，后续完成时内部可能再次调 SaveRunResult，
                         * 但 SaveRunResult 是 upsert（按 LogicalRunGuid + TestSteps 定位），
                         * 后续写入会 update 同一条记录，不会产生重复。 */
                        try
                        {
                            var timeoutActualResult = SecurityHelper.Base64Encoded(
                                JsonConvert.SerializeObject(new
                                {
                                    status = "failed",
                                    error = result.Reason,
                                    timeout = true,
                                    root_cause = result.RootCauseCode
                                }));
                            await _resultService.SaveRunResult(
                                runGuid, scheme, testCase, certificate,
                                $"{step.StepNo}. {step.Action}", step.Expectation,
                                null,
                                timeoutActualResult,
                                null, null,
                                testCaseId, environmentId, suiteId,
                                step.McpToolCallName ?? "", step.UseMcpToolCall, step.McpToolCallInput ?? "",
                                null,
                                !string.IsNullOrEmpty(step.LockedStepScript));
                            LogHelper.Info(
                                $"[StepExecutor-Timeout] runGuid={runGuid}, Step{step.StepNo} " +
                                $"timeout RunResult saved to DB (frontend StepsDetail will now show this failed step)");
                        }
                        catch (Exception timeoutSaveEx)
                        {
                            LogHelper.Warn(
                                $"[StepExecutor-Timeout] runGuid={runGuid}, Step{step.StepNo} " +
                                $"timeout RunResult save failed (non-fatal): {timeoutSaveEx.Message}");
                        }
                    }
                }
                else
                {
                    // 正常完成（含内部 retry 逻辑）
                    result = await stepTask;
                }
                } /* end using (stepCts) — P-Fix-SessionTimeoutCancel */

                /* Phase 2: fast-path hit and step passed → strengthen the learned capability.
                 * Placed before the nextStep block so strengthen fires for the last step too. */
                if (result.Status == "passed" && _currentStepLearnedId > 0)
                {
                    try
                    {
                        await _capabilityLearnedBll.StrengthenAsync(_currentStepLearnedId);
                        LogHelper.Info(
                            $"[StepExecutor-FastPath] runGuid={runGuid}, Step{step.StepNo} passed → " +
                            $"strengthened cap#{_currentStepLearnedId}");
                    }
                    catch (Exception strengthenEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-FastPath] runGuid={runGuid}, Step{step.StepNo} " +
                            $"strengthen exception (non-fatal): {strengthenEx.Message}");
                    }

                    /* P-Fix-Lazy-Invalidation (Task 4): if the cached record had a hash mismatch
                     * but the cached script still executed successfully → migrate the stored hash
                     * to the current hash. This auto-migrates records across template edits without
                     * forcing an LLM round-trip.
                     * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
                     *       MODIFIED Requirement: FastPath 缓存失效策略
                     *       Scenario: template_hash mismatch 但缓存脚本仍可执行 */
                    if (_currentStepHashMismatch)
                    {
                        try
                        {
                            string currentHash = await EnsureTemplateHashAsync();
                            string oldHashPreview = !string.IsNullOrEmpty(_currentStepOldTemplateHash)
                                ? _currentStepOldTemplateHash.Substring(0, Math.Min(8, _currentStepOldTemplateHash.Length)) + "..."
                                : "<empty>";
                            string newHashPreview = !string.IsNullOrEmpty(currentHash)
                                ? currentHash.Substring(0, Math.Min(8, currentHash.Length)) + "..."
                                : "<empty>";
                            await _capabilityLearnedBll.UpdateTemplateHashAsync(_currentStepLearnedId, currentHash);
                            LogHelper.Info(
                                $"[FastPath-Hash-Migration] runGuid={runGuid}, Step{step.StepNo}: " +
                                $"hash migrated {oldHashPreview} → {newHashPreview} (cap#{_currentStepLearnedId})");
                        }
                        catch (Exception migrateEx)
                        {
                            LogHelper.Warn(
                                $"[FastPath-Hash-Migration] runGuid={runGuid}, Step{step.StepNo} " +
                                $"migrate exception (non-fatal): {migrateEx.Message}");
                        }
                    }
                }
                else if (result.Status == "passed" && _currentStepLearnedId == 0)
                {
                    /* C1-Fix: fast-path miss but LLM succeeded → sediment the verified intent_hint.
                     * This is the HIGHEST quality intent_hint (human-reviewed NL → LLM → execution-verified).
                     * Without this, every re-run hits LLM again (9s/step) — debug hell returns.
                     * Spec: recording-human-in-the-loop/spec.md §10.1 断点 C1
                     *
                     * P-Fix-SedimentColumn: 优先使用 LLM 生成的 routedToolArgs（含 column/row 等
                     * LLM 路由时补充的字段），而非 step 的 IntentHintJson（只有标准化阶段产出的字段）。
                     * 这样缓存中就持久化了 column 字段，后续 FastPath 命中时可直接使用。
                     * 案例：Case 1 Step 3 — LLM 路由 column="Project Name" 成功，但 sediment 用
                     *   GetIntentHintJson(step) 保存（无 column），导致 Run 7 FastPath 命中时 column=empty。
                     *
                     * P-DefSed (P-Fix-DeferredSediment): defer sedimentation to case completion.
                     * Previously sedimented immediately per step → silent false-pass cached wrong
                     * intents (e.g., Step25 context=table for button outside table) → FastPath
                     * kept reusing wrong intent → repeated failures. Now we add to PendingSediments
                     * and flush at case end with N-5 suspect window filter. */
                    try
                    {
                        var verifiedHint = ResolveStepIntentHint(step);
                        if (verifiedHint != null && !string.IsNullOrEmpty(verifiedHint.Action))
                        {
                            /* P-DefSed-ScopeReduction (Spec: enforce-intent-driven-execution-no-llm-redundancy):
                             * Previously sedimented the LLM-routed hintJson verbatim, which overwrote
                             * the Standardize stage's IntentHint business fields (action/target_type/
                             * context/label/value) with LLM non-deterministic output → IntentHint
                             * drifted across 13 cases into 4 different shapes.
                             *
                             * New behavior: business fields are ALWAYS taken from the DB hint
                             * (Standardize output, authoritative). Only execution-related fields
                             * (dna_id/dna_suggested_id/dna_params) are supplemented from the
                             * LLM-routed JSON when missing in the DB hint.
                             *
                             * P-Fix-RoutedArgsFlatten: routedToolArgs is nested {"intent":"{...}"}，
                             * FastPath merge expects flat {"context":"...","action":"...","target_type":"..."}.
                             * NormalizeRoutedToolArgsForSediment flattens it before supplementation. */
                            string dbHintJson = GetIntentHintJson(step);
                            string llmRoutedJson = !string.IsNullOrEmpty(result.RoutedToolArgs)
                                ? NormalizeRoutedToolArgsForSediment(result.RoutedToolArgs)
                                : null;
                            var (sedimentHintJson, supplementedFields, businessFieldsIncomplete) =
                                BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

                            /* P5 (v6 Spec): stamp the current template hash on the verified_run
                             * upsert so the record is bound to the current template version.
                             * Lazy-fetched via EnsureTemplateHashAsync (cached per case execution). */
                            string sedimentTemplateHash = await EnsureTemplateHashAsync();
                            string sedimentProject = ResolveProjectKey(_projectId);

                            /* P-DefSed: defer to PendingSediments instead of immediate UpsertVerifiedRunAsync.
                             * Will be flushed by ClosedLoopService.FinalizeAsync at case end. */
                            CaseSedimentContext.AddPending(runGuid, new PendingSediment
                            {
                                StepNo = step.StepNo,
                                Project = sedimentProject,
                                Context = verifiedHint.Context ?? "page",
                                Action = verifiedHint.Action,
                                TargetType = verifiedHint.TargetType ?? "button",
                                IntentHintJson = sedimentHintJson,
                                TemplateHash = sedimentTemplateHash,
                            });

                            /* P-DefSed-Supplement: log when fields were supplemented from LLM
                             * (either business fields missing in DB hint, or dna_id supplemented). */
                            if (supplementedFields.Count > 0)
                            {
                                LogHelper.Info(
                                    $"[P-DefSed-Supplement] runGuid={runGuid}, Step{step.StepNo}: " +
                                    $"supplemented_fields=[{string.Join(",", supplementedFields)}], " +
                                    $"reason=standardize_omitted | project={sedimentProject}");
                            }

                            /* P-DefSed-ScopeReduction: report CapabilityGap when Standardize stage
                             * produced an incomplete IntentHint (missing business fields). This
                             * triggers downstream Standardize prompt/schema fix. Fire-and-forget
                             * (don't block sediment on gap reporting). */
                            if (businessFieldsIncomplete)
                            {
                                string gapRunGuid = runGuid;
                                int gapStepNo = step.StepNo;
                                string gapProject = sedimentProject;
                                string gapContext = verifiedHint.Context ?? "page";
                                string gapAction = verifiedHint.Action ?? "unknown";
                                string gapTargetType = verifiedHint.TargetType ?? "unknown";
                                string gapSnippet = TruncateString(sedimentHintJson, 256);
                                _ = Task.Run(async () =>
                                {
                                    try
                                    {
                                        var gapBll = new CapabilityGapBLL();
                                        await gapBll.ReportBuilderFailureAsync(
                                            project: gapProject,
                                            context: gapContext,
                                            action: gapAction,
                                            targetType: gapTargetType,
                                            errorPattern: "IntentHint missing business fields after Standardize",
                                            rootCauseCode: "standardize_incomplete",
                                            runGuid: gapRunGuid,
                                            intentSnippet: gapSnippet);
                                    }
                                    catch (Exception gapEx)
                                    {
                                        LogHelper.Warn(
                                            $"[P-DefSed-Supplement] runGuid={gapRunGuid}, Step{gapStepNo} " +
                                            $"CapabilityGap report failed (non-fatal): {gapEx.Message}");
                                    }
                                });
                            }

                            var hintPreview = (sedimentHintJson ?? "").Length > 200
                                ? (sedimentHintJson ?? "").Substring(0, 200) + "..."
                                : (sedimentHintJson ?? "");
                            LogHelper.Info(
                                $"[StepExecutor-C1Fix] runGuid={runGuid}, Step{step.StepNo} passed via LLM → " +
                                $"deferred sediment (P-DefSed) | project={sedimentProject}" +
                                $" | ctx={verifiedHint.Context ?? "page"}/act={verifiedHint.Action}/tt={verifiedHint.TargetType ?? "button"}" +
                                $" | source=db_hint_with_llm_supplement" +
                                $" | business_complete={!businessFieldsIncomplete}" +
                                $" | supplemented=[{string.Join(",", supplementedFields)}]" +
                                $" | hintJson={hintPreview}");
                        }
                    }
                    catch (Exception sedimentEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-C1Fix] runGuid={runGuid}, Step{step.StepNo} " +
                            $"pending sediment exception (non-fatal): {sedimentEx.Message}");
                    }
                }

                if (_testPlatform > 0)
                {
                    var completedStep = new JObject
                    {
                        ["step_no"] = step.StepNo,
                        ["step_text"] = TruncateString(step.Action, 500),
                        ["expectation"] = TruncateString(step.Expectation, 500),
                        ["status"] = result.Status,
                        ["result"] = TruncateString(result.Reason, 500),
                        ["url"] = result.CurrentUrl,
                        ["actions"] = result.MobileActionReceipts?.DeepClone()
                    };
                    mobileStepHistory = new JArray(
                        mobileStepHistory.Concat(new[] { completedStep }));
                    _mobileStepHistory.Value = mobileStepHistory;
                }

                /* 步骤 N 执行成功后：
                 * 1. 启动 Step N+1 的 Layer1 提前并行（_layer1Router.RouteAsync）
                 * 2. 如果 Layer1 miss，调 PrefetchNextStepScriptAsync 做 Layer2 */
                if (result.Status == "passed")
                {
                    _lastPassedStepAction = step.Action;

                    /* P0-A: 更新 case 上下文 */
                    var resolvedHint = ResolveStepIntentHint(step);
                    _caseContext.UpdateOnStepPassed(step, resolvedHint, result.CurrentUrl, result.CurrentBlade);

                    // Intent-Aware Concurrent Scheduling: update StepFlagProgressTracker.
                    // Spec: intent-aware-concurrent-scheduling Task 4.1 + 4.2.
                    // Advisory only — wrapped in try/catch so tracker failure never
                    // breaks the case.
                    try
                    {
                        var flag = StepFlagClassifier.Classify(resolvedHint);
                        StepFlagProgressTracker.UpdateStepCompleted(
                            testCaseId, environmentId, suiteId,
                            step.StepNo, flag);
                    }
                    catch (Exception flagEx)
                    {
                        LogHelper.Warn($"[FlagTracker] UpdateStepCompleted failed (non-fatal): {flagEx.Message}");
                    }

                    /* P-VarMemory: 捕获步骤返回的值，存入 StepVariables 供后续步骤引用。
                     * 变量名优先级：
                     *   1. 步骤文本中 "as {var}" / "为 {var}" 显式指定
                     *   2. IntentHint.label（如 "log count"、"Filter by Section"）
                     *   3. 按动作类型自动生成（count→last_count, select→last_selected）
                     * 捕获来源：result.CapturedValue（由 execResult.captured_value/selected_value 填充） */
                    if (!string.IsNullOrEmpty(result.CapturedValue))
                    {
                        var varName = CaseExecutionContext.ExtractVariableName(step.Action, resolvedHint?.Label)
                            ?? (resolvedHint?.Action == "select" ? "last_selected"
                                : (resolvedHint?.Action == "verify" ? "last_captured" : "captured_value"));
                        varName = varName.ToLowerInvariant().Replace(" ", "_");
                        _caseContext.StepVariables[varName] = result.CapturedValue;
                        /* 同时按步骤号存一份，供 "the value from step N" 引用 */
                        _caseContext.StepVariables["step_" + step.StepNo] = result.CapturedValue;
                        /* P-StepVarActionMeta: record action type per step_N for downstream
                         * filtering (e.g., InjectRowMatchValuesForDelete only takes input-class
                         * actions: fill/select/input/enter/choose/type). This prevents noise
                         * values (toast text from click, verify captured) from polluting
                         * row_match_values and causing wrong-row deletion. */
                        var actionType = (resolvedHint?.Action ?? "").ToLowerInvariant();
                        // P-Fix-LockVarAction: when IntentHint.Action is empty (lock mode with
                        // no/empty hint in DB), infer action type from step.Action text so
                        // StepVariableActions has correct metadata. This enables InjectCrossStepValues
                        // to correctly filter input-class actions (fill/select) from verify/click noise.
                        // Evidence: runGuid=d4ca5751 Step10 verify failed because all stepVariableActions
                        // had action="" → InjectCrossStepValues skipped all values → expected_values empty.
                        if (string.IsNullOrEmpty(actionType))
                        {
                            actionType = StepActionSemantics.InferActionType(step.Action);
                        }
                        _caseContext.StepVariableActions["step_" + step.StepNo] = actionType;
                        /* P-Fix-SearchNoiseFilter: record label per step_N so InjectCrossStepValues
                         * can exclude search/filter-class fill steps from expected_values.
                         * Without this, "test" from Step3 search input pollutes filter_tokens
                         * → verify step "newly created record appears" fails with filter mismatch. */
                        var stepLabel = resolvedHint?.Label ?? "";
                        _caseContext.StepVariableLabels["step_" + step.StepNo] = stepLabel;
                        LogHelper.Info(
                            $"[StepExecutor-VarMemory] runGuid={runGuid}, Step{step.StepNo}: " +
                            $"captured '{varName}' = '{result.CapturedValue}' (action={actionType}, label={stepLabel}, also as step_{step.StepNo})");
                    }

                    /* P-Snapshot: store before/after element state for cross-step verify (ref_step).
                     * verify_runtime's state_changed assertion reads step_<N>_snapshot to compare
                     * before/after values of an attribute (e.g., checked, value, color).
                     * Source: Python playwright_manager.py captures 5 attributes (checked/value/text/
                     * color/visible) before/after action steps and exposes via response "snapshot".
                     * SnapshotJson is the compact JSON string form of {before:{...}, after:{...}}.
                     * Stored as-is in StepVariables (Dictionary<string,string>) — when passed to the
                     * verify MCP tool, BuildStepVariablesJsonForVerify re-parses snapshot values as
                     * nested objects so verify_runtime's isinstance(_snapshot, dict) check passes. */
                    if (!string.IsNullOrEmpty(result.SnapshotJson))
                    {
                        var snapshotKey = "step_" + step.StepNo + "_snapshot";
                        _caseContext.StepVariables[snapshotKey] = result.SnapshotJson;
                        LogHelper.Info(
                            $"[StepExecutor-Snapshot] runGuid={runGuid}, Step{step.StepNo}: " +
                            $"stored {snapshotKey} (len={result.SnapshotJson.Length})");
                    }

                    LogHelper.Info(
                        $"[StepExecutor-P0A-Verify] runGuid={runGuid}, Step{step.StepNo} passed → UpdateOnStepPassed | intentHint={(resolvedHint == null ? "NULL" : $"ctx={resolvedHint.Context}/act={resolvedHint.Action}/label={resolvedHint.Label ?? "null"}")} | openDropdownLabel={_caseContext.OpenDropdownLabel ?? "null"}");

                    if (nextStep == null)
                    {
                        /* 最后一步通过，无需 prefetch，清理状态后跳过下方逻辑 */
                        _prefetchedScriptBase64 = null;
                        _prefetchedExecutionSource = null;
                        _prefetchedRoutedToolName = null;
                        _prefetchedRoutedToolArgs = null;
                        _prefetchedStepNo = -1;
                        _prefetchedLayer1Result = null;
                        _prefetchTask = null;
                        _layer1Task = null;
                    }
                    else
                    {

                    /* 清理旧 prefetched 状态（为下一步准备） */
                    _prefetchedScriptBase64 = null;
                    _prefetchedExecutionSource = null;
                    _prefetchedRoutedToolName = null;
                    _prefetchedRoutedToolArgs = null;
                    _prefetchedStepNo = -1;
                    _prefetchedLayer1Result = null;

                    /* 锁定步骤无需预生成 */
                    if (!string.IsNullOrEmpty(nextStep.LockedStepScript))
                    {
                        LogHelper.Info(
                            $"[Prefetch] runGuid={runGuid}, Step{nextStep.StepNo}: has locked script, skip prefetch");
                        _prefetchTask = null;
                        _layer1Task = null;
                    }
                    /* P-Appium-NoPrefetch (Task 3.2): Layer1 预取结果在消费时会真实调用
                     * STRUCTURED_INTENT_TOOL（platform>0 调用即执行），App 平台禁止启动。 */
                    else if (!AppiumExecutionGuards.ShouldSkipLayer1Prefetch(_testPlatform)
                             && (!IsReadOnlyStep(nextStep.Action, nextStep.Expectation) || ShouldBypassVerifyEngine(nextStep))
                             && OrchestratorToolRouter.CouldMatchTool(nextStep.Action))
                    {
                        /* ── Layer1 提前并行启动 ──
                         * 在 Step N+1 执行前（即 Step N 完成后）启动 Layer1 路由，
                         * 与 Step N 的 MCP 执行并行（实际上 Step N 已完成，这里是与 Step N+1 的下载并行）。
                         *
                         * 4 层防御 - 层级 1：_layer1Router 通过 IToolDefinitionProvider 窄接口隔离 MCP 执行类方法，
                         * 物理上无法碰 browser session。 */
                        _layer1Cts?.Cancel();
                        _layer1Cts?.Dispose();
                        _layer1Cts = null;
                        _layer1Task = null;

                        _layer1Cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
                        var caseCtxJson = _caseContext.ToRouterContextJson();
                        var intentHintJson = GetIntentHintJson(nextStep);
                        var nextStepNo = nextStep.StepNo;
                        var nextStepAction = nextStep.Action;

                        _layer1Task = Task.Run(async () =>
                        {
                            if (_layer1Router == null)
                            {
                                _prefetchedLayer1Result = null;
                                return;
                            }
                            _prefetchedLayer1Result = await _layer1Router.RouteAsync(
                                nextStepAction, nextStepNo,
                                caseContextJson: caseCtxJson,
                                intentHintJson: intentHintJson,
                                semanticMemoryJson: await BuildSemanticMemoryJsonAsync(nextStepAction),
                                ct: _layer1Cts.Token);
                        }, _layer1Cts.Token);

                        /* 同时启动 Layer2（原 PrefetchNextStepScriptAsync）作为 fallback：
                         * - 如果 Layer1 命中，PrefetchNextStepScriptAsync 内部的 Layer1 路由会缓存命中，
                         *   快速完成（不浪费 LLM 调用）
                         * - 如果 Layer1 miss，PrefetchNextStepScriptAsync 会做 Layer2（HTML + LLM）
                         * 保留原 _prefetchTask 逻辑不变，确保向后兼容 */
                        _prefetchTask = PrefetchNextStepScriptAsync(
                            runGuid, nextStep, step.Action, isMonitor, cancellationToken,
                            previousFailureSummary, previousFailurePhase,
                            previousFailureDetails, previousFailedSteps);
                    }
                    else
                    {
                        /* 只读步骤或 CouldMatchTool=false：跳过 Layer1，直接做 Layer2 */
                        _layer1Task = null;
                        _prefetchTask = PrefetchNextStepScriptAsync(
                            runGuid, nextStep, step.Action, isMonitor, cancellationToken,
                            previousFailureSummary, previousFailurePhase,
                            previousFailureDetails, previousFailedSteps);
                    }
                    } /* end else nextStep != null */
                }
                else
                {
                    _prefetchTask = null;
                    _prefetchedStepNo = -1;
                    /* Step N 失败：取消 Layer1 任务，避免资源泄漏 */
                    _layer1Cts?.Cancel();
                    _layer1Cts?.Dispose();
                    _layer1Cts = null;
                    _layer1Task = null;
                }

                allStepResults.Add(result);

                /* A returned case_step_results array is the explicit contract that Copilot
                 * handled the full-case session. Preserve any runner-owned steps completed
                 * before that handoff, then merge Copilot results by the original case step
                 * number. A normal Appium step without this array remains runner-owned. */
                if (result.CopilotCaseResults != null)
                {
                    copilotCaseWasHandled = true;
                    var runnerResultsByNo = allStepResults
                        .Where(x => x != null && x.StepNo > 0)
                        .GroupBy(x => x.StepNo)
                        .ToDictionary(g => g.Key, g => g.Last());
                    var byNo = result.CopilotCaseResults
                        .OfType<JObject>()
                        .Where(x => int.TryParse(x["step_no"]?.ToString(), out _))
                        .GroupBy(x => int.Parse(x["step_no"].ToString()))
                        .ToDictionary(g => g.Key, g => g.Last());
                    var copilotCaseSteps = (fullMobileCaseContext["case_steps"] as JArray)
                        ?.OfType<JObject>()
                        .Where(x => int.TryParse(x["step_no"]?.ToString(), out _))
                        .OrderBy(x => int.Parse(x["step_no"].ToString()))
                        .ToList()
                        ?? new List<JObject>();
                    if (copilotCaseSteps.Count == 0)
                    {
                        copilotCaseSteps = steps.Select(s => new JObject
                        {
                            ["step_no"] = s.StepNo,
                            ["step_text"] = s.Action ?? "",
                            ["expectation"] = s.Expectation ?? ""
                        }).ToList();
                    }
                    copilotAuthoredStepCount = copilotCaseSteps.Count;

                    var reconciledResults = new List<StepExecutionResult>(copilotCaseSteps.Count);
                    var reconciledStepNos = new HashSet<int>();
                    int preservedRunnerCount = 0;
                    int skippedCount = 0;
                    int failedCount = 0;

                    foreach (var caseStep in copilotCaseSteps)
                    {
                        var stepNo = int.Parse(caseStep["step_no"].ToString());
                        var action = caseStep["step_text"]?.ToString() ?? "";
                        var expectation = caseStep["expectation"]?.ToString() ?? "";
                        byNo.TryGetValue(stepNo, out var copilotStep);

                        StepExecutionResult stepResult;
                        if (copilotStep != null)
                        {
                            var copilotStatus = (copilotStep["status"]?.ToString() ?? "").Trim();
                            var normalizedStatus = copilotStatus.ToLowerInvariant();
                            var passedByCopilot = normalizedStatus == "passed";
                            var skippedByCopilot = normalizedStatus == "blocked"
                                || normalizedStatus == "skipped"
                                || normalizedStatus == "not_attempted";
                            var resultStatus = passedByCopilot ? "passed"
                                : skippedByCopilot ? "skipped" : "failed";
                            var outcomeReason = copilotStep["reason"]?.ToString()
                                ?? "Copilot returned no explanation for this step outcome";

                            stepResult = new StepExecutionResult
                            {
                                StepNo = stepNo,
                                Status = resultStatus,
                                Reason = outcomeReason,
                                MobileActionReceipts = copilotStep["action_receipts"] as JArray
                            };

                            var actualObject = new JObject
                            {
                                ["status"] = resultStatus,
                                [passedByCopilot ? "verified" : "error"] = outcomeReason,
                                ["execution_source"] = "copilot_case",
                                ["copilot_status"] = string.IsNullOrEmpty(copilotStatus)
                                    ? "missing" : copilotStatus
                            };
                            if (stepResult.MobileActionReceipts != null)
                                actualObject["action_receipts"] = stepResult.MobileActionReceipts.DeepClone();
                            var actual = SecurityHelper.Base64Encoded(
                                actualObject.ToString(Formatting.None));
                            try
                            {
                                await _resultService.SaveRunResult(
                                    runGuid, scheme, testCase, certificate,
                                    $"{stepNo}. {action}", expectation,
                                    "", actual, "", "", testCaseId, environmentId, suiteId,
                                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL, 1,
                                    copilotStep.ToString(Formatting.None), "", false, true);
                            }
                            catch (Exception persistEx)
                            {
                                LogHelper.Error(
                                    $"[StepExecutor-CopilotCase] runGuid={runGuid}, Step{stepNo}: " +
                                    $"failed to persist Copilot verdict: {persistEx.Message}");
                            }
                        }
                        else if (runnerResultsByNo.TryGetValue(stepNo, out var runnerStepResult))
                        {
                            // This step completed before Copilot's handoff. Keep its actual
                            // runner verdict rather than replacing it with a synthetic failure.
                            stepResult = runnerStepResult;
                            preservedRunnerCount++;
                        }
                        else
                        {
                            // No executor reported an outcome. Keep the run result explicit
                            // without claiming that Copilot attempted the step.
                            const string missingOutcomeReason =
                                "No Copilot outcome or earlier runner result was returned for this step.";
                            stepResult = new StepExecutionResult
                            {
                                StepNo = stepNo,
                                Status = "skipped",
                                Reason = missingOutcomeReason
                            };
                            var actualObject = new JObject
                            {
                                ["status"] = "skipped",
                                ["error"] = missingOutcomeReason,
                                ["execution_source"] = "copilot_case",
                                ["copilot_status"] = "missing"
                            };
                            var actual = SecurityHelper.Base64Encoded(
                                actualObject.ToString(Formatting.None));
                            try
                            {
                                await _resultService.SaveRunResult(
                                    runGuid, scheme, testCase, certificate,
                                    $"{stepNo}. {action}", expectation,
                                    "", actual, "", "", testCaseId, environmentId, suiteId,
                                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL, 1,
                                    "{}", "", false, true);
                            }
                            catch (Exception persistEx)
                            {
                                LogHelper.Error(
                                    $"[StepExecutor-CopilotCase] runGuid={runGuid}, Step{stepNo}: " +
                                    $"failed to persist missing outcome: {persistEx.Message}");
                            }
                        }

                        if (stepResult.Status == "skipped") skippedCount++;
                        else if (stepResult.Status == "failed") failedCount++;
                        reconciledResults.Add(stepResult);
                        reconciledStepNos.Add(stepNo);
                    }

                    // Retain any auxiliary runner rows that are outside the numbered case
                    // instruction list so reconciliation never silently drops a result.
                    foreach (var extraResult in runnerResultsByNo.Values
                        .Where(x => !reconciledStepNos.Contains(x.StepNo))
                        .OrderBy(x => x.StepNo))
                    {
                        reconciledResults.Add(extraResult);
                    }

                    allStepResults.Clear();
                    allStepResults.AddRange(reconciledResults);
                    LogHelper.Info(
                        $"[StepExecutor-CopilotCase] runGuid={runGuid}: Copilot returned " +
                        $"{byNo.Count} outcomes; preserved {preservedRunnerCount} earlier runner outcomes, " +
                        $"marked {skippedCount} unattempted, {failedCount} failed; runner will not " +
                        "execute individual steps after the handoff");
                    break;
                }
                /* 步骤失败 → 终止执行，后续步骤标记为 skipped
                 * P-FailOpen: L1 verify 失败标记 warning 不中断 case，只 failed 才 aborting。
                 * 原因：L1 verify 误判（NO_SIDE_EFFECT/NAV_NOT_TRIGGERED）不应阻断整个 case，
                 *       case 应继续执行直到真正执行不下去（如下一步找不到元素）为止。 */
                if (result.Status == "failed")
                {
                    /* Phase 2: fast-path hit and step failed → DELETE the learned capability.
                     * Closed-loop delete (not degrade): immediately soft-deletes the record.
                     * Next fast-path query misses → LLM routing → on success UpsertAsync
                     * re-sediments → fast-path can hit again. Forms closed loop:
                     * delete → LLM → re-sediment → re-hit.
                     * Fires before recording handling so delete happens regardless of recording. */
                    if (_currentStepLearnedId > 0)
                    {
                        try
                        {
                            await _capabilityLearnedBll.DeleteAsync(_currentStepLearnedId);
                            /* P-Fix-Lazy-Invalidation (Task 4): when the cached record had a hash
                             * mismatch and the cached script failed, log the lazy-invalidation
                             * reason explicitly so the failure chain is distinguishable from a
                             * normal FastPath hit failure.
                             * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
                             *       MODIFIED Requirement: FastPath 缓存失效策略
                             *       Scenario: template_hash mismatch 且缓存脚本执行失败 */
                            if (_currentStepHashMismatch)
                            {
                                LogHelper.Info(
                                    $"[FastPath-Lazy-Invalidation] runGuid={runGuid}, Step{step.StepNo}: " +
                                    $"cache_entry_deleted, reason={{execution_failure}} (cap#{_currentStepLearnedId}, " +
                                    $"stored hash='{(_currentStepOldTemplateHash ?? "").Substring(0, Math.Min(8, (_currentStepOldTemplateHash ?? "").Length))}...')");
                            }
                            LogHelper.Info(
                                $"[StepExecutor-FastPath] runGuid={runGuid}, Step{step.StepNo} failed → " +
                                $"deleted cap#{_currentStepLearnedId} (closed-loop: LLM will re-sediment on success)");
                        }
                        catch (Exception deleteEx)
                        {
                            LogHelper.Warn(
                                $"[StepExecutor-FastPath] runGuid={runGuid}, Step{step.StepNo} " +
                                $"delete exception (non-fatal): {deleteEx.Message}");
                        }
                    }

                    /* ── v3.0: 失败触发录制 ──
                     * 优先于暂停处理（暂停 + 失败同时发生时优先处理失败）。
                     * _isRecordingCompleted 防止重复进入录制（一个 case 只能录制一次）。
                     * 录制成功 → InsertRange 步骤 → continue（从录制步骤后继续执行）
                     * 录制超时 → 走原 fail 逻辑（标记后续 skipped + break）
                     * Spec: interactive-case-recorder/spec.md §4 / §5 MODIFIED Requirements
                     *
                     * Wave 3 Task 9 Phase 2: recording logic Moved to RecordingCoordinatorPhase.cs.
                     * Phase returns ShortCircuit + RecordingDecision(Completed=true) on success;
                     * Continue on timeout / not-eligible (fall through to existing fail logic). */
                    if (_testPlatform > 0)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-Copilot-Continue] runGuid={runGuid}, Step{result.StepNo} " +
                            $"failed; preserving failure and continuing remaining mobile steps");
                        continue;
                    }

                    var failPhaseResult = await _recordingPhase.ProcessAsync(new StepPhaseContext
                    {
                        PhaseKind = StepPhaseKind.FailureRecording,
                        RunGuid = runGuid,
                        StepNo = step.StepNo,
                        FailureReason = result.Reason,
                        CancellationToken = cancellationToken
                    });
                    if (failPhaseResult.Outcome == PhaseOutcome.ShortCircuit
                        && failPhaseResult.Data is RecordingDecision failDecision
                        && failDecision.Completed)
                    {
                        steps.InsertRange(i + 1, failDecision.RecordedSteps);
                        // Task 5 (改动 4): Do NOT auto-continue to execute the next step. Recorded steps
                        // are persisted to TestStepComplete by the frontend; the user reviews screenshots,
                        // edits intent nouns, then clicks Run From Start to re-enter the step loop.
                        break;
                    }

                    LogHelper.Warn(
                        $"[StepExecutor] runGuid={runGuid}, Step{result.StepNo} failed " +
                        $"(reason: {result.Reason}), aborting remaining steps");

                    foreach (var remaining in steps.SkipWhile(s => s.StepNo != step.StepNo).Skip(1))
                    {
                        allStepResults.Add(new StepExecutionResult
                        {
                            StepNo = remaining.StepNo,
                            Status = "skipped",
                            Reason = $"Previous step {result.StepNo} failed"
                        });
                    }
                    break;
                }
            }

            /* P3.2: prefetch hit rate 统计（case 级别）
             * 目标命中率 >80%，每步省 4.5-5s，12 步省 ~60s */
            var hitRate = layer1AttemptCount > 0
                ? (layer1HitCount * 100.0 / layer1AttemptCount).ToString("F1")
                : "0.0";
            LogHelper.Info(
                $"[PrefetchLayer1-Stats] runGuid={runGuid}: " +
                $"attempts={layer1AttemptCount}, hits={layer1HitCount}, misses={layer1MissCount}, " +
                $"hitRate={hitRate}% " +
                $"(target >80% for >54s savings on 12-step case)");

            await executionTraceBll.WriteTraceAsync(
                runGuid, suiteId, testCaseId,
                "Phase3_AllSteps", "Completed",
                startTime: phaseStart, endTime: DateTime.Now,
                outputSnapshot: JsonConvert.SerializeObject(new
                {
                    totalSteps = copilotCaseWasHandled && copilotAuthoredStepCount > 0
                        ? copilotAuthoredStepCount : steps.Count,
                    passed = allStepResults.FindAll(r => r.Status == "passed").Count,
                    failed = allStepResults.FindAll(r => r.Status == "failed").Count,
                    skipped = allStepResults.FindAll(r => r.Status == "skipped").Count,
                    prefetchLayer1Attempts = layer1AttemptCount,
                    prefetchLayer1Hits = layer1HitCount,
                    prefetchLayer1HitRate = hitRate + "%"
                }));

            /* P-Fix-UnlockCascadeCache: clear the per-case AsyncLocal context before return
             * so the next case (if scheduled on the same async flow) starts clean.
             * ClearCacheByTestCase already evicted this case's entries on unlock. */
            OrchestratorToolRouter.ClearCurrentTestCaseContext();

            return allStepResults;
        }

        /* ════════════════════════════════════════════════════════════════════
         * ── v3.0: Interactive Case Recorder 辅助方法 ──
         * ════════════════════════════════════════════════════════════════════ */

        /// <summary>
        /// 注入录制基础设施并启用录制模式。
        /// 由 CaseExecutionOrchestrator 在 "Run with Recording" 模式下调用。
        /// null 参数 → 禁用录制（向后兼容）。
        ///
        /// Wave 3 Task 9 Phase 2: body Moved to RecordingCoordinatorPhase.SetRecordingInfrastructure.
        /// Public signature preserved for backwards compatibility with CaseExecutionOrchestrator
        /// and OrchestratorStepExecutor_RecordingTests.
        /// </summary>
        public void SetRecordingInfrastructure(
            RecordingWaiter waiter,
            RecordingCoordinator coordinator,
            bool enableRecording = true)
        {
            _recordingPhase.SetRecordingInfrastructure(waiter, coordinator, enableRecording);
        }

        /* ── Moved to RecordingCoordinatorPhase.cs (Wave 3 Task 9 Phase 2) ──
         *   EnterRecordingAndWaitAsync        → RecordingCoordinatorPhase.EnterRecordingAndWaitAsync
         *   ParseRecordedStepsFromMcpResponse → RecordingCoordinatorPhase.ParseRecordedStepsFromMcpResponse
         *   ConvertToTestSteps                → RecordingCoordinatorPhase.ConvertToTestSteps
         *   UpsertRecordedStepsToCapabilityLearnedAsync
         *                                     → RecordingCoordinatorPhase.UpsertRecordedStepsToCapabilityLearnedAsync
         * All four methods were extracted verbatim (behavior preserved). */

        /// <summary>
        /// 流水线预生成 - 在步骤 N 执行期间，并行为步骤 N+1 做准备
        ///
        /// 单层预取策略（LLM-free per user requirement: 不希望每一个步骤内还要fallback 到llm）：
        ///   Layer 1: IntentHint 预取（不需要 HTML，不需要 LLM）
        ///            直接从 DB IntentHint 构造 MCP args 并调用 structured_intent_executor，
        ///            与 ExecuteViaIntentHintDirectAsync 主路径完全一致（复用 9 个 Inject*FromHint 函数）。
        ///            预取失败时，下一步会走 IntentDirect 主路径（ExecuteViaIntentHintDirectAsync）。
        ///
        /// 已移除的 Layer 2（原 LLM 脚本预取）：
        ///   原 Layer 2 调 _openAiService.GeneratePlaywrightScript（LLM）为下一步预取 Python 脚本，
        ///   与用户要求"不希望每一个步骤内还要fallback 到llm"冲突，已删除。
        ///   Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 3
        ///
        /// 场景覆盖：
        ///   - 任意步骤 (click/verify/navigate/...): Layer 1 命中即省 ~3-5s（无 LLM 调用）
        ///   - Layer 1 miss: 下一步走 IntentDirect 主路径（不浪费预取 LLM 调用）
        /// </summary>
        private async Task PrefetchNextStepScriptAsync(
            string runGuid, TestStep nextStep, string currentStepAction,
            int isMonitor, CancellationToken cancellationToken,
            string previousFailureSummary, string previousFailurePhase,
            string previousFailureDetails, string previousFailedSteps)
        {
            /* P-Appium-NoPrefetch (spec fix-appium-runtime-result-contract Task 3.2):
             * platform>0 时 STRUCTURED_INTENT_TOOL 调用即执行动作 — 为步骤 N+1 预取
             * 等于提前执行步骤 N+1（设备副作用先行）。App 平台完全禁用预热，下一步
             * 由 IntentDirect 主路径按时执行。Web (=0) 预热流水线不变。 */
            if (AppiumExecutionGuards.ShouldSkipPrefetch(_testPlatform))
            {
                LogHelper.Info(
                    $"[Prefetch] runGuid={runGuid}, Step{nextStep?.StepNo}: " +
                    $"appium platform — prefetch disabled (structured intent call would execute)");
                return;
            }

            try
            {
                /* 锁定步骤无需预生成（执行时直接用 LockedStepScript） */
                if (!string.IsNullOrEmpty(nextStep.LockedStepScript))
                {
                    LogHelper.Info(
                        $"[Prefetch] runGuid={runGuid}, Step{nextStep.StepNo}: " +
                        $"has locked script, skip prefetch");
                    return;
                }

                /* ── Layer 1: IntentHint 预取（不需要 HTML，不需要 LLM） ──
                 * 直接从 DB IntentHint 构造 MCP args 并调用 structured_intent_executor，
                 * 与 ExecuteViaIntentHintDirectAsync 主路径完全一致（复用 9 个 Inject*FromHint 函数）。
                 * 不再调 LLM Router — 与用户要求"不希望每一个步骤内还要fallback 到llm"一致。
                 * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 3
                 *
                 * 保留原 Layer1 的门控条件：
                 *   - 只读步骤（verify/check/...）跳过预取（消费端 L4119 也会丢弃 prefetched script）
                 *   - 例外：表单 checkbox/radio 勾选操作允许预取（ShouldBypassVerifyEngine=true）
                 *   - CouldMatchTool=false 跳过预取（避免无意义的 MCP 调用）
                 */
                if ((!IsReadOnlyStep(nextStep.Action, nextStep.Expectation) || ShouldBypassVerifyEngine(nextStep)) && OrchestratorToolRouter.CouldMatchTool(nextStep.Action))
                {
                    try
                    {
                        var nextIntentHintJson = GetIntentHintJson(nextStep);
                        if (!string.IsNullOrEmpty(nextIntentHintJson))
                        {
                            /* 复用 ExecuteViaIntentHintDirectAsync 的完整性校验逻辑：
                             * 3 个核心字段（action/target_type/context）必须非空。
                             * label 可选（P-LabelOptional）— MCP structured_intent_executor
                             * 可从 value/action text 推断。
                             * 任一核心字段缺失 → 跳过预取，让主路径处理。 */
                            var nextHint = ResolveStepIntentHint(nextStep);
                            if (nextHint != null
                                && !string.IsNullOrEmpty(nextHint.Action)
                                && !string.IsNullOrEmpty(nextHint.TargetType)
                                && !string.IsNullOrEmpty(nextHint.Context))
                            {
                                /* 构造 MCP args（与 ExecuteViaIntentHintDirectAsync L1724-L1727 一致） */
                                /* P-Appium-PlatformRoute: platform>0 → inject numeric platform.
                                 * P-Role-DeviceRoute: 叠加 device_profile 注入（幂等）。 */
                                var args = new Dictionary<string, object>
                                {
                                    { "intent", InjectDeviceProfileIntoIntentJson(
                                        InjectPlatformIntoIntentJson(nextIntentHintJson, _testPlatform),
                                        _testPlatform, _deviceProfileBase64) }
                                };

                                /* 应用 9 个 Inject*FromHint 函数（与 ExecuteViaIntentHintDirectAsync L1733-L1741 一致）
                                 * 确保 Layer1 预取路径和 IntentDirect 主路径产出等价的 args。 */
                                InjectWaitNavigationFromHint(args, nextStep);
                                InjectDropdownTargetType(args, nextStep);
                                InjectRadioTargetType(args, nextStep);
                                InjectFieldIndexFromStepAction(args, nextStep);
                                InjectRecordedLocatorFromHint(args, nextStep);
                                InjectRowMatchValuesForDelete(args, nextStep);
                                InjectEadAliasOverride(args, nextStep);
                                InjectDnaFieldsFromHint(args, nextStep);
                                InjectPositionalDescriptorFromHint(args, nextStep);

                                /* 调 MCP structured_intent_executor 获取脚本（不调 LLM） */
                                var toolResult = await _mcpService.CallOneFormaToolAsync(
                                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL, args);

                                if (toolResult.IsSuccess)
                                {
                                    var scriptBase64 = await DownloadScriptFromToolResult(toolResult.Content);
                                    if (!string.IsNullOrEmpty(scriptBase64))
                                    {
                                        _prefetchedScriptBase64 = scriptBase64;
                                        _prefetchedExecutionSource = "prefetch_intent_direct";
                                        _prefetchedRoutedToolName = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL;
                                        _prefetchedRoutedToolArgs = JsonConvert.SerializeObject(args);
                                        _prefetchedStepNo = nextStep.StepNo;

                                        LogHelper.Info(
                                            $"[Prefetch] runGuid={runGuid}, Step{nextStep.StepNo}: " +
                                            $"Layer1 IntentHint prefetch hit (no LLM)");
                                        return; /* 预取成功 */
                                    }
                                }
                            }
                        }
                    }
                    catch (Exception prefetchEx)
                    {
                        LogHelper.Warn(
                            $"[Prefetch] runGuid={runGuid}, Step{nextStep.StepNo}: " +
                            $"Layer1 IntentHint prefetch failed: {prefetchEx.Message}");
                    }
                }

                /* ── Layer 2 已移除 ──
                 * 原 Layer 2 调 LLM 生成脚本（_openAiService.GeneratePlaywrightScript），
                 * 与用户要求"不希望每一个步骤内还要fallback 到llm"冲突，已删除。
                 * 预取失败时，下一步会走 IntentDirect 主路径（ExecuteViaIntentHintDirectAsync）。 */
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[Prefetch] runGuid={runGuid}, Step{nextStep.StepNo}: " +
                    $"prefetch failed (will fall back to normal generation): {ex.Message}");
                _prefetchedStepNo = -1;
            }
        }

        /// <summary>
        /// Task 10 B4: Static script security check.
        /// Returns true (with the matched pattern) when the script contains any
        /// forbidden code-injection pattern (import os, eval(, exec(, open(, etc.).
        /// Empty/null scripts pass through (handled by the caller as a no-script
        /// failure path, not a security violation).
        /// </summary>
        /// <param name="script">Decoded (plain-text) script source to inspect</param>
        /// <param name="matchedPattern">The first forbidden pattern matched, or null if not blocked</param>
        /// <returns>True if the script must NOT be handed to execute_script</returns>
        private static bool IsScriptBlocked(string script, out string matchedPattern)
        {
            if (string.IsNullOrEmpty(script))
            {
                matchedPattern = null;
                return false;
            }
            foreach (var pattern in _forbiddenScriptPatterns)
            {
                if (script.Contains(pattern, StringComparison.OrdinalIgnoreCase))
                {
                    matchedPattern = pattern;
                    return true;
                }
            }
            matchedPattern = null;
            return false;
        }

        /// <summary>
        /// 执行单个步骤 - 优先 MCP 工具，降级 LLM
        ///
        /// 对应 Dify 工作流中的 iteration 循环体:
        ///   Agent → oneforma_mcp 工具 → 条件分支 → AIGeneratePlaywright → execute_script
        /// </summary>
        private async Task<StepExecutionResult> ExecuteSingleStepAsync(
            string runGuid, TestStep step,
            string scheme, string testCase, string certificate,
            long testCaseId, long environmentId, long suiteId,
            int isMonitor, CancellationToken cancellationToken,
            ExecutionTraceBLL executionTraceBll,
            string previousFailureSummary = "",
            string previousFailurePhase = "",
            string previousFailureDetails = "",
            string previousFailedSteps = "",
            string runMode = "standard",
            string startUrl = "")
        {
            var stepStart = DateTime.Now;
            // Keep the host deadline across routing/retries, reserving time for transport and detach cleanup.
            using var mobileStepScope = _testPlatform > 0
                ? _mcpService.BeginMobileStep(
                    DateTimeOffset.UtcNow.AddSeconds(Math.Max(0, _currentStepTimeoutSeconds - 5)),
                    cancellationToken)
                : null;
            var stepLabel = $"Step{step.StepNo}";
            string routedToolName = "";     /* LLM Agent 路由到的 MCP 工具名 */
            string routedToolArgs = "";     /* LLM Agent 路由到的 MCP 工具参数 */

            /* Spec: single-owner-session-lifecycle/spec.md Change 3 — Per-Step Heartbeat
             * Update LastStepTime before each step so CleanGhostRunningAsync can
             * distinguish truly-stuck cases (no step progress) from slow-but-active
             * cases (LLM call / recording wait / long verify). Without this update,
             * LastStepTime stays null → CleanGhostRunningAsync falls back to legacy
             * StartRunTime-based judgment → misjudges slow steps as ghost → releases
             * session mid-case → "Session does not exist" on the next step.
             *
             * Fire-and-forget is intentionally avoided: a slow DB write is preferable
             * to a missed heartbeat, because a missed heartbeat causes the exact
             * root cause this spec is eliminating. */
            try
            {
                var heartbeatBll = new TestCaseRunHistoryEntityBLL();
                await heartbeatBll.UpdateLastStepTimeAsync(runGuid, stepStart);
            }
            catch (Exception hbEx)
            {
                /* Non-fatal: heartbeat failure must not break step execution.
                 * Log so the issue is visible but proceed with the step. */
                LogHelper.Warn(
                    $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                    $"UpdateLastStepTimeAsync failed (non-fatal): {hbEx.Message}");
            }

            /* P2-Fix: 复合步骤检测（Run Standard 不拆分 StepNo，提示用户 Run From Start）
               检测 "input X, then click key enter" / "fill X and press enter" / "输入 X 然后按回车" 等复合步骤。
               原因：LLM Router 无法在单步骤内同时处理 fill + keyboard，
                     且会把带引号的变量值截断。Run Standard 不改 StepNo，
                     所以标记失败并提示用户 Run From Start（标准化阶段会拆分）。 */
            if (_testPlatform != 1 && runMode != "start" && IsCompoundFillEnterStep(step.Action))
            {
                var compoundMsg = "Compound step detected (fill + keyboard Enter). " +
                                  "Please Run From Start to let the standardization phase split it into separate steps.";
                LogHelper.Info(
                    $"[StepExecutor] runGuid={runGuid}, {stepLabel}: P2-Compound detected, " +
                    $"action=\"{step.Action}\" → suggest Run From Start");

                return new StepExecutionResult
                {
                    StepNo = step.StepNo,
                    Status = "failed",
                    Reason = compoundMsg,
                    RootCauseCode = "COMPOUND_STEP"
                };
            }

            /* Spec: single-owner-session-lifecycle/spec.md Change 6 — Remove Session Gate Self-Healing
             * Session missing during step execution is a hard fail (NOT auto-rebuilt).
             * Root cause must be visible (Phase2 didn't create session OR session was released mid-run),
             * not masked by self-healing. Replaced the previous auto-rebuild logic.
             * P-Appium-NoBrowser: App 平台无 Playwright 会话（Phase2 已跳过），不做此门。 */
            if (!AppiumExecutionGuards.ShouldSkipBrowserSession(_testPlatform))
            try
            {
                bool sessionExists = await _mcpService.GetSessionStatusAsync(runGuid);
                if (!sessionExists)
                {
                    LogHelper.Warn(
                        $"[SessionGate] runGuid={runGuid}, {stepLabel}: session missing — failing step (no auto-rebuild)");
                    return new StepExecutionResult
                    {
                        StepNo = step.StepNo,
                        Status = "failed",
                        Reason = "Session does not exist (root cause: investigate why Phase2 didn't create session OR why session was released mid-run)",
                        RootCauseCode = "SESSION_MISSING"
                    };
                }
            }
            catch (Exception sessionCheckEx)
            {
                /* Non-fatal: session check failure must not break step execution.
                 * The step will fail naturally if the session is truly missing. */
                LogHelper.Warn(
                    $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                    $"GetSessionStatusAsync threw (non-fatal): {sessionCheckEx.Message}");
            }

            /* P1: 重置当前 step 的 EAD 缓存 */
            _currentEadId = null;
            _currentEadActualLabel = null;
            _currentEadOriginalAlias = null;

            /* P0-HealRouter: Step1 前快速采集 DOM 信号（< 300ms）。
             * 后续 Step N 的 signal 在 Step N-1 verify 成功时已采集，无需重复。 */
            if (step.StepNo == 1 && _lastStepHealSignal == null
                && !AppiumExecutionGuards.ShouldSkipBrowserSession(_testPlatform))
            {
                try
                {
                    var collectResult = await _mcpService.McpCollectHealSignal(runGuid);
                    var healSignalJson = collectResult?.GetValue("heal_signal") as JObject;
                    if (healSignalJson != null)
                    {
                        _lastStepHealSignal = HealSignal.ExtractFromAuditSummary(healSignalJson);
                        if (_lastStepHealSignal != null)
                        {
                            LogHelper.Info(
                                $"[HealSignal] runGuid={runGuid}, {stepLabel}: " +
                                $"pre-step collect (Step1) | {_lastStepHealSignal.ToDiagString()}");
                            /* P1-埋点: HealSignal 采集写入 DebugInfo */
                            try
                            {
                                var sigEntry = DebugInfoCollector.HealSignal(
                                    signalSummary: $"Step1 pre-collect: {_lastStepHealSignal.ToDiagString()}",
                                    stepAction: step.Action,
                                    testCaseId: testCaseId,
                                    stepNo: step.StepNo,
                                    diagJson: healSignalJson.ToString());
                                _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { sigEntry }, runGuid), "SaveDebugInfo-SigEntry");
                            }
                            catch (Exception sigDebugEx)
                            {
                                LogHelper.Warn($"[HealSignal] DebugInfo write failed: {sigDebugEx.Message} | Inner: {sigDebugEx.InnerException?.Message} | Stack: {sigDebugEx.StackTrace?.Substring(0, Math.Min(300, sigDebugEx.StackTrace?.Length ?? 0))}");
                            }
                        }
                    }
                }
                catch (Exception collectEx)
                {
                    LogHelper.Warn($"[HealSignal] Step1 pre-collect failed (non-fatal): {collectEx.Message}");
                }
            }

            try
            {
                /* ── P1: ElementAliasDictionary (EAD) 硬覆盖 ──
                 * 在 LLM 路由之前，根据 IntentHint.Label 查询 EAD 表。
                 * 分级置信度：
                 *   - 高（manual + success>=1）：硬覆盖 label
                 *   - 中（auto_learn + success>=3 + hit>=3）：硬覆盖 label
                 *   - 低（其他）：仅日志，不覆盖
                 * 锁定脚本路径跳过 EAD（已验证过的脚本不需要 auto-healing）。 */
                if (_projectId > 0 && string.IsNullOrEmpty(step.LockedStepScript))
                {
                    try
                    {
                        var resolvedHintForEad = ResolveStepIntentHint(step);
                        /* P1-Fix: EAD alias 取值 — Label 优先，Label 为空时回退到 Value（不限 navigate）。
                         *   原逻辑只允许 navigate 才回退 Value，导致 click text/icon/Action列菜单项等
                         *   Label 空+值在 Value 的步骤无法命中 EAD（如 "点击'Today'文本" Today→Now）。
                         *   标记 eadAliasFromValue 供后续覆盖逻辑按来源字段回写。 */
                        string eadAlias = resolvedHintForEad?.Label;
                        bool eadAliasFromValue = false;
                        if (string.IsNullOrEmpty(eadAlias)
                            && resolvedHintForEad != null
                            && !string.IsNullOrEmpty(resolvedHintForEad.Value))
                        {
                            eadAlias = resolvedHintForEad.Value;
                            eadAliasFromValue = true;
                        }
                        if (resolvedHintForEad != null && !string.IsNullOrEmpty(eadAlias))
                        {
                            string eadContext = _caseContext.CurrentBlade ?? _caseContext.CurrentUrl ?? "";
                            var eadRecord = await _elementAliasBll.QueryAsync(_projectId, eadAlias, eadContext);
                            if (eadRecord != null)
                            {
                                await _elementAliasBll.IncrementHitCountAsync(eadRecord.Id ?? 0);
                                _currentEadId = eadRecord.Id;
                                /* P1-Fix-EAD-PostRoute: 缓存 ActualLabel，供 LLM Router 后处理强制覆盖 args */
                                _currentEadActualLabel = eadRecord.ActualLabel;
                                _currentEadOriginalAlias = eadAlias;

                                bool shouldHardOverride = false;
                                string confidenceLevel = "none";

                                if (eadRecord.IsManual == 1 && eadRecord.SuccessCount >= 1)
                                {
                                    shouldHardOverride = true;
                                    confidenceLevel = "high (manual+verified)";
                                }
                                else if (eadRecord.IsManual == 0 && eadRecord.SuccessCount >= 3 && eadRecord.HitCount >= 3)
                                {
                                    shouldHardOverride = true;
                                    confidenceLevel = "medium (auto+verified x3)";
                                }
                                else
                                {
                                    confidenceLevel = $"low (manual={eadRecord.IsManual}, success={eadRecord.SuccessCount}, hit={eadRecord.HitCount})";
                                    LogHelper.Info(
                                        $"[StepExecutor-EAD] runGuid={runGuid}, {stepLabel}: " +
                                        $"EAD low confidence hit: Alias='{eadAlias}' → '{eadRecord.ActualLabel}' ({confidenceLevel}), no override");
                                }

                                if (shouldHardOverride && !string.IsNullOrEmpty(eadRecord.ActualLabel)
                                    && eadRecord.ActualLabel != eadAlias)
                                {
                                    string originalAlias = eadAlias;
                                    /* P1-Fix: 按 alias 来源字段回写覆盖值，避免下游消费原始未覆盖值。
                                     *   - alias 来自 Value（click text/icon/Action列菜单项 等 Label 空场景）→ 覆盖 Value
                                     *   - alias 来自 Label（click button/link/tab/dropdown 等）→ 覆盖 Label
                                     *   - navigate 始终从 Value 取，eadAliasFromValue=true，自然走 Value 覆盖分支
                                     *   原 Bug1：alias 从 Value 取但只覆盖 Label，导致 click_text 下游仍读 Value="Today"
                                     *   原 Bug2：LLM 标准化时把 "Today" 同时写入 Label 和 Value，alias 从 Label 取到（eadAliasFromValue=false）
                                     *           只覆盖 Label，但下游 click_text 读 Value="Today" 仍是原值 → 同步覆盖 Value
                                     *   修复：alias 来自 Label 但 Value 字段值与 alias 相同时，同步覆盖 Value（click text/icon/cell 场景）*/
                                    bool overrideValueField = eadAliasFromValue || resolvedHintForEad.Action == "navigate";
                                    bool syncOverrideValue = !overrideValueField
                                        && !string.IsNullOrEmpty(resolvedHintForEad.Value)
                                        && string.Equals(resolvedHintForEad.Value, eadAlias, StringComparison.OrdinalIgnoreCase);
                                    string overrideFieldName;
                                    if (overrideValueField)
                                    {
                                        resolvedHintForEad.Value = eadRecord.ActualLabel;
                                        overrideFieldName = "Value";
                                    }
                                    else
                                    {
                                        resolvedHintForEad.Label = eadRecord.ActualLabel;
                                        overrideFieldName = "Label";
                                        if (syncOverrideValue)
                                        {
                                            resolvedHintForEad.Value = eadRecord.ActualLabel;
                                            overrideFieldName = "Label+Value(sync)";
                                        }
                                    }
                                    /* 同步回写 step.IntentHint JSON，供 Router/Executor 消费 */
                                    step.IntentHint = JsonConvert.SerializeObject(new
                                    {
                                        context = resolvedHintForEad.Context,
                                        action = resolvedHintForEad.Action,
                                        target_type = resolvedHintForEad.TargetType,
                                        label = resolvedHintForEad.Label,
                                        value = resolvedHintForEad.Value,
                                        column = resolvedHintForEad.Column,
                                        row = resolvedHintForEad.Row,
                                        inherits_label_from = resolvedHintForEad.InheritsLabelFrom,
                                        wait_navigation = resolvedHintForEad.WaitNavigation,
                                        expected = resolvedHintForEad.Expected,
                                        // P-Fix-ContainerAnchor: inject container_anchor from EAD.
                                        container_anchor = !string.IsNullOrEmpty(eadRecord.ContainerAnchorJson)
                                            ? JToken.Parse(eadRecord.ContainerAnchorJson) : null,
                                        // P3-RecordedLocator: preserve recorded_locator from the
                                        // resolved hint (EAD override only changes label, not locator).
                                        recorded_locator = !string.IsNullOrEmpty(resolvedHintForEad.RecordedLocator)
                                            ? JToken.Parse(resolvedHintForEad.RecordedLocator) : null
                                    });
                                    LogHelper.Info(
                                        $"[StepExecutor-EAD] runGuid={runGuid}, {stepLabel}: " +
                                        $"EAD hard override [{confidenceLevel}]: {overrideFieldName} '{originalAlias}' → '{eadRecord.ActualLabel}'" +
                                        (!string.IsNullOrEmpty(eadRecord.ContainerAnchorJson) ? " + container_anchor" : ""));
                                }
                                // P-Fix-ContainerAnchor: even without label override, inject
                                // container_anchor if EAD has one. This enables hand-written NL
                                // steps (e.g., "toggle QA") to get the container anchor from EAD.
                                else if (shouldHardOverride && !string.IsNullOrEmpty(eadRecord.ContainerAnchorJson)
                                    && string.IsNullOrEmpty(resolvedHintForEad.ContainerAnchor))
                                {
                                    resolvedHintForEad.ContainerAnchor = eadRecord.ContainerAnchorJson;
                                    step.IntentHint = JsonConvert.SerializeObject(new
                                    {
                                        context = resolvedHintForEad.Context,
                                        action = resolvedHintForEad.Action,
                                        target_type = resolvedHintForEad.TargetType,
                                        label = resolvedHintForEad.Label,
                                        value = resolvedHintForEad.Value,
                                        column = resolvedHintForEad.Column,
                                        row = resolvedHintForEad.Row,
                                        inherits_label_from = resolvedHintForEad.InheritsLabelFrom,
                                        wait_navigation = resolvedHintForEad.WaitNavigation,
                                        expected = resolvedHintForEad.Expected,
                                        container_anchor = JToken.Parse(eadRecord.ContainerAnchorJson),
                                        // P3-RecordedLocator: preserve recorded_locator from the
                                        // resolved hint (anchor injection does not change locator).
                                        recorded_locator = !string.IsNullOrEmpty(resolvedHintForEad.RecordedLocator)
                                            ? JToken.Parse(resolvedHintForEad.RecordedLocator) : null
                                    });
                                    LogHelper.Info(
                                        $"[StepExecutor-EAD] runGuid={runGuid}, {stepLabel}: " +
                                        $"EAD container_anchor injected (no label override needed)");
                                }
                                /* P1-埋点: EAD 命中写入 DebugInfo */
                                try
                                {
                                    var eadEntry = DebugInfoCollector.EADEvent(
                                        eventType: shouldHardOverride ? "hard-override" : "hit",
                                        alias: eadAlias,
                                        resolvedSelector: eadRecord.ActualLabel,
                                        testCaseId: testCaseId,
                                        stepNo: step.StepNo,
                                        suggestion: shouldHardOverride ? $"Label overridden: {eadRecord.ActualLabel}" : null);
                                    _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { eadEntry }, runGuid), "SaveDebugInfo-EadEntry");
                                }
                                catch (Exception eadDebugEx)
                                {
                                    LogHelper.Warn($"[EAD] DebugInfo write failed: {eadDebugEx.Message}");
                                }
                            }
                            else
                            {
                                /* EAD 未命中：记录便于排查（可能 EAD 表无此 alias 记录） */
                                LogHelper.Info(
                                    $"[StepExecutor-EAD] runGuid={runGuid}, {stepLabel}: " +
                                    $"EAD miss: no record for Alias='{eadAlias}', ProjectId={_projectId}, Context='{eadContext}'");
                                /* P1-埋点: EAD 未命中写入 DebugInfo */
                                try
                                {
                                    var eadMissEntry = DebugInfoCollector.EADEvent(
                                        eventType: "miss",
                                        alias: eadAlias,
                                        resolvedSelector: null,
                                        testCaseId: testCaseId,
                                        stepNo: step.StepNo,
                                        suggestion: "Consider adding EAD record for this alias");
                                    _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { eadMissEntry }, runGuid), "SaveDebugInfo-EadMissEntry");
                                }
                                catch (Exception eadMissDebugEx)
                                {
                                    LogHelper.Warn($"[EAD-miss] DebugInfo write failed: {eadMissDebugEx.Message}");
                                }
                            }
                        }
                        else
                        {
                            /* eadAlias 为空：IntentHint 无 Label 且无 Value（navigate），无法查询 EAD */
                            LogHelper.Info(
                                $"[StepExecutor-EAD] runGuid={runGuid}, {stepLabel}: " +
                                $"EAD skip: empty alias (Label='', Value='{resolvedHintForEad?.Value}'), Action='{resolvedHintForEad?.Action}'");
                        }
                    }
                    catch (Exception eadEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-EAD] runGuid={runGuid}, {stepLabel}: " +
                            $"EAD query failed (non-fatal): {eadEx.Message}");
                    }
                }

                /* ── 脚本来源选择 ──
                   Verify 步骤: Universal VerifyEngine 优先（跳过 locked LLM 验证脚本）
                   其他步骤: locked script 优先 */
                string scriptBase64 = null;
                string executionSource = "llm"; /* 默认标记来源 */
                /* P-Appium-ResultContract: 本步已获得 Appium 裁决后置为非 null
                 * （passed 或 failed 均计入）。非 null 期间下游所有会再次调用执行型
                 * 工具的分支（prefetch 消费 / LLM fallback / B4 / McpExecuteScript /
                 * locked + B1 重试）一律跳过 — 动作已在设备上恰好执行一次。
                 * Web (=0) 恒为 null，不参与任何分支。 */
                IntentDirectResult appiumVerdict = null;
                /* P3 (v6 Spec): IntentHint.action == "verify" is the schema-driven
                 * source of truth for verify routing. The NL heuristic
                 * IsReadOnlyStep remains as a fallback for steps without a
                 * parsed IntentHint (e.g., legacy NL-only test steps). Either
                 * trigger qualifies the step for VerifyEngine routing —
                 * ShouldBypassVerifyEngine below still filters out form
                 * checkbox/radio selections that were mis-standardized as
                 * action="verify" (see StepActionSemantics.ShouldBypassVerifyEngine). */
                bool isVerifyStep = IsReadOnlyStep(step.Action, step.Expectation)
                    || IsIntentHintVerifyAction(step);
                bool bypassVerifyEngine = ShouldBypassVerifyEngine(step);

                /* P-Appium-VerifyNotChecked (Task 3.4): universal_verify_executor 无
                 * appium 分支（verify_dispatch.py 零 appium 命中）— App 用例 verify 步骤
                 * 会生成 Web 验证脚本并被 execute_script 误执行到设备 session。App 平台
                 * 对"真验证步骤"（会进 VerifyEngine 的步骤；表单勾选等 bypass 步骤除外，
                 * 它们是真实动作）整链跳过：不调 UNIVERSAL_VERIFY_TOOL、不产出/不执行
                 * Web 验证脚本、不走 IntentDirect/LLM fallback，验证结论记 not_checked，
                 * 步骤终局失败（与修复前 App verify 必败的终局一致，但不再执行任何东西）。
                 * Web (=0) 不可达，字节不变。
                 * P-Appium-VerifyViaIntent: App verify 步骤先走 IntentDirect —
                 * appium_intent_adapter 把 verify 映射为 find_element（弱存在性检查），
                 * 裁决与 click 步骤同形；仅当 IntentDirect 无裁决（hint 缺失/字段不全/
                 * 传输错误）时才落到 not_checked 终局失败。下方 VerifyEngine 块与
                 * L4982 IntentDirect 门都排除 verify 步骤，因此设备动作恰好执行一次。 */
                bool appiumVerifyNotChecked = false;
                if (_testPlatform == 1)
                {
                    appiumVerdict = await ExecuteViaIntentHintDirectAsync(step, runGuid, stepLabel)
                        ?? new IntentDirectResult
                        {
                            ExecutionSource = "appium",
                            AppiumVerdict = "failed",
                            AppiumError = "Android LLM step could not be dispatched"
                        };
                    executionSource = appiumVerdict.ExecutionSource;
                    routedToolName = appiumVerdict.RoutedToolName;
                    routedToolArgs = appiumVerdict.RoutedToolArgs;
                }
                else if (AppiumExecutionGuards.ShouldRouteVerifyViaIntentDirect(
                        _testPlatform, isVerifyStep, bypassVerifyEngine))
                {
                    var verifyDirectResult = await ExecuteViaIntentHintDirectAsync(
                        step, runGuid, stepLabel);
                    if (verifyDirectResult?.AppiumVerdict != null)
                    {
                        appiumVerdict = verifyDirectResult;
                        executionSource = verifyDirectResult.ExecutionSource;
                        routedToolName = verifyDirectResult.RoutedToolName;
                        routedToolArgs = verifyDirectResult.RoutedToolArgs;
                        LogHelper.Info(
                            $"[StepExecutor-AppiumVerifyViaIntent] runGuid={runGuid}, {stepLabel}: " +
                            $"verify routed to structured intent (find_element presence check), " +
                            $"verdict={verifyDirectResult.AppiumVerdict}");
                    }
                    else
                    {
                        appiumVerifyNotChecked = true;
                    }
                }
                if (appiumVerifyNotChecked)
                {
                    LogHelper.Warn(
                        $"[StepExecutor-AppiumVerifyNotChecked] runGuid={runGuid}, {stepLabel}: " +
                        $"verify engine has no appium branch — verification not_checked, " +
                        $"step fails terminally without any execution-type tool call " +
                        $"(action='{step.Action}', expectation='{step.Expectation}')");

                    var notCheckedObj = new JObject
                    {
                        ["status"] = "failed",
                        ["error"] = "verification not performed on appium platform (not_checked): " +
                            "universal verify engine has no appium branch",
                        ["execution_source"] = "appium_not_checked",
                        ["_l1_verify"] = new JObject { ["appium_verify"] = "not_checked" }
                    };
                    string notCheckedActual = SecurityHelper.Base64Encoded(
                        JsonConvert.SerializeObject(notCheckedObj));

                    await _resultService.SaveRunResult(runGuid, scheme, testCase, certificate,
                        $"{step.StepNo}. {step.Action}", step.Expectation,
                        "", notCheckedActual, "", "", testCaseId, environmentId, suiteId,
                        step.McpToolCallName, step.UseMcpToolCall, step.McpToolCallInput);

                    return new StepExecutionResult
                    {
                        StepNo = step.StepNo,
                        Status = "failed",
                        Reason = "verification not performed on appium platform (not_checked)"
                    };
                }

                /* 表单 checkbox/radio 勾选操作跳过 VerifyEngine（StepActionSemantics）：
                 * "Check the 'External Resource' option/checkbox" 曾被 ^check\b 误判为 verify，
                 * 导致 universal_verify_executor 短路 LLM 路由。 */
                if (isVerifyStep && !bypassVerifyEngine && appiumVerdict == null)
                {
                    try
                    {
                        /* P-VarMemory: {{var}} 占位符已在循环顶部解析，这里直接使用已解析的 step */
                        /* P-Fix-ExpectedRef: Pass StepVariables to VerifyIntentBuilder so
                         * assertion.expected with {{step_N}} / {{var_name}} can be resolved
                         * from values captured by prior steps (cross-step verification). */
                        var verifyIntentJson = VerifyIntentBuilder.Build(step, GetIntentHintJson(step),
                            _caseContext?.StepVariables,
                            _caseContext?.StepVariableActions,
                            _caseContext?.StepVariableLabels);
                        if (!string.IsNullOrEmpty(verifyIntentJson))
                        {
                            /* P-Snapshot: pass StepVariables JSON to universal_verify_executor so
                             * verify_runtime's state_changed assertion can read step_<ref_step>_snapshot
                             * entries (captured by prior action steps). Snapshot values are re-parsed
                             * as nested objects (not strings) so verify_runtime's isinstance(_snapshot,
                             * dict) check passes. Empty StepVariables → "{}" to prevent null crashes. */
                            /* P-Appium-PlatformRoute: platform>0 → inject numeric platform
                             * into verify intent (universal_verify_executor also routes on it).
                             * P-Role-DeviceRoute: 叠加 device_profile 注入（幂等）。 */
                            var verifyArgs = new Dictionary<string, object>
                            {
                                { "intent", InjectDeviceProfileIntoIntentJson(
                                    InjectPlatformIntoIntentJson(verifyIntentJson, _testPlatform),
                                    _testPlatform, _deviceProfileBase64) },
                                { "expectation", VerifyIntentBuilder.ResolveVerifyText(step) },
                                { "step_variables", BuildStepVariablesJsonForVerify() }
                            };
                            var verifyToolResult = await _mcpService.CallOneFormaToolAsync(
                                OrchestratorToolRouter.UNIVERSAL_VERIFY_TOOL, verifyArgs);

                            if (verifyToolResult.IsSuccess)
                            {
                                var verifyScript = await DownloadScriptFromToolResult(verifyToolResult.Content);
                                if (!string.IsNullOrEmpty(verifyScript))
                                {
                                    scriptBase64 = verifyScript;
                                    executionSource = $"mcp:{OrchestratorToolRouter.UNIVERSAL_VERIFY_TOOL}";
                                    routedToolName = OrchestratorToolRouter.UNIVERSAL_VERIFY_TOOL;
                                    routedToolArgs = verifyIntentJson;
                                    LogHelper.Info(
                                        $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                                        $"Universal VerifyEngine succeeded (priority over locked), source={executionSource}");
                                }
                            }
                            else
                            {
                                LogHelper.Info(
                                    $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                                    $"Universal VerifyEngine unavailable: {verifyToolResult.ErrorMessage}");
                            }
                        }
                    }
                    catch (Exception verifyEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                            $"Universal VerifyEngine exception: {verifyEx.Message}");
                    }
                }

                /* ── Phase 2: CapabilityLearned fast-path ──
                 * Query learned capabilities BEFORE locked script and LLM routing.
                 * Hit (confidence >= 0.5) → call structured_intent_executor with learned
                 *   IntentHintJson directly, skipping the expensive RouteViaLlmAsync call.
                 * Miss → fall through to locked script → LLM path (unchanged).
                 * Only applies to non-verify steps (verify steps already handled by VerifyEngine)
                 * and only when projectId is known.
                 * Spec: stepwise-sedimentation/spec.md §5 */
                _currentStepLearnedId = 0; /* reset per step */
                /* P-Fix-Lazy-Invalidation (Task 4): reset hash-mismatch tracking per step */
                _currentStepHashMismatch = false;
                _currentStepOldTemplateHash = null;
                /* P-Fix-FastPathPriority: FastPath must NOT override locked script.
                 * Original bug: FastPath (Phase 2) runs BEFORE locked script (Phase 3),
                 * so a stale/wrong learned capability hijacks execution even when a
                 * valid locked script exists. Step 9 had a working locked script but
                 * FastPath matched cap#997196137305743360 (scroll action not supported)
                 * → Step 9 failed despite having a locked script.
                 * Fix: skip FastPath when a locked script is available. Locked script
                 * represents a verified, human/AI-approved execution path and must
                 * take priority over auto-learned capabilities. */
                /* P-Appium-NoFastPath (Task 3.3): App 用例不应有沉淀的 Web capability
                 * 脚本；命中 learned 脚本并 execute_script 到设备 session 属于误执行，
                 * 防御性跳过 FastPath（Web (=0) 不受影响）。 */
                if (string.IsNullOrEmpty(scriptBase64) && !isVerifyStep && _projectId > 0
                    && string.IsNullOrEmpty(step.LockedStepScript)
                    && !AppiumExecutionGuards.ShouldSkipFastPath(_testPlatform))
                {
                    /* P-Fix-RangePicker: skip fast-path for RangePicker continuous steps.
                     * Range values containing '~' must go through TryRouteRangePicker pre-route
                     * to preserve the full range value and label. Cached IntentHint from
                     * previous wrong runs (where LLM split the range) would cause only Start
                     * or only End to be selected → OK button never enables.
                     * Detection: step.Action contains '~' and 'date picker' (case-insensitive). */
                    bool isRangePickerStep = false;
                    if (!string.IsNullOrEmpty(step.Action))
                    {
                        var act = step.Action;
                        isRangePickerStep = act.Contains("~")
                            && (act.IndexOf("date picker", StringComparison.OrdinalIgnoreCase) >= 0
                                || act.IndexOf("datepicker", StringComparison.OrdinalIgnoreCase) >= 0
                                || act.IndexOf("range picker", StringComparison.OrdinalIgnoreCase) >= 0
                                // P-Fix-CJKKeywords: 中英文双语 — 日期选择器/日期范围/时间选择器/日期选择
                                || act.IndexOf("日期选择器", StringComparison.Ordinal) >= 0
                                || act.IndexOf("日期范围", StringComparison.Ordinal) >= 0
                                || act.IndexOf("时间选择器", StringComparison.Ordinal) >= 0
                                || act.IndexOf("日期选择", StringComparison.Ordinal) >= 0);
                    }
                    if (isRangePickerStep)
                    {
                        LogHelper.Info(
                            $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                            $"skipping fast-path for RangePicker step (value contains '~'), will use pre-route");
                    }
                    else
                    {
                    try
                    {
                        var fastPathHint = ResolveStepIntentHint(step);
                        /* P-Fix-AgainStep: skip FastPath for "again"/"repeat" steps.
                         * When the step action contains "again" or "repeat", the page state has
                         * changed from the first execution (e.g., sort icon changes after first click,
                         * toggle state changes after first toggle). The cached code from the first
                         * execution may not work for the second execution.
                         * Bug: sort icon steps (step 4 succeeds → sedimented → step 6 "again" hits
                         * cache → fails because icon changed from lucide-arrow-up-down to lucide-arrow-up).
                         * Fix: route "again" steps to LLM for fresh code generation. */
                        string _againStepAction = (step?.Action ?? "").ToLowerInvariant();
                        bool _isAgainStep = _againStepAction.Contains(" again") || _againStepAction.Contains(" repeat")
                            // P-Fix-CJKKeywords: 中英文双语 — 再次/重复/重新
                            || _againStepAction.Contains("再次") || _againStepAction.Contains("重复") || _againStepAction.Contains("重新");
                        if (_isAgainStep)
                        {
                            LogHelper.Info(
                                $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                $"SKIP fast-path (again/repeat step — page state may have changed from first execution), " +
                                $"falling back to LLM routing");
                        }
                        else if (fastPathHint != null && !string.IsNullOrEmpty(fastPathHint.Action))
                        {
                            string fastPathProject = ResolveProjectKey(_projectId);
                            /* P-Fix-FastPath: pass targetType so candidate query filters by it.
                             * Without this, click:button (conf=0.9) could be returned for a
                             * click:link step → wrong IntentHintJson → wrong locator strategy. */
                            /* P5 (v6 Spec): pass current template hash to filter out stale
                             * cached capabilities whose stored hash differs from the current
                             * MCP-side template version. Lazily fetched on first FastPath
                             * hit per case execution, cached in _templateHash for reuse.
                             * Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354) */
                            string currentTemplateHash = await EnsureTemplateHashAsync();
                            /* P-Fix-Lazy-Invalidation (Task 4): do NOT pass currentTemplateHash
                             * to QueryAsync. The old behavior filtered out hash-mismatch records
                             * at the SQL level → every step fell back to LLM → 429 avalanche
                             * under parallel case load.
                             * New behavior: query returns ALL active candidates regardless of hash.
                             * Hash mismatch is detected after hit (below) and handled lazily —
                             * the cached script is still attempted; on success → migrate hash;
                             * on failure → existing closed-loop DeleteAsync removes the record.
                             * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
                             *       MODIFIED Requirement: FastPath 缓存失效策略 */
                            var learnedQuery = await _capabilityLearnedBll.QueryAsync(
                                fastPathProject, fastPathHint.Context, fastPathHint.Action,
                                targetType: fastPathHint.TargetType, topN: 1,
                                templateHash: null);
                            if (learnedQuery != null && learnedQuery.Tag == 1
                                && learnedQuery.Data != null && learnedQuery.Data.Count > 0)
                            {
                                var learned = learnedQuery.Data[0];
                                /* P-Fix-Lazy-Invalidation (Task 4): detect hash mismatch AFTER hit.
                                 * Stored hash differs from current → mark for lazy invalidation.
                                 * Wildcard (empty stored hash) is treated as match (pre-P5 records
                                 * or freshly migrated). The cached script is still attempted;
                                 * on success → UpdateTemplateHashAsync migrates the hash (auto-migration);
                                 * on failure → existing DeleteAsync closed-loop handles removal.
                                 * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
                                 *       MODIFIED Requirement: FastPath 缓存失效策略 */
                                string storedTemplateHash = learned.TemplateHash ?? "";
                                if (!string.IsNullOrEmpty(currentTemplateHash)
                                    && !string.IsNullOrEmpty(storedTemplateHash)
                                    && !string.Equals(storedTemplateHash, currentTemplateHash,
                                        StringComparison.Ordinal))
                                {
                                    _currentStepHashMismatch = true;
                                    _currentStepOldTemplateHash = storedTemplateHash;
                                    LogHelper.Info(
                                        $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                        $"hash mismatch detected (cap#{learned.Id}, stored='{storedTemplateHash.Substring(0, 8)}...' " +
                                        $"vs current='{currentTemplateHash.Substring(0, 8)}...'). " +
                                        $"Lazy invalidation: will attempt cached script; on success migrate hash, " +
                                        $"on failure delete entry.");
                                }
                                /* confidence threshold: >= 0.5 to use fast-path
                                 * (below 0.5 may be stale or unstable, let LLM handle) */
                                if (learned.Confidence >= 0.5m
                                    && !string.IsNullOrEmpty(learned.IntentHintJson))
                                {
                                    /* P-Fix-FastPathLabelGate: 根源修复 FastPath 误命中
                                     * FastPath 用四元组 (Project, Context, Action, TargetType) 匹配，
                                     * 但不包含 Label。同一页面多个 tab/button/input 共享四元组时，
                                     * 会导致 Step A 的缓存被 Step B 误命中。
                                     *
                                     * 根源修复：Label 双向严格匹配
                                     * - 双方都有 label：必须匹配（不区分大小写），否则跳过
                                     * - 一方有 label 另一方没有：跳过（可能不是同一个元素）
                                     * - 双方都没有 label：允许命中（如 navigate 等无目标元素操作）
                                     *
                                     * 覆盖场景：
                                     * 1. "Audit Logs" tab 缓存被 "Max Txn Combos" tab 误用 → label 不匹配，跳过
                                     * 2. "Fill 'bulk_upload'" 缓存被 "Clear" 误用 → label 匹配(Search)，但 value 需 clear 特例处理
                                     * 3. step 无 label 但缓存有 label → 跳过（可能不是同一个元素）
                                     * 4. step 有 label 但缓存无 label → 跳过（可能不是同一个元素）
                                     */
                                    bool labelMismatch = false;
                                    string stepLabelValue = (fastPathHint.Label ?? "").Trim();
                                    string cachedLabelValue = "";
                                    /* P-Fix-FastPathContainerAnchorGate: extend label gate to also
                                     * compare container_anchor.heading when label is absent.
                                     *
                                     * Root cause: FastPath's four-tuple (Project, Context, Action,
                                     * TargetType) cannot distinguish two same-kind no-label controls
                                     * in different cards. Step3 "Toggle switch in [QA] card" and
                                     * Step4 "Toggle switch in [Rush Job] card" share the same
                                     * four-tuple (page/toggle/switch), both have label="". The
                                     * recorder captures the nearest card heading as
                                     * container_anchor.heading (e.g., "QA" vs "Rush Job"), so we
                                     * gate on it as a secondary key when label is empty.
                                     *
                                     * Evidence (runGuid=8f6c2b8b, 2026-07-17):
                                     *   - cap#998 IntentHintJson: heading="QA"
                                     *   - Step3 intent_hint: heading="QA" (label="") -> correct hit
                                     *   - Step4 intent_hint: heading="Rush Job" (label="") -> WRONG
                                     *     hit on cap#998 -> clicked QA switch -> Step5 verify failed
                                     *
                                     * Gate rules (mirror label gate semantics):
                                     *   - Both have heading: must match (case-insensitive)
                                     *   - One has heading, the other does not: skip fast-path
                                     *   - Neither has heading: allow hit (e.g., navigate steps) */
                                    string stepHeadingValue = "";
                                    string cachedHeadingValue = "";
                                    try
                                    {
                                        var cachedJo = JObject.Parse(learned.IntentHintJson);
                                        cachedLabelValue = (cachedJo["label"]?.Value<string>() ?? "").Trim();
                                        var cachedAnchor = cachedJo["container_anchor"] as JObject;
                                        if (cachedAnchor != null)
                                        {
                                            cachedHeadingValue = (cachedAnchor["heading"]?.Value<string>() ?? "").Trim();
                                        }
                                        if (!string.IsNullOrEmpty(fastPathHint.ContainerAnchor))
                                        {
                                            try
                                            {
                                                var stepAnchorJo = JObject.Parse(fastPathHint.ContainerAnchor);
                                                stepHeadingValue = (stepAnchorJo["heading"]?.Value<string>() ?? "").Trim();
                                            }
                                            catch { /* ignore parse error — treat as no heading */ }
                                        }

                                        bool stepHasLabel = !string.IsNullOrEmpty(stepLabelValue);
                                        bool cachedHasLabel = !string.IsNullOrEmpty(cachedLabelValue);

                                        if (stepHasLabel && cachedHasLabel)
                                        {
                                            /* Both have label: must match (case-insensitive) */
                                            if (!string.Equals(cachedLabelValue, stepLabelValue,
                                                StringComparison.OrdinalIgnoreCase))
                                            {
                                                labelMismatch = true;
                                            }
                                        }
                                        else if (stepHasLabel != cachedHasLabel)
                                        {
                                            /* One has label, the other does not: skip (different elements) */
                                            labelMismatch = true;
                                        }
                                        else
                                        {
                                            /* Neither has label: fall back to container_anchor.heading
                                             * gate (P-Fix-FastPathContainerAnchorGate). Same rules:
                                             *   - Both have heading: must match
                                             *   - One has heading, the other does not: skip
                                             *   - Neither has heading: allow hit */
                                            bool stepHasHeading = !string.IsNullOrEmpty(stepHeadingValue);
                                            bool cachedHasHeading = !string.IsNullOrEmpty(cachedHeadingValue);
                                            if (stepHasHeading && cachedHasHeading)
                                            {
                                                if (!string.Equals(cachedHeadingValue, stepHeadingValue,
                                                    StringComparison.OrdinalIgnoreCase))
                                                {
                                                    labelMismatch = true;
                                                }
                                            }
                                            else if (stepHasHeading != cachedHasHeading)
                                            {
                                                labelMismatch = true;
                                            }
                                        }

                                        if (labelMismatch)
                                        {
                                            LogHelper.Info(
                                                $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                                $"SKIP fast-path (label/heading mismatch: cached label='{cachedLabelValue}' vs step label='{stepLabelValue}'" +
                                                $", cached heading='{cachedHeadingValue}' vs step heading='{stepHeadingValue}'), " +
                                                $"falling back to LLM routing");
                                        }
                                    }
                                    catch (Exception labelEx)
                                    {
                                        LogHelper.Warn(
                                            $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                            $"label gate parse failed (non-fatal, skip fast-path): {labelEx.Message}");
                                        labelMismatch = true;
                                    }
                                    if (labelMismatch)
                                    {
                                        /* 跳过 FastPath，回退到 LLM 路由 */
                                    }
                                    else
                                    {
                                    /* P-Fix-FastPathValue: merge current step's value/label into
                                     * cached IntentHintJson before passing to tool.
                                     * Without this, select steps reuse a cached IntentHint that
                                     * has no "value" field -> tool picks the first option regardless
                                     * of what the step specifies -> wrong value selected -> false pass.
                                     * Fix: inject fastPathHint.Value and Label into the cached JSON. */
                                    string mergedIntentJson = learned.IntentHintJson;
                                    try
                                    {
                                        var learnedJo = JObject.Parse(learned.IntentHintJson);
                                        bool merged = false;
                                        /* P-Fix-ClearFastPath: 检测 clear 操作，强制将 value 设为 ""
                                         * 避免 FastPath 命中 fill 记录时复用错误的 value（如 "bulk_upload"）
                                         * 场景：Step3 "Fill 'bulk_upload'" 和 Step5 "Clear" 共享四元组
                                         * (Project, Context=form, Action=fill, TargetType=input)
                                         * 不修复则 Step5 会复用 Step3 的 value="bulk_upload" → 输入框没清空 */
                                        string stepActionLower = (step?.Action ?? "").ToLowerInvariant();
                                        bool isClearAction = stepActionLower.Contains("clear")
                                            || stepActionLower.Contains("清空")
                                            || stepActionLower.Contains("清除");
                                        if (isClearAction)
                                        {
                                            learnedJo["value"] = "";
                                            merged = true;
                                        }
                                        else if (!string.IsNullOrEmpty(fastPathHint.Value))
                                        {
                                            var existingValue = learnedJo["value"]?.Value<string>();
                                            if (string.IsNullOrEmpty(existingValue)
                                                || !string.Equals(existingValue, fastPathHint.Value,
                                                    StringComparison.OrdinalIgnoreCase))
                                            {
                                                learnedJo["value"] = fastPathHint.Value;
                                                merged = true;
                                            }
                                        }
                                        if (!string.IsNullOrEmpty(fastPathHint.Label))
                                        {
                                            /* P-Fix-LabelTrim: trim whitespace from cached label and
                                             * overwrite with current step's label when they differ
                                             * (case-insensitive, trimmed comparison).
                                             * Bug: cached label 'Role ' (trailing space) causes combobox
                                             * lookup to use 'Role ' instead of 'Role'. The form template
                                             * _locate_combobox strips internally, but the error message
                                             * and some downstream logic use the raw label.
                                             * Fix: always normalize cached label by trimming, and prefer
                                             * current step's label (more accurate for this run). */
                                            var cachedLabel = learnedJo["label"]?.Value<string>();
                                            var currentStepLabel = fastPathHint.Label;
                                            if (string.IsNullOrEmpty(cachedLabel))
                                            {
                                                learnedJo["label"] = currentStepLabel;
                                                merged = true;
                                            }
                                            else if (!string.Equals(cachedLabel.Trim(), currentStepLabel.Trim(),
                                                StringComparison.OrdinalIgnoreCase))
                                            {
                                                /* Labels differ — current step's label is authoritative */
                                                learnedJo["label"] = currentStepLabel;
                                                merged = true;
                                            }
                                            else if (cachedLabel != cachedLabel.Trim())
                                            {
                                                /* Same label (case-insensitive) but cached has whitespace — trim it */
                                                learnedJo["label"] = currentStepLabel.Trim();
                                                merged = true;
                                            }
                                        }
                                        /* P-Fix-RecordIntentHint: FastPath prefers record_intenthint.
                                         * When the step has a recorder-captured record_intenthint
                                         * (immutable recorder output with recorded_locator +
                                         * container_anchor), inject these selector fields into the
                                         * cached IntentHintJson before passing to the MCP tool.
                                         * This ensures the MCP template's _locate_by_recorded_locator
                                         * (first-priority location strategy) gets the recorder's
                                         * selector data, not just the LLM-standardized label.
                                         * Without this, FastPath uses the cached capability's
                                         * selectors (which may be missing or stale). */
                                        if (!string.IsNullOrEmpty(step?.RecordIntentHint))
                                        {
                                            try
                                            {
                                                var recordJo = JObject.Parse(step.RecordIntentHint);
                                                /* Extract recorded_locator from both top-level and nested paths */
                                                var recRl = recordJo["recorded_locator"]
                                                    ?? recordJo["target"]?["semantic_locator"]?["recorded_locator"];
                                                if (recRl != null && learnedJo["recorded_locator"] == null)
                                                {
                                                    var nestedRl = learnedJo["target"]?["semantic_locator"]?["recorded_locator"];
                                                    if (nestedRl == null)
                                                    {
                                                        learnedJo["recorded_locator"] = recRl.DeepClone();
                                                        merged = true;
                                                    }
                                                }
                                                /* Extract container_anchor from both top-level and nested paths */
                                                var recAnchor = recordJo["container_anchor"]
                                                    ?? recordJo["target"]?["semantic_locator"]?["container_anchor"];
                                                if (recAnchor != null && learnedJo["container_anchor"] == null)
                                                {
                                                    var nestedAnchor = learnedJo["target"]?["semantic_locator"]?["container_anchor"];
                                                    if (nestedAnchor == null)
                                                    {
                                                        learnedJo["container_anchor"] = recAnchor.DeepClone();
                                                        merged = true;
                                                    }
                                                }
                                            }
                                            catch (Exception recEx)
                                            {
                                                LogHelper.Warn(
                                                    $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                                    $"record_intenthint merge failed (non-fatal): {recEx.Message}");
                                            }
                                        }
                                        /* P-Fix-FastPathContext: merge column/row/target_type/context
                                         * fields from current step into cached IntentHintJson.
                                         * Bug: FastPath cache hit reuses cached IntentHintJson as-is,
                                         * but the cached JSON may lack column/row (e.g. table context
                                         * steps where LLM previously succeeded without these fields
                                         * being persisted). When current step has column/row info,
                                         * it must be injected into the cached JSON so the MCP tool
                                         * receives the correct table coordinates.
                                         * Symptom: table click step fails with "column=" (empty)
                                         * because cached JSON has no column field.
                                         * Fix: always overwrite cached fields with current step's
                                         * non-empty values (current step is authoritative). */
                                        if (!string.IsNullOrEmpty(fastPathHint.Column))
                                        {
                                            var cachedColumn = learnedJo["column"]?.Value<string>();
                                            if (!string.Equals(cachedColumn ?? "", fastPathHint.Column,
                                                StringComparison.OrdinalIgnoreCase))
                                            {
                                                learnedJo["column"] = fastPathHint.Column;
                                                merged = true;
                                            }
                                        }
                                        if (!string.IsNullOrEmpty(fastPathHint.Row))
                                        {
                                            var cachedRow = learnedJo["row"]?.Value<string>();
                                            if (!string.Equals(cachedRow ?? "", fastPathHint.Row,
                                                StringComparison.OrdinalIgnoreCase))
                                            {
                                                learnedJo["row"] = fastPathHint.Row;
                                                merged = true;
                                            }
                                        }
                                        if (!string.IsNullOrEmpty(fastPathHint.TargetType))
                                        {
                                            var cachedTargetType = learnedJo["target_type"]?.Value<string>();
                                            if (!string.Equals(cachedTargetType ?? "", fastPathHint.TargetType,
                                                StringComparison.OrdinalIgnoreCase))
                                            {
                                                learnedJo["target_type"] = fastPathHint.TargetType;
                                                merged = true;
                                            }
                                        }
                                        if (!string.IsNullOrEmpty(fastPathHint.Context))
                                        {
                                            var cachedContext = learnedJo["context"]?.Value<string>();
                                            if (!string.Equals(cachedContext ?? "", fastPathHint.Context,
                                                StringComparison.OrdinalIgnoreCase))
                                            {
                                                learnedJo["context"] = fastPathHint.Context;
                                                merged = true;
                                            }
                                        }
                                        /* P-Fix-FastPathResolvedUrl: merge resolved_url /
                                         * resolved_menu_path from current step into cached
                                         * IntentHintJson.
                                         * Bug: FastPath cache hit reuses the learned
                                         * capability's IntentHintJson as-is. Capabilities
                                         * learned BEFORE the harness resolver stage injected
                                         * resolved_url carry a stale hint without it, so the
                                         * MCP template falls back to label-driven
                                         * _navigate_menu and fails with "Navigation target
                                         * 'X' not found" (Evidence: 2026-09-02 DealForce
                                         * batch runGuid — Step1 source=learned:cap#...,
                                         * mcpToolArgs had no resolved_url although DB
                                         * IntentHints had resolved_url='?view=dashboard').
                                         * Fix: always overwrite cached fields with the
                                         * current step's non-empty resolver values (current
                                         * step is authoritative, mirrors P-Fix-FastPathContext). */
                                        if (!string.IsNullOrEmpty(fastPathHint.ResolvedUrl))
                                        {
                                            var cachedResolvedUrl = learnedJo["resolved_url"]?.Value<string>();
                                            if (!string.Equals(cachedResolvedUrl ?? "", fastPathHint.ResolvedUrl,
                                                StringComparison.OrdinalIgnoreCase))
                                            {
                                                learnedJo["resolved_url"] = fastPathHint.ResolvedUrl;
                                                merged = true;
                                            }
                                        }
                                        if (!string.IsNullOrEmpty(fastPathHint.ResolvedMenuPath))
                                        {
                                            var cachedResolvedMenuPath = learnedJo["resolved_menu_path"]?.Value<string>();
                                            if (!string.Equals(cachedResolvedMenuPath ?? "", fastPathHint.ResolvedMenuPath,
                                                StringComparison.OrdinalIgnoreCase))
                                            {
                                                learnedJo["resolved_menu_path"] = fastPathHint.ResolvedMenuPath;
                                                merged = true;
                                            }
                                        }
                                        /* P-DNA-Inject: merge dna_id / dna_suggested_id / dna_params
                                         * from current step into cached IntentHintJson.
                                         * Bug: FastPath cache hit reuses cached IntentHintJson as-is,
                                         * but the cached JSON may lack dna_id (e.g. capability was
                                         * learned before DNA was added to IntentHint, or DNA was
                                         * added to TestCaseEntity after capability learning).
                                         * Without this, FastPath uses cached JSON without dna_id →
                                         * MCP skips 5a DNA checkpoint → "Select not found" for
                                         * hard-to-locate controls (project navigator etc.).
                                         * Fix: always inject current step's DNA fields when cached
                                         * JSON lacks them (current step is authoritative). */
                                        if (!string.IsNullOrEmpty(fastPathHint.DnaId)
                                            && learnedJo["dna_id"] == null)
                                        {
                                            learnedJo["dna_id"] = fastPathHint.DnaId;
                                            merged = true;
                                        }
                                        if (!string.IsNullOrEmpty(fastPathHint.DnaSuggestedId)
                                            && learnedJo["dna_suggested_id"] == null)
                                        {
                                            learnedJo["dna_suggested_id"] = fastPathHint.DnaSuggestedId;
                                            merged = true;
                                        }
                                        if (fastPathHint.DnaParams != null && fastPathHint.DnaParams.HasValues
                                            && learnedJo["dna_params"] == null)
                                        {
                                            learnedJo["dna_params"] = fastPathHint.DnaParams.DeepClone();
                                            merged = true;
                                        }
                                        if (merged)
                                        {
                                            mergedIntentJson = learnedJo.ToString(Formatting.None);
                                            LogHelper.Info(
                                                $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                                $"merged current step value/label into cached IntentHint " +
                                                $"(value='{fastPathHint.Value}', label='{fastPathHint.Label}')");
                                        }
                                    }
                                    catch (Exception mergeEx)
                                    {
                                        LogHelper.Warn(
                                            $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                            $"IntentHint merge failed (non-fatal): {mergeEx.Message}");
                                    }

                                    /* P-Appium-PlatformRoute: platform>0 → inject numeric platform.
                                     * P-Role-DeviceRoute: 叠加 device_profile 注入（幂等）。 */
                                    var learnedArgs = new Dictionary<string, object>
                                    {
                                        { "intent", InjectDeviceProfileIntoIntentJson(
                                            InjectPlatformIntoIntentJson(mergedIntentJson, _testPlatform),
                                            _testPlatform, _deviceProfileBase64) }
                                    };
                                    /* P-DeleteRowAutoLink: FastPath also needs row_match_values
                                     * for delete/remove actions to target the specific row. */
                                    InjectRowMatchValuesForDelete(learnedArgs, step);
                                    /* P-Fix-FastPathArgs: refresh mergedIntentJson if row_match_values was injected
                                     * so routedToolArgs reflects the same intent passed to MCP. */
                                    mergedIntentJson = learnedArgs["intent"]?.ToString() ?? mergedIntentJson;
                                    var learnedToolResult = await _mcpService.CallOneFormaToolAsync(
                                        OrchestratorToolRouter.STRUCTURED_INTENT_TOOL, learnedArgs);
                                    if (learnedToolResult.IsSuccess)
                                    {
                                        var learnedScript = await DownloadScriptFromToolResult(
                                            learnedToolResult.Content);
                                        if (!string.IsNullOrEmpty(learnedScript))
                                        {
                                            /* P1-FastPathSanity: skip FastPath when cached context=modal but
                                             * previous step audit_dom shows no modal in DOM. This handles
                                             * centrifuge_pricing Step 12 case where Delete button cached as
                                             * context=modal but actually opens no modal (direct delete).
                                             * Without this check, L1Verify would expect modal_appeared=True
                                             * and fail with MODAL_NOT_OPENED root_cause.
                                             * Fix: fall through to LLM routing which can correctly classify
                                             * the action (context=table, not modal). */
                                            bool fastPathSanityFailed = false;
                                            if (learned?.Context == "modal"
                                                && _lastStepHealSignal != null
                                                && !_lastStepHealSignal.HasModal)
                                            {
                                                fastPathSanityFailed = true;
                                                LogHelper.Warn(
                                                    $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                                    $"SKIP sanity check — cached context=modal but previous step HasModal=False " +
                                                    $"(cap#{learned.Id}), fall through to LLM routing");
                                            }

                                            // P0-FastPathTableSanity: skip FastPath when cached context=table but
                                            // previous step HealSignal shows TableCount=0. This handles the case where
                                            // NavMenu navigation failed (landed on /home?refresh) but was marked passed,
                                            // and the next step tries to click a table row via FastPath.
                                            //
                                            // Evidence: batch run 2026-08-17 06:44 had 2 "Button 'Remove' not found"
                                            // failures where Step2 NavMenu landed on /home?refresh (TableCount=0) but
                                            // was marked passed, then Step3 "Click 'first row'" used FastPath
                                            // (context=table) and returned passed (false-pass) because the cached
                                            // script executed on a page with no table. This caused Step4 "Click Remove"
                                            // to fail with "Button 'Remove' not found on page".
                                            //
                                            // Applicability boundary:
                                            //   - Effective: NavMenu false-pass leading to table action on wrong page
                                            //   - Safe: if table IS present (TableCount>0), FastPath proceeds normally
                                            if (learned?.Context == "table"
                                                && _lastStepHealSignal != null
                                                && _lastStepHealSignal.TableCount == 0)
                                            {
                                                fastPathSanityFailed = true;
                                                LogHelper.Warn(
                                                    $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                                    $"SKIP sanity check — cached context=table but previous step TableCount=0 " +
                                                    $"(cap#{learned.Id}, url={_lastStepHealSignal.PageUrl}), fall through to LLM routing");
                                            }

                                            if (!fastPathSanityFailed)
                                            {
                                                scriptBase64 = learnedScript;
                                                executionSource = $"learned:cap#{learned.Id}";
                                                routedToolName = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL;
                                                /* P-Fix-FastPathArgs: 用 mergedIntentJson 而非 learned.IntentHintJson
                                                 * 确保 clear/值合并后的 intent 传递给后续流程（日志记录/重试等） */
                                                routedToolArgs = mergedIntentJson;
                                                _currentStepLearnedId = learned.Id ?? 0;
                                                LogHelper.Info(
                                                    $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                                    $"CapabilityLearned HIT | id={learned.Id} | confidence={learned.Confidence} | " +
                                                    $"context={learned.Context}/action={learned.Action} | skipping LLM routing");
                                            }
                                        }
                                        else
                                        {
                                            LogHelper.Warn(
                                                $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                                $"HIT but script download empty, fallback to LLM");
                                        }
                                    }
                                    else
                                    {
                                        LogHelper.Warn(
                                            $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                                            $"HIT but MCP tool failed: {learnedToolResult.ErrorMessage}, fallback to LLM");
                                    }
                                    } /* end else (not labelMismatch) */
                                }
                            }
                            /* P-Fix-Lazy-Invalidation (Task 4): the previous else-if branch that
             * diagnosed hash-mismatch-filtered records has been removed. With lazy
             * invalidation, QueryAsync is called with templateHash=null, so 0 results
             * means there are genuinely no cached capabilities for this 4-tuple (not
             * that they were filtered by hash). Falls through to LLM routing normally
             * — successful execution will re-sediment with the current hash via the
             * C1-Fix deferred sediment path (see L2217 area).
             * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
             *       MODIFIED Requirement: FastPath 缓存失效策略 */
                        }
                    }
                    catch (Exception fastPathEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-FastPath] runGuid={runGuid}, {stepLabel}: " +
                            $"fast-path query exception (non-fatal): {fastPathEx.Message}");
                    }
                    } /* end else (not isRangePickerStep) */
                }

                if (string.IsNullOrEmpty(scriptBase64) && !string.IsNullOrEmpty(step.LockedStepScript))
                {
                    if (isVerifyStep && !bypassVerifyEngine)
                    {
                        LogHelper.Info(
                            $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                            $"verify step skipping locked script (use VerifyEngine or LLM verification)");
                    }
                    else if (runMode == "start")
                    {
                        LogHelper.Warn(
                            $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                            $"RunFromStart mode, ignoring locked script (defense-in-depth), " +
                            $"falling through to MCP tool / LLM");
                    }
                    else if (AppiumExecutionGuards.ShouldSkipLockedScript(_testPlatform))
                    {
                        /* P-Appium-ResultContract (Task 3.3): locked script 由 Web 执行沉淀
                         * （Playwright 代码）。Web 锁定用例切到 App 平台执行时，若不跳过，
                         * scriptBase64 在 IntentDirect 之前被赋值 → IntentDirect 被下方
                         * string.IsNullOrEmpty(scriptBase64) 门跳过 → appiumVerdict 保持
                         * null → 锁定 Web 脚本被 execute_script 打进设备 session（本 spec
                         * 修复的"Web 脚本误执行"缺陷类别）。防御性跳过：scriptBase64 保持
                         * 空 → IntentDirect 路径接 Appium 裁决（无 hint 时经 L4879 门终局
                         * 失败，不执行任何东西）。Web (=0) 守卫恒 false，字节不变。 */
                        LogHelper.Warn(
                            $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                            $"appium platform — locked script is Playwright code, " +
                            $"skipping (defense-in-depth), falling through to IntentDirect");
                    }
                    else
                    {
                        scriptBase64 = step.LockedStepScript;
                        executionSource = "locked";
                        LogHelper.Info(
                            $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                            $"using locked script (skipped MCP tool and LLM)" +
                            (!string.IsNullOrEmpty(step.McpToolCallName) ? $", McpToolCallName={step.McpToolCallName} (metadata only)" : ""));
                    }
                }

                /* ── Task 2: IntentHint Direct Path (default, skip LLM) ──
                 * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 2
                 *
                 * Priority chain: FastPath → IntentHintDirect → LLM Fallback
                 *   - FastPath miss (scriptBase64 still empty) → try IntentHintDirect
                 *   - IntentHintDirect success → scriptBase64 populated, LLM routing block
                 *     below is skipped (its `string.IsNullOrEmpty(scriptBase64)` guard is false)
                 *   - IntentHintDirect fail/missing-field → returns null, scriptBase64 stays
                 *     empty, LLM routing block below executes as fallback
                 *
                 * Reuses the 9 Inject*FromHint functions (L3677-L3717 in the LLM path)
                 * to produce args equivalent to LLM route output, without the LLM call.
                 *
                 * Same verify-step gate as the LLM routing block: verify steps that don't
                 * bypass VerifyEngine are excluded (they have their own VerifyEngine path
                 * at Phase 1 above). */
                if (appiumVerdict == null && string.IsNullOrEmpty(scriptBase64)
                    && (!isVerifyStep || ShouldBypassVerifyEngine(step)))
                {
                    var intentDirectResult = await ExecuteViaIntentHintDirectAsync(
                        step, runGuid, stepLabel);
                    if (intentDirectResult != null
                        && !string.IsNullOrEmpty(intentDirectResult.ScriptBase64))
                    {
                        scriptBase64 = intentDirectResult.ScriptBase64;
                        executionSource = intentDirectResult.ExecutionSource;
                        routedToolName = intentDirectResult.RoutedToolName;
                        routedToolArgs = intentDirectResult.RoutedToolArgs;
                    }
                    /* P-Appium-ResultContract: platform>0 → IntentDirect 已消费结构化
                     * 裁决（动作已在设备上执行）。记录裁决；下方 appiumVerdict 门会
                     * 跳过其余所有脚本路径。 */
                    else if (intentDirectResult != null
                        && intentDirectResult.AppiumVerdict != null)
                    {
                        appiumVerdict = intentDirectResult;
                        executionSource = intentDirectResult.ExecutionSource;
                        routedToolName = intentDirectResult.RoutedToolName;
                        routedToolArgs = intentDirectResult.RoutedToolArgs;
                    }
                }

                /* ── 降级路径: Prefetched script / Step failure (LLM fallback removed per spec) ──
                 * P-Appium-ResultContract (Task 3.1): appiumVerdict 非 null 时整个降级
                 * 块跳过 — IntentDirect 裁决即终局（passed/failed），不允许 LLM fallback
                 * 重调执行型工具造成设备动作二次执行。Web (=0) 条件恒真，字节不变。 */
                if (string.IsNullOrEmpty(scriptBase64) && appiumVerdict == null)
                {
                    /* 优先使用流水线预生成结果（步骤 N 执行期间并行为步骤 N+1 生成的脚本） */
                    if (_prefetchedStepNo == step.StepNo && !string.IsNullOrEmpty(_prefetchedScriptBase64))
                    {
                        // If this is a verification/read-only step, prefer on-demand LLM verification script
                        // and skip using prefetched MCP/LLM scripts to ensure verification-specific prompt is used.
                        // 例外：表单 checkbox/radio 勾选操作使用 prefetched script。
                        // P3 (v6 Spec): use isVerifyStep (schema-driven) for consistency with Phase 1.
                        if (!isVerifyStep || ShouldBypassVerifyEngine(step))
                        {
                            scriptBase64 = _prefetchedScriptBase64;
                            executionSource = _prefetchedExecutionSource;
                            routedToolName = _prefetchedRoutedToolName;
                            routedToolArgs = _prefetchedRoutedToolArgs;
                            _prefetchedStepNo = -1;
                            LogHelper.Info(
                                $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                                $"using prefetched script (saved ~5-15s LLM wait)");
                        }
                        else
                        {
                            // drop prefetched script for verification steps
                            _prefetchedStepNo = -1;
                            LogHelper.Info($"[StepExecutor] runGuid={runGuid}, {stepLabel}: prefetched script skipped for verification step");
                        }
                    }
                    else
                    {
                        /* ── Task 1: Marker-driven LLM Fallback ──
                         * Spec: restore-llm-fallback-with-throttling-and-incremental-harness
                         *
                         * IntentDirect + PrefetchLayer1 both failed. Before giving up,
                         * check if this step is eligible for LLM fallback. This is the
                         * ONLY LLM call in the runtime execution path, strictly controlled
                         * by the llm_fallback_eligible marker (default false → 90% of steps
                         * never invoke LLM).
                         *
                         * Three conditions must ALL be true to attempt LLM fallback:
                         *   1. step.LlmFallbackEligible == true
                         *      (marker set by harness standardize Task 2 or user UI toggle)
                         *   2. step.LockedStepScript is empty
                         *      (AutoStepLock collaboration: locked cases already have
                         *       sedimented scripts from CapabilityLearned — LLM would
                         *       be redundant and risks overwriting a working lock)
                         *   3. _openAiService.IsLlmQuotaAvailable() == true
                         *      (LLM_RPM_QUOTA not exhausted — skip to avoid 429 avalanche)
                         *
                         * If any condition fails → skip LLM, save failed result.
                         * Case enters diagnostic SOP (Task 2 worker picks up
                         * failed_diagnostic_pending status for auto-diagnosis).
                         */
                        bool isLlmEligible = step.LlmFallbackEligible;
                        /* AutoStepLock collaboration (SubTask 1.3): locked steps have
                         * already-sedimented scripts. If IntentDirect failed on a
                         * locked step, the lock is stale — LLM won't fix a structural
                         * page change. Route to diagnostic SOP instead. */
                        bool isLockedStep = !string.IsNullOrEmpty(step.LockedStepScript);
                        bool hasLlmQuota = _openAiService?.IsLlmQuotaAvailable() ?? false;

                        if (isLlmEligible && !isLockedStep && hasLlmQuota)
                        {
                            LogHelper.Info(
                                $"[IntentDirectFallback] runGuid={runGuid}, {stepLabel}: " +
                                $"IntentDirect failed (eligible=true, locked=false, quota=true), " +
                                $"attempting LLM fallback via RouteViaLlmAsync");

                            var llmOutcome = await ExecuteLlmFallbackAsync(
                                step, runGuid, stepLabel, cancellationToken);
                            if (llmOutcome != null)
                            {
                                /* LLM fallback produced a script — set scriptBase64
                                 * and let the flow continue naturally to set_step_meta
                                 * + McpExecuteScript + L1Verify. No return here. */
                                scriptBase64 = llmOutcome.ScriptBase64;
                                executionSource = "llm_fallback";
                                routedToolName = llmOutcome.RoutedToolName;
                                routedToolArgs = llmOutcome.RoutedToolArgs;

                                /* SubTask 1.5: Mark for AutoStepLock sediment.
                                 * RecordHealedStep registers this stepNo so
                                 * ClosedLoopService.FinalizeAsync →
                                 * AutoLockHealedStepsAsync upgrades it from trial
                                 * lock to full CapabilityLearned sediment.
                                 * Next run: FastPath HIT, no LLM call needed. */
                                ClosedLoopService.RecordHealedStep(
                                    runGuid, step.StepNo);

                                LogHelper.Info(
                                    $"[IntentDirectFallback] runGuid={runGuid}, {stepLabel}: " +
                                    $"LLM fallback script generated (tool={llmOutcome.RoutedToolName}), " +
                                    $"proceeding to execution (healed step recorded for AutoStepLock)");
                            }
                            else
                            {
                                /* If LLM fallback failed to produce a script, save failed
                                 * result. Case enters diagnostic SOP (Task 2 worker). */
                                _ = FireAndForgetAsync(() => WriteStepDebugInfoAsync(
                                    runGuid, suiteId, testCaseId, step.StepNo,
                                    "LLM fallback exhausted (eligible=true but route/tool/script failed)",
                                    "llm_fallback_failed", step.Action), "WriteStepDebugInfo");

                                await _resultService.SaveRunResult(runGuid, scheme, testCase,
                                    certificate, $"{step.StepNo}. {step.Action}", step.Expectation,
                                    "", "", "", "", testCaseId, environmentId, suiteId,
                                    step.McpToolCallName, step.UseMcpToolCall, step.McpToolCallInput);
                                return new StepExecutionResult
                                {
                                    StepNo = step.StepNo, Status = "failed",
                                    Reason = "IntentDirect + LLM fallback both failed"
                                };
                            }
                            /* else: scriptBase64 is set — flow continues to set_step_meta
                             * + McpExecuteScript below. L1Verify + retry logic applies
                             * to LLM fallback scripts the same as any other source. */
                        }
                        else
                        {
                            /* Task 7.2: Runtime LLM Fallback Trigger (Harness Miss Recovery).
                             * When step.LlmFallbackEligible == false (harness marked as
                             * deterministic) but IntentDirect failed, allow LLM fallback as
                             * a safety net. Controlled by ENABLE_RUNTIME_LLM_FALLBACK env
                             * var (default "1" = enabled).
                             * Rationale: harness may have misclassified a step as
                             * deterministic when it actually needs LLM routing (e.g., new
                             * page structure not yet in EAD). Without this safety net, the
                             * case would fail and enter diagnostic SOP unnecessarily. */
                            bool runtimeFallbackEnabled = (Environment.GetEnvironmentVariable("ENABLE_RUNTIME_LLM_FALLBACK") ?? "1") == "1";
                            bool canRuntimeFallback = runtimeFallbackEnabled
                                && !isLlmEligible
                                && !isLockedStep
                                && hasLlmQuota;

                            if (canRuntimeFallback)
                            {
                                LogHelper.Info(
                                    $"[RuntimeFallback] runGuid={runGuid}, {stepLabel}: " +
                                    $"harness=eligible=false, but IntentDirect failed, triggering LLM fallback");

                                var llmOutcome = await ExecuteLlmFallbackAsync(
                                    step, runGuid, stepLabel, cancellationToken);
                                if (llmOutcome != null)
                                {
                                    scriptBase64 = llmOutcome.ScriptBase64;
                                    executionSource = "llm_fallback";
                                    routedToolName = llmOutcome.RoutedToolName;
                                    routedToolArgs = llmOutcome.RoutedToolArgs;

                                    /* RecordHealedStep: same as eligible path — sediment
                                     * the LLM-generated script via AutoStepLock so next run
                                     * uses FastPath (no LLM call needed). */
                                    ClosedLoopService.RecordHealedStep(
                                        runGuid, step.StepNo);

                                    LogHelper.Info(
                                        $"[RuntimeFallback] runGuid={runGuid}, {stepLabel}: " +
                                        $"LLM fallback succeeded (tool={llmOutcome.RoutedToolName}), " +
                                        $"proceeding to execution (healed step recorded for AutoStepLock)");
                                    /* flow continues to set_step_meta + McpExecuteScript below. */
                                }
                                else
                                {
                                    _ = FireAndForgetAsync(() => WriteStepDebugInfoAsync(
                                        runGuid, suiteId, testCaseId, step.StepNo,
                                        "Runtime LLM fallback failed (route/tool/script failed)",
                                        "runtime_llm_fallback_failed", step.Action), "WriteStepDebugInfo");

                                    await _resultService.SaveRunResult(runGuid, scheme, testCase,
                                        certificate, $"{step.StepNo}. {step.Action}", step.Expectation,
                                        "", "", "", "", testCaseId, environmentId, suiteId,
                                        step.McpToolCallName, step.UseMcpToolCall, step.McpToolCallInput);
                                    return new StepExecutionResult
                                    {
                                        StepNo = step.StepNo, Status = "failed",
                                        Reason = "IntentDirect failed + runtime LLM fallback failed"
                                    };
                                }
                            }
                            else
                            {
                                /* Not eligible for LLM fallback — save failed result.
                                 * Specific reason logged for diagnostics:
                                 *   - eligible=false: default, step not marked (90% of cases)
                                 *   - locked=true: AutoStepLock collaboration, locked skips LLM
                                 *   - quota=false: LLM_RPM_QUOTA exhausted, skip to avoid 429 */
                                string skipReason = !isLlmEligible
                                    ? "LLM fallback not eligible (marker=false)"
                                    : (isLockedStep
                                        ? "LLM fallback skipped (AutoStepLock: locked step)"
                                        : "LLM fallback skipped (quota exhausted)");

                                LogHelper.Warn(
                                    $"[IntentDirectFallback] runGuid={runGuid}, {stepLabel}: " +
                                    $"script generation failed (IntentDirect + PrefetchLayer1 exhausted), " +
                                    $"LLM fallback skipped — {skipReason}");

                                _ = FireAndForgetAsync(() => WriteStepDebugInfoAsync(
                                    runGuid, suiteId, testCaseId, step.StepNo,
                                    $"Script generation failed: {skipReason}",
                                    "intent_direct_failed", step.Action), "WriteStepDebugInfo");

                                await _resultService.SaveRunResult(runGuid, scheme, testCase,
                                    certificate, $"{step.StepNo}. {step.Action}", step.Expectation,
                                    "", "", "", "", testCaseId, environmentId, suiteId,
                                    step.McpToolCallName, step.UseMcpToolCall, step.McpToolCallInput);
                                return new StepExecutionResult
                                {
                                    StepNo = step.StepNo, Status = "failed",
                                    Reason = skipReason
                                };
                            }
                        }
                    }
                }

                /* P2-L1Verify: 调用 set_step_meta 把 wait_navigation hint 传给 MCP 端
                 * L1 操作确认在 MCP execute_script 内部统一做，不依赖 LLM 脚本内容
                 * 这样无论 LLM 生成 908 行模板脚本还是 27 行简化脚本，验证都生效
                 *
                 * P-Fix-L1IntentSingleSource: 同时传入 hint.Action (LLM 标准化后的
                 * intent action，如 "click"/"fill"/"select"/"verify")。此前 MCP 端
                 * L1Verify 用 StepIntentClassifier 从 step.Action 文本重新推断 intent，
                 * 会因为子串匹配（如 "Adjustor Type" 含 "type"）误判为 text_input。
                 * 改为单一真相源：C# 端 LLM Router 的 hint.Action 优先，文本推断兜底。
                 * Evidence: runGuid=95f0afa2 Step8 — hint.Action="select" 但 classifier
                 * 误判为 text_input → INPUT_REJECTED (脚本其实 passed)。 */
                if (!AppiumExecutionGuards.ShouldSkipBrowserSession(_testPlatform))
                try
                {
                    var nvrHint = ResolveStepIntentHint(step);
                    bool waitNav = nvrHint != null && nvrHint.WaitNavigation.HasValue && nvrHint.WaitNavigation.Value;
                    string hintAction = nvrHint?.Action ?? "";
                    await _mcpService.McpSetStepMeta(runGuid, waitNav ? 1 : 0, step.StepNo, step.Action ?? "", hintAction);
                }
                catch (Exception metaEx)
                {
                    LogHelper.Warn($"[StepExecutor-L1Verify] set_step_meta failed (non-fatal): {metaEx.Message}");
                }

                /* ── Task 10 B4: Static script security check ──
                 * The MCP execute_script tool runs the script via Python exec() with
                 * NO sandbox (see playwright_manager.py L1657). To prevent code
                 * injection from LLM-generated / locked / prefetched scripts, we
                 * decode the Base64 script and scan it for forbidden patterns
                 * (import os, eval(, exec(, open(, subprocess.*, etc.) BEFORE
                 * handing it to McpExecuteScript.
                 *
                 * If blocked:
                 *   - Log [StepExecutor-ScriptBlocked] pattern=... script_hash=...
                 *   - Fall back to the structured_intent_executor path
                 *     (ExecuteViaIntentHintDirectAsync) which produces a constrained,
                 *     intent-driven script instead of executing the unsafe one.
                 *   - If the fallback also fails or is itself blocked, fail the step
                 *     (do NOT execute the unsafe script).
                 * If not blocked: proceed with McpExecuteScript as normal. */
                string decodedScriptForCheck = SecurityHelper.Base64Decoded(scriptBase64);
                if (IsScriptBlocked(decodedScriptForCheck, out string blockedPattern))
                {
                    string blockedScriptHash = SecurityHelper.MD5Encrypt(decodedScriptForCheck);
                    LogHelper.Warn(
                        $"[StepExecutor-ScriptBlocked] runGuid={runGuid}, {stepLabel}: " +
                        $"pattern={blockedPattern}, script_hash={blockedScriptHash}, " +
                        $"source={executionSource} — rerouting to IntentDirect (structured_intent_executor)");

                    var blockedFallback = await ExecuteViaIntentHintDirectAsync(
                        step, runGuid, stepLabel);
                    if (blockedFallback != null
                        && !string.IsNullOrEmpty(blockedFallback.ScriptBase64)
                        && !IsScriptBlocked(
                            SecurityHelper.Base64Decoded(blockedFallback.ScriptBase64),
                            out _))
                    {
                        scriptBase64 = blockedFallback.ScriptBase64;
                        executionSource = "blocked_fallback_intent_direct";
                        routedToolName = blockedFallback.RoutedToolName;
                        routedToolArgs = blockedFallback.RoutedToolArgs;
                        LogHelper.Info(
                            $"[StepExecutor-ScriptBlocked] runGuid={runGuid}, {stepLabel}: " +
                            $"IntentDirect fallback generated a safe replacement script, proceeding with execution");
                    }
                    else
                    {
                        /* Either IntentDirect failed to produce a script, or the
                         * fallback script itself contained a forbidden pattern.
                         * Refuse to execute the unsafe script — fail the step so
                         * the case enters diagnostic SOP (Task 2 worker). */
                        LogHelper.Warn(
                            $"[StepExecutor-ScriptBlocked] runGuid={runGuid}, {stepLabel}: " +
                            $"IntentDirect fallback did not produce a safe script — failing step (refusing to execute unsafe script)");

                        _ = FireAndForgetAsync(() => WriteStepDebugInfoAsync(
                            runGuid, suiteId, testCaseId, step.StepNo,
                            $"Script blocked by B4 static security check (pattern={blockedPattern}) and IntentDirect fallback failed",
                            "script_blocked_b4", step.Action), "WriteStepDebugInfo");

                        await _resultService.SaveRunResult(runGuid, scheme, testCase,
                            certificate, $"{step.StepNo}. {step.Action}", step.Expectation,
                            "", "", "", "", testCaseId, environmentId, suiteId,
                            step.McpToolCallName, step.UseMcpToolCall, step.McpToolCallInput);
                        return new StepExecutionResult
                        {
                            StepNo = step.StepNo, Status = "failed",
                            Reason = $"Script blocked by B4 static security check (pattern={blockedPattern}); IntentDirect fallback unavailable"
                        };
                    }
                }

                /* ── 执行脚本 (无论代码来源，最终都通过 execute_script) ── */
                /* Variables declared outside the try so the B1 catch block can
                 * reassign them when the IntentDirect fallback recovers the step.
                 * Initialized to defaults so the compiler's definite-assignment
                 * analysis is satisfied on the catch's recovered path (the
                 * assignments live in a nested if guarded by b1Recovered). */
                JObject execResult = null;
                string resultStatus = "unknown";
                string resultHtml = "";
                string resultImg = "";
                try
                {
                    /* P-Appium-ResultContract (Task 4): platform>0 + 已获裁决 → 动作已由
                     * STRUCTURED_INTENT_TOOL 在设备上执行完毕，没有脚本可执行。用裁决
                     * 合成 execResult 形状载荷，下游 ActualResult / SaveRunResult /
                     * 终局裁决装配路径原样复用。Web (=0) 走原 execute_script 路径。 */
                    if (appiumVerdict != null)
                    {
                        execResult = BuildAppiumExecResult(appiumVerdict);
                        resultStatus = string.Equals(appiumVerdict.AppiumVerdict, "passed", StringComparison.Ordinal)
                            ? "success" : "failed";
                        resultImg = execResult.GetValue("img")?.ToString() ?? "";
                    }
                    else
                    {
                        execResult = await _mcpService.McpExecuteScript(
                            runGuid, scriptBase64, isMonitor);
                        resultStatus = execResult.GetValue("status")?.ToString() ?? "unknown";
                        resultHtml = execResult.GetValue("html")?.ToString() ?? "";
                        resultImg = execResult.GetValue("img")?.ToString() ?? "";
                    }
                }
                catch (Exception scriptEx)
                {
                    /* ── Task 10 B1: Script execution failure fallback ──
                     * When the primary execute_script MCP call THROWS (timeout /
                     * network / HTTP / disposal / max-retries-exhausted), fall
                     * back to the structured_intent_executor path
                     * (ExecuteViaIntentHintDirectAsync) for a single retry.
                     *
                     * Trigger conditions (see CallMcpToolWithRetry for full list):
                     *   - HttpClient.Timeout            (execute_script 60s hang — no retry)
                     *   - OperationCanceledException    (step timeout / Force Stop)
                     *   - ObjectDisposedException       (engine cleanup after step timeout)
                     *   - InvalidOperationException      (max retries exhausted / session error)
                     *   - General network/protocol exceptions
                     *
                     * Non-trigger (returns normally with status=error in JSON):
                     *   - Script ran but assertion failed (real test failure — NOT B1)
                     *   - Python script exception        (status=error in JSON — left to
                     *                                     the existing retry/heal flow for now)
                     *
                     * Recovery contract:
                     *   - IntentDirect produces a constrained, intent-driven script that
                     *     bypasses the failed execute_script invocation.
                     *   - If IntentDirect generation OR its execute_script call also
                     *     throws, the original exception is rethrown so the outer catch
                     *     (~L7047) reports the step failure normally. */
                    string scriptError = scriptEx.Message ?? scriptEx.GetType().Name;
                    LogHelper.Warn(
                        $"[StepExecutor-ScriptFailed-Fallback] runGuid={runGuid}, {stepLabel}: " +
                        $"execute_script MCP call threw (type={scriptEx.GetType().Name}), " +
                        $"attempting IntentDirect fallback before reporting step failure. " +
                        $"script_error={TruncateString(scriptError, 200)}");

                    /* Step 1: ask IntentDirect to produce a fallback script.
                     * Wrap in try/catch so a generation exception doesn't mask
                     * the original execute_script exception. */
                    IntentDirectResult b1Fallback = null;
                    try
                    {
                        b1Fallback = await ExecuteViaIntentHintDirectAsync(
                            step, runGuid, stepLabel);
                    }
                    catch (Exception fallbackGenEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-ScriptFailed-Fallback] runGuid={runGuid}, {stepLabel}: " +
                            $"IntentDirect fallback generation threw: {fallbackGenEx.Message}");
                    }

                    bool b1Recovered = false;
                    if (b1Fallback != null && !string.IsNullOrEmpty(b1Fallback.ScriptBase64))
                    {
                        /* Step 2: execute the fallback script via McpExecuteScript.
                         * Wrap in try/catch — a second MCP exception must not mask
                         * the original; if this throws, we rethrow the original. */
                        try
                        {
                            var b1ExecResult = await _mcpService.McpExecuteScript(
                                runGuid, b1Fallback.ScriptBase64, isMonitor);
                            string b1Status = b1ExecResult.GetValue("status")?.ToString() ?? "unknown";

                            if (b1Status == "success")
                            {
                                LogHelper.Info(
                                    $"[StepExecutor-ScriptFailed-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                    $"IntentDirect fallback SUCCEEDED after primary execute_script threw ({scriptEx.GetType().Name})");

                                /* Use fallback result — populate execResult fields so the
                                 * downstream success/warning path picks them up. ExecutionSource
                                 * is tagged b1_fallback_intent_direct so the locked/retry branches
                                 * below (which check executionSource == "locked" / "llm" / "mcp:")
                                 * are skipped naturally. */
                                execResult = b1ExecResult;
                                resultStatus = b1Status;
                                scriptBase64 = b1Fallback.ScriptBase64;
                                resultHtml = b1ExecResult.GetValue("html")?.ToString() ?? "";
                                resultImg = b1ExecResult.GetValue("img")?.ToString() ?? "";
                                executionSource = "b1_fallback_intent_direct";
                                routedToolName = b1Fallback.RoutedToolName;
                                routedToolArgs = b1Fallback.RoutedToolArgs;
                                b1Recovered = true;
                            }
                            else
                            {
                                /* Fallback script ran but reported status=error/warning.
                                 * This is a script-level failure (NOT a B1 trigger), so we
                                 * fall through to the rethrow — the outer catch reports the
                                 * original execute_script exception as the step failure. */
                                LogHelper.Warn(
                                    $"[StepExecutor-ScriptFailed-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                    $"IntentDirect fallback executed but reported status={b1Status}: " +
                                    $"{b1ExecResult.GetValue("error")?.ToString()}");
                            }
                        }
                        catch (Exception fallbackExecEx)
                        {
                            LogHelper.Warn(
                                $"[StepExecutor-ScriptFailed-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                $"IntentDirect fallback execute_script threw: {fallbackExecEx.Message}");
                        }
                    }
                    else
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-ScriptFailed-Fallback] runGuid={runGuid}, {stepLabel}: " +
                            $"IntentDirect fallback returned no script — proceeding to normal step failure path");
                    }

                    if (!b1Recovered)
                    {
                        /* Fallback unavailable, returned no script, or also failed.
                         * Rethrow the ORIGINAL execute_script exception so the outer
                         * catch (~L7047) reports the step failure normally (saves
                         * RunResult as failed, writes trace + DebugInfo, deletes
                         * FastPath cache if applicable). */
                        throw;
                    }
                    /* else: b1Recovered == true — fall through to normal
                     * success-path processing below. */
                }


                /* ── 锁定脚本失败降级: 回退到 IntentDirect（无 LLM）──
                 * 锁定脚本是历史快照，不适应页面变化。失败时回退到 IntentDirect 实时路径，
                 * 不再使用 LLM 路由或 LLM 直接生成脚本。
                 *
                 * Spec: enforce-intent-driven-execution-no-llm-redundancy Task 8
                 * User requirement: 不希望每一个步骤内还要 fallback 到 LLM。
                 * 锁定脚本失败属于"每步内 fallback"，按用户要求移除 LLM 路径，
                 * 改用 IntentHint + DNA + semantic_snapshot 驱动的 IntentDirect。
                 *
                 * IntentDirect 复用 ExecuteViaIntentHintDirectAsync（与主执行路径同源），
                 * 内部已应用 9 个 Inject*FromHint 函数（含 recorded_locator、dna_id、
                 * positional_descriptor 等），等价于 LLM 路由后处理输出。 */
                if (resultStatus != "success" && executionSource == "locked")
                {
                    string lockedError = execResult.GetValue("error")?.ToString() ?? "unknown";
                    LogHelper.Warn(
                        $"[StepExecutor-LockedFallback] runGuid={runGuid}, {stepLabel}: " +
                        $"locked script failed ({lockedError}), falling back to IntentDirect (no LLM per spec Task 8)");

                    var lockedFallbackResult = await ExecuteViaIntentHintDirectAsync(
                        step, runGuid, stepLabel);

                    if (lockedFallbackResult != null
                        && !string.IsNullOrEmpty(lockedFallbackResult.ScriptBase64))
                    {
                        var fallbackExecResult = await _mcpService.McpExecuteScript(
                            runGuid, lockedFallbackResult.ScriptBase64, isMonitor);
                        string fallbackStatus = fallbackExecResult.GetValue("status")?.ToString() ?? "unknown";

                        if (fallbackStatus == "success")
                        {
                            resultStatus = fallbackStatus;
                            scriptBase64 = lockedFallbackResult.ScriptBase64;
                            resultHtml = fallbackExecResult.GetValue("html")?.ToString() ?? resultHtml;
                            resultImg = fallbackExecResult.GetValue("img")?.ToString() ?? resultImg;
                            execResult = fallbackExecResult;
                            executionSource = "locked_fallback_intent_direct";
                            routedToolName = lockedFallbackResult.RoutedToolName;
                            routedToolArgs = lockedFallbackResult.RoutedToolArgs;
                            LogHelper.Info(
                                $"[StepExecutor-LockedFallback] runGuid={runGuid}, {stepLabel}: " +
                                $"locked script fallback SUCCEEDED via IntentDirect (no LLM)");

                            /* Update Lock table with the IntentDirect-generated script so the
                             * next run can FastPath-hit the working script instead of the stale
                             * locked snapshot. Preserves original lock-update behavior. */
                            try
                            {
                                var lockService = new LockTestCaseQueryService();
                                var lockRecords = await lockService.GetList(new LockTestCaseQueryListParam
                                {
                                    TestCaseId = testCaseId,
                                    SuiteId = suiteId
                                });
                                var targetLock = lockRecords?
                                    .FirstOrDefault(l => l.IsStepLock && l.StepNo == step.StepNo);
                                if (targetLock != null)
                                {
                                    // Strip debug logs to keep the locked script clean
                                    var cleanedFallbackBase64 = ScriptHelper.StripDebugLogs(lockedFallbackResult.ScriptBase64);
                                    targetLock.TestScript = SecurityHelper.Base64Decoded(cleanedFallbackBase64);
                                    if (!string.IsNullOrEmpty(lockedFallbackResult.RoutedToolName))
                                    {
                                        targetLock.MCPToolCallName = lockedFallbackResult.RoutedToolName;
                                        targetLock.UseMCPToolCall = 1;
                                    }
                                    if (!string.IsNullOrEmpty(lockedFallbackResult.RoutedToolArgs))
                                    {
                                        targetLock.MCPToolCallInput = lockedFallbackResult.RoutedToolArgs;
                                    }
                                    await lockService.SaveForm(targetLock);
                                    LogHelper.Info(
                                        $"[StepExecutor-LockedFallback] runGuid={runGuid}, {stepLabel}: " +
                                        $"Lock table updated with IntentDirect fallback script (source=locked_fallback_intent_direct)");
                                }
                            }
                            catch (Exception lockUpdateEx)
                            {
                                LogHelper.Warn(
                                    $"[StepExecutor-LockedFallback] runGuid={runGuid}, {stepLabel}: " +
                                    $"Lock table update failed (non-critical): {lockUpdateEx.Message}");
                            }
                        }
                        else
                        {
                            LogHelper.Warn(
                                $"[StepExecutor-LockedFallback] runGuid={runGuid}, {stepLabel}: " +
                                $"IntentDirect fallback also failed: {fallbackExecResult.GetValue("error")?.ToString()}");
                        }
                    }
                    else
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-LockedFallback] runGuid={runGuid}, {stepLabel}: " +
                            $"IntentDirect returned no script (LLM fallback disabled per spec Task 8)");
                    }
                }

                /* ── 自动重试：Strict Mode + No-Navigation Warning (NVR) ──
                 * 1. strict mode violation: LLM 脚本定位到多个元素 → 重新生成更精确的脚本
                 * 2. No-Navigation warning: 点击成功但 URL 未变化 (NVR 规则) → 重新生成脚本并重试
                 * 最多重试 1 次
                 *
                 * P1-CrossPath: 扩展触发条件到 MCP tool 路径（executionSource.StartsWith("mcp:")）。
                 * 之前只有 LLM 路径失败才重试，MCP tool 失败直接 abort。
                 * 现在 MCP tool 失败（如 Dropdown not found）也降级到 LLM 重试，
                 * 利用 exploration_trail + audit_clue + intent_hint 让 LLM 生成更精准的脚本。 */
                if (resultStatus != "success"
                    && (executionSource == "llm" || executionSource.StartsWith("mcp:")))
                {
                    string errorMsg = execResult.GetValue("error")?.ToString() ?? "";
                    /* P1-RootCauseCode: 解析 MCP Python 端 _infer_root_cause 推断的根因码
                     * （经 _fail_extra 透传到响应顶层）。供 HealRouter 精准决策 + DebugInfo 分类。 */
                    string rootCauseCode = execResult.GetValue("_root_cause")?.ToString() ?? "";
                    bool isStrictModeError = errorMsg.Contains("strict mode violation")
                        || errorMsg.Contains("resolved to") && errorMsg.Contains("elements");
                    bool isNoNavigationWarning = resultStatus == "warning"
                        && errorMsg.Contains("URL did not change");
                    /* P9-CascadeDetect: NVR warning 出现时记录 stepNo 和 url_before，
                     * 供下游失败时级联回溯使用。url_before 来自 nav_transition.url_before。 */
                    if (isNoNavigationWarning)
                    {
                        _caseContext.LastNavWarningStepNo = step.StepNo;
                        string navUrlBefore = execResult.GetValue("nav_transition")?["url_before"]?.ToString() ?? "";
                        if (!string.IsNullOrEmpty(navUrlBefore))
                        {
                            _caseContext.LastNavWarningUrlBefore = navUrlBefore;
                        }
                        else if (!string.IsNullOrEmpty(_caseContext.CurrentUrl))
                        {
                            /* fallback：nav_transition 没返回 url_before 时用 caseContext.CurrentUrl */
                            _caseContext.LastNavWarningUrlBefore = _caseContext.CurrentUrl;
                        }
                        LogHelper.Info(
                            $"[P9-CascadeDetect] NVR warning recorded: runGuid={runGuid}, Step{step.StepNo}, " +
                            $"url_before={TruncateString(_caseContext.LastNavWarningUrlBefore, 100)}");
                    }
                    /* P1-CrossPath: MCP tool 路径的失败（如 "Dropdown not found"、"Input not found"）
                     * 也触发降级重试，让 LLM 利用 exploration_trail 重新生成脚本
                     * P5-Fix: prefetch_mcp: 前缀也属于 MCP 工具失败，需触发重试/自愈。
                     * 曾导致 Step6 verify table 失败时 executionSource="prefetch_mcp:structured_intent_executor"，
                     * StartsWith("mcp:") 返回 false → 不触发重试 → 直接判定失败，
                     * HealRouter/AutoHeal 全部跳过，无自愈机会。 */
                    bool isMcpToolFailure = (executionSource.StartsWith("mcp:") || executionSource.StartsWith("prefetch_mcp:"))
                        && (errorMsg.Contains("not found") || errorMsg.Contains("Unknown action")
                            || errorMsg.Contains("Timeout") || errorMsg.Contains("failed"));
                    /* P2-FalsePass: 假通过检测 — select 选错值或 click 成功但页面状态未变化
                     * 触发重试，让 LLM 生成更精确的脚本 */
                    bool isFalsePass = errorMsg.Contains("False-pass")
                        || (resultStatus == "warning" && errorMsg.Contains("URL did not change"));

                    /* P2-VerifySkipRetry: Verify steps have a fixed intent (assertion.type/expected/value
                     * are semantic, not selector-based), so an LLM retry with the same intent will
                     * deterministically fail again. Retrying only wastes ~10s (3x LLM call timeouts).
                     * Evidence: runGuid=93392c84 (2026-07-17), Step7 verify "Text not found: test"
                     * retried 3 times via LLM, all failed with the same ELEMENT_NOT_FOUND.
                     * Skip the retry block for verify steps and go straight to failure path.
                     * Exception: false-pass on verify (rare, e.g. stale DOM) still retries.
                     * Implementation: invert the retry condition — only enter retry block when
                     * NOT a verify step (or when it's a false-pass). goto skipRetry can't be used
                     * here because skipRetry label is outside this if-block's scope (CS0159). */
                    bool shouldSkipRetryForVerify = isVerifyStep && !isFalsePass;
                    if (shouldSkipRetryForVerify)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-VerifySkipRetry] runGuid={runGuid}, {stepLabel}: " +
                            $"verify step failed with fixed intent (errorMsg={TruncateString(errorMsg, 120)}), " +
                            $"skipping LLM retry (intent is semantic, retry would deterministically fail)");
                    }

                    if (!shouldSkipRetryForVerify
                        && (isStrictModeError || isNoNavigationWarning || isMcpToolFailure || isFalsePass))
                    {
                        /* P3-TimeoutAwareRetry: Compute remaining step time budget before retry.
                         * If remaining < MIN_RETRY_TIME (15s), skip retry and fail fast —
                         * the LLM call + backoff would almost certainly exceed the step timeout,
                         * causing a confusing "Step timeout" failure instead of a clean fail.
                         * This also caps 429 backoff downstream (in ChatCompletionWithRetry). */
                        double elapsedSeconds = (DateTime.Now - stepStart).TotalSeconds;
                        double remainingSeconds = _currentStepTimeoutSeconds - elapsedSeconds;
                        if (remainingSeconds < MIN_RETRY_TIME)
                        {
                            LogHelper.Warn(
                                $"[StepExecutor-P3] runGuid={runGuid}, {stepLabel}: " +
                                $"Retry skipped: remaining={remainingSeconds:F1}s < minRetryTime={MIN_RETRY_TIME}s " +
                                $"(elapsed={elapsedSeconds:F1}s, timeout={_currentStepTimeoutSeconds:F0}s)");
                            goto skipRetry;
                        }

                        /* P2-B2 + P3-B3: 在 retry 前调用 HealRouter.Classify 统一决策。
                         * - 级联失败（LastNavWarning + URL 未变化）→ FailFast，跳过 retry
                         * - 其他根因 → 保持现有 retry 逻辑（DefaultRetry/AutoHealScript/LmslReRoute/CorrectType）
                         * 注意：当前步骤自身是 NVR 警告时不调 Classify（NVR 重试是等异步导航，有意义）。
                         * HealRouter 的 L1736 retry-failed 调用保持不变（兜底）。 */
                        if (!isNoNavigationWarning)
                        {
                            /* P2-B2: retry 前调 HealRouter.Classify 做统一决策。
                             * intentHint 在 retry-failed 分支（L1762）才解析，此处传 null：
                             * 级联失败判断只需 caseContext，不需要 intentHint；
                             * 其他 strategy 即使误判，retry-failed 后 L1763 会再次 Classify 做精准路由。 */
                            var healStrategy = HealRouter.Classify(
                                _lastStepHealSignal, step.Action, errorMsg, (IntentHint)null, _caseContext);
                            if (healStrategy == HealStrategy.FailFast)
                            {
                                LogHelper.Warn(
                                    $"[HealRouter-B3] runGuid={runGuid}, {stepLabel}: " +
                                    $"FailFast strategy returned (cascaded failure), skipping retry. " +
                                    $"LastNavWarningStepNo={_caseContext.LastNavWarningStepNo}, " +
                                    $"CurrentUrl={TruncateString(_caseContext.CurrentUrl, 80)}");
                                /* 标记为级联失败，跳过 retry 块，直接走失败路径 */
                                goto skipRetry;
                            }
                            /* P2-B2: 其他 strategy 暂不分支，仍走现有 retry（DefaultRetry 路径）。
                             * 后续可按 strategy 分支：AutoHealScript → 调 AutoHeal 而非 LLM 重生成，
                             * LmslReRoute → 调 RouteViaLlmAsync 重新路由。当前最小改动先打通 HealRouter 入口。 */
                            LogHelper.Info(
                                $"[HealRouter-B2] runGuid={runGuid}, {stepLabel}: " +
                                $"strategy={healStrategy} (proceeding with existing retry path)");
                        }

                        string retryReason = isNoNavigationWarning ? "no-navigation warning"
                            : isStrictModeError ? "strict mode violation"
                            : isFalsePass ? "false-pass detected"
                            : $"MCP tool failure ({executionSource})";
                        string retrySummary = isNoNavigationWarning
                            ? $"Step {step.StepNo} click succeeded but URL did not change (navigation may have failed)"
                            : isStrictModeError
                                ? $"Step {step.StepNo} script failed with strict mode violation"
                                : isFalsePass
                                    ? $"Step {step.StepNo} false-pass detected (selected wrong value or page state unchanged), retrying with LLM"
                                    : $"Step {step.StepNo} MCP tool failed ({executionSource}), degrading to LLM retry";

                        /* P1-CrossPath: 从 execResult 提取 exploration_trail，供 LLM 重试消费。
                         * trail 记录了 MCP tool 执行器探过的所有区域（星际争霸探地图），
                         * 让 LLM 知道哪些 selector 已试过、找到多少元素，避免重复死路。 */
                        string retryExplorationTrail = null;
                        var retryTrailToken = execResult.GetValue("exploration_trail");
                        if (retryTrailToken != null)
                        {
                            try
                            {
                                retryExplorationTrail = retryTrailToken.Type == JTokenType.String
                                    ? retryTrailToken.ToString()
                                    : JsonConvert.SerializeObject(retryTrailToken, Formatting.None);
                            }
                            catch (Exception trailEx)
                            {
                                LogHelper.Warn($"[StepExecutor-AutoHeal] runGuid={runGuid}, failed to serialize exploration_trail for retry: {trailEx.Message}");
                            }
                        }
                        LogHelper.Info(
                            $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                            $"{retryReason} detected, retrying with error context..." +
                            (string.IsNullOrEmpty(retryExplorationTrail) ? "" : $" [trail: {TruncateString(retryExplorationTrail, 100)}...]"));

                        try
                        {
                            /* O4: 重试前检查 URL 是否已变化（异步导航可能延迟）
                             * 通过 execute_script 获取当前 URL，与 nav_transition.url_before 比较 */
                            if (isNoNavigationWarning)
                            {
                                string urlCheckScript = SecurityHelper.Base64Encoded(
                                    "import json\nasync def __exec__():\n    return json.dumps({\"url\": page.url})");
                                var urlCheckResult = await _mcpService.McpExecuteScript(
                                    runGuid, urlCheckScript, isMonitor);
                                string currentUrl = urlCheckResult.GetValue("url")?.ToString() ?? "";
                                string urlBefore = execResult.GetValue("nav_transition")?["url_before"]?.ToString() ?? "";
                                if (!string.IsNullOrEmpty(currentUrl) && !string.IsNullOrEmpty(urlBefore)
                                    && currentUrl != urlBefore)
                                {
                                    LogHelper.Info(
                                        $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                                        $"URL changed before retry ({urlBefore} → {currentUrl}), skipping retry");
                                    resultStatus = "success";
                                    executionSource = "llm_nav_delayed";
                                    /* P9-CascadeDetect: URL 已变化，NVR warning 已被异步导航解决，
                                     * 清空 LastNavWarning 避免下游误判级联 */
                                    _caseContext.LastNavWarningStepNo = null;
                                    _caseContext.LastNavWarningUrlBefore = null;
                                    goto skipRetry;
                                }
                            }

                            string retryHtml = await _mcpService.McpGetPageHtml(runGuid, isMonitor);
                            if (!string.IsNullOrEmpty(retryHtml))
                            {
                                /* P1-AutoHeal: Inject intent_hint + caseContext into retry
                                 * LLM gets structured "what I'm trying to do" + "page state"
                                 * instead of blind regeneration from raw HTML + error text */
                                string retryIntentHint = GetIntentHintJson(step);
                                string retryCaseContext = _caseContext.ToRouterContextJson();

                                /* P4.3: OverrideIntentLabel — 当 P3 探针在 execResult 中
                                 * 发现 actual_label（与原始 LLM label 不同）时，用 actual_label
                                 * 替换 retryIntentHint 的 label 字段。
                                 * 这样 LLM 重试时会基于"真实页面标签"生成脚本，避免重复用错标签导致再次失败。
                                 * 数据来源：
                                 *   1. execResult.actual_label（顶层，value-reverse-match 成功路径或 P3 探针直接附加）
                                 *   2. execResult.exploration_trail[].actual_label（P3 反向探测发现的真实标签） */
                                if (!string.IsNullOrEmpty(retryIntentHint))
                                {
                                    try
                                    {
                                        string overrideActualLabel = null;
                                        var directActual = execResult.GetValue("actual_label");
                                        if (directActual != null && !string.IsNullOrEmpty(directActual.ToString()))
                                        {
                                            overrideActualLabel = directActual.ToString();
                                        }
                                        else
                                        {
                                            var retryTrailTokenLocal = execResult.GetValue("exploration_trail");
                                            if (retryTrailTokenLocal != null)
                                            {
                                                string trailJsonLocal = retryTrailTokenLocal.Type == JTokenType.String
                                                    ? retryTrailTokenLocal.ToString()
                                                    : JsonConvert.SerializeObject(retryTrailTokenLocal, Formatting.None);
                                                overrideActualLabel = ExtractActualLabelFromTrail(trailJsonLocal);
                                            }
                                        }
                                        if (!string.IsNullOrEmpty(overrideActualLabel))
                                        {
                                            var hintJo = JObject.Parse(retryIntentHint);
                                            string originalLabel = hintJo["label"]?.ToString() ?? "";
                                            if (!string.IsNullOrEmpty(originalLabel)
                                                && !string.Equals(originalLabel, overrideActualLabel, StringComparison.OrdinalIgnoreCase))
                                            {
                                                hintJo["label"] = overrideActualLabel;
                                                retryIntentHint = hintJo.ToString(Formatting.None);
                                                LogHelper.Info(
                                                    $"[StepExecutor-AdaptRepeat] runGuid={runGuid}, {stepLabel}: " +
                                                    $"adapting intent label for retry: '{originalLabel}' → '{overrideActualLabel}' " +
                                                    "(source: P3 probe actual_label)");
                                            }
                                        }
                                    }
                                    catch (Exception adaptEx)
                                    {
                                        LogHelper.Warn(
                                            $"[StepExecutor-AdaptRepeat] runGuid={runGuid}, {stepLabel}: " +
                                            $"intent label override failed (non-fatal): {adaptEx.Message}");
                                    }
                                }

                                /* P2-AutoHeal: 调用 audit_dom 获取 DOM 诊断线索
                                 * 让 LLM 知道 WHY it failed at DOM level（如 dropdown closed、no table、skeleton visible）
                                 * 增加 ~3-5 秒延迟，但能显著提升重试成功率 */
                                string retryAuditClue = null;
                                try
                                {
                                    var auditResult = await _mcpService.McpAuditDom(runGuid, "summary");
                                    var auditStatus = auditResult?.GetValue("status")?.ToString();
                                    if (auditStatus == "success" || auditStatus == "passed")
                                    {
                                        var summary = auditResult.GetValue("summary");
                                        var summaryObj = summary as JObject;
                                        if (summaryObj == null && summary?.Type == JTokenType.Object)
                                            summaryObj = (JObject)summary;
                                        if (summaryObj != null)
                                        {
                                            retryAuditClue = ExtractAuditClueForRetry(summaryObj);
                                        }
                                    }
                                }
                                catch (Exception auditEx)
                                {
                                    LogHelper.Warn($"[StepExecutor-AutoHeal] runGuid={runGuid}, audit_dom failed (non-fatal): {auditEx.Message}");
                                }

                                /* P3-HealRouter: 统一自愈分发器
                                 * 在 audit_dom 采集后、脚本生成前，先分类失败根因，决定走哪条自愈路径：
                                 *   - LmslReRoute:   modals 存在 + 通用按钮不在 form → 重新 RouteViaLlmAsync（同 run 重路由）
                                 *   - AutoHealScript: dropdown 没展开 / skeleton / spinner → 强制前置脚本
                                 *   - CorrectType:   type 识别错误 → 修正 target_type + 重新 RouteViaLlmAsync
                                 *   - FailFast:       级联失败 → 跳过重试（Step N-1 的导航警告导致 Step N 必然失败）
                                 *   - DefaultRetry:   兜底 → LLM 重新生成脚本（原路径）
                                 *
                                 * 关键：LmslReRoute 实现"铁掌水上漂"——路由错误同 run 自愈，不需要 Run #2。
                                 * 信号来源：_lastStepHealSignal（上一步 verify 成功时采集，或 Step1 前快速采集） */
                                /* P2-IntentHint: 传结构化意图给 HealRouter，替代 errorMsg 字符串匹配 */
                                var hintForHeal = ResolveStepIntentHint(step);
                                var healStrategy = HealRouter.Classify(_lastStepHealSignal, step.Action, errorMsg, hintForHeal);
                                LogHelper.Info(
                                    $"[HealRouter] runGuid={runGuid}, {stepLabel}: " +
                                    $"strategy={healStrategy} | step='{TruncateString(step.Action, 80)}' | " +
                                    $"signal={(_lastStepHealSignal == null ? "NULL" : "PRESENT")} | " +
                                    $"rootCause={rootCauseCode}");

                                /* P1-埋点: HealRouter 决策写入 DebugInfo（自愈雷达 Tab 可见） */
                                try
                                {
                                    var healEntry = DebugInfoCollector.HealRouter(
                                        strategy: healStrategy.ToString(),
                                        reason: $"signal={(_lastStepHealSignal == null ? "NULL" : "PRESENT")}, rootCause={rootCauseCode}",
                                        stepAction: step.Action,
                                        testCaseId: testCaseId,
                                        stepNo: step.StepNo,
                                        rootCauseCode: rootCauseCode,
                                        intentHint: GetIntentHintJson(step),
                                        signalDiag: _lastStepHealSignal?.ToDiagString());
                                    _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { healEntry }, runGuid), "SaveDebugInfo-HealEntry");
                                }
                                catch (Exception healDebugEx)
                                {
                                    LogHelper.Warn($"[HealRouter] DebugInfo write failed: {healDebugEx.Message}");
                                }

                                if (healStrategy == HealStrategy.LmslReRoute)
                                {
                                    /* ★ LMSL 同 run 重路由 ★
                                     * 重新调用 RouteViaLlmAsync，让 LLM 看到 _lastStepHealSignal 中的 modals 信息，
                                     * 路由到 modal context → ModalExecutor 找到按钮。
                                     * 这是 HealRouter 的战略核心：路由错误同 run 自愈。 */
                                    LogHelper.Info(
                                        $"[HealRouter-LmslReRoute] runGuid={runGuid}, {stepLabel}: " +
                                        $"re-routing via LLM with modal context (signal: " +
                                        $"{(_lastStepHealSignal?.ToDiagString() ?? "null")})");

                                    /* 重新走 LLM 路由 → 重新生成脚本 → 重新执行
                                     * 复用现有 RouteViaLlmAsync + GeneratePlaywrightScript 流程，
                                     * 但 LLM prompt 中会注入语义记忆（modals 存在），
                                     * 路由结果应为 modal context。 */
                                    /* 这里不直接 return，而是 fall through 到下面的 GeneratePlaywrightScript，
                                     * 但 retryAuditClue 中补充 modal 信号，让 LLM 知道 modals 存在 */
                                    if (_lastStepHealSignal != null && _lastStepHealSignal.HasModal)
                                    {
                                        /* 关键：clue 中必须包含 "modal open" 和 "dismiss first" 关键词，
                                         * 这样 P0-AutoHeal (GenerateMandatoryPreamble) 才能识别并注入
                                         * 关闭 modal 的前置脚本（.ant-modal-close click）。
                                         * 否则 LLM 重路由后 modal 还开着 → tabs container not visible → 失败。
                                         *
                                         * 有根据的关闭：clue 中注入 HasForm 信号
                                         * - HasForm=False → P0-AutoHeal 关闭 modal（非业务弹窗）
                                         * - HasForm=True  → P0-AutoHeal 不关闭（业务表单弹窗，避免丢失数据） */
                                        string modalClue = $"[HealRouter-LMSL] modal open, dismiss first. " +
                                            $"HasForm={_lastStepHealSignal.HasForm}. " +
                                            $"modals exist with buttons: " +
                                            $"{string.Join(", ", _lastStepHealSignal.ModalButtons)}. " +
                                            $"Target button likely in modal, not form. " +
                                            $"Suggest routing to modal context.";
                                        retryAuditClue = string.IsNullOrEmpty(retryAuditClue)
                                            ? modalClue
                                            : retryAuditClue + " | " + modalClue;
                                        LogHelper.Info(
                                            $"[HealRouter-LmslReRoute] runGuid={runGuid}, {stepLabel}: " +
                                            $"injected modal clue into retryAuditClue");
                                    }
                                }

                                if (healStrategy == HealStrategy.CorrectType)
                                {
                                    /* ★ CorrectType: type/context 识别错误纠正 ★
                                     * 两种纠正路径：
                                     *   A) target_type 纠正（recommended-item 卡片场景）
                                     *      - 触发：RecommendedItemCount>0 + checkbox/switch not found
                                     *      - 修正：target_type: checkbox→card
                                     *      - 注入 auditClue: 用 .recommended-item 定位
                                     *   B) context 纠正（modal 内 radio/checkbox 场景）— P1-Fix-Step14
                                     *      - 触发：HasModal=True + verify + not-found（被规则 1.5 改路到这里）
                                     *      - 修正：semantic_locator.context: table→modal
                                     *      - 注入 auditClue: 保持 modal 打开，在 .ant-modal-body 内定位
                                     *      - 重新路由（context 改变需要重路由，否则执行器找不到目标）
                                     *
                                     * 与 LmslReRoute 区别：
                                     *   - LmslReRoute 关 modal（错误地丢失目标元素）
                                     *   - CorrectType-B 保持 modal 打开，改 context 在 modal 内找 */
                                    bool needReRoute = false;
                                    if (_lastStepHealSignal != null
                                        && _lastStepHealSignal.HasModal
                                        && !string.IsNullOrEmpty(retryIntentHint))
                                    {
                                        /* 路径 B: modal 内 verify 失败 → 改 context=table→modal */
                                        try
                                        {
                                            var hintJo = JObject.Parse(retryIntentHint);
                                            string originalContext = "";
                                            var targetNode = hintJo["target"] as JObject;
                                            var semLoc = targetNode?["semantic_locator"] as JObject;
                                            if (semLoc != null)
                                            {
                                                originalContext = semLoc["context"]?.ToString() ?? "";
                                            }
                                            if (!string.IsNullOrEmpty(originalContext) && originalContext != "modal")
                                            {
                                                if (semLoc != null) semLoc["context"] = "modal";
                                                retryIntentHint = hintJo.ToString(Formatting.None);
                                                needReRoute = true;
                                                LogHelper.Info(
                                                    $"[HealRouter-CorrectType-B] runGuid={runGuid}, {stepLabel}: " +
                                                    $"corrected context: '{originalContext}' → 'modal' " +
                                                    $"(verify target likely in modal, keep modal open)");
                                            }
                                        }
                                        catch (Exception correctEx)
                                        {
                                            LogHelper.Warn(
                                                $"[HealRouter-CorrectType-B] runGuid={runGuid}, {stepLabel}: " +
                                                $"context correction failed (non-fatal): {correctEx.Message}");
                                        }

                                        /* 注入 auditClue 告知 LLM 在 modal 内定位，保持 modal 打开 */
                                        string modalClue = $"[HealRouter-CorrectType-B] verify target is INSIDE the open modal, " +
                                            $"DO NOT close modal. Use .ant-modal-body as form context to locate target " +
                                            $"(e.g., radio/checkbox). The previous context=table was wrong — target is " +
                                            $"a form control in the modal dialog.";
                                        retryAuditClue = string.IsNullOrEmpty(retryAuditClue)
                                            ? modalClue
                                            : retryAuditClue + " | " + modalClue;
                                        LogHelper.Info(
                                            $"[HealRouter-CorrectType-B] runGuid={runGuid}, {stepLabel}: " +
                                            $"injected modal-context clue into retryAuditClue");
                                    }
                                    else if (_lastStepHealSignal != null
                                        && _lastStepHealSignal.RecommendedItemCount > 0
                                        && !string.IsNullOrEmpty(retryIntentHint))
                                    {
                                        /* 路径 A: recommended-item 卡片场景 → 改 target_type=card */
                                        try
                                        {
                                            var hintJo = JObject.Parse(retryIntentHint);
                                            string originalType = hintJo["target_type"]?.ToString() ?? "";
                                            if (!string.IsNullOrEmpty(originalType))
                                            {
                                                hintJo["target_type"] = "card";
                                                retryIntentHint = hintJo.ToString(Formatting.None);
                                                LogHelper.Info(
                                                    $"[HealRouter-CorrectType-A] runGuid={runGuid}, {stepLabel}: " +
                                                    $"corrected target_type: '{originalType}' → 'card' " +
                                                    $"(recommended-item count: {_lastStepHealSignal?.RecommendedItemCount})");
                                            }
                                        }
                                        catch (Exception correctEx)
                                        {
                                            LogHelper.Warn(
                                                $"[HealRouter-CorrectType-A] runGuid={runGuid}, {stepLabel}: " +
                                                $"target_type correction failed (non-fatal): {correctEx.Message}");
                                        }

                                        /* 注入 auditClue 告知 LLM 用 .recommended-item 定位 */
                                        string cardClue = $"[HealRouter-CorrectType-A] target is recommended-item card, " +
                                            $"not checkbox. Use .recommended-item:has(.recommended-title:has-text(label)) " +
                                            $"to locate, check class 'recommended-item-selected' for selected state. " +
                                            $"recommended-item count: {_lastStepHealSignal?.RecommendedItemCount}.";
                                        retryAuditClue = string.IsNullOrEmpty(retryAuditClue)
                                            ? cardClue
                                            : retryAuditClue + " | " + cardClue;
                                        LogHelper.Info(
                                            $"[HealRouter-CorrectType-A] runGuid={runGuid}, {stepLabel}: " +
                                            $"injected card-location clue into retryAuditClue");
                                    }

                                    /* 路径 B 改变了 context，需要重新路由；路径 A 只改 target_type 可直接重生成 */
                                    if (needReRoute)
                                    {
                                        LogHelper.Info(
                                            $"[HealRouter-CorrectType-B] runGuid={runGuid}, {stepLabel}: " +
                                            $"context changed, will re-route via LLM");
                                    }
                                }

                                LogHelper.Info(
                                    $"[StepExecutor-AutoHeal] runGuid={runGuid}, {stepLabel}: " +
                                    $"{retryReason} retry with intentHint={(string.IsNullOrEmpty(retryIntentHint) ? "ABSENT" : "PRESENT")} " +
                                    $"| caseContext={(string.IsNullOrEmpty(retryCaseContext) ? "ABSENT" : "PRESENT")} " +
                                    $"| auditClue={(string.IsNullOrEmpty(retryAuditClue) ? "ABSENT" : "PRESENT")}" +
                                    (string.IsNullOrEmpty(retryAuditClue) ? "" : $" | auditClueContent={TruncateString(retryAuditClue, 500)}"));

                                /* P2: AutoHealScript / DefaultRetry 注入 Gap 上下文
                                 * RootCause：AutoHealScript 36次触发 0次成功，原因之一是 LLM 不知道历史失败教训
                                 * 修复：从 CapabilityGap 表查询同 Project 的历史失败，追加到 auditClue
                                 * 限制：500 字符截断，topN=3，避免 prompt 过长
                                 * 同时覆盖 AutoHealScript 和 DefaultRetry（原 P4-Fix 只覆盖 AutoHealScript） */
                                string gapAuditClue = await BuildGapAuditClueAsync();
                                if (!string.IsNullOrEmpty(gapAuditClue))
                                {
                                    retryAuditClue = string.IsNullOrEmpty(retryAuditClue)
                                        ? gapAuditClue
                                        : retryAuditClue + "\n" + gapAuditClue;
                                    LogHelper.Info(
                                        $"[StepExecutor-AutoHeal-P2] runGuid={runGuid}, {stepLabel}: " +
                                        $"injected Gap auditClue ({gapAuditClue.Length} chars)");
                                }

                                string retryScript = await _openAiService.GeneratePlaywrightScript(
                                    step, retryHtml, cancellationToken,
                                    previousFailureSummary: retrySummary,
                                    previousFailureDetails: errorMsg,
                                    previousFailedSteps: SecurityHelper.Base64Encoded(scriptBase64),
                                    intentHintJson: retryIntentHint,
                                    caseContextJson: retryCaseContext,
                                    auditClue: retryAuditClue,
                                    explorationTrail: retryExplorationTrail);

                                /* P0-AutoHeal: AuditClue → 强制前置脚本
                                 * 将 auditClue 中的关键诊断转换为强制前置动作，直接注入脚本头部，
                                 * 不依赖 LLM 理解 auditClue（LLM 可忽略建议性文本，但无法忽略已注入的代码）。
                                 * 例如：auditClue="AntDesign dropdown closed" → 前置点击 .ant-select 展开
                                 * P3-Fix: wait 类型 step 跳过 dropdown expand preamble —
                                 * wait 失败通常是脚本逻辑错误（如缺少 duration），与 dropdown 状态无关，
                                 * 注入"点击 .ant-select"会破坏页面状态（曾导致 Step11 retry 误展开下拉框，
                                 * 后续 Step12 在错误页面状态下误点 ant-btn-link 而非目标 Delete 按钮）
                                 * P4-Fix: 仅 AutoHealScript 策略注入 preamble —
                                 * DefaultRetry 语义是"LLM 重新生成脚本"，不应有前置脚本干预。
                                 * 曾导致 Step6 verify table 失败时，HealRouter 正确返回 DefaultRetry，
                                 * 但 preamble 仍注入 click .ant-select → 误展开 dropdown 且未关闭。 */
                                string mandatoryPreamble = healStrategy == HealStrategy.AutoHealScript
                                    ? BuildMandatoryPreambleFromAuditClue(retryAuditClue, step.Action)
                                    : null;
                if (!string.IsNullOrEmpty(mandatoryPreamble))
                {
                    /* P0 preamble 必须注入到 __exec__ 函数内部的 try 块之后，
                     * 不能拼接到脚本开头，否则 await 语句在模块顶层会报 'await' outside function。
                     * MCP 端 exec(script) 后调用 __exec__()，preamble 需要在 __exec__ 内执行。 */
                    retryScript = InjectPreambleIntoExecFunction(retryScript, mandatoryPreamble);
                    LogHelper.Info(
                        $"[StepExecutor-AutoHeal-P0] runGuid={runGuid}, {stepLabel}: " +
                        $"injected mandatory preamble ({mandatoryPreamble.Length} chars) from auditClue");
                }

                                string retryScriptBase64 = SecurityHelper.Base64Encoded(retryScript);
                                var retryExecResult = await _mcpService.McpExecuteScript(
                                    runGuid, retryScriptBase64, isMonitor);
                                string retryStatus = retryExecResult.GetValue("status")?.ToString() ?? "unknown";

                                if (retryStatus == "success")
                                {
                                    LogHelper.Info(
                                        $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                                        $"{retryReason} retry succeeded");
                                    resultStatus = retryStatus;
                                    scriptBase64 = retryScriptBase64;
                                    resultHtml = retryExecResult.GetValue("html")?.ToString() ?? resultHtml;
                                    resultImg = retryExecResult.GetValue("img")?.ToString() ?? resultImg;
                                    execResult = retryExecResult;
                                    executionSource = isNoNavigationWarning ? "llm_nav_retry" : "llm_retry";

                                    /* P1-B4: 记录 healed stepNo，供 ClosedLoopService.FinalizeAsync
                                     * 调用 AutoLockHealedStepsAsync 升级试用期锁定。 */
                                    ClosedLoopService.RecordHealedStep(runGuid, step.StepNo);
                                }
                                else
                                {
                                    LogHelper.Warn(
                                        $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                                        $"{retryReason} retry also failed: {retryExecResult.GetValue("error")?.ToString()}");
                                    /* 路由缓存可能导致了错误的脚本，标记失败 */
                                    OrchestratorToolRouter.MarkRouteCacheFailed(step.Action);

                                    /* P1-AutoHeal-Extended: retry 失败后，尝试 EAD 兜底查询
                                     * 原 EAD 只在 LLM 路由前查询（line 458），但很多失败场景
                                     * 是元素找不到（非标签不匹配），此时 EAD 未触发。
                                     * 扩展：retry 失败后，用 step 的原始 Label/Value 再查一次 EAD，
                                     * 如果有低置信度记录（之前未触发硬覆盖），尝试用 ActualLabel 重新生成脚本。
                                     * 这覆盖了"首次查询时 EAD 记录置信度低，但实际是正确映射"的场景。 */
                                    if (_projectId > 0 && _currentEadId == null)
                                    {
                                        try
                                        {
                                            var fallbackHint = ResolveStepIntentHint(step);
                                            string fallbackAlias = fallbackHint?.Label;
                                            if (string.IsNullOrEmpty(fallbackAlias)
                                                && fallbackHint != null
                                                && fallbackHint.Action == "navigate"
                                                && !string.IsNullOrEmpty(fallbackHint.Value))
                                            {
                                                fallbackAlias = fallbackHint.Value;
                                            }
                                            if (fallbackHint != null && !string.IsNullOrEmpty(fallbackAlias))
                                            {
                                                string fallbackCtx = _caseContext.CurrentBlade ?? _caseContext.CurrentUrl ?? "";
                                                var fallbackEad = await _elementAliasBll.QueryAsync(_projectId, fallbackAlias, fallbackCtx);
                                                if (fallbackEad != null
                                                    && !string.IsNullOrEmpty(fallbackEad.ActualLabel)
                                                    && fallbackEad.ActualLabel != fallbackAlias
                                                    && (fallbackEad.SuccessCount >= 1 || fallbackEad.IsManual == 1))
                                                {
                                                    /* 有实际映射且至少成功过1次 → 用 ActualLabel 重新生成脚本 */
                                                    bool isNav = fallbackHint.Action == "navigate";
                                                    string originalAlias = fallbackAlias;
                                                    if (isNav)
                                                        fallbackHint.Value = fallbackEad.ActualLabel;
                                                    else
                                                        fallbackHint.Label = fallbackEad.ActualLabel;

                                                    LogHelper.Info(
                                                        $"[StepExecutor-EAD-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                                        $"EAD fallback override after retry failure: '{originalAlias}' → '{fallbackEad.ActualLabel}'" +
                                                        (isNav ? " (navigate: Value)" : " (Label)"));

                                                    /* 用 EAD 映射后的 hint 重新生成脚本 */
                                                    string fallbackIntentHint = JsonConvert.SerializeObject(new
                                                    {
                                                        context = fallbackHint.Context,
                                                        action = fallbackHint.Action,
                                                        target_type = fallbackHint.TargetType,
                                                        label = fallbackHint.Label,
                                                        value = fallbackHint.Value,
                                                        column = fallbackHint.Column,
                                                        row = fallbackHint.Row,
                                                        inherits_label_from = fallbackHint.InheritsLabelFrom,
                                                        wait_navigation = fallbackHint.WaitNavigation,
                                                        expected = fallbackHint.Expected
                                                    });
                                                    string fallbackScript = await _openAiService.GeneratePlaywrightScript(
                                                        step, retryHtml, cancellationToken,
                                                        previousFailureSummary: retrySummary,
                                                        previousFailureDetails: errorMsg,
                                                        previousFailedSteps: SecurityHelper.Base64Encoded(scriptBase64),
                                                        intentHintJson: fallbackIntentHint,
                                                        caseContextJson: retryCaseContext,
                                                        auditClue: retryAuditClue,
                                                        explorationTrail: retryExplorationTrail);

                                                    /* P0: 同样注入强制前置脚本（wait 类型同样跳过 dropdown preamble） */
                                                    string fallbackPreamble = BuildMandatoryPreambleFromAuditClue(retryAuditClue, step.Action);
                                                    if (!string.IsNullOrEmpty(fallbackPreamble))
                                                        fallbackScript = fallbackPreamble + "\n" + fallbackScript;

                                                    string fallbackScriptBase64 = SecurityHelper.Base64Encoded(fallbackScript);
                                                    var fallbackExecResult = await _mcpService.McpExecuteScript(
                                                        runGuid, fallbackScriptBase64, isMonitor);
                                                    string fallbackStatus = fallbackExecResult.GetValue("status")?.ToString() ?? "unknown";

                                                    if (fallbackStatus == "success")
                                                    {
                                                        LogHelper.Info(
                                                            $"[StepExecutor-EAD-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                                            $"EAD fallback retry succeeded");
                                                        resultStatus = fallbackStatus;
                                                        scriptBase64 = fallbackScriptBase64;
                                                        resultHtml = fallbackExecResult.GetValue("html")?.ToString() ?? resultHtml;
                                                        resultImg = fallbackExecResult.GetValue("img")?.ToString() ?? resultImg;
                                                        execResult = fallbackExecResult;
                                                        executionSource = "llm_ead_fallback";
                                                        _currentEadId = fallbackEad.Id;
                                                    }
                                                    else
                                                    {
                                                        LogHelper.Warn(
                                                            $"[StepExecutor-EAD-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                                            $"EAD fallback retry also failed: {fallbackExecResult.GetValue("error")?.ToString()}");
                                                    }
                                                }
                                            }
                                        }
                                        catch (Exception fallbackEadEx)
                                        {
                                            LogHelper.Warn(
                                                $"[StepExecutor-EAD-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                                $"EAD fallback query failed (non-fatal): {fallbackEadEx.Message}");
                                        }
                                    }

                                    /* P1-DefaultRetry-Fallback: AutoHealScript 重试失败后，fallback 到 DefaultRetry
                                     * 场景：Step6 "验证表格显示 Language,Term,Status,Action 列" 失败，
                                     *       HealRouter 走了 AutoHealScript（ant-select closed），preamble 展开 dropdown，
                                     *       但页面确实没有 table → 重试也失败。
                                     * 修复：AutoHealScript 重试失败后，再用 LLM 重新生成脚本（不带 preamble），
                                     *       让 LLM 用文本验证替代 table 验证，或识别为页面路由错误。
                                     * 关键：只对 AutoHealScript 策略 fallback，避免无限循环。 */
                                    if (healStrategy == HealStrategy.AutoHealScript)
                                    {
                                        try
                                        {
                                            LogHelper.Info(
                                                $"[StepExecutor-DefaultRetry-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                                $"AutoHealScript retry failed, falling back to DefaultRetry (LLM regenerate without preamble)");

                                            /* DefaultRetry: LLM 重新生成脚本，不带 preamble，注入 retry 上下文 */
                                            string fallbackRetryScript = await _openAiService.GeneratePlaywrightScript(
                                                step, retryHtml, cancellationToken,
                                                previousFailureSummary: $"AutoHealScript retry failed: {retryExecResult.GetValue("error")?.ToString()}",
                                                previousFailureDetails: errorMsg,
                                                previousFailedSteps: SecurityHelper.Base64Encoded(scriptBase64),
                                                intentHintJson: retryIntentHint,
                                                caseContextJson: retryCaseContext,
                                                auditClue: retryAuditClue,
                                                explorationTrail: retryExplorationTrail);

                                            string fallbackRetryScriptBase64 = SecurityHelper.Base64Encoded(fallbackRetryScript);
                                            var fallbackRetryExecResult = await _mcpService.McpExecuteScript(
                                                runGuid, fallbackRetryScriptBase64, isMonitor);
                                            string fallbackRetryStatus = fallbackRetryExecResult.GetValue("status")?.ToString() ?? "unknown";

                                            if (fallbackRetryStatus == "success")
                                            {
                                                LogHelper.Info(
                                                    $"[StepExecutor-DefaultRetry-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                                    $"DefaultRetry fallback succeeded");
                                                resultStatus = fallbackRetryStatus;
                                                scriptBase64 = fallbackRetryScriptBase64;
                                                resultHtml = fallbackRetryExecResult.GetValue("html")?.ToString() ?? resultHtml;
                                                resultImg = fallbackRetryExecResult.GetValue("img")?.ToString() ?? resultImg;
                                                execResult = fallbackRetryExecResult;
                                                executionSource = "llm_default_retry_fallback";
                                            }
                                            else
                                            {
                                                LogHelper.Warn(
                                                    $"[StepExecutor-DefaultRetry-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                                    $"DefaultRetry fallback also failed: {fallbackRetryExecResult.GetValue("error")?.ToString()}");
                                            }
                                        }
                                        catch (Exception defaultRetryEx)
                                        {
                                            LogHelper.Warn(
                                                $"[StepExecutor-DefaultRetry-Fallback] runGuid={runGuid}, {stepLabel}: " +
                                                $"DefaultRetry fallback exception (non-fatal): {defaultRetryEx.Message}");
                                        }
                                    }
                                }
                            }
                        }
                        catch (Exception retryEx)
                        {
                            LogHelper.Warn(
                                $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                                $"{retryReason} retry exception: {retryEx.Message}");
                        }
                        skipRetry:;
                    }
                }

                /* P1: EAD 执行结果回写计数（命中硬覆盖时） */
                if (_currentEadId.HasValue && _currentEadId.Value > 0)
                {
                    try
                    {
                        bool eadSuccess = (resultStatus == "success" || resultStatus == "warning");
                        await _elementAliasBll.UpdateResultCountAsync(_currentEadId.Value, eadSuccess);
                        LogHelper.Info(
                            $"[StepExecutor-EAD] runGuid={runGuid}, {stepLabel}: " +
                            $"EAD result reported: id={_currentEadId.Value}, success={eadSuccess}");
                    }
                    catch (Exception eadReportEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-EAD] runGuid={runGuid}, {stepLabel}: " +
                            $"EAD result report failed (non-fatal): {eadReportEx.Message}");
                    }
                }

                string actualResult;
                if (resultStatus == "success" || resultStatus == "warning")
                {
                    /* P2-L1Verify + P1-ActualResultIntelligence: 成功/warning 时嵌入 L1 验证结果
                     * 和 MCP 返回的执行情况字段（filled/clicked/selected/nav_transition/via）到 actualResult
                     * 前端 detail 页面会解码并生成人类可读的事实描述（如 "filled input 'X' with 'Y'"）
                     * warning 场景前端显示橙色文字 */
                    var l1Obj = new JObject { ["status"] = "passed" };

                    /* L1 验证信号 */
                    var l1VerifyTok = execResult.GetValue("_l1_verify");
                    if (l1VerifyTok != null)
                        l1Obj["_l1_verify"] = l1VerifyTok.DeepClone();
                    var l1RootCauseTok = execResult.GetValue("_l1_root_cause");
                    if (l1RootCauseTok != null)
                        l1Obj["_l1_root_cause"] = l1RootCauseTok.ToString();

                    /* P1-ActualResultIntelligence: 透传执行情况字段供前端生成事实描述 */
                    foreach (var field in ActualResultExecutionFields)
                    {
                        var tok = execResult.GetValue(field);
                        if (tok != null && tok.Type != JTokenType.Null)
                            l1Obj[field] = tok.DeepClone();
                    }

                    /* P-CrossStepAutoLink: 透传 cross_step_matches / cross_step_summary 供前端显示
                     * 例：Step 10 "Verify new combination appears in table" →
                     *   cross_step_summary = "Row matches: AD1 ✓, test ✓, 100 ✓"
                     * 前端 decodeActualResult.ts 可以直接展示这个摘要
                     *
                     * P-Fix-VerifiedScope: verify_runtime.py.tpl 把 cross_step_matches 放在
                     * `_result_detail` dict 中，最终通过 `verified: _result_detail` 返回。
                     * 所以 cross_step_matches 实际位于 verified.cross_step_matches，而不是
                     * result_detail.cross_step_matches 或顶层。这里补上 verified.* 的查找路径。 */
                    var crossStepMatchesTok = execResult.SelectToken("result_detail.cross_step_matches")
                        ?? execResult.SelectToken("verified.cross_step_matches")
                        ?? execResult.SelectToken("cross_step_matches");
                    if (crossStepMatchesTok != null)
                        l1Obj["cross_step_matches"] = crossStepMatchesTok.DeepClone();
                    var crossStepSummaryTok = execResult.SelectToken("result_detail.cross_step_summary")
                        ?? execResult.SelectToken("verified.cross_step_summary")
                        ?? execResult.SelectToken("cross_step_summary");
                    if (crossStepSummaryTok != null)
                        l1Obj["cross_step_summary"] = crossStepSummaryTok.ToString();

                    /* P-VerifiedSummary: 同时透传 verified 整体（包含 row_count/filter_tokens/
                     * matched_count 等），让前端可以展示完整的验证上下文。
                     * 前端可以读取 verified.row_count 显示 "找到 2 行匹配"，读取
                     * verified.filter_tokens 显示 "过滤条件: AD1, test, 100"。 */
                    var verifiedTok = execResult.GetValue("verified");
                    if (verifiedTok != null && verifiedTok.Type != JTokenType.Null)
                        l1Obj["verified"] = verifiedTok.DeepClone();
                    if (_testPlatform > 0 && execResult.GetValue("action_receipts") is JArray receipts)
                        l1Obj["action_receipts"] = receipts.DeepClone();

                    /* warning 分支：从 error 字段提取 warning 内容 */
                    if (resultStatus == "warning")
                    {
                        string warning = execResult.GetValue("error")?.ToString() ?? "navigation warning";
                        l1Obj["warning"] = warning;
                        LogHelper.Warn(
                            $"[StepExecutor] runGuid={runGuid}, {stepLabel}: " +
                            $"step passed with warning: {warning}");
                    }

                    actualResult = SecurityHelper.Base64Encoded(
                        JsonConvert.SerializeObject(l1Obj));
                }
                else
                {
                    /* P-Fix-ActualResultRich: failed 步骤也要展示 intent_hint + L1 verify + root_cause + capability_gap，
                     * 让 View AI Analysis 能展示完整诊断上下文（用户反馈："每一个失败的步骤，都要把
                     * intenthint 展示在 actual result 里面"，"gap 也要放在报错信息里面"）。
                     * Evidence: runGuid=5f46bce1 Step6 INPUT_REJECTED → ActualResult 只有 {status, error}，
                     * View AI Analysis 看不到 intent_hint（LLM Router 用的 intent）和 root_cause（L1 判定原因），
                     * 用户无法判断是 LLM 误判 target_type 还是 MCP 执行脚本错误。 */
                    string error = execResult.GetValue("error")?.ToString() ?? "unknown error";
                    var failedObj = new JObject
                    {
                        ["status"] = "failed",
                        ["error"] = error,
                    };

                    /* P-VerifiedValuesDisplay: verify_runtime returns FILTER_MISMATCH as a JSON
                     * string buried inside the error field (e.g. {"status":"failed","error":"Filter
                     * mismatch...","expected_values":["test"],"verified_values":[...],"verified_row":""}).
                     * The frontend (decodeActualResult.ts) reads expected_values/verified_values/
                     * verified_row from the top level, not from inside the error string.
                     *
                     * Fix: try to parse the error string as JSON. If it's a JSON object, promote
                     * verify-related fields to the top level so the frontend can find them.
                     *
                     * Evidence: runGuid=8c6cb156 Step7 — DB had expected_values in the error
                     * string but frontend showed nothing because it reads parsed.expected_values
                     * (top level), not parsed.error (nested string). */
                    if (!string.IsNullOrEmpty(error) && error.TrimStart().StartsWith("{"))
                    {
                        try
                        {
                            var innerError = JObject.Parse(error);
                            if (innerError != null)
                            {
                                // Promote verify fields to top level (don't overwrite if already set)
                                foreach (var verifyField in new[]
                                {
                                    "expected_values", "verified_values", "verified_row",
                                    "filter_tokens", "matched_count", "mismatched_count",
                                    "mismatched_rows", "_root_cause",
                                    // P-Diag-RowScan: row scan diagnostics (total vs visible)
                                    "total_rows", "skipped_invisible"
                                })
                                {
                                    var tok = innerError.GetValue(verifyField);
                                    if (tok != null && tok.Type != JTokenType.Null && failedObj.GetValue(verifyField) == null)
                                    {
                                        failedObj[verifyField] = tok.DeepClone();
                                    }
                                }
                                // If inner error has a cleaner error message, use it
                                var innerErrorMsg = innerError.GetValue("error")?.ToString();
                                if (!string.IsNullOrEmpty(innerErrorMsg) && innerErrorMsg.Length < error.Length)
                                {
                                    failedObj["error"] = innerErrorMsg;
                                }
                            }
                        }
                        catch { /* not JSON, keep original error string */ }
                    }

                    /* L1 验证结果（含 root_cause, url_before, url_after, side_effect） */
                    var l1VerifyTok = execResult.GetValue("_l1_verify");
                    if (l1VerifyTok != null)
                        failedObj["_l1_verify"] = l1VerifyTok.DeepClone();
                    var l1RootCauseTok = execResult.GetValue("_l1_root_cause");
                    if (l1RootCauseTok != null)
                        failedObj["_l1_root_cause"] = l1RootCauseTok.ToString();

                    /* IntentHint：LLM Router 使用的 intent_hint（含 action, target_type, label, context, container_anchor）
                     * 让用户判断是 LLM 误判（如 dropdown 误判为 input）还是 MCP 执行问题 */
                    string failedIntentHintJson = GetIntentHintJson(step);
                    if (!string.IsNullOrEmpty(failedIntentHintJson))
                    {
                        try
                        {
                            failedObj["intent_hint"] = JObject.Parse(failedIntentHintJson);
                        }
                        catch
                        {
                            failedObj["intent_hint"] = failedIntentHintJson;
                        }
                    }

                    /* 执行来源（llm/fastpath/locked/verification）— 帮助判断是哪条路径生成的脚本 */
                    if (!string.IsNullOrEmpty(executionSource))
                        failedObj["execution_source"] = executionSource;

                    /* 当前 URL（失败时页面位置） */
                    string failedUrl = execResult.GetValue("current_url")?.ToString()
                        ?? execResult.GetValue("actual_url")?.ToString();
                    if (!string.IsNullOrEmpty(failedUrl))
                        failedObj["page_url"] = TruncateString(failedUrl, 512);

                    /* 失败脚本片段（前 2000 字符）— 让用户看到 LLM 生成/锁定的脚本内容 */
                    if (!string.IsNullOrEmpty(scriptBase64))
                    {
                        try
                        {
                            string failedScript = TruncateString(
                                SecurityHelper.Base64Decoded(scriptBase64), 2000);
                            failedObj["failed_script"] = failedScript;
                        }
                        catch { /* ignore decode error */ }
                    }

                    /* 执行情况字段（filled/clicked/selected/nav_transition 等） */
                    foreach (var field in ActualResultExecutionFields)
                    {
                        var tok = execResult.GetValue(field);
                        if (tok != null && tok.Type != JTokenType.Null)
                            failedObj[field] = tok.DeepClone();
                    }

                    /* P-Fix-CapGapInActualResult: capability gap 信息写入 ActualResult（用户反馈：
                     * "gap 也要放在报错信息里面"）。gap 在后续 P3-BuilderFailure 块（L4535-4685）上报到
                     * CapabilityGap 表 + DebugInfo，但 ActualResult 此时已构建。所以这里先放占位，
                     * 实际 gap 信息在 P3-BuilderFailure 块通过 _capabilityGapInfo 变量回填。
                     * 简化：这里直接从 step + intent_hint 推导 gap 信息（context/action/targetType）。 */
                    var gapHint = ResolveStepIntentHint(step);
                    if (gapHint != null)
                    {
                        var gapInfo = new JObject
                        {
                            ["context"] = gapHint.Context ?? "unknown",
                            ["action"] = gapHint.Action ?? "unknown",
                            ["target_type"] = gapHint.TargetType ?? "unknown",
                            ["error_pattern"] = TruncateString(error, 80),
                            ["root_cause_code"] = execResult.GetValue("_root_cause")?.ToString() ?? "",
                        };
                        failedObj["capability_gap"] = gapInfo;
                    }

                    actualResult = SecurityHelper.Base64Encoded(
                        JsonConvert.SerializeObject(failedObj));

                    /* B5 fix: Recording 启用 + step 失败时，在 SaveRunResult 之前先标记 RunStatus = Recording。
                     * 原因：SaveRunResult 内部 Task.Run(TryCloseLoopAsync) 会异步把 RunStatus 标记为 Finished，
                     * 而 Recording 检查在 SaveRunResult 之后才执行。如果不提前标记，
                     * ClosedLoop 会先标记 Finished → 前端轮询拿到 Finished → 录制面板消失。
                     * 标记后 ClosedLoop.FinalizeAsync 检查 RunStatus == Recording 会跳过。
                     *
                     * Wave 3 Task 9 Phase 2: Moved to RecordingCoordinatorPhase.MarkRecordingBeforeSave. */
                    await _recordingPhase.ProcessAsync(new StepPhaseContext
                    {
                        PhaseKind = StepPhaseKind.MarkRecordingBeforeSave,
                        RunGuid = runGuid,
                        StepNo = step.StepNo,
                        StepLabel = "" // phase defaults to "Step{N}"
                    });
                }

                string genPhaseTestScript = null;
                /* GenPhase_TestScript 生成条件：未 lock 的步骤 + 有用户变量时才生成。
                 * locked step 不在本层生成，依赖 SaveRunResult 从历史 RunResult 复用（update 而非 insert）。
                 * 历史记录的 GenPhase_TestScript 在首次 Run Standard（未 lock + 有变量）时已固化。 */
                if (!string.IsNullOrEmpty(scriptBase64) && string.IsNullOrEmpty(step.LockedStepScript))
                {
                    genPhaseTestScript = await GenerateGenPhaseTestScript(
                        scriptBase64, testCaseId, suiteId, environmentId, step.StepNo);
                }

                await _resultService.SaveRunResult(runGuid, scheme, testCase, certificate,
                    $"{step.StepNo}. {step.Action}", step.Expectation,
                    scriptBase64, actualResult, resultHtml, resultImg,
                    testCaseId, environmentId, suiteId,
                    !string.IsNullOrEmpty(routedToolName) ? routedToolName : step.McpToolCallName,
                    !string.IsNullOrEmpty(routedToolName) ? 1 : step.UseMcpToolCall,
                    !string.IsNullOrEmpty(routedToolArgs) ? routedToolArgs : step.McpToolCallInput,
                    genPhaseTestScript,
                    _testPlatform == 0 && !string.IsNullOrEmpty(step.LockedStepScript)); // Appium results belong to this run, never a historical locked row.

                /* P-Fix-RevertToBatchLock (2026-07-20): Removed per-step auto-lock call.
                 * Per-step AutoLockSingleStepAsync (2026-07-16) caused SQL connection pool
                 * starvation (5 roundtrips × N steps competing with main flow → 11s stall).
                 * Replaced by ClosedLoopService.FinalizeAsync calling AutoLockPassedStepsAsync
                 * once at run-end with AutoStepLock flag check.
                 *
                 * User requirement: "渐进锁我要的是结果，并不是要 run 一步锁一步"
                 *   - run 时 AutoStepLock=false → 主流程不锁（避免连接池争抢）
                 *   - run 完成后 AutoStepLock=true → ClosedLoopService 批量锁所有 passed 步骤
                 */

                /* P2-SideEffects: Wrap user-invisible trace write in fire-and-forget.
                 * Trace records appear in DB logs (not UI) — non-blocking saves 3-6s/step. */
                _ = FireAndForgetAsync(() => _executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    $"Phase3_Step{step.StepNo}",
                    (resultStatus == "success" || resultStatus == "warning") ? "Success" : "Failed",
                    startTime: stepStart, endTime: DateTime.Now,
                    outputSnapshot: BuildStepOutputSnapshot(step, resultStatus, executionSource,
                        routedToolName, routedToolArgs, execResult)), "WriteTrace");

                /* 脚本执行返回 failed 时写入 Step 级别 DebugInfo */
                if (resultStatus != "success")
                {
                    /* P3: 重新提取 rootCauseCode（内层 if 块的 rootCauseCode 不在此作用域） */
                    string failedRootCause = execResult.GetValue("_root_cause")?.ToString() ?? "";
                    string scriptError = execResult.GetValue("error")?.ToString() ?? "unknown error";
                    var mcpTool = !string.IsNullOrEmpty(routedToolName) ? routedToolName : step.McpToolCallName;
                    var mcpArgs = !string.IsNullOrEmpty(routedToolArgs) ? routedToolArgs : step.McpToolCallInput;
                    /* P0-ExplorationTrail: 从 execResult 中提取 executor 返回的探路轨迹，
                       供 DebugInfo 和后续 AutoHealing 重试消费 */
                    string explorationTrailJson = null;
                    var trailToken = execResult.GetValue("exploration_trail");
                    if (trailToken != null)
                    {
                        try
                        {
                            explorationTrailJson = trailToken.Type == JTokenType.String
                                ? trailToken.ToString()
                                : JsonConvert.SerializeObject(trailToken, Formatting.None);
                        }
                        catch (Exception trailEx)
                        {
                            LogHelper.Warn($"[StepExecutor] Failed to serialize exploration_trail: {trailEx.Message}");
                        }
                        if (!string.IsNullOrEmpty(explorationTrailJson))
                        {
                            int trailCount = trailToken.Type == JTokenType.Array ? trailToken.Count() : 1;
                            LogHelper.Info($"[StepExecutor] Exploration trail captured: runGuid={runGuid}, Step{step.StepNo}, source={executionSource}, trail_entries={trailCount}");
                        }
                    }
                    LogHelper.Info($"[StepExecutor] Writing DebugInfo for failed step: runGuid={runGuid}, Step{step.StepNo}, error={TruncateString(scriptError, 200)}, source={executionSource}");
                    /* P2-SideEffects: DebugInfo write fire-and-forget (user-invisible).
                     * Closures capture all locals (step, scriptError, mcpTool, etc.) by reference;
                     * they are not mutated after this point in the calling code, so deferred
                     * evaluation inside Task.Run produces the same result as inline await. */
                    _ = FireAndForgetAsync(() => WriteStepDebugInfoAsync(runGuid, suiteId, testCaseId,
                        step.StepNo, scriptError, executionSource, step.Action,
                        mcpToolName: mcpTool, mcpToolArgs: mcpArgs,
                        generatedScript: scriptBase64 != null ? SecurityHelper.Base64Decoded(scriptBase64) : null,
                        expectation: step.Expectation,
                        intentHintJson: GetIntentHintJson(step),
                        caseContextJson: _caseContext.ToRouterContextJson(),
                        explorationTrailJson: explorationTrailJson), "WriteStepDebugInfo");

                    /* P3-埋点: StepSummary 写入 DebugInfo（步骤失败摘要，含 rootCause） */
                    try
                    {
                        var failSummary = DebugInfoCollector.StepSummary(
                            stepNo: step.StepNo,
                            action: step.Action,
                            finalStatus: "failed",
                            routedTool: routedToolName ?? step.McpToolCallName,
                            healStrategy: null,
                            rootCauseCode: failedRootCause,
                            testCaseId: testCaseId,
                            executionSource: executionSource);
                        _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { failSummary }, runGuid), "SaveDebugInfo-FailSummary");
                    }
                    catch (Exception failSummaryEx)
                    {
                        LogHelper.Warn($"[StepSummary-failed] DebugInfo write failed: {failSummaryEx.Message}");
                    }

                    /* P3-BuilderFailure: executor 失败时上报 CapabilityGap + 写 DebugInfo 告警 */
                    try
                    {
                        var gapBll = new CapabilityGapBLL();
                        var gapHint = ResolveStepIntentHint(step);
                        /* P1b-CapGap: 用 normalized project key（"flow"/"oneforma"）替代 pid_，
                         * 与 MCP 端 _detect_project 对齐，使前端 PROJECT_COLOR 映射生效 */
                        string gapProject = ResolveProjectKey(_projectId);
                        /* P0-CapGap: gapHint 为 null 时（IntentHint 未生成或解析失败），
                         * 从 step.Action / McpToolCallName / scriptError 反推 context/action/targetType，
                         * 避免 5/9 记录落入 unknown 噪音桶。 */
                        string gapContext, gapAction, gapTargetType;
                        if (gapHint != null)
                        {
                            gapContext = gapHint.Context ?? "unknown";
                            gapAction = gapHint.Action ?? "unknown";
                            gapTargetType = gapHint.TargetType ?? "unknown";
                        }
                        else
                        {
                            var inferred = InferGapFromStep(step, scriptError);
                            gapContext = inferred.Context;
                            gapAction = inferred.Action;
                            gapTargetType = inferred.TargetType;
                        }
                        /* 错误模式签名：取错误前 80 字符作为聚合 key（去掉动态部分如行数） */
                        string errorPattern = TruncateString(scriptError, 80);
                        /* P7-ControlInspector: 定向探针失败控件（移到 Report 之前，以便 domSnapshot 作为 domSummary 上报）。
                         * 原因：用户反馈 CapabilityGap 只记 error pattern，没记失败时的 DOM 快照，
                         * 无法定位"input 在 popconfirm 里不在 form 里"这类根因。
                         * 现在：调用 inspect_control 针对失败 step 的 label 定位目标控件，
                         * 分析其 DOM 容器上下文（popconfirm/modal/form/table/drawer），
                         * 输出结构化诊断（strategy/target/ancestors/suggested_locator）。 */
                        string domSnapshot = "";
                        string gapLabel = gapHint?.Label ?? "";
                        try
                        {
                            if (!string.IsNullOrEmpty(gapLabel)
                                && !AppiumExecutionGuards.ShouldSkipBrowserSession(_testPlatform))
                            {
                                var probeResult = await _mcpService.McpInspectControl(runGuid, runGuid, gapLabel, gapAction);
                                var probeStatus = probeResult?.GetValue("status")?.ToString();
                                if (probeStatus == "passed" || probeStatus == "success")
                                {
                                    bool found = probeResult.GetValue("found")?.ToString() == "True";
                                    if (found)
                                    {
                                        string containerType = probeResult.GetValue("container_type")?.ToString() ?? "unknown";
                                        string strategy = probeResult.GetValue("strategy")?.ToString() ?? "";
                                        var targetInfo = probeResult.GetValue("target") as JObject;
                                        string targetTag = targetInfo?.GetValue("tag")?.ToString() ?? "";
                                        string targetClass = targetInfo?.GetValue("className")?.ToString() ?? "";
                                        string suggested = probeResult.GetValue("suggested_locator")?.ToString() ?? "";
                                        domSnapshot = $"container={containerType} strategy={strategy} " +
                                            $"target=<{targetTag} class='{targetClass}'> suggested_locator='{suggested}'";
                                    }
                                    else
                                    {
                                        domSnapshot = "control NOT FOUND by label (all strategies exhausted)";
                                    }
                                }
                            }
                        }
                        catch (Exception gapAuditEx)
                        {
                            LogHelper.Warn($"[CapabilityGap] inspect_control failed (non-fatal): {gapAuditEx.Message}");
                        }
                        /* P8-DiagRich: 收集诊断快照，让 CapabilityGap 真正能指导 template 修正。
                         * - failedScript: LLM 生成的脚本（看脚本哪里错，如 wait_for_load_state("load") 超时）
                         * - pageUrl: 失败时页面 URL（知道在哪个页面失败）
                         * - domSummary: ControlProbe DOM 快照（知道控件在什么容器里） */
                        string gapFailedScript = scriptBase64 != null
                            ? TruncateString(SecurityHelper.Base64Decoded(scriptBase64), 2000)
                            : null;
                        string gapPageUrl = execResult.GetValue("current_url")?.ToString()
                            ?? execResult.GetValue("actual_url")?.ToString();
                        /* P9-CascadeDetect: 检测级联失败。
                         * 触发条件：
                         * 1. _caseContext.LastNavWarningStepNo 有值（前序步骤触发过 NVR warning）
                         * 2. LastNavWarningStepNo < step.StepNo（warning 来自前序步骤）
                         * 3. 当前 URL == LastNavWarningUrlBefore（URL 仍未变化，证明前序 NVR 重试也失败）
                         * 满足以上三条 → 标记级联失败，root_step 指向触发 NVR 的步骤。
                         * 否则 → 独立失败，root_step = 本步骤号。 */
                        bool isCascaded = false;
                        int? rootStepNo = step.StepNo;
                        if (_caseContext.LastNavWarningStepNo.HasValue
                            && _caseContext.LastNavWarningStepNo.Value < step.StepNo
                            && !string.IsNullOrEmpty(_caseContext.LastNavWarningUrlBefore)
                            && !string.IsNullOrEmpty(gapPageUrl)
                            && string.Equals(gapPageUrl, _caseContext.LastNavWarningUrlBefore,
                                StringComparison.OrdinalIgnoreCase))
                        {
                            isCascaded = true;
                            rootStepNo = _caseContext.LastNavWarningStepNo.Value;
                            LogHelper.Info(
                                $"[P9-CascadeDetect] Cascaded failure detected: runGuid={runGuid}, " +
                                $"Step{step.StepNo} failed due to upstream Step{rootStepNo} NVR warning " +
                                $"still unresolved (url={TruncateString(gapPageUrl, 100)}). " +
                                $"Marking as cascaded (NOT counted in stats).");
                        }
                        var gapResult = await gapBll.ReportBuilderFailureAsync(
                            project: gapProject, context: gapContext, action: gapAction,
                            targetType: gapTargetType, errorPattern: errorPattern,
                            rootCauseCode: failedRootCause, runGuid: runGuid,
                            intentSnippet: TruncateString(GetIntentHintJson(step), 256),
                            failedScript: gapFailedScript,
                            pageUrl: TruncateString(gapPageUrl, 512),
                            domSummary: TruncateString(domSnapshot, 2000),
                            isCascadedFailure: isCascaded,
                            stepNo: step.StepNo,
                            rootStepNo: rootStepNo);
                        /* P7-Fix: 每次失败都写 CapabilityGap DebugInfo（不只阈值达 3 时）
                         * 原因：原逻辑只在 count>=3 才写 DebugInfo，导致未达阈值的缺口在前端显示 0，
                         *   用户看不到"已发生但未告警"的能力缺口。
                         * 现在：每次都写，Severity 按 count 区分（>=3 Warn，否则 Info）。
                         *   gapResult.Data=true 表示达阈值，false 表示未达。
                         *   count 从 gapResult.Message 解析（格式 "reported (count=N, threshold=3)" 或 "ALERT: ... reached N"）。 */
                        int gapCount = 1;
                        try
                        {
                            var m = System.Text.RegularExpressions.Regex.Match(gapResult.Message ?? "", @"count=(\d+)|reached (\d+)");
                            if (m.Success) gapCount = int.Parse(m.Groups[1].Value + m.Groups[2].Value);
                        }
                        catch { /* ignore parse error */ }

                        string gapSampleError = scriptError;
                        if (!string.IsNullOrEmpty(domSnapshot))
                        {
                            gapSampleError = scriptError + "\n[ControlProbe] " + domSnapshot;
                        }

                        var gapEntry = DebugInfoCollector.CapabilityGap(
                            gapType: "BuilderFailure",
                            pattern: errorPattern,
                            occurrenceCount: gapCount,
                            testCaseId: testCaseId,
                            sampleError: gapSampleError,
                            suggestedAction: $"Add/fix builder for action='{gapAction}' context='{gapContext}' targetType='{gapTargetType}'" +
                                (gapResult.Data ? " [ALERT: threshold reached]" : ""));
                        _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { gapEntry }, runGuid), "SaveDebugInfo-GapEntry");
                        LogHelper.Warn($"[CapabilityGap] runGuid={runGuid}, {stepLabel}: {gapResult.Message} (DebugInfo written, count={gapCount})");
                    }
                    catch (Exception gapEx)
                    {
                        LogHelper.Warn($"[CapabilityGap] report failed: {gapEx.Message}");
                    }

                    /* Phase 3 Task 14: Auto-invoke View AI Analysis on step failure.
                     * Calls FailureAnalysisBLL.GetAiSuggestionAsync to obtain AI diagnosis,
                     * writes the suggestion to DebugInfoEntity (Category=AutoHeal), and marks
                     * the step for semantic_extender / locator_extender based on suggestion content.
                     * Fire-and-forget — never blocks the main failure flow.
                     * Spec: harness-business-driven-pipeline Phase 3 Task 14.1-14.4 */
                    _ = FireAndForgetAsync(
                        () => InvokeAutoAiSuggestionAsync(
                            testCaseId, suiteId, step.StepNo, step.Expectation, scriptError, runGuid),
                        "AutoAiSuggestion");
                }
                else
                {
                    _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                    {
                        DebugInfoCollector.StepExecution(
                            $"Step {step.StepNo} passed",
                            $"Action: {step.Action}, Source: {executionSource}, " +
                            $"MCP Tool: {(string.IsNullOrEmpty(routedToolName) ? (step.McpToolCallName ?? "none") : routedToolName)}",
                            testCaseId: testCaseId,
                            stepNo: step.StepNo,
                            expectedValue: step.Expectation,
                            actualValue: "passed")
                    }, runGuid), "SaveDebugInfo-StepPassed");

                    /* P3-埋点: StepSummary 写入 DebugInfo（步骤成功摘要） */
                    try
                    {
                        var summaryEntry = DebugInfoCollector.StepSummary(
                            stepNo: step.StepNo,
                            action: step.Action,
                            finalStatus: "passed",
                            routedTool: routedToolName ?? step.McpToolCallName,
                            healStrategy: null,
                            rootCauseCode: null,
                            testCaseId: testCaseId,
                            executionSource: executionSource);
                        _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { summaryEntry }, runGuid), "SaveDebugInfo-SummaryEntry");
                    }
                    catch (Exception summaryEx)
                    {
                        LogHelper.Warn($"[StepSummary] DebugInfo write failed: {summaryEx.Message}");
                    }

                    /* P2-CapGap: 自动 resolved — step 成功后清理同 (Project, Context, Action) 的 open 缺口。
                     * 场景：开发者修复 builder 后，跑通一次该步骤即自动清理历史失败缺口，无需手动点 Resolve。
                     * 仅清理 BuilderFailure（GapType=2），不动 NoBuilder（GapType=1，未修复前仍缺 builder）。
                     * 注意：这里按 (Project, Context, Action) 匹配而非 ErrorPattern，
                     *   因为成功时没有 errorPattern，而同步骤的不同 errorPattern 都应视为已修复。 */
                    try
                    {
                        var gapBll = new CapabilityGapBLL();
                        var gapHint = ResolveStepIntentHint(step);
                        string autoProject = ResolveProjectKey(_projectId);
                        string autoContext = gapHint?.Context ?? InferGapFromStep(step, "").Context;
                        string autoAction = gapHint?.Action ?? InferGapFromStep(step, "").Action;
                        if (!string.IsNullOrEmpty(autoContext) && autoContext != "unknown"
                            && !string.IsNullOrEmpty(autoAction) && autoAction != "unknown")
                        {
                            var autoResult = await gapBll.ResolveBatchAsync(
                                project: autoProject, context: autoContext, action: autoAction,
                                gapType: 2); /* P2: 仅清理 BuilderFailure，不动 NoBuilder */
                            if (autoResult.Tag == 1 && autoResult.Data > 0)
                            {
                                LogHelper.Info(
                                    $"[CapabilityGap-AutoResolve] runGuid={runGuid}, Step{step.StepNo} passed → " +
                                    $"auto-resolved {autoResult.Data} open gap(s) for " +
                                    $"project={autoProject}, context={autoContext}, action={autoAction}");
                            }
                        }
                    }
                    catch (Exception autoResolveEx)
                    {
                        LogHelper.Warn($"[CapabilityGap-AutoResolve] failed: {autoResolveEx.Message}");
                    }
                }

                /* P3: 自动学习 — 仅在 label_mismatch 时触发，避免网络/超时噪声。
                 * 触发条件：
                 *   1. 步骤失败 + exploration_trail 中探针明确找到了 actualLabel（与 LLM label 不同）
                 *      或 步骤成功 + execResult 直接携带 actual_label（value-reverse-match 成功路径）
                 *   2. 未命中 EAD 硬覆盖（_currentEadId 为 null，避免重复学习）
                 * P4.7: 扩展触发条件 — 步骤成功 + 携带 dom_signature 也触发学习，
                 * 即使 label 没有不匹配，也能写入 DomSignature 用于结构化相似度匹配。
                 * 但仅在 label_mismatch 时写入 ActualLabel；P4.7 路径只更新 DomSignature。 */
                bool hasLabelMismatch = execResult.GetValue("label_mismatch") != null
                    || execResult.GetValue("actual_label") != null;
                bool hasDomSignature = execResult.GetValue("dom_signature") != null;
                if (_projectId > 0 && !_currentEadId.HasValue
                    && (resultStatus == "failed" || (resultStatus == "success" && (hasLabelMismatch || hasDomSignature))))
                {
                    try
                    {
                        string actualLabelFromTrail = null;
                        /* 优先从 execResult 顶层读取 actual_label（value-reverse-match 成功路径） */
                        var directActualLabel = execResult.GetValue("actual_label");
                        if (directActualLabel != null && !string.IsNullOrEmpty(directActualLabel.ToString()))
                        {
                            actualLabelFromTrail = directActualLabel.ToString();
                        }
                        else
                        {
                            var trailToken = execResult.GetValue("exploration_trail");
                            if (trailToken != null)
                            {
                                string trailJson = trailToken.Type == JTokenType.String
                                    ? trailToken.ToString()
                                    : JsonConvert.SerializeObject(trailToken, Formatting.None);
                                actualLabelFromTrail = ExtractActualLabelFromTrail(trailJson);
                            }
                        }
                        var hintForLearn = ResolveStepIntentHint(step);
                        if (hintForLearn != null && !string.IsNullOrEmpty(hintForLearn.Label))
                        {
                            /* P4.7: Extract structural DOM signature from execResult.
                             * Generated by form_executor on success path (via _extract_dom_signature).
                             * Used by EAD SmartMatch's priority-3 DomSignature similarity match. */
                            string domSignatureForLearn = execResult.GetValue("dom_signature")?.ToString();

                            /* P3 path: actualLabel discovered by probe → write both ActualLabel + DomSignature
                             * P4.7 path: only dom_signature (no label mismatch) → write DomSignature with
                             *   ActualLabel = Alias (no label change, just structural learning).
                             * Both paths update the same Alias record's DomSignature column. */
                            string actualLabelToWrite = !string.IsNullOrEmpty(actualLabelFromTrail)
                                ? actualLabelFromTrail
                                : hintForLearn.Label; // P4.7-only: no label change

                            bool isLabelMismatchLearn = !string.IsNullOrEmpty(actualLabelFromTrail)
                                && !string.Equals(hintForLearn.Label, actualLabelFromTrail, StringComparison.OrdinalIgnoreCase);

                            // P5-扩展: navigate/操作失败也学习 (低置信留痕, 待后续 actual_label 补充)
                            // 场景: 用户把 "groups" 改成 "group", navigate 超时 — 无 trail 也无 dom_signature,
                            // 原逻辑不学习 → EAD 表无记录。现在留痕, 后续 probe 或成功执行时补 ActualLabel。
                            bool isNavigateTimeoutLearn = !isLabelMismatchLearn
                                && string.IsNullOrEmpty(domSignatureForLearn)
                                && resultStatus == "failed";

                            // P3 path requires label mismatch; P4.7 path requires dom_signature
                            // P5-扩展: navigate_timeout 路径在上述都不满足时, failed 即留痕
                            // P-Fix-ContainerAnchor: recorded step with container_anchor also
                            // triggers learning — stores the anchor in EAD so future hand-written
                            // NL steps can use it. Only on success (anchor is validated).
                            bool hasContainerAnchor = !string.IsNullOrEmpty(hintForLearn.ContainerAnchor);
                            bool isContainerAnchorLearn = hasContainerAnchor && resultStatus == "success";

                            if (isLabelMismatchLearn || !string.IsNullOrEmpty(domSignatureForLearn) || isNavigateTimeoutLearn || isContainerAnchorLearn)
                            {
                                string failureType = isLabelMismatchLearn ? "label_mismatch"
                                    : (!string.IsNullOrEmpty(domSignatureForLearn) ? "dom_signature_only"
                                    : (isContainerAnchorLearn ? "container_anchor" : "navigate_timeout"));
                                await _elementAliasBll.AutoLearnAsync(new ElementAliasAutoLearnParam
                                {
                                    ProjectId = _projectId.ToString(),
                                    Alias = hintForLearn.Label,
                                    ActualLabel = actualLabelToWrite,
                                    Context = _caseContext.CurrentBlade ?? "",
                                    DomSignature = domSignatureForLearn,
                                    FailureType = failureType,
                                    // P-Fix-ContainerAnchor: pass container anchor JSON to EAD.
                                    ContainerAnchorJson = hintForLearn.ContainerAnchor
                                });
                                LogHelper.Info(
                                    $"[StepExecutor-EAD-AutoLearn] runGuid={runGuid}, {stepLabel}: " +
                                    $"auto-learned: Alias='{hintForLearn.Label}'" +
                                    (isLabelMismatchLearn ? $" → ActualLabel='{actualLabelToWrite}'" : " (label unchanged, dom_signature only)") +
                                    (isContainerAnchorLearn ? " + container_anchor" : "") +
                                    $" (status={resultStatus}" +
                                    (string.IsNullOrEmpty(domSignatureForLearn) ? ", no dom_signature" : $", dom_signature len={domSignatureForLearn.Length}") + ")");
                            }
                        }
                    }
                    catch (Exception autoLearnEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-EAD-AutoLearn] runGuid={runGuid}, {stepLabel}: " +
                            $"auto-learn failed (non-fatal): {autoLearnEx.Message}");
                    }
                }

                /* P1-VerifyGate: 步骤执行成功后，调用 audit_dom 验证当前页面是否正确。
                 * 触发条件：resultStatus 为 success/warning（脚本本身没崩）
                 * 失败处理：verify_result.ok=false → 把 resultStatus 改为 "failed"，
                 *   上层循环会 abort 整个 case，避免错误页面继续执行浪费 3×60s 超时。
                 *
                 * 注意：verify 异常不阻塞 case（fail-open），仅在 verify 明确返回 ok=false 时才 gate。
                 * expected_url_substring 暂不传（case 定义未约束），依赖 empty_dom 检查。
                 * Case 定义若需 URL 匹配，后续扩展 step.ExpectedUrl 字段即可。 */
                if (resultStatus == "success" || resultStatus == "warning")
                {
                    /* P2-L1Verify: 解析 MCP execute_script 返回的 L1 操作确认结果
                     * L1 验证在 MCP Python 端统一做（不依赖 LLM 脚本内容），通过 _l1_root_cause 字段传回
                     * 如果 L1 验证发现明确问题（NAV_NOT_TRIGGERED/PAGE_CRASHED/ERROR_TOAST），直接判定失败
                     * 性能：仅 JSON 字段读取，<1ms，无额外 execute_script 调用 */
                    try
                    {
                        string l1RootCause = execResult.GetValue("_l1_root_cause")?.ToString() ?? "";

                        /* P0-NavUrlUnchanged: Extract URL before/after for navigate false-pass detection.
                         * Previously l1UrlBefore/l1UrlAfter were only extracted inside the failed
                         * branch (行 6038-6040), making them unavailable for PASSED branch checks.
                         * Move extraction here so both branches can access them. */
                        var l1VerifyForUrl = execResult.GetValue("_l1_verify") as JObject;
                        string l1UrlBefore = l1VerifyForUrl?.GetValue("url_before")?.ToString() ?? "";
                        string l1UrlAfter = l1VerifyForUrl?.GetValue("url_after")?.ToString() ?? "";

                        /* Task 7.1: L1Verify Strict Mode for LLM Fallback Scripts.
                         * When executionSource == "llm_fallback", Python status="warning"
                         * is escalated to "failed". LLM-generated scripts are less
                         * trustworthy than harness-sedimented ones — a warning (ambiguous
                         * side effect) on an LLM script likely means the script clicked the
                         * wrong element or missed the target, and downstream steps would
                         * cascade-fail on the wrong page state.
                         *
                         * Python contract: _l1_root_cause (top-level) is only set when
                         * _l1_verdict.status == "failed". For "warning" status, we must
                         * read _l1_verify.verdict.root_cause directly to get the reason.
                         *
                         * Warning root_causes escalated to failed in strict mode:
                         *   MODAL_NOT_OPENED_BUT_CLICKED, SPA_INPAGE_NO_URL_CHANGE,
                         *   NO_SIDE_EFFECT, SUBMIT_NO_FEEDBACK, SELECT_NO_EFFECT */
                        bool l1StrictEscalated = false;
                        if (string.IsNullOrEmpty(l1RootCause)
                            && executionSource == "llm_fallback")
                        {
                            var l1VerifyForStrict = execResult.GetValue("_l1_verify") as JObject;
                            var l1Verdict = l1VerifyForStrict?.GetValue("verdict") as JObject;
                            string l1VerdictStatus = l1Verdict?.GetValue("status")?.ToString() ?? "";
                            string l1VerdictRootCause = l1Verdict?.GetValue("root_cause")?.ToString() ?? "";

                            if (l1VerdictStatus == "warning" && !string.IsNullOrEmpty(l1VerdictRootCause))
                            {
                                /* Extract dom_delta from _l1_verify.effect for the dom_delta-based
                                 * exemptions below (L8 SUBMIT_NO_FEEDBACK, L14-C NO_REFRESH).
                                 * Python side_effect_detector serializes SideEffect as JSON via
                                 * asdict(); dom_delta is an int field. Missing/parse failure = 0. */
                                int l1DomDelta = 0;
                                var l1EffectForStrict = l1VerifyForStrict?.GetValue("effect") as JObject;
                                if (l1EffectForStrict != null)
                                {
                                    var domDeltaToken = l1EffectForStrict.GetValue("dom_delta");
                                    if (domDeltaToken != null && domDeltaToken.Type == JTokenType.Integer)
                                    {
                                        l1DomDelta = domDeltaToken.Value<int>();
                                    }
                                }

                                /* Task 2: STRICT mode NO_REFRESH exemption for SPA refresh buttons.
                                 * SPA in-page Refresh/Reload buttons do not change URL by design.
                                 * Do NOT escalate NO_REFRESH to failed when target_type=button and
                                 * label matches /refresh|reload/i (case-insensitive). Mirrors Python
                                 * VerdictEngine.is_strict_refresh_exempt. */
                                if (l1VerdictRootCause == "NO_REFRESH" && IsStrictRefreshExempt(step))
                                {
                                    LogHelper.Info(
                                        $"[L1Verify-Strict-RefreshExempt] runGuid={runGuid}, step={step.StepNo}: " +
                                        $"NO_REFRESH not escalated to failed (refresh button, source={executionSource})");
                                }
                                /* P-Fix-SubmitNoFeedbackStrictExempt (L8): AJAX form submissions
                                 * that produce SOME DOM change (dom_delta > 0) but below the 1000
                                 * threshold should not be escalated to failed in STRICT mode.
                                 * Evidence: V9 batch 3 cases failed with "SUBMIT_NO_FEEDBACK
                                 * (warning escalated to failed for LLM fallback script)" on
                                 * forms that submitted via AJAX without modal/URL change but
                                 * DID produce small DOM deltas (form reset, field clear, etc.).
                                 * Escalating these to failed causes false failures on any AJAX
                                 * form that doesn't produce a toast/redirect/large DOM change.
                                 * Generic fix: applies to ALL projects, not just testing_coworker.
                                 * Only escalate when dom_delta == 0 (absolutely no change —
                                 * submit likely didn't work at all). */
                                else if (l1VerdictRootCause == "SUBMIT_NO_FEEDBACK" && l1DomDelta > 0)
                                {
                                    LogHelper.Info(
                                        $"[L1Verify-Strict-SubmitExempt] runGuid={runGuid}, step={step.StepNo}: " +
                                        $"SUBMIT_NO_FEEDBACK not escalated to failed (dom_delta={l1DomDelta} > 0, " +
                                        $"AJAX form likely succeeded without modal/URL change, source={executionSource})");
                                }
                                /* P-Fix-NoRefreshDomDeltaExempt (L14-C, 2026-08-19):
                                 * Cross-project fix for SPA data-refresh buttons (Search/Filter/
                                 * Reload/etc.) when invoked via LLM fallback scripts. Such buttons
                                 * reload table data via AJAX without changing the URL, producing
                                 * small but non-zero DOM deltas (table re-render). Previously
                                 * NO_REFRESH was only exempted for "refresh/reload" label matches;
                                 * any other label (e.g. "Search", "Filter", "查询", "搜索") was
                                 * escalated to failed in STRICT mode, causing false failures on
                                 * any SPA where data refresh doesn't bump the URL.
                                 * Evidence: V9 batch TC=1009962363870384128 Step8 — LLM fallback
                                 * script clicked "Search" button, dom_delta>0 (table reloaded),
                                 * but L1Verify returned NO_REFRESH warning → STRICT escalated to
                                 * failed → case aborted even though the click objectively worked.
                                 * Generic fix: applies to ALL projects with AJAX data refresh.
                                 * Only escalate NO_REFRESH when dom_delta == 0 (truly nothing
                                 * happened — click likely missed target or page didn't respond). */
                                else if (l1VerdictRootCause == "NO_REFRESH" && l1DomDelta > 0)
                                {
                                    LogHelper.Info(
                                        $"[L1Verify-Strict-NoRefreshExempt] runGuid={runGuid}, step={step.StepNo}: " +
                                        $"NO_REFRESH not escalated to failed (dom_delta={l1DomDelta} > 0, " +
                                        $"AJAX data refresh likely succeeded without URL change, source={executionSource})");
                                }
                                /* Task 3: NAV_CLICK_NO_EFFECT is a WARNING by design (spec
                                 * fix-l1verify-batch-run-stability). Navigation-intent click
                                 * produced zero side effect (no_effect=True, dom_delta=0,
                                 * url_changed=False) — likely missed target or page not ready.
                                 * Do NOT escalate to failed in STRICT mode: the case continues,
                                 * and if navigation truly did not happen, the downstream step
                                 * fails visibly (e.g., "element not found"), which is the
                                 * correct user-visible error. Mirrors the NO_REFRESH exemption
                                 * rationale (warning-level root_cause, downstream catches real
                                 * failures). See spec REMOVED Requirements: STRICT Escalation. */
                                else if (l1VerdictRootCause == "NAV_CLICK_NO_EFFECT")
                                {
                                    LogHelper.Info(
                                        $"[L1Verify-Strict-NavNoEffectExempt] runGuid={runGuid}, step={step.StepNo}: " +
                                        $"NAV_CLICK_NO_EFFECT not escalated to failed (navigation warning, source={executionSource})");
                                }
                                /* P-Fix-SelectNoEffectExempt: select 操作（下拉框选值）不会改变 URL，
                                 * L1 验证 SELECT_NO_EFFECT 是基于 URL 未变化判定的 warning，但对 select
                                 * 来说 URL 不变是正常的。当 LLM fallback 脚本返回 selected.captured_value
                                 * 非空时，说明 select 已客观成功（如 {"field":"ACCOUNT","value":"Amazon",
                                 * "via":"native_select","captured_value":"Amazon"}），不应升级为 failed。
                                 * Evidence: runGuid=dca8af1d Step3 select 'ACCOUNT' dropdown with value 'Amazon'
                                 *   - 脚本返回 status=passed + selected.captured_value='Amazon'
                                 *   - 但 L1 verdict=warning (SELECT_NO_EFFECT, URL 未变)
                                 *   - STRICT 模式升级为 failed → 中止 case → Step 4-7 全部 skipped */
                                else if (l1VerdictRootCause == "SELECT_NO_EFFECT")
                                {
                                    var selectedToken = execResult.GetValue("selected");
                                    var capturedValue = (selectedToken as JObject)?.GetValue("captured_value")?.ToString();
                                    if (!string.IsNullOrEmpty(capturedValue))
                                    {
                                        LogHelper.Info(
                                            $"[L1Verify-Strict-SelectExempt] runGuid={runGuid}, step={step.StepNo}: " +
                                            $"SELECT_NO_EFFECT not escalated to failed (script returned " +
                                            $"selected.captured_value='{capturedValue}', select action objectively succeeded, " +
                                            $"source={executionSource})");
                                    }
                                    else
                                    {
                                        l1RootCause = l1VerdictRootCause;
                                        l1StrictEscalated = true;
                                        LogHelper.Info(
                                            $"[L1Verify-Strict] runGuid={runGuid}, step={step.StepNo}: " +
                                            $"status=warning→failed, root_cause={l1VerdictRootCause}, " +
                                            $"source={executionSource} (LLM fallback script requires strict verdict)");
                                    }
                                }
                                else
                                {
                                    l1RootCause = l1VerdictRootCause;
                                    l1StrictEscalated = true;
                                    LogHelper.Info(
                                        $"[L1Verify-Strict] runGuid={runGuid}, step={step.StepNo}: " +
                                        $"status=warning→failed, root_cause={l1VerdictRootCause}, " +
                                        $"source={executionSource} (LLM fallback script requires strict verdict)");
                                }
                            }
                        }

                        /* P0-NavUrlUnchanged: Detect NavMenu locked script false-pass.
                         * When L1Verify returns PASSED (l1RootCause empty) but URL is completely
                         * unchanged (url_before == url_after) for a navigate step, downgrade to
                         * warning with NAV_URL_UNCHANGED root_cause.
                         *
                         * Root cause: MCP L1Verify (l1_verdict_engine.py 行 421-424) returns
                         * passed when dom_delta >= 2000, even if URL unchanged. This causes
                         * NavMenu false-pass: Step2 "Click header menu" lands on /home?refresh
                         * (URL unchanged) but marked PASSED → Step3/Step4 cascade fail.
                         *
                         * Evidence: batch run f0fd0266 (2026-08-17), TC=1009177643687481344
                         * Step2 url_before=url_after=/home?refresh=... but L1 PASSED →
                         * Step3 "No row found" → Step4 "Button 'Remove' not found".
                         *
                         * Applicability boundary:
                         *   - Effective: cross-page navigation (menu/header nav) where URL MUST change
                         *   - Excluded: SPA in-page operations (tab/pagination/accordion/switch)
                         *     where URL unchanged is normal — detected via step.Action keywords
                         *   - Safe: if URL DID change, l1RootCause stays empty → normal PASSED path */
                        if (string.IsNullOrEmpty(l1RootCause)
                            && !string.IsNullOrEmpty(l1UrlBefore)
                            && l1UrlBefore == l1UrlAfter)
                        {
                            var hintForNav = ResolveStepIntentHint(step);
                            string hintAction = hintForNav?.Action ?? "";
                            string hintContext = hintForNav?.Context ?? "";
                            string stepActionLower = (step.Action ?? "").ToLower();

                            bool isNavigateIntent = hintAction == "navigate" || hintContext == "menu";
                            bool isSpaInPage = stepActionLower.Contains("tab")
                                || stepActionLower.Contains("pagination")
                                || stepActionLower.Contains("accordion")
                                || stepActionLower.Contains("switch");

                            /* P-Fix-NavUrlUnchangedStartUrl: exempt "already at StartUrl" —
                             * the orchestrator itself navigated to StartUrl right before Step 1
                             * (P-Fix-StartUrl). Harness cases set StartUrl to Step 1's own
                             * navigation target (e.g. ?view=historical + "Click header menu
                             * 'Historical Data'"), so the menu click lands on the SAME URL.
                             * URL unchanged here means "already on destination", NOT a
                             * NavMenu false-pass — flagging it aborts the whole case at
                             * Step 1 via ClosedLoop (warning → non-passed → EndRunSignal).
                             * Evidence: runGuid=1565fcb7 (2026-09-01) Step1
                             * url_before==url_after==StartUrl → NAV_URL_UNCHANGED → case
                             * aborted with 5 steps skipped.
                             *
                             * Soundness: if url_after == StartUrl, the page state matches the
                             * declared entry point regardless of whether the click did
                             * anything — subsequent steps execute on the correct page. The
                             * original false-pass scenario (NavMenu click lands on /home?refresh
                             * mid-case) has url_after != StartUrl, so it stays covered. */
                            bool alreadyAtStartUrl = !string.IsNullOrWhiteSpace(startUrl)
                                && string.Equals(
                                    (l1UrlAfter ?? "").Trim().TrimEnd('/'),
                                    startUrl.Trim().TrimEnd('/'),
                                    StringComparison.OrdinalIgnoreCase);

                            if (isNavigateIntent && !isSpaInPage && !alreadyAtStartUrl)
                            {
                                l1RootCause = "NAV_URL_UNCHANGED";
                                LogHelper.Warn(
                                    $"[StepExecutor-L1Verify] runGuid={runGuid}, {stepLabel}: " +
                                    $"NAV_URL_UNCHANGED detected — navigate step URL unchanged " +
                                    $"(url_before={l1UrlBefore}, url_after={l1UrlAfter}, " +
                                    $"hintAction={hintAction}, hintContext={hintContext}), " +
                                    $"downgrading PASSED → warning to trigger retry");
                            }
                        }

                        if (!string.IsNullOrEmpty(l1RootCause))
                        {
                            /* P-FailOpen: L1 验证发现问题 → 标记 warning（不中断 case）
                             * 设计原则：L1 verify 误判不应阻断整个 case。
                             *   - NO_SIDE_EFFECT: 点击 Actions 图标弹菜单，URL/DOM 变化小但操作有效
                             *   - NAV_NOT_TRIGGERED: 已在目标页或 SPA 视图切换，URL 不变但操作有效
                             * case 应继续执行，直到真正执行不下去（下一步找不到元素）为止。 */
                            string l1Reason = l1RootCause switch
                            {
                                RootCauseCode.NavNotTriggered => "L1_VERIFY_WARNING: navigation not triggered (URL unchanged after click)",
                                RootCauseCode.PageCrashed => "L1_VERIFY_FAILED: page crashed after action",
                                RootCauseCode.ErrorToast => "L1_VERIFY_FAILED: error toast appeared after action",
                                RootCauseCode.ModalNotOpened => "L1_VERIFY_FAILED: modal not opened after click (script likely clicked wrong element outside dialog)",
                                RootCauseCode.ModalNotOpenedZeroEffect => "L1_VERIFY_FAILED: modal not opened and zero side effect (click hit icon/disabled/covered element, no event bubbling)",
                                _ => l1StrictEscalated
                                    ? $"L1_VERIFY_FAILED [STRICT]: {l1RootCause} (warning escalated to failed for LLM fallback script)"
                                    : $"L1_VERIFY_WARNING: {l1RootCause}"
                            };

                            /* Python 端 playwright_manager.py L723-724: _l1_root_cause 只在
                             * _l1_verdict.status == "failed" 时才设置（warning/passed 不设置）。
                             * 所以只要 _l1_root_cause 非空，就一定是 Python 判定的 failed。
                             * C# 端不再用白名单降级 — Python 端 failed 即 C# 端 failed。
                             *
                             * 历史白名单（已废弃，保留注释供参考）：
                             *   PageCrashed / ErrorToast / ModalNotOpened /
                             *   ModalNotOpenedZeroEffect / InputRejected
                             * 遗漏的 failed root_cause（白名单导致被误降级为 warning）：
                             *   NAV_NOT_TRIGGERED / WIZARD_STUCK / TAB_NOT_SWITCHED
                             * 修复证据: runGuid=5f46bce1 Step6 INPUT_REJECTED 被降级为 warning →
                             *   不触发 recording → ClosedLoop 1.8s 后标记 Finished →
                             *   录制面板消失（run-with-recording 模式失效）
                             * 用户反馈: "L1Verify Python 端是 failed，C# 端也要是 failed，
                             *   降级的只是几个链接不跳转的场景"（指 SPA_INPAGE_NO_URL_CHANGE → warning）
                             *
                             * Task 3 (spec fix-l1verify-batch-run-stability):
                             *   NAV_CLICK_NO_EFFECT is warning (case continues) — see spec.
                             *   Per Python contract above, _l1_root_cause (top-level) is NEVER
                             *   "NAV_CLICK_NO_EFFECT" (only set when status="failed"). The STRICT
                             *   escalation block above also exempts NAV_CLICK_NO_EFFECT, so
                             *   l1RootCause can never be "NAV_CLICK_NO_EFFECT" at this point.
                             *   Therefore l1IsRealFailure=true is sound — NAV_CLICK_NO_EFFECT
                             *   never reaches this branch. If navigation truly did not happen,
                             *   the downstream step fails visibly (correct user-visible error). */
                            bool l1IsRealFailure = true;

                            /* P0-NavUrlUnchanged: NAV_URL_UNCHANGED is a warning (not failed),
                             * case continues to allow retry logic (行 4526-4555) to re-navigate.
                             * Unlike MCP-side root_causes (which are always failed per Python
                             * contract), NAV_URL_UNCHANGED is a backend-side detection for
                             * NavMenu false-pass where URL didn't change but DOM did. */
                            if (l1RootCause == "NAV_URL_UNCHANGED")
                            {
                                l1IsRealFailure = false;
                            }

                            /* l1UrlBefore/l1UrlAfter 已在上方提取（P0-NavUrlUnchanged） */

                            LogHelper.Warn(
                                $"[StepExecutor-L1Verify] runGuid={runGuid}, {stepLabel}: " +
                                $"L1 FAILED → root_cause={l1RootCause} | " +
                                $"url_before={l1UrlBefore} | url_after={l1UrlAfter} | " +
                                $"stepAction=\"{step.Action}\"");

                            resultStatus = l1IsRealFailure ? "failed" : "warning";
                            if (execResult is JObject l1ExecObj)
                            {
                                l1ExecObj["error"] = l1Reason;
                                l1ExecObj["status"] = l1IsRealFailure ? "failed" : "warning";
                                l1ExecObj["_root_cause"] = l1RootCause;
                            }

                            /* P2-SideEffects: trace write fire-and-forget (user-invisible) */
                            _ = FireAndForgetAsync(() => _executionTraceBll.WriteTraceAsync(
                                runGuid, suiteId, testCaseId,
                                $"Phase3_Step{step.StepNo}", l1IsRealFailure ? "L1_VERIFY_FAILED" : "L1_VERIFY_WARNING",
                                startTime: stepStart, endTime: DateTime.Now,
                                errorMessage: $"{l1RootCause}: url_before={l1UrlBefore}, url_after={l1UrlAfter}"), "WriteTrace");

                            try
                            {
                                /* P-Fix-L1FailedRich: L1Failed DebugInfoEntry 加 intent_hint + execution_source，
                                 * 让 View AI Analysis 能展示 LLM 用的 intent（判断是否 target_type 误判）。
                                 * Evidence: runGuid=5f46bce1 Step6 INPUT_REJECTED → DebugInfo 只有 url_before/url_after，
                                 * 看不到 intent_hint.target_type="dropdown"（正确）vs LLM 输出 target.type="input"（错误）。 */
                                string l1FailedIntentHint = TruncateString(GetIntentHintJson(step), 512);
                                string l1FailedActual = $"url_before={l1UrlBefore}, url_after={l1UrlAfter}" +
                                    (!string.IsNullOrEmpty(l1FailedIntentHint) ? $", intent_hint={l1FailedIntentHint}" : "") +
                                    (!string.IsNullOrEmpty(executionSource) ? $", source={executionSource}" : "");
                                _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                                {
                                    DebugInfoCollector.ExecutionFailed(
                                        $"Step {step.StepNo} L1 verify {(l1IsRealFailure ? "failed" : "warning")}: {l1RootCause}",
                                        testCaseId: testCaseId,
                                        stepNo: step.StepNo,
                                        actualValue: l1FailedActual,
                                        suggestion: l1RootCause == RootCauseCode.NavNotTriggered
                                            ? "Popup may have been dismissed instead of clicking the target button. Check if the button was actually clicked."
                                            : $"L1 verify detected: {l1RootCause}")
                                }, runGuid), "SaveDebugInfo-L1Failed");
                            }
                            catch (Exception l1DebugEx)
                            {
                                LogHelper.Warn($"[StepExecutor-L1Verify] DebugInfo write failed: {l1DebugEx.Message}");
                            }

                            /* P-Fix-L1SaveRunResult: L1Verify failed 时必须先写 SaveRunResult 再 return，
                             * 否则前端看不到该步骤失败（数据库里没有记录）。
                             * 之前 L1Verify failed 直接 return，完全跳过了 L3320 的 SaveRunResult 调用。 */
                            try
                            {
                                var l1ErrorResultObj = JsonConvert.SerializeObject(
                                    new { status = l1IsRealFailure ? "failed" : "warning", error = l1Reason, rootCause = l1RootCause });
                                string l1ErrorResult = SecurityHelper.Base64Encoded(l1ErrorResultObj);
                                await _resultService.SaveRunResult(runGuid, scheme, testCase, certificate,
                                    $"{step.StepNo}. {step.Action}", step.Expectation,
                                    scriptBase64 ?? "", l1ErrorResult, resultHtml ?? "", resultImg ?? "",
                                    testCaseId, environmentId, suiteId,
                                    !string.IsNullOrEmpty(routedToolName) ? routedToolName : step.McpToolCallName,
                                    !string.IsNullOrEmpty(routedToolName) ? 1 : step.UseMcpToolCall,
                                    !string.IsNullOrEmpty(routedToolArgs) ? routedToolArgs : step.McpToolCallInput);

                                /* P2-SideEffects: trace write fire-and-forget (user-invisible) */
                                _ = FireAndForgetAsync(() => _executionTraceBll.WriteTraceAsync(
                                    runGuid, suiteId, testCaseId,
                                    $"Phase3_Step{step.StepNo}",
                                    l1IsRealFailure ? "Failed" : "Warning",
                                    startTime: stepStart, endTime: DateTime.Now,
                                    errorMessage: l1Reason,
                                    outputSnapshot: JsonConvert.SerializeObject(new
                                    {
                                        stepNo = step.StepNo,
                                        action = step.Action,
                                        result = l1IsRealFailure ? "failed" : "warning",
                                        l1RootCause = l1RootCause,
                                        l1Reason = l1Reason,
                                        source = "L1Verify",
                                        mcpTool = !string.IsNullOrEmpty(routedToolName) ? routedToolName : (step.McpToolCallName ?? ""),
                                        mcpToolArgs = !string.IsNullOrEmpty(routedToolArgs) ? routedToolArgs : (step.McpToolCallInput ?? "")
                                    })), "WriteTrace");
                            }
                            catch (Exception l1SaveEx)
                            {
                                LogHelper.Warn(
                                    $"[StepExecutor-L1Verify] SaveRunResult failed (non-fatal): {l1SaveEx.Message}");
                            }

                            /* P-FailOpen: 真实失败(PAGE_CRASHED/ERROR_TOAST/MODAL_NOT_OPENED)返回 failed 中断 case；
                             * L1 误判(NO_SIDE_EFFECT/NAV_NOT_TRIGGERED)返回 warning，case 继续执行下一步。
                             * MODAL_NOT_OPENED 中断 case 是因为后续 verify steps 会基于错误状态假 pass
                             * (如 Step8 "Verify dialog closes" 在 dialog 没开时 trivially true)。 */
                            return new StepExecutionResult
                            {
                                StepNo = step.StepNo,
                                Status = l1IsRealFailure ? "failed" : "warning",
                                Reason = l1Reason,
                                CurrentUrl = l1UrlAfter,
                                RootCauseCode = l1RootCause,
                                /* P-Fix-SedimentColumn: 透传 routedToolArgs 供外层 sediment 使用 */
                                RoutedToolArgs = routedToolArgs
                            };
                        }
                        else
                        {
                            /* L1 验证通过（或无明确问题）→ 继续走 PageVerify */
                            string l1VerifyInfo = execResult.GetValue("_l1_verify")?.ToString() ?? "";
                            LogHelper.Info(
                                $"[StepExecutor-L1Verify] runGuid={runGuid}, {stepLabel}: " +
                                $"L1 PASSED | _l1_verify={l1VerifyInfo}");
                        }
                    }
                    catch (Exception l1Ex)
                    {
                        LogHelper.Warn($"[StepExecutor-L1Verify] exception (fail-open): {l1Ex.Message}");
                    }

                    /* P8-ShortCircuit: L1 strong-signal short-circuit — skip audit_dom
                     * when the step already proved success via a strong signal.
                     *
                     * Rationale:
                     *   audit_dom is a generic post-step DOM sanity check (~300ms-10s).
                     *   For steps that already have a strong success signal, audit_dom
                     *   is redundant and wastes time. Two strong-signal paths:
                     *
                     *   Path A (non-verify step): L1 verify passed + URL changed
                     *     - L1 verify does URL before/after, page crash, error toast,
                     *       modal-not-opened detection. URL change = navigation succeeded.
                     *
                     *   Path B (verify step): verify_runtime returned status=passed + verified payload
                     *     - verify_runtime already did the actual DOM assertion (text/value/
                     *       visible/color/checkbox etc.) using Playwright native expect() patterns.
                     *     - It returns status=passed ONLY when the assertion succeeded.
                     *     - Re-running audit_dom would just re-check generic selectors — it cannot
                     *       re-validate the specific assertion (e.g., "Verify '100' in input").
                     *     - audit_dom's empty_dom/url_mismatch checks are irrelevant for verify steps
                     *       (verify steps don't navigate, URL unchanged is expected).
                     *
                     * Performance impact:
                     *   - Before: 10 verify steps × ~600ms-10s each = 6s-100s wasted per case
                     *   - After: verify steps skip audit_dom entirely, saving ~6s-100s per case
                     *
                     * False-positive safety:
                     *   - verify_runtime returns status=failed on assertion failure → step fails
                     *     before reaching this short-circuit (L4756 only enters on success/warning)
                     *   - L1 verify still runs for verify steps but is a no-op (VERIFY intent
                     *     returns passed unconditionally — see l1_verdict_engine.py)
                     *   - If verify_runtime has a bug (e.g., fallback returns passed when it
                     *     shouldn't), that's a verify_runtime bug to fix at the source, not a
                     *     reason to add an audit_dom layer that can't catch it anyway. */
                    bool shouldShortCircuitVerify = false;
                    string shortCircuitReason = "";
                    string l1RootCauseForSkip = execResult?.GetValue("_l1_root_cause")?.ToString() ?? "";
                    if (AppiumExecutionGuards.ShouldSkipBrowserSession(_testPlatform))
                    {
                        /* P-Appium-NoBrowser: Appium 裁决即终局，无 Playwright 页面可审计。 */
                        shouldShortCircuitVerify = true;
                        shortCircuitReason = "appium platform (device verdict is authoritative, no browser page)";
                    }
                    else if (string.IsNullOrEmpty(l1RootCauseForSkip))
                    {
                        if (isVerifyStep)
                        {
                            /* Path B: verify step — trust verify_runtime's verdict.
                             * verify_runtime already ran Playwright assertions; audit_dom
                             * would just re-check generic selectors (irrelevant to the
                             * specific assertion being verified). */
                            shouldShortCircuitVerify = true;
                            shortCircuitReason = "verify_runtime passed (assertion already verified)";
                        }
                        else
                        {
                            /* Path A: non-verify step — require URL change as strong signal.
                             * P-Fix-UrlChangedQueryFalsePositive (spec: harness-execution-contract-audit-and-p4-failures):
                             * Compare URL PATH only, not the full URL. ProjectSelector appends a
                             * monotonic timestamp to /home?refresh=<ts> on every project selection,
                             * so a full-string compare treats "/home?refresh=A → /home?refresh=B"
                             * as "URL changed" and short-circuits audit_dom on a step that never
                             * navigated (batch 2026-08-30: Step2 re-ran project_selector via a
                             * mis-restored DNA, L1 was fooled by the timestamp, Step3 then failed
                             * with "Input not found" on the wrong page). Query-only changes must
                             * NOT count as a navigation strong-signal. */
                            var l1VerifyForSkip = execResult?.GetValue("_l1_verify") as JObject;
                            if (l1VerifyForSkip != null)
                            {
                                string l1UrlBeforeSkip = l1VerifyForSkip.GetValue("url_before")?.ToString() ?? "";
                                string l1UrlAfterSkip = l1VerifyForSkip.GetValue("url_after")?.ToString() ?? "";
                                string UrlPathOnly(string raw)
                                {
                                    if (string.IsNullOrEmpty(raw)) return "";
                                    try
                                    {
                                        var u = new Uri(raw);
                                        return u.AbsolutePath + u.Fragment;
                                    }
                                    catch (UriFormatException) { return raw; }
                                }
                                string beforePath = UrlPathOnly(l1UrlBeforeSkip);
                                string afterPath = UrlPathOnly(l1UrlAfterSkip);
                                if (!string.IsNullOrEmpty(afterPath)
                                    && !string.Equals(beforePath, afterPath, StringComparison.OrdinalIgnoreCase))
                                {
                                    shouldShortCircuitVerify = true;
                                    shortCircuitReason =
                                        $"L1 passed + URL path changed ({beforePath} → {afterPath})";
                                }
                            }
                        }
                    }

                    if (shouldShortCircuitVerify)
                    {
                        /* L1 strong-signal → skip audit_dom, mark step as verified */
                        LogHelper.Info(
                            $"[StepExecutor-P1VerifyGate] runGuid={runGuid}, {stepLabel}: " +
                            $"SHORT-CIRCUIT audit_dom | reason={shortCircuitReason}");
                        /* verifyResult stays null → verifyOk defaults to true via ?? operator below */
                    }
                    else
                    {
                    try
                    {
                        var verifyResult = await _mcpService.McpVerifyPage(
                            runGuid,
                            expectedUrlSubstring: null,  /* P1.0: 仅做 empty_dom 检查；URL 匹配待 case 定义扩展 */
                            project: testCaseId > 0 ? ResolveProjectKey(_projectId) : "default",
                            pageKey: BuildStableStepPageKey(step.Action),
                            stepIndex: step.StepNo,
                            stepAction: step.Action);  /* P3-fix: 传 step.Action 启用启发式 URL 反向验证 */

                        bool verifyOk = verifyResult?.GetValue("ok")?.Value<bool>() ?? true;
                        string verifyReason = verifyResult?.GetValue("reason")?.ToString() ?? "unknown";
                        string currentUrl = verifyResult?.GetValue("current_url")?.ToString() ?? "";

                        if (!verifyOk)
                        {
                            /* P8-Fix: verify retry 仍触发（其他 reason 如 url_mismatch /
                             * redirected_to_login / url_action_mismatch 需要重试），但 empty_dom
                             * 不再走这里 —— playwright_tools.py._verify_audit_summary 已将
                             * empty_dom 改为 ok=true warning（reason='empty_dom_warning'），
                             * 因为 SPA 渲染过渡期 DOM 暂空是正常状态。
                             *
                             * 历史背景（v6 Spec 误导性假设，已修正）：
                             *   v6 假设 "audit_dom 内部 wait_for_load_state('domcontentloaded')
                             *   已经等过 DOM 加载，2s delay 是冗余的"。
                             *   实际上 domcontentloaded 对 React SPA 只是 HTML 解析完成信号，
                             *   React/Vue 组件异步渲染需要 1-3s。这导致 centrifuge_pricing
                             *   跳转到 /proposals/{id} 后 audit_dom 立即读 DOM → empty_dom 误判。
                             *
                             * 正确修复（P8 已实施）：
                             *   1. audit_dom sample_code 添加 page.wait_for_function() 等待
                             *      body 有交互元素（Playwright 原生，100ms 内部轮询，比 Task.Delay 智能）
                             *   2. _verify_audit_summary 中 empty_dom 改为 ok=true warning（不阻塞）
                             *   3. 保留 retry 给其他 reason（url_mismatch / login_redirect 等）
                             *
                             * 重试后仍失败才真正 abort，且写 DebugInfo 让用户看到失败原因。 */
                            LogHelper.Warn(
                                $"[StepExecutor-P1VerifyGate] runGuid={runGuid}, {stepLabel}: " +
                                $"PageVerify first-fail (reason={verifyReason}), retrying " +
                                $"(empty_dom 已改为 warning 不走此处)...");
                            var retryVerifyResult = await _mcpService.McpVerifyPage(
                                runGuid,
                                expectedUrlSubstring: null,
                                project: testCaseId > 0 ? ResolveProjectKey(_projectId) : "default",
                                pageKey: BuildStableStepPageKey(step.Action),
                                stepIndex: step.StepNo,
                                stepAction: step.Action);
                            bool retryVerifyOk = retryVerifyResult?.GetValue("ok")?.Value<bool>() ?? true;
                            string retryReason = retryVerifyResult?.GetValue("reason")?.ToString() ?? "unknown";
                            string retryUrl = retryVerifyResult?.GetValue("current_url")?.ToString() ?? "";

                            if (!retryVerifyOk)
                            {
                                LogHelper.Warn(
                                    $"[StepExecutor-P1VerifyGate] runGuid={runGuid}, {stepLabel}: " +
                                    $"PageVerify RETRY FAILED → abort case | reason={retryReason} | current_url={retryUrl}");

                                resultStatus = "failed";
                                try
                                {
                                    if (execResult is JObject execObj)
                                    {
                                        execObj["error"] = $"PageVerifyFailed: {retryReason} (current_url={retryUrl})";
                                        execObj["status"] = "failed";
                                        execObj["_root_cause"] = "MODAL_BLOCKED";
                                    }
                                }
                                catch (Exception setEx)
                                {
                                    LogHelper.Warn($"[StepExecutor-P1VerifyGate] set execResult error failed: {setEx.Message}");
                                }

                                /* P2-SideEffects: trace write fire-and-forget (user-invisible) */
                                _ = FireAndForgetAsync(() => _executionTraceBll.WriteTraceAsync(
                                    runGuid, suiteId, testCaseId,
                                    $"Phase3_Step{step.StepNo}", "PageVerifyFailed",
                                    startTime: stepStart, endTime: DateTime.Now,
                                    errorMessage: $"reason={retryReason}, current_url={retryUrl}"), "WriteTrace");

                                /* P4-Fix: 写 DebugInfo 让用户看到 verify 失败原因（之前只写 trace，前端看不到） */
                                try
                                {
                                    _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                                    {
                                        DebugInfoCollector.ExecutionFailed(
                                            $"Step {step.StepNo} verify failed: {retryReason}",
                                            testCaseId: testCaseId,
                                            stepNo: step.StepNo,
                                            actualValue: $"current_url={retryUrl}",
                                            suggestion: "Check if page is redirecting to login/error page, or if DOM is empty due to SPA loading")
                                    }, runGuid), "SaveDebugInfo-VerifyFailed");
                                }
                                catch (Exception debugEx)
                                {
                                    LogHelper.Warn($"[StepExecutor-P1VerifyGate] DebugInfo write failed: {debugEx.Message}");
                                }
                            }
                            else
                            {
                                LogHelper.Info(
                                    $"[StepExecutor-P1VerifyGate] runGuid={runGuid}, {stepLabel}: " +
                                    $"PageVerify retry OK (first-fail was transient) | reason={retryReason} | current_url={retryUrl}");
                            }
                        }
                        else
                        {
                            LogHelper.Info(
                                $"[StepExecutor-P1VerifyGate] runGuid={runGuid}, {stepLabel}: " +
                                $"PageVerify OK | reason={verifyReason} | current_url={currentUrl}");

                            /* P0-HealRouter: 从 verify 返回的 summary 提取 HealSignal，
                             * 供下一步失败时 HealRouter 判断走哪条自愈路径。
                             * verify 返回结构含 summary（audit_dom 的完整快照），
                             * 提取简化版 HealSignal 存内存，不写 DB。 */
                            try
                            {
                                var summary = verifyResult?.GetValue("summary") as JObject;
                                if (summary != null)
                                {
                                    _lastStepHealSignal = HealSignal.ExtractFromAuditSummary(summary);
                                    if (_lastStepHealSignal != null)
                                    {
                                        LogHelper.Info(
                                            $"[HealSignal] runGuid={runGuid}, {stepLabel}: " +
                                            $"captured for next step | {_lastStepHealSignal.ToDiagString()}");
                                        /* P7-Fix: 每步 HealSignal 都写 DebugInfo（不只 Step1）
                                         * 原因：原逻辑只在 Step1 写 DebugInfo，Step2-N 只存内存，
                                         *   导致前端 HealSignal Tab 显示 0（或仅 1 条）。
                                         *   用户反馈"L2 Self-Heal Radar (23) → HealSignal (0) 不可能为 0"。
                                         * 现在：每步 verify 成功采集的 signal 都写 DebugInfo，
                                         *   让用户能在前端看到每步的 DOM 信号快照。 */
                                        try
                                        {
                                            var sigEntry = DebugInfoCollector.HealSignal(
                                                signalSummary: $"{stepLabel} post-verify: {_lastStepHealSignal.ToDiagString()}",
                                                stepAction: step.Action,
                                                testCaseId: testCaseId,
                                                stepNo: step.StepNo,
                                                diagJson: summary.ToString());
                                            _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { sigEntry }, runGuid), "SaveDebugInfo-VerifySigEntry");
                                        }
                                        catch (Exception sigDebugEx)
                                        {
                                            LogHelper.Warn($"[HealSignal] DebugInfo write failed: {sigDebugEx.Message} | Inner: {sigDebugEx.InnerException?.Message} | Stack: {sigDebugEx.StackTrace?.Substring(0, Math.Min(300, sigDebugEx.StackTrace?.Length ?? 0))}");
                                        }
                                    }
                                }
                            }
                            catch (Exception extractEx)
                            {
                                LogHelper.Warn($"[HealSignal] extract failed (non-fatal): {extractEx.Message}");
                            }
                        }
                    }
                    catch (Exception verifyEx)
                    {
                        /* verify 异常不阻塞 case（fail-open） */
                        LogHelper.Warn(
                            $"[StepExecutor-P1VerifyGate] runGuid={runGuid}, {stepLabel}: " +
                            $"verify exception (fail-open): {verifyEx.Message}");
                    }
                    } /* end else (non-short-circuit path) */
                }

                return new StepExecutionResult
                {
                    StepNo = step.StepNo,
                    Status = (resultStatus == "success" || resultStatus == "warning") ? "passed" : "failed",
                    Reason = (resultStatus == "success" || resultStatus == "warning")
                        ? (_testPlatform > 0 ? execResult.SelectToken("verified.verified")?.ToString() ?? "" : "")
                        : (execResult.GetValue("error")?.ToString() ?? ""),
                    CurrentUrl = execResult.GetValue("current_url")?.ToString()
                        ?? (execResult.GetValue("_l1_verify") as JObject)?.GetValue("url_after")?.ToString(),
                    /* P1-RootCauseCode: 填充 executor 失败根因码（失败时由 MCP 推断，成功时为空） */
                    RootCauseCode = execResult.GetValue("_root_cause")?.ToString() ?? "",
                    MobileActionReceipts = _testPlatform > 0
                        ? execResult.GetValue("action_receipts") as JArray : null,
                    CopilotCaseResults = execResult.GetValue("case_step_results") as JArray,
                    CurrentBlade = execResult.GetValue("current_blade")?.ToString(),
                    /* P-VarMemory: 提取 MCP 返回的 captured_value / selected_value，
                     * 供上层循环在 UpdateOnStepPassed 时写入 StepVariables。
                     * 捕获来源：
                     *   - verify count/row_count/value/text → captured_value（页面实际值）
                     *   - select 空value选第一个 → selected_value（实际选中的选项）
                     *   - 任何步骤的 _captured_value 字段 */
                    CapturedValue = execResult.GetValue("captured_value")?.ToString()
                        ?? execResult.GetValue("selected_value")?.ToString()
                        ?? execResult.GetValue("_captured_value")?.ToString()
                        ?? "",
                    /* P-Snapshot: extract MCP-returned element state snapshot ({before, after}).
                     * Python playwright_manager.py captures 5 attributes (checked/value/text/color/visible)
                     * before/after action steps (click/toggle/fill/select) and exposes them via the
                     * "snapshot" field. Outer loop stores this in StepVariables["step_N_snapshot"]
                     * for downstream verify state_changed assertions (ref_step lookup).
                     * Serialize JToken → compact JSON string (StepVariables is Dictionary<string,string>). */
                    SnapshotJson = execResult.GetValue("snapshot") is JToken snapToken && snapToken.Type != JTokenType.Null
                        ? snapToken.ToString(Formatting.None)
                        : "",
                    /* P-Fix-SedimentColumn: 透传 routedToolArgs（LLM 生成的完整 JSON，含 column/row），
                     * 供外层 C1-Fix sediment 逻辑持久化到 CapabilityLearned 缓存。
                     * 空 = 非 LLM 路由（FastPath hit / Locked Script），sediment 不触发。 */
                    RoutedToolArgs = routedToolArgs
                };
            }
            catch (Exception stepEx)
            {
                LogHelper.Error(
                    $"[StepExecutor] runGuid={runGuid}, {stepLabel} execution failed: {stepEx.Message}");

                /* Phase 2: fast-path hit but execution threw → DELETE the learned capability.
                 * Closed-loop delete: record removed → next run LLM routes → UpsertAsync re-sediments. */
                if (_currentStepLearnedId > 0)
                {
                    try
                    {
                        await _capabilityLearnedBll.DeleteAsync(_currentStepLearnedId);
                        /* P-Fix-Lazy-Invalidation (Task 4): when cached record had hash mismatch
                         * and step threw an exception, log lazy-invalidation reason explicitly.
                         * Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
                         *       MODIFIED Requirement: FastPath 缓存失效策略
                         *       Scenario: template_hash mismatch 且缓存脚本执行失败 */
                        if (_currentStepHashMismatch)
                        {
                            LogHelper.Info(
                                $"[FastPath-Lazy-Invalidation] runGuid={runGuid}, Step{step.StepNo}: " +
                                $"cache_entry_deleted, reason={{execution_failure}} (cap#{_currentStepLearnedId}, " +
                                $"stored hash='{(_currentStepOldTemplateHash ?? "").Substring(0, Math.Min(8, (_currentStepOldTemplateHash ?? "").Length))}...')");
                        }
                        LogHelper.Info(
                            $"[StepExecutor-FastPath] runGuid={runGuid}, Step{step.StepNo} exception → " +
                            $"deleted cap#{_currentStepLearnedId} (closed-loop: LLM will re-sediment on success)");
                    }
                    catch (Exception deleteEx)
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-FastPath] runGuid={runGuid}, Step{step.StepNo} " +
                            $"delete exception (non-fatal): {deleteEx.Message}");
                    }
                }

                var errorResultObj = JsonConvert.SerializeObject(
                    new { status = "failed", error = stepEx.Message });
                string errorResult = SecurityHelper.Base64Encoded(errorResultObj);

                /* P-Fix-CatchMarkRecording: B5 fix盲区 — catch 分支也要标记 Recording。
                 * 之前只在 else 分支（execResult.status=failed）调 MarkRecordingStatusAsync，
                 * 但 LLM 500 等异常走 catch 分支 → DB RunStatus 没被标 Recording →
                 * SaveRunResult 内部 Task.Run(TryCloseLoopAsync) → FinalizeAsync 的 B5 fix
                 * 检查 DB RunStatus=Running → 不跳过 → 把 case 标 Finished →
                 * ConsolidateAsync 误判 IsLockQuery=true。
                 * Fix: catch 分支在 SaveRunResult 之前也调 MarkRecordingStatusAsync。
                 *
                 * Wave 3 Task 9 Phase 2: Moved to RecordingCoordinatorPhase.MarkRecordingBeforeSave.
                 * StepLabel carries "{stepLabel} (catch)" so the phase log distinguishes
                 * catch-branch failures from main-exec failures (preserves P-Fix-CatchMarkRecording
                 * diagnostic intent). */
                await _recordingPhase.ProcessAsync(new StepPhaseContext
                {
                    PhaseKind = StepPhaseKind.MarkRecordingBeforeSave,
                    RunGuid = runGuid,
                    StepNo = step.StepNo,
                    StepLabel = $"{stepLabel} (catch)"
                });

                await _resultService.SaveRunResult(runGuid, scheme, testCase, certificate,
                    $"{step.StepNo}. {step.Action}", step.Expectation,
                    "", errorResult, "", "", testCaseId, environmentId, suiteId,
                    !string.IsNullOrEmpty(routedToolName) ? routedToolName : step.McpToolCallName,
                    !string.IsNullOrEmpty(routedToolName) ? 1 : step.UseMcpToolCall,
                    !string.IsNullOrEmpty(routedToolArgs) ? routedToolArgs : step.McpToolCallInput);

                /* P2-SideEffects: trace write fire-and-forget (user-invisible) */
                _ = FireAndForgetAsync(() => _executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    $"Phase3_Step{step.StepNo}", "Failed",
                    startTime: stepStart, endTime: DateTime.Now,
                    errorMessage: stepEx.Message,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        stepNo = step.StepNo,
                        action = step.Action,
                        result = "failed",
                        mcpTool = !string.IsNullOrEmpty(routedToolName) ? routedToolName : (step.McpToolCallName ?? ""),
                        mcpToolArgs = !string.IsNullOrEmpty(routedToolArgs) ? routedToolArgs : (step.McpToolCallInput ?? "")
                    })), "WriteTrace");

                /* 写入 Step 级别 DebugInfo，通过 runGuid 关联 */
                /* P2-SideEffects: DebugInfo write fire-and-forget (user-invisible) */
                _ = FireAndForgetAsync(() => WriteStepDebugInfoAsync(runGuid, suiteId, testCaseId,
                    step.StepNo, stepEx), "WriteStepDebugInfo");

                return new StepExecutionResult
                {
                    StepNo = step.StepNo, Status = "failed", Reason = stepEx.Message
                };
            }
        }

        /// <summary>
        /// Task 7.2: LLM fallback outcome (script + routed tool info).
        /// Returned by ExecuteLlmFallbackAsync on success; null on failure.
        /// </summary>
        private class LlmFallbackOutcome
        {
            public string ScriptBase64 { get; set; }
            public string RoutedToolName { get; set; }
            public string RoutedToolArgs { get; set; }
        }

        /// <summary>
        /// Task 7.2: Core LLM fallback logic extracted for reuse.
        /// RouteViaLlmAsync → CallOneFormaToolAsync → DownloadScriptFromToolResult.
        /// Used by both Task 1 (eligible path) and Task 7.2 (runtime fallback for
        /// harness miss recovery). Returns the script + tool info on success, null
        /// on failure (with warning logs for each failure mode).
        /// </summary>
        private async Task<LlmFallbackOutcome> ExecuteLlmFallbackAsync(
            TestStep step, string runGuid, string stepLabel,
            CancellationToken cancellationToken)
        {
            try
            {
                /* RouteViaLlmAsync: LLM routes the step to the best MCP
                 * tool and generates fresh IntentHint-based args. This is
                 * the single LLM call allowed per eligible step failure.
                 * On success, the routed tool generates a Playwright script
                 * that we execute via the normal McpExecuteScript path. */
                string llmIntentHint = GetIntentHintJson(step);
                var routeResult = await OrchestratorToolRouter.RouteViaLlmAsync(
                    step.Action, _openAiService, _mcpService, cancellationToken,
                    intentHint: llmIntentHint);

                if (routeResult == null || string.IsNullOrEmpty(routeResult.ToolName))
                {
                    LogHelper.Warn(
                        $"[IntentDirectFallback] runGuid={runGuid}, {stepLabel}: " +
                        $"LLM fallback failed (RouteViaLlmAsync returned null/empty tool)");
                    return null;
                }

                /* P-Fix-LlmProjectInjection (L14-B, 2026-08-19):
                 * Cross-project fix to ensure helper_bundle is injected into
                 * LLM fallback scripts. When the LLM routes to
                 * structured_intent_executor, the LLM-generated intent JSON
                 * may lack the "project" field (the LLM doesn't know the
                 * project context). Without "project" in the intent JSON:
                 *   1. Python ExecutorBase.build() can't load the correct
                 *      semantic_snapshot → wrong CSS prefix → element
                 *      locators miss (e.g., .ant-* vs .ai-testing-*)
                 *   2. Python extract_project_from_script() returns "" →
                 *      helper_bundle NOT injected → NameError on
                 *      _locate_input, _navigate_menu, etc.
                 *
                 * Fix: inject the project (from ResolveProjectKey) into the
                 * intent JSON before calling the MCP tool. This ensures:
                 *   - Python build() can load the correct snapshot
                 *   - Python runtime can detect the project and inject
                 *     the correct helper_bundle namespace
                 *   - P-Fix-ProjectBackflow (template_base.py) sees the
                 *     project and writes it back into the embedded
                 *     intent JSON for runtime extraction
                 *
                 * Cross-project: works for ALL projects (testing_coworker,
                 * oneforma, ups, intune, flow, centrifuge_pricing) because
                 * ResolveProjectKey resolves the project name from the
                 * current test case's ProjectId. */
                if (routeResult.ToolName == OrchestratorToolRouter.STRUCTURED_INTENT_TOOL
                    && routeResult.Arguments != null
                    && routeResult.Arguments.ContainsKey("intent"))
                {
                    var intentArg = routeResult.Arguments["intent"]?.ToString();
                    if (!string.IsNullOrEmpty(intentArg))
                    {
                        var llmProject = ResolveProjectKey(_projectId);
                        if (!string.IsNullOrEmpty(llmProject))
                        {
                            intentArg = InjectProjectIntoIntentJson(intentArg, llmProject);
                            LogHelper.Info(
                                $"[StepExecutor-LlmProjectInject] runGuid={runGuid}, " +
                                $"{stepLabel}: injected project='{llmProject}' into " +
                                $"LLM-routed intent (tool={routeResult.ToolName})");
                        }
                        /* P-Appium-PlatformRoute: platform>0 → inject numeric platform
                         * into LLM-routed intent (no-op for web, byte-identical).
                         * P-Role-DeviceRoute: 叠加 device_profile 注入（幂等）。 */
                        intentArg = InjectPlatformIntoIntentJson(intentArg, _testPlatform);
                        intentArg = InjectDeviceProfileIntoIntentJson(
                            intentArg, _testPlatform, _deviceProfileBase64);
                        routeResult.Arguments["intent"] = intentArg;
                    }
                }

                var llmToolResult = await _mcpService.CallOneFormaToolAsync(
                    routeResult.ToolName, routeResult.Arguments);

                if (!llmToolResult.IsSuccess)
                {
                    LogHelper.Warn(
                        $"[IntentDirectFallback] runGuid={runGuid}, {stepLabel}: " +
                        $"LLM fallback failed (MCP tool error: {llmToolResult.ErrorMessage})");
                    return null;
                }

                var llmScript = await DownloadScriptFromToolResult(llmToolResult.Content);
                if (string.IsNullOrEmpty(llmScript))
                {
                    LogHelper.Warn(
                        $"[IntentDirectFallback] runGuid={runGuid}, {stepLabel}: " +
                        $"LLM fallback failed (script download empty from tool={routeResult.ToolName})");
                    return null;
                }

                /* P-Appium-ResultContract (Task 3.1): platform>0 — 上面的 LLM 路由工具
                 * 调用已在设备上执行过动作（单次调用预算已消耗）。此时返回的任何脚本
                 * 都是 Web 脚本，execute_script 打到设备 session 上正是本 spec 修复的
                 * "Web 脚本误执行"缺陷类别。拒绝执行：返回 null → 步骤经既有
                 * "LLM fallback produced no script" 路径终局失败。Web (=0) 不可达。 */
                if (_testPlatform > 0)
                {
                    LogHelper.Warn(
                        $"[IntentDirectFallback] runGuid={runGuid}, {stepLabel}: " +
                        $"appium platform — LLM fallback produced a Web script " +
                        $"(tool={routeResult.ToolName}), refusing to execute against device session");
                    return null;
                }

                return new LlmFallbackOutcome
                {
                    ScriptBase64 = llmScript,
                    RoutedToolName = routeResult.ToolName,
                    RoutedToolArgs = JsonConvert.SerializeObject(routeResult.Arguments)
                };
            }
            catch (Exception llmEx)
            {
                LogHelper.Warn(
                    $"[IntentDirectFallback] runGuid={runGuid}, {stepLabel}: " +
                    $"LLM fallback exception: {llmEx.Message}");
                return null;
            }
        }

        /// <summary>
        /// 从 oneforma_mcp 工具返回结果中下载代码
        ///
        /// oneforma_mcp 工具返回格式 (对应 Python oneforma_tools.py):
        ///   { "type": "file", "name": "output.txt", "mime_type": "text/plain", "url": "<文件URL>" }
        ///
        /// URL 指向一个文本文件，内容为 Base64 编码的 Python 脚本
        /// 下载后直接传给 execute_script 即可执行
        /// </summary>
        private async Task<string> DownloadScriptFromToolResult(string toolResultContent)
        {
            try
            {
                /* 解析工具返回的 JSON */
                var resultJson = JObject.Parse(toolResultContent);
                var url = resultJson.GetValue("url")?.ToString();

                /* P-Fix: url 为 null 时，尝试从 content 字段读取内联 base64 脚本 */
                if (string.IsNullOrEmpty(url) || url == "<url of the file>")
                {
                    var inlineContent = resultJson.GetValue("content")?.ToString();
                    if (!string.IsNullOrEmpty(inlineContent) && IsBase64(inlineContent.Trim()))
                    {
                        LogHelper.Info(
                            $"[StepExecutor] MCP tool result has inline base64 content (upload fallback), using directly");
                        return inlineContent.Trim();
                    }
                    LogHelper.Warn(
                        $"[StepExecutor] MCP tool result has no URL and no inline content: {toolResultContent}");
                    return null;
                }

                /* 下载代码文件 (内容为 Base64 编码的脚本) */
                /* MCP 工具返回的 URL 可能是相对路径 (如 /Resource/Import/...)，需拼接 base URL */
                var downloadUrl = url.StartsWith("http", StringComparison.OrdinalIgnoreCase)
                    ? url
                    : $"{_webApiBaseUrl}{url}";

                var scriptBase64 = await _downloadClient.GetStringAsync(downloadUrl);

                if (string.IsNullOrEmpty(scriptBase64))
                {
                    LogHelper.Warn(
                        $"[StepExecutor] Downloaded script file is empty: {url}");
                    return null;
                }

                return scriptBase64.Trim();
            }
            catch (JsonException jsonEx)
            {
                /* 工具返回的不是 JSON 格式，可能是直接的 Base64 脚本 */
                LogHelper.Warn(
                    $"[StepExecutor] MCP tool returned non-JSON, trying as direct script: {jsonEx.Message}");

                /* 如果内容本身就是 Base64 编码的脚本，直接返回 */
                if (!string.IsNullOrEmpty(toolResultContent) && IsBase64(toolResultContent.Trim()))
                {
                    return toolResultContent.Trim();
                }

                return null;
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[StepExecutor] Failed to download MCP tool script: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// 检查字符串是否为有效的 Base64 编码
        /// </summary>
        private static bool IsBase64(string input)
        {
            if (string.IsNullOrEmpty(input)) return false;
            try
            {
                var bytes = Convert.FromBase64String(input);
                return bytes.Length > 0;
            }
            catch
            {
                return false;
            }
        }

        /// <summary>
        /// P2-Fix: 检测复合步骤 "input X, then click key enter" 等。
        /// Run Standard 遇到此类步骤直接失败并提示用户 Run From Start。
        /// </summary>
        private static bool IsCompoundFillEnterStep(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            var a = action.Trim();

            /* 英文模式1："input X, then click key enter" / "fill X, then click key enter" */
            if (System.Text.RegularExpressions.Regex.IsMatch(
                a,
                @"^.+?\s*,\s*then\s+click\s+key\s+enter\s*\.?$",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase))
                return true;

            /* 英文模式2："fill X and press enter" / "input X and press enter" */
            if (System.Text.RegularExpressions.Regex.IsMatch(
                a,
                @"^.+?\s+and\s+press\s+enter\s*\.?$",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase))
                return true;

            /* 中文模式："输入 X 然后按回车" / "填写 X 并按回车键" */
            if (System.Text.RegularExpressions.Regex.IsMatch(
                a,
                @"^.+?\s*(?:然后|并).*?(?:按回车|敲回车|按下回车).*?$"))
                return true;

            return false;
        }

        /// <summary>
        /// 写入 Step 级别 DebugInfo，通过 runGuid 关联到运行记录
        ///
        /// 两种调用场景:
        ///   1. 脚本执行返回 failed (非异常) → 传入 errorMessage + executionSource + action
        ///   2. 步骤执行抛出异常 → 传入 exception
        /// </summary>
        private async Task WriteStepDebugInfoAsync(
            string runGuid, long suiteId, long testCaseId,
            int stepNo, string errorMessage, string executionSource, string action,
            string mcpToolName = null, string mcpToolArgs = null,
            string generatedScript = null, string expectation = null,
            string intentHintJson = null, string caseContextJson = null,
            string explorationTrailJson = null)
        {
            try
            {
                // Extract meaningful error from JSON like {"status":"failed","error":"Timeout 30000ms exceeded."}
                var actualValue = ExtractErrorFromJson(errorMessage);

                // Build rich detail: action + MCP tool + script snippet + intent/context
                // Detail has MaxLength(2000), reserve space for Action+MCP parts
                var detailParts = new List<string>();
                detailParts.Add($"Action: {action}");
                if (!string.IsNullOrEmpty(mcpToolName))
                    detailParts.Add($"MCP Tool: {mcpToolName}");
                if (!string.IsNullOrEmpty(mcpToolArgs))
                    detailParts.Add($"MCP Tool Args: {TruncateString(mcpToolArgs, 300)}");
                /* P0-D: 记录 intent_hint 和 caseContext，方便离线诊断失败原因 */
                if (!string.IsNullOrEmpty(intentHintJson))
                    detailParts.Add($"Intent Hint: {TruncateString(intentHintJson, 300)}");
                if (!string.IsNullOrEmpty(caseContextJson))
                    detailParts.Add($"Case Context: {TruncateString(caseContextJson, 300)}");
                /* P0-ExplorationTrail: 记录 executor 探路轨迹，让 DebugInfo 显示
                   "探过哪些区域、各找到多少元素"，便于诊断雾件问题 */
                if (!string.IsNullOrEmpty(explorationTrailJson))
                    detailParts.Add($"Exploration Trail: {TruncateString(explorationTrailJson, 500)}");

                var headerPart = string.Join("\n", detailParts);
                int scriptBudget = 2000 - headerPart.Length - 50;
                if (!string.IsNullOrEmpty(generatedScript) && scriptBudget > 200)
                    headerPart += $"\nGenerated Script:\n{TruncateString(generatedScript, scriptBudget)}";

                var entry = DebugInfoCollector.ExecutionFailed(
                        TruncateString($"Step {stepNo} execution failed (source: {executionSource}): {actualValue}", 1000),
                        testCaseId, null, stepNo,
                        expectedValue: TruncateString(expectation, 500),
                        actualValue: TruncateString(actualValue, 500),
                        suggestion: TruncateString(BuildStepSuggestion(errorMessage, action), 1000));
                entry.Detail = TruncateString(headerPart, 2000);

                /* P2-SideEffects: DebugInfo save fire-and-forget (user-invisible).
                 * LogHelper.Info moved INSIDE the lambda to preserve "log after save" semantics —
                 * otherwise the log would fire before the save completes (misleading message). */
                _ = FireAndForgetAsync(async () =>
                {
                    await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { entry }, runGuid);
                    LogHelper.Info($"[StepExecutor] DebugInfo saved for failed step: runGuid={runGuid}, Step{stepNo}, source={executionSource}");
                }, "SaveDebugInfo");
            }
            catch (Exception debugEx)
            {
                var innerMsg = debugEx.InnerException?.Message ?? "(no inner)";
                LogHelper.Warn($"[StepExecutor] DebugInfo write failed: {debugEx.Message} | Inner: {innerMsg}");
            }
        }

        /// <summary>
        /// P2-AutoHeal: 从 audit_dom 的 summary 中提取关键诊断线索，供 LLM 重试时参考。
        /// 输出简洁文本（非 JSON），包含 framework、warnings、dropdowns 等关键信息。
        /// 返回 null 表示无可用线索。
        /// </summary>
        private static string ExtractAuditClueForRetry(JObject summary)
        {
            if (summary == null) return null;
            try
            {
                /* 兼容 inline JS / scan_engine 两种格式 */
                var selectors = summary["selectors"] as JObject;
                var intuneFrameworkCounts = summary["intune_framework_counts"] as JObject;
                if (selectors == null && intuneFrameworkCounts != null)
                    selectors = intuneFrameworkCounts["static_counts"] as JObject;
                if (selectors == null) return null;

                var parts = new List<string>();

                /* 框架检测 */
                var fxsBlade = selectors["fxs-blade"]?.Value<int>() ?? 0;
                var fuiButton = selectors["fui-Button"]?.Value<int>() ?? 0;
                var msDetailsList = selectors["ms-DetailsList"]?.Value<int>() ?? 0;
                var msDropdown = selectors["ms-Dropdown"]?.Value<int>() ?? 0;
                var elSelect = selectors["el-select"]?.Value<int>() ?? 0;
                var antSelect = selectors["ant-select"]?.Value<int>() ?? 0;
                var elTable = selectors["el-table"]?.Value<int>() ?? 0;
                var antTable = selectors["ant-table"]?.Value<int>() ?? 0;

                if (fxsBlade > 0 || fuiButton > 0 || msDetailsList > 0 || msDropdown > 0)
                    parts.Add($"Framework=FluentUI (fxs-blade={fxsBlade}, fui-Button={fuiButton}, ms-DetailsList={msDetailsList}, ms-Dropdown={msDropdown})");
                else if (elSelect > 0 || elTable > 0)
                    parts.Add($"Framework=ElementPlus (el-select={elSelect}, el-table={elTable})");
                else if (antSelect > 0 || antTable > 0)
                    parts.Add($"Framework=AntDesign (ant-select={antSelect}, ant-table={antTable})");

                /* 关键警告 */
                var elSelectDropdown = selectors["el-select-dropdown"]?.Value<int>() ?? 0;
                var antSelectDropdown = selectors["ant-select-dropdown"]?.Value<int>() ?? 0;
                var msDropdownItems = selectors["ms-Dropdown-items"]?.Value<int>() ?? 0;
                var totalFluentDropdown = msDropdown + (selectors["fui-Dropdown"]?.Value<int>() ?? 0);

                if (elSelect > 0 && elSelectDropdown == 0)
                    parts.Add($"WARNING: ElementPlus dropdown closed ({elSelect} el-select, 0 dropdown open) — needs click to expand");
                if (antSelect > 0 && antSelectDropdown == 0)
                    parts.Add($"WARNING: AntDesign dropdown closed ({antSelect} ant-select, 0 dropdown open) — needs click to expand");
                if (totalFluentDropdown > 0 && msDropdownItems == 0)
                    parts.Add($"WARNING: FluentUI dropdown closed ({totalFluentDropdown} ms-Dropdown, 0 items open) — needs click to expand");

                var proListTable = selectors["pro-list-table"]?.Value<int>() ?? 0;
                var azcGrid = selectors["azc-grid"]?.Value<int>() ?? 0;
                /* P-Fix-CssPrefixDiagnostic: also check native-table for projects with
                 * custom prefixCls (e.g., testing_coworker uses 'ai-testing'). Their antd
                 * Table renders with .{prefix}-table class, not .ant-table; the inner
                 * <table> elements are counted as native-table. Without this check, the
                 * diagnostic falsely reports "No table found" — generation-execution
                 * inconsistency (generation sees .ai-testing-table, execution only checks
                 * .ant-table). */
                var nativeTable = selectors["native-table"]?.Value<int>() ?? 0;
                if (elTable == 0 && antTable == 0 && proListTable == 0 && msDetailsList == 0 && azcGrid == 0 && nativeTable == 0)
                    parts.Add("WARNING: No table found on page (expected table for table_* operations)");

                var skeleton = selectors["skeleton-box"]?.Value<int>() ?? 0;
                if (skeleton > 0)
                    parts.Add($"WARNING: Skeleton still visible ({skeleton} skeleton-box) — page not fully loaded, add wait");

                var msSpinner = selectors["ms-Spinner"]?.Value<int>() ?? 0;
                if (msSpinner > 0)
                    parts.Add($"WARNING: FluentUI Spinner visible ({msSpinner} ms-Spinner) — page still loading, add wait");

                var antModal = selectors["ant-modal"]?.Value<int>() ?? 0;
                var msDialog = selectors["ms-Dialog"]?.Value<int>() ?? 0;
                if (antModal > 0)
                    parts.Add($"WARNING: AntDesign modal open ({antModal} ant-modal) — may block interaction, dismiss first");
                if (msDialog > 0)
                    parts.Add($"WARNING: FluentUI dialog open ({msDialog} ms-Dialog) — may block interaction, dismiss first");

                /* 下拉框标签 */
                var dropdownLabels = summary["dropdown_labels"] as JArray;
                if (dropdownLabels != null && dropdownLabels.Count > 0)
                {
                    var labels = dropdownLabels.Take(5).Select(item =>
                        $"{item["text"]?.ToString()}({item["id"]?.ToString()})").ToList();
                    parts.Add($"Dropdowns on page: {string.Join(", ", labels)}");
                }

                var intuneMsDropdowns = summary["intune_ms_dropdowns"] as JArray;
                if (intuneMsDropdowns != null && intuneMsDropdowns.Count > 0)
                {
                    var labels = intuneMsDropdowns.Take(5).Select(item =>
                    {
                        var label = item["label"]?.ToString() ?? item["title"]?.ToString() ?? "";
                        var value = item["current_value"]?.ToString() ?? "";
                        return string.IsNullOrEmpty(value) ? label : $"{label}={value}";
                    }).Where(l => !string.IsNullOrEmpty(l)).ToList();
                    if (labels.Any())
                        parts.Add($"FluentUI Dropdowns: {string.Join(", ", labels)}");
                }

                /* 表格表头 */
                var tableHeaders = summary["table_headers"] as JArray;
                if (tableHeaders != null && tableHeaders.Count > 0)
                {
                    var headers = tableHeaders.Take(8).Select(h => h.ToString()).ToList();
                    parts.Add($"Table headers: {string.Join(", ", headers)}");
                }

                /* 导航菜单项 — 供 navigate 操作自愈使用 */
                var menuItems = summary["menu_items"] as JArray;
                if (menuItems != null && menuItems.Count > 0)
                {
                    var menuTexts = menuItems
                        .Take(15)
                        .Select(m => m["text"]?.ToString())
                        .Where(t => !string.IsNullOrEmpty(t))
                        .ToList();
                    if (menuTexts.Any())
                        parts.Add($"Menu items on page: {string.Join(", ", menuTexts)}");
                }

                return parts.Count > 0 ? string.Join(" | ", parts) : null;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// P0-AutoHeal: 根据 auditClue 文本生成强制前置脚本片段。
        /// 将 auditClue 中的关键诊断（dropdown closed、skeleton visible、modal open 等）
        /// 转换为 Playwright 代码，直接注入 retry 脚本头部，不依赖 LLM 理解。
        /// 重要：生成的代码必须 0 缩进（与 LLM 生成的原始代码一致），
        /// 因为 MCP 端 encode_custom_code 会统一 dedent + indent 8 空格。
        /// 如果 preamble 有缩进而 retryScript 无缩进，dedent 后会导致 unexpected indent。
        /// 所有操作都用 try/except 包裹，避免前置失败影响主脚本。
        /// </summary>
        /// <summary>
        /// 将 preamble 注入到 LLM 脚本的 __exec__ 函数内部的 try 块之后。
        /// MCP 端 exec(script) 后调用 __exec__()，preamble 必须在 __exec__ 内才能使用 await。
        /// 脚本结构：async def __exec__():\n    try:\n        {代码}\n        return ...
        /// 注入后：async def __exec__():\n    try:\n        {preamble}\n        {代码}\n        return ...
        /// </summary>
        private static string InjectPreambleIntoExecFunction(string script, string preamble)
        {
            if (string.IsNullOrEmpty(script) || string.IsNullOrEmpty(preamble))
                return script;

            /* 查找 "async def __exec__():" 后的第一个 "try:" 行 */
            int execIdx = script.IndexOf("async def __exec__");
            if (execIdx < 0)
            {
                /* 没有 __exec__ 函数（可能是旧格式脚本），回退到拼接到开头 */
                return preamble + "\n" + script;
            }

            /* 找 try: 行 */
            int tryIdx = script.IndexOf("try:", execIdx, StringComparison.Ordinal);
            if (tryIdx < 0)
            {
                /* 没有 try: 块，回退到拼接到开头 */
                return preamble + "\n" + script;
            }

            /* 找 try: 行的换行符位置 */
            int newlineAfterTry = script.IndexOf('\n', tryIdx);
            if (newlineAfterTry < 0) newlineAfterTry = script.Length;

            /* 将 preamble 缩进 8 空格（与 try 块内代码对齐） */
            string indentedPreamble = string.Join("\n",
                preamble.Split('\n').Select(line => string.IsNullOrEmpty(line) ? line : "        " + line));

            /* 在 try: 之后、原代码之前插入 preamble */
            return script.Substring(0, newlineAfterTry + 1) + indentedPreamble + "\n" + script.Substring(newlineAfterTry + 1);
        }

        internal static string BuildMandatoryPreambleFromAuditClue(string auditClue, string stepAction = null)
        {
            if (string.IsNullOrEmpty(auditClue)) return null;
            var actions = new List<string>();
            string clue = auditClue.ToLowerInvariant();

            /* P3-Fix: 被动操作 step（wait/verify/assert/scroll/navigate）跳过 dropdown expand preamble
             * 原因：这些 step 不涉及主动 UI 交互，注入"点击 .ant-select"会破坏页面状态。
             * 案例：Step11 "Waiting time 5s" retry 误展开下拉框，导致后续 Step12 在错误页面状态下
             * 误点 ant-btn-link 而非目标 Delete 按钮。
             * 保留其他 preamble（modal dismiss/skeleton wait 等），因为它们对被动 step 也可能有用。 */
            bool isPassiveStep = IsPassiveAction(stepAction);

            /* 注意：所有生成的 Python 代码行必须无前导空格（包括 try 块内的语句）。
             * encode_custom_code() 的 dedent 会移除所有行的公共前导空格，
             * 如果 preamble 有缩进而 LLM 脚本无缩进，dedent 后会导致 unexpected indent。
             * 因此 try/except 块内代码不缩进，依赖 indent("        ") 统一加 8 空格。
             * 但这样会导致 try 块内代码与 try 同级 → 语法错误。
             * 解决方案：不使用 try/except，直接写 await 语句。
             * 失败由模板外层 try/except 捕获，但会中断后续代码。
             * 权衡：preamble 失败概率低（都是等待/点击操作），且失败说明页面状态异常，
             *       继续执行主脚本也无意义，所以直接失败是可接受的。 */
            /* P6-Fix: 表格行/checkbox 操作步骤跳过 dropdown expand preamble
             * 原因：表格 checkbox 步骤（如"勾选表格第一行"）不需要展开 dropdown，
             * 注入"点击 .ant-select"会错误展开 Source Status 下拉框，遮挡表格，
             * 导致后续找不到表格元素。
             * 案例：Step6 "勾选表格第一行" retry 时误展开 Source Status dropdown，
             *   preamble 点击 .ant-select 后 dropdown 遮挡表格 → ant-table=0 → 失败 */
            bool isTableOrCheckboxStep = IsTableOrCheckboxAction(stepAction);
            /* P7-Fix: 文本框输入步骤也跳过 dropdown expand preamble
             * 原因：文本框输入不依赖 dropdown，注入 .ant-select 点击会被 modal 拦截失败。
             * 案例：Step12 "在'Add Configure Template'文本框输入'TestTmp'"（input 在 modal 内），
             *   auditClue 误判 "dropdown closed"，preamble 点 .ant-select 被 modal 拦截 → Timeout 2000ms */
            bool isTextInputStep = IsTextInputAction(stepAction);

            if (!isPassiveStep && !isTableOrCheckboxStep && !isTextInputStep && (clue.Contains("dropdown closed") || clue.Contains("needs click to expand")))
            {
                if (clue.Contains("antdesign") || clue.Contains("ant-select"))
                {
                    actions.Add("# P0-AutoHeal: AntDesign dropdown closed -> click to expand\nawait page.locator('.ant-select').first.click(timeout=2000)\nawait asyncio.sleep(0.3)");
                }
                else if (clue.Contains("elementplus") || clue.Contains("el-select"))
                {
                    actions.Add("# P0-AutoHeal: ElementPlus dropdown closed -> click to expand\nawait page.locator('.el-select').first.click(timeout=2000)\nawait asyncio.sleep(0.3)");
                }
                else if (clue.Contains("fluentui") || clue.Contains("ms-dropdown"))
                {
                    actions.Add("# P0-AutoHeal: FluentUI dropdown closed -> click to expand\nawait page.locator('.ms-Dropdown, [class*=\"fui-Dropdown\"]').first.click(timeout=2000)\nawait asyncio.sleep(0.3)");
                }
            }

            if (clue.Contains("skeleton") && clue.Contains("visible"))
            {
                actions.Add("# P0-AutoHeal: Skeleton visible -> wait for it to disappear\nawait page.wait_for_selector('.skeleton-box, .ant-skeleton, .el-skeleton', state='hidden', timeout=8000)");
            }

            if (clue.Contains("spinner") && clue.Contains("visible"))
            {
                actions.Add("# P0-AutoHeal: Spinner visible -> wait for loading to complete\nawait page.wait_for_selector('.ms-Spinner, .ant-spin, .el-loading-spinner', state='hidden', timeout=8000)");
            }

            if ((clue.Contains("modal open") || clue.Contains("dialog open")) && clue.Contains("dismiss first"))
            {
                /* P7-Fix: 文本框输入步骤跳过 modal dismiss preamble
                 * 原因：input 可能在 modal/popconfirm 内，关闭 modal = 销毁目标 input。
                 * 案例：Step12 "在'Add Configure Template'文本框输入'TestTmp'"，
                 *   input 在 popconfirm 内（auditClue 误判为 modal），preamble 按 ESC
                 *   → popconfirm 关闭 → input 消失 → "Input not found or not visible" */
                if (!clue.Contains("HasForm=True") && !isTextInputStep)
                {
                    actions.Add("# P0-AutoHeal: Modal/dialog open -> dismiss blocking popup (best-effort)\n" +
                        "try:\n" +
                        "    await page.locator('.ant-modal-close, .el-dialog__close, button[aria-label=\"Close\"]').first.click(timeout=1000)\n" +
                        "except Exception:\n" +
                        "    pass\n" +
                        "try:\n" +
                        "    await page.keyboard.press('Escape')\n" +
                        "except Exception:\n" +
                        "    pass\n" +
                        "await asyncio.sleep(0.3)");
                }
            }

            if (clue.Contains("menu") && (clue.Contains("not visible") || clue.Contains("no menu")))
            {
                actions.Add("# P0-AutoHeal: Menu not visible -> wait for menu to load\nawait page.wait_for_selector('.ant-menu, .el-menu', state='visible', timeout=8000)");
            }

            if (clue.Contains("no table found"))
            {
                /* P5-Fix-AutoHeal (方案A): 仅对 table_* 操作生成 table-wait preamble。
                 *
                 * 历史背景：原实现只跳过层级导航（=> / -> / →），导致 form 填写、click 按钮、
                 * navigate、select dropdown 等所有非导航 step 在"页面上无表格"时都被误注入
                 * wait_for_selector('.ant-table, .el-table, .ms-DetailsList, table', timeout=8000)，
                 * 8s 超时后整个 step 失败。
                 *
                 * WCX 铁证 (audit-dom-20260630-080620.json, Step2)：
                 *   - stepAction: Enter 'xxx' into 'Name' input  (form 操作)
                 *   - DOM: .ant-table=0 / .el-table=0 / .ms-DetailsList=0 / table=0
                 *   - 误生成 preamble: await page.wait_for_selector('.ant-table, ...', timeout=8000)
                 *   - 结果: 8s 超时 → Step2 failed → 整个 case 失败
                 *
                 * 修复策略 (反转判断条件)：
                 *   - 旧: !isHierarchicalNav → 生成 table-wait  (覆盖太广)
                 *   - 新: isTableOp → 生成 table-wait          (只对真正需要表格的操作)
                 *
                 * 判定 stepAction 是否为表格操作的关键字（大小写不敏感）：
                 *   - "table" → "Verify the table has 5 rows" / "Click row in table"
                 *   - "row"   → "Click row 2" / "Verify row count" (table 行操作)
                 *   - "grid"  → "Check azc-grid items" (Fluent UI 表格变体)
                 *
                 * 注意：层级导航（=> / -> / →）、form 输入、按钮点击、select 下拉、navigate、
                 * wait、verify(非表格) 等全部自动跳过，无需单独白名单。
                 */
                bool isTableOp = IsTableOrCheckboxAction(stepAction);
                if (isTableOp)
                {
                    /* P6-Fix: 表格选择器增加 pro-list-table（Flow Document Translation 布局）
                     * 原 HealSignal 显示 Table=1 但 ant-table=0，说明表格用的是 .pro-list-table
                     * 而非标准 .ant-table，原选择器找不到表格 → 8s 超时失败 */
                    actions.Add("# P0-AutoHeal: table operation but no table found -> wait for table to render\nawait page.wait_for_selector('.ant-table, .el-table, .pro-list-table, .ms-DetailsList, table', state='visible', timeout=8000)");
                }
            }

            return actions.Count > 0 ? string.Join("\n", actions) : null;
        }

        /// <summary>
        /// 判断 step.Action 是否属于被动操作（不涉及主动 UI 交互）。
        /// 用于跳过对被动 step 无意义甚至会破坏页面状态的 autoheal preamble（如展开 dropdown）。
        /// 涵盖：wait（等待）/ verify/assert（验证）/ scroll（滚动）/ navigate（导航）。
        /// 案例：Step11 "Waiting time 5s" retry 误展开下拉框，破坏页面状态，导致后续 Step12 误点 ant-btn-link。
        /// 注意：复合动作如 "click and wait" 不应判为被动 — 仅当 action 以被动动词开头时才返回 true。
        /// </summary>
        internal static bool IsPassiveAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string a = action.ToLowerInvariant().Trim();

            /* wait 类型：Wait 5s / Waiting time 2 s / wait for element / waiting page load */
            // P-Fix-CJKKeywords: 中英文双语 — 等待/等候
            if (a.StartsWith("wait")) return true;
            if (a.StartsWith("waiting")) return true;
            if (a.StartsWith("等待") || a.StartsWith("等候")) return true;

            /* verify/assert 类型：Verify the table / Assert that value / check that */
            // P-Fix-CJKKeywords: 中英文双语 — 验证/检查/断言/确认/核实
            if (a.StartsWith("verify")) return true;
            if (a.StartsWith("assert")) return true;
            if (a.StartsWith("验证") || a.StartsWith("检查") || a.StartsWith("断言") || a.StartsWith("确认") || a.StartsWith("核实")) return true;

            /* scroll 类型：Scroll down / Scroll to bottom — 滚动操作不应触发 dropdown 点击 */
            // P-Fix-CJKKeywords: 中英文双语 — 滚动
            if (a.StartsWith("scroll")) return true;
            if (a.StartsWith("滚动")) return true;

            /* navigate 类型：Navigate to URL / Go to page — 导航会切换页面，前置点击无意义 */
            // P-Fix-CJKKeywords: 中英文双语 — 导航/跳转
            if (a.StartsWith("navigate")) return true;
            if (a.StartsWith("导航") || a.StartsWith("跳转")) return true;

            return false;
        }

        /// <summary>
        /// 判断 step.Action 是否属于表格行/checkbox 操作。
        /// 用于跳过对表格操作无意义的 dropdown expand preamble。
        /// 涵盖：table（表格）/ row（行）/ checkbox（勾选）/ grid（网格）。
        /// 支持中英文：表格/行/勾选/网格。
        /// </summary>
        internal static bool IsTableOrCheckboxAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string a = action.ToLowerInvariant();
            return a.Contains("table") || a.Contains("表格") ||
                   a.Contains("row") || a.Contains("行") ||
                   a.Contains("checkbox") || a.Contains("勾选") ||
                   a.Contains("grid") || a.Contains("网格");
        }

        /// <summary>
        /// 判断 step.Action 是否属于文本框输入操作。
        /// 用于跳过对文本输入无意义的 dropdown expand preamble。
        /// 涵盖：input（输入）/ fill（填写）/ enter（录入）/ type（键入）/ 文本框 / 输入框。
        /// 案例：Step12 "在'Add Configure Template'文本框输入'TestTmp'" 时，
        ///   auditClue 误判 "dropdown closed needs click to expand"，注入 .ant-select 点击，
        ///   但目标 input 在 modal 内，.ant-select 被 modal 拦截 → Timeout 2000ms 失败。
        ///   文本框输入不依赖 dropdown 状态，应跳过此 preamble。
        /// </summary>
        internal static bool IsTextInputAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string a = action.ToLowerInvariant();
            return a.Contains("input") || a.Contains("输入") ||
                   a.Contains("fill") || a.Contains("填写") ||
                   a.Contains("enter") || a.Contains("录入") ||
                   a.Contains("type") || a.Contains("键入") ||
                   a.Contains("文本框") || a.Contains("输入框");
        }

        /// <summary>
        /// Extract meaningful error message from JSON like {"status":"failed","error":"Timeout 30000ms exceeded."}
        /// If not JSON or no error field, return as-is.
        /// </summary>
        private static string ExtractErrorFromJson(string message)
        {
            if (string.IsNullOrEmpty(message) || !message.TrimStart().StartsWith("{")) return message;
            try
            {
                var json = Newtonsoft.Json.Linq.JObject.Parse(message);
                var error = json.GetValue("error")?.ToString();
                return !string.IsNullOrEmpty(error) ? error : message;
            }
            catch
            {
                return message;
            }
        }

        private static string TruncateString(string s, int maxLength)
        {
            if (string.IsNullOrEmpty(s) || s.Length <= maxLength) return s;
            return s.Substring(0, maxLength) + "...(truncated)";
        }

        /// <summary>
        /// P-Appium-ResultContract (Task 4): 从 Appium 裁决合成 execResult 形状的
        /// JObject，让既有 ActualResult / SaveRunResult / 终局裁决装配路径原样复用：
        ///   - passed → status=success；_l1_verify 内放真实 element_found 信号
        ///     （仅 element_id 非空且能取到 selector 信息时；不伪造其它信号）
        ///   - failed → status=failed + error；page_source 落入 BuildStepOutputSnapshot 诊断白名单
        ///   - 截图（成功/失败均有）走 Web 同槽（execResult["img"] → resultImg）
        /// </summary>
        private JObject BuildAppiumExecResult(IntentDirectResult verdict)
        {
            bool passed = string.Equals(verdict.AppiumVerdict, "passed", StringComparison.Ordinal);
            var obj = new JObject { ["status"] = passed ? "success" : "failed" };

            if (!passed && !string.IsNullOrEmpty(verdict.AppiumError))
                obj["error"] = verdict.AppiumError;

            var elementFound = BuildAppiumElementFoundSignal(verdict);
            if (elementFound != null)
                obj["_l1_verify"] = new JObject { ["element_found"] = elementFound };

            /* 与 Web 同槽：SaveRunResult 经 resultImg 消费 execResult["img"]（只放上传后的 URL，
             * base64 落入 ScreenShortUrl 前端无法显示） */
            if (AppiumIntentExecutionResult.IsScreenshotUrl(verdict.AppiumScreenshotUrl))
                obj["img"] = verdict.AppiumScreenshotUrl;

            /* 由 BuildStepOutputSnapshot 白名单并入步骤诊断 */
            if (!string.IsNullOrEmpty(verdict.AppiumPageSource))
                obj["page_source"] = verdict.AppiumPageSource;

            if (string.Equals(verdict.AppiumVerificationMode, "llm_judged", StringComparison.Ordinal))
                obj["verified"] = new JObject
                {
                    ["verified"] = verdict.AppiumReason,
                    ["source"] = verdict.AppiumVerifiedBy,
                    ["verification_mode"] = verdict.AppiumVerificationMode
                };
            else if (verdict.AppiumEvidence != null)
                obj["verified"] = new JObject
                {
                    ["verified"] = verdict.AppiumEvidence.GetValue("text")?.ToString(),
                    ["source"] = verdict.AppiumVerifiedBy,
                    ["url"] = verdict.AppiumEvidence.GetValue("url")?.ToString()
                };
            if (verdict.AppiumActionReceipts != null)
                obj["action_receipts"] = verdict.AppiumActionReceipts.DeepClone();
            if (verdict.AppiumCaseStepResults != null)
                obj["case_step_results"] = verdict.AppiumCaseStepResults.DeepClone();

            return obj;
        }

        /// <summary>
        /// P-Appium-ResultContract (Task 4): 按前端 decodeActualResult.ts 的 appium
        /// 信号契约构造 element_found{by,value}。by/value 取该步 intent 的 selector
        /// （selector.{strategy,value}，回退 target_type + value/label）；element_id
        /// 缺失或取不到 selector 信息时整个信号省略 — 不伪造。
        /// </summary>
        private static JObject BuildAppiumElementFoundSignal(IntentDirectResult verdict)
        {
            if (string.IsNullOrEmpty(verdict.AppiumElementId))
                return null;

            string by = null;
            string value = null;
            try
            {
                var intent = JObject.Parse(verdict.RoutedToolArgs ?? "");
                if (intent.GetValue("selector") is JObject selector)
                {
                    by = selector.GetValue("strategy")?.ToString();
                    value = selector.GetValue("value")?.ToString();
                }
                if (string.IsNullOrEmpty(by))
                    by = intent.GetValue("target_type")?.ToString();
                if (string.IsNullOrEmpty(value))
                    value = intent.GetValue("value")?.ToString()
                        ?? intent.GetValue("label")?.ToString();
            }
            catch
            {
                /* intent JSON 不可解析 → 下方统一省略信号 */
            }

            if (string.IsNullOrEmpty(by) && string.IsNullOrEmpty(value))
                return null;

            var signal = new JObject();
            if (!string.IsNullOrEmpty(by)) signal["by"] = by;
            if (!string.IsNullOrEmpty(value)) signal["value"] = value;
            return signal;
        }

        /// <summary>
        /// 构建 Step 级 OutputSnapshot，合并固定元数据 + execResult 中的诊断字段。
        /// 诊断字段（diag/verified/exploration_trail）由 Python 端 form/page template 回传，
        /// 用于前端 trace 面板展示复杂场景的"清除前/后"对比、探针轨迹等。
        /// </summary>
        private static string BuildStepOutputSnapshot(TestStep step, string resultStatus, string executionSource,
            string routedToolName, string routedToolArgs, JObject execResult)
        {
            var snapshot = new Dictionary<string, object>
            {
                ["stepNo"] = step.StepNo,
                ["action"] = step.Action ?? "",
                ["result"] = resultStatus,
                ["source"] = executionSource ?? "",
                ["mcpTool"] = !string.IsNullOrEmpty(routedToolName) ? routedToolName : (step.McpToolCallName ?? ""),
                ["mcpToolArgs"] = !string.IsNullOrEmpty(routedToolArgs) ? routedToolArgs : (step.McpToolCallInput ?? "")
            };

            if (execResult != null)
            {
                /* 合并 Python 端回传的诊断字段
                 * P-Appium-ResultContract (Task 4): "page_source" 为 App 失败现场
                 * page_source（appium failure_artifacts）的诊断白名单槽位。 */
                foreach (var field in new[] { "diag", "verified", "exploration_trail", "actual_label", "dom_signature", "page_source" })
                {
                    var token = execResult.GetValue(field);
                    if (token != null)
                    {
                        try
                        {
                            snapshot[field] = token.Type == JTokenType.String
                                ? (object)token.ToString()
                                : JsonConvert.DeserializeObject(token.ToString());
                        }
                        catch
                        {
                            snapshot[field] = token.ToString();
                        }
                    }
                }
            }

            return JsonConvert.SerializeObject(snapshot);
        }

        /// <summary>
        /// P-Snapshot: build a JSON string of StepVariables for the verify MCP tool's
        /// step_variables argument. StepVariables is Dictionary&lt;string,string&gt;
        /// (captured values are stored as strings, snapshots are JSON-encoded strings).
        ///
        /// To support verify_runtime's state_changed assertion (which requires
        /// step_N_snapshot to be a dict after JSON parsing, not a string), this
        /// helper re-parses each value as JSON: if the value parses to a JObject/
        /// JArray, it is embedded as a nested structure; otherwise it stays a string.
        ///
        /// Example input:
        ///   {"step_3":"false","step_3_snapshot":"{\"before\":{\"checked\":false},\"after\":{\"checked\":true}}"}
        /// Example output:
        ///   {"step_3":"false","step_3_snapshot":{"before":{"checked":false},"after":{"checked":true}}}
        ///
        /// Returns "{}" when StepVariables is null/empty (prevents null crashes on
        /// the Python side).
        /// </summary>
        private string BuildStepVariablesJsonForVerify()
        {
            // Wave 3 Task 9: delegated to CrossStepStateCoordinator (behavior preserved).
            return CrossStepStateCoordinator.BuildStepVariablesJsonForVerify(_caseContext);
        }

        /// <summary>
        /// P5-PreVerify: 执行前验证 LLM 路由的 Intent 是否与 step.Action 语义匹配。
        ///
        /// 场景：step.Action="Click Groups" 但 LLM 路由成 intent.label="group policy"
        /// → 语义不匹配，执行前就该拒绝，避免点错元素。
        ///
        /// 匹配规则（任一通过即视为匹配）：
        /// 1. step.Action 中的核心名词出现在 intent.label/value 中（或反过来）
        /// 2. intent.label/value 中的核心名词出现在 step.Action 中
        /// 3. step.Action 无明确目标关键词（如纯动词"Click"）→ 放行（无法验证）
        ///
        /// 返回 null 表示匹配通过；返回非空字符串表示不匹配的原因。
        /// </summary>
        private static string VerifyIntentMatchesStepAction(
            Dictionary<string, object> arguments, string stepAction,
            string eadOriginalAlias = null, string eadActualLabel = null)
        {
            if (string.IsNullOrEmpty(stepAction) || arguments == null || arguments.Count == 0)
                return null;

            /* 从 arguments 中提取 intent JSON */
            if (!arguments.TryGetValue("intent", out var intentObj) || intentObj == null)
                return null;
            string intentJson = intentObj.ToString();
            if (string.IsNullOrEmpty(intentJson))
                return null;

            string intentLabel = null;
            string intentValue = null;
            string intentAction = null;
            try
            {
                var intent = JObject.Parse(intentJson);
                intentAction = intent["action"]?.ToString()?.ToLowerInvariant();
                var target = intent["target"];
                if (target != null)
                {
                    var semLocator = target["semantic_locator"];
                    if (semLocator != null)
                    {
                        intentLabel = semLocator["label"]?.ToString();
                        intentValue = target["value"]?.ToString();
                    }
                    /* 也兼容顶层 value */
                    if (string.IsNullOrEmpty(intentValue))
                        intentValue = target["value"]?.ToString();
                }
                /* 顶层 value（fill/select 操作的输入值） */
                if (string.IsNullOrEmpty(intentValue))
                    intentValue = intent["value"]?.ToString();
            }
            catch
            {
                /* intent JSON 解析失败 → 放行（不阻塞执行） */
                return null;
            }

            /* 如果 intent 没有 label 和 value（如 navigate 操作），无法验证 → 放行 */
            if (string.IsNullOrEmpty(intentLabel) && string.IsNullOrEmpty(intentValue))
                return null;

            /* 从 step.Action 提取目标关键词
             * 策略：去掉前导动词（Click/Enter/Fill/Select/Click...），提取剩余的核心名词
             * 示例：
             *   "Click Groups" → "groups"
             *   "Click Group=>New group" → "group", "new group"
             *   "Enter Group Name 'User-user004-g'" → "group name", "user-user004-g"
             *   "Click No members selected, search content = crr-user03" → "no members selected", "crr-user03" */
            var stepKeywords = ExtractStepActionKeywords(stepAction);
            if (stepKeywords == null || stepKeywords.Count == 0)
            {
                /* step.Action 无明确目标关键词 → 放行（无法验证） */
                return null;
            }

            /* 检查 intent.label/value 是否与 step.Action 关键词有交集
             * 匹配条件（任一满足）：
             *   1. step 关键词是 intent.label/value 的子串（或反过来）
             *   2. step 关键词与 intent.label/value 的第一个单词匹配
             *   3. P-Fix-DuplicateLabelValue: 当 label=value（如 "Jobs"/"Jobs"）时，
             *      intentText 会变成 "jobs jobs"，导致 kwLower.Contains(intentText) 失败。
             *      改为对 intent 的 distinct 单词列表做匹配，避免重复词干扰。 */
            var intentWords = new HashSet<string>(
                $"{intentLabel} {intentValue}".Split(new[] { ' ', '_', '-' }, StringSplitOptions.RemoveEmptyEntries)
                    .Select(w => w.ToLowerInvariant()),
                StringComparer.OrdinalIgnoreCase);
            intentWords.RemoveWhere(w => w.Length <= 2);
            string intentText = $"{intentLabel} {intentValue}".Trim().ToLowerInvariant();
            if (string.IsNullOrEmpty(intentText))
                return null;

            foreach (var kw in stepKeywords)
            {
                var kwLower = kw.ToLowerInvariant();
                /* 跳过太短的关键词（<=2 字符），避免误匹配 */
                if (kwLower.Length <= 2)
                    continue;

                /* 子串匹配（双向） */
                if (intentText.Contains(kwLower) || kwLower.Contains(intentText))
                    return null; /* 匹配通过 */

                /* P-Fix-DuplicateLabelValue: intent 的任一 distinct 单词出现在 step 关键词中
                 * 例：step="the Jobs page" intent_label="Jobs" → "jobs" in "the jobs page" → 匹配 */
                var kwWords = kwLower.Split(new[] { ' ', '_', '-' }, StringSplitOptions.RemoveEmptyEntries);
                foreach (var intentWord in intentWords)
                {
                    if (kwWords.Any(w => w == intentWord || w.Contains(intentWord) || intentWord.Contains(w)))
                        return null; /* 匹配通过 */
                }

                /* 第一个单词匹配（处理复数/单数差异，如 "Groups" vs "group"） */
                var kwFirstWord = kwWords[0];
                var intentFirstWord = intentText.Split(new[] { ' ', '_', '-' }, StringSplitOptions.RemoveEmptyEntries)[0];
                if (kwFirstWord.Length > 2 &&
                    (kwFirstWord.Contains(intentFirstWord) || intentFirstWord.Contains(kwFirstWord)))
                    return null; /* 匹配通过 */
            }

            /* P-Fix-EadPreVerify: EAD override 场景下，step.Action 含原始 alias（如 'Today'），
             * 但 intent_value 是 EAD ActualLabel（如 'Now'）。此时 step_keywords=[Today] 与
             * intent_value=[Now] 不匹配会被误判为 mismatch，导致 MCP tool 被拒绝、fallback
             * 到 LLM script 用原始 alias（'Today'）去页面找元素，最终失败（页面上只有 'Now'）。
             * 修复：如果 intent_value/label == eadActualLabel 且 eadOriginalAlias 出现在
             * stepKeywords 中，说明这是合法的 EAD 映射，放行。 */
            if (!string.IsNullOrEmpty(eadActualLabel)
                && (string.Equals(intentValue, eadActualLabel, StringComparison.OrdinalIgnoreCase)
                    || string.Equals(intentLabel, eadActualLabel, StringComparison.OrdinalIgnoreCase)))
            {
                bool aliasInKeywords = !string.IsNullOrEmpty(eadOriginalAlias)
                    && stepKeywords.Any(k => string.Equals(k, eadOriginalAlias, StringComparison.OrdinalIgnoreCase)
                        || k.IndexOf(eadOriginalAlias, StringComparison.OrdinalIgnoreCase) >= 0
                        || eadOriginalAlias.IndexOf(k, StringComparison.OrdinalIgnoreCase) >= 0);
                if (aliasInKeywords)
                    return null; /* EAD override 合法映射，放行 */
            }

            /* 所有关键词都不匹配 → 返回不匹配原因 */
            return $"step_keywords=[{string.Join(",", stepKeywords)}] vs intent_label=[{intentLabel}] intent_value=[{intentValue}]";
        }

        /// <summary>
        /// 从 step.Action 中提取目标关键词（去掉动词后的核心名词）。
        /// 支持多种格式：
        ///   "Click Groups" → ["Groups"]
        ///   "Click Group=>New group" → ["Group", "New group"]
        ///   "Enter Group Name 'User-user004-g'" → ["Group Name", "User-user004-g"]
        ///   "Click No members selected, search content = crr-user03" → ["No members selected", "crr-user03"]
        ///   "Select 'No' from 'Is Resource Expert Talent' dropdown list"
        ///     → ["No", "Is Resource Expert Talent"]  (P-Fix-AllQuotes)
        /// </summary>
        private static List<string> ExtractStepActionKeywords(string stepAction)
        {
            if (string.IsNullOrEmpty(stepAction))
                return null;

            var keywords = new List<string>();
            var action = stepAction.Trim();

            /* 去掉前导动词：Click/Enter/Fill/Select/Choose/Toggle/Navigate/Verify/Wait/Check/Click... */
            // P-Fix-CJKKeywords: 中英文双语动词 — 点击/输入/填写/选择/勾选/切换/导航/验证/等待/检查 等
            var verbs = new[] { "Click ", "Enter ", "Fill ", "Select ", "Choose ", "Toggle ",
                                "Navigate ", "Verify ", "Wait ", "Check ", "Open ", "Close ",
                                "Search ", "Input ", "Type ", "Press ", "Access ", "Go ",
                                "Visit ", "View ", "Load ",
                                "点击 ", "输入 ", "填写 ", "选择 ", "勾选 ", "切换 ",
                                "导航 ", "跳转 ", "验证 ", "等待 ", "检查 ", "打开 ",
                                "关闭 ", "搜索 ", "按下 ", "查看 ", "访问 ", "加载 " };
            var remainder = action;
            foreach (var verb in verbs)
            {
                if (remainder.StartsWith(verb, StringComparison.OrdinalIgnoreCase))
                {
                    remainder = remainder.Substring(verb.Length).Trim();
                    break;
                }
            }

            if (string.IsNullOrEmpty(remainder))
                return keywords;

            /* P-Fix-AllQuotes: 提取全部引号内容（不只第一个）。
             * 旧逻辑只取第一个引号后 Replace 掉所有引号 → Select 'No' from 'Label' 会丢掉 Label，
             * PreVerify 只剩 ["No","from dropdown list"] → 误杀 MCP tool。
             * 示例：'RECRUITMENT->Jobs' 也整段保留，避免 "->" 拆分污染。 */
            var allQuoteMatches = System.Text.RegularExpressions.Regex.Matches(
                remainder, @"['""]([^'""]+)['""]");
            if (allQuoteMatches.Count > 0)
            {
                foreach (System.Text.RegularExpressions.Match m in allQuoteMatches)
                {
                    var quoted = m.Groups[1].Value?.Trim();
                    if (!string.IsNullOrEmpty(quoted) && !keywords.Contains(quoted))
                        keywords.Add(quoted);
                }
                remainder = System.Text.RegularExpressions.Regex.Replace(
                    remainder, @"['""][^'""]*['""]", " ").Trim();
            }

            if (string.IsNullOrEmpty(remainder))
                return keywords;

            /* 处理 "=>" 分隔符（菜单层级）：Click Group=>New group → ["Group", "New group"] */
            var parts = remainder.Split(new[] { "=>", "->", ">", "→" }, StringSplitOptions.RemoveEmptyEntries);
            foreach (var part in parts)
            {
                var trimmed = part.Trim();
                if (string.IsNullOrEmpty(trimmed))
                    continue;

                /* 处理 "search content =" 格式：No members selected, search content = crr-user03 */
                var searchMatch = System.Text.RegularExpressions.Regex.Match(
                    trimmed, @"search\s+content\s*=\s*(\S+)", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
                if (searchMatch.Success)
                {
                    keywords.Add(searchMatch.Groups[1].Value);
                }

                /* 去掉已提取引号和 search content 后的剩余部分作为关键词 */
                var cleaned = System.Text.RegularExpressions.Regex.Replace(
                    trimmed, @"['""].*?['""]", "").Trim();
                cleaned = System.Text.RegularExpressions.Regex.Replace(
                    cleaned, @"search\s+content\s*=\s*\S+", "", System.Text.RegularExpressions.RegexOptions.IgnoreCase).Trim();
                cleaned = cleaned.Trim(new[] { ',', '，', ':', '：', '|', '-' });
                /* 过滤无信息噪声：from / dropdown list / combo box 等 */
                cleaned = System.Text.RegularExpressions.Regex.Replace(
                    cleaned,
                    @"\b(from|in|of|the|a|an|dropdown|list|combo\s*box|combobox)\b",
                    " ",
                    System.Text.RegularExpressions.RegexOptions.IgnoreCase).Trim();
                cleaned = System.Text.RegularExpressions.Regex.Replace(cleaned, @"\s{2,}", " ").Trim();
                if (!string.IsNullOrEmpty(cleaned) && cleaned.Length > 2
                    && !keywords.Contains(cleaned, StringComparer.OrdinalIgnoreCase))
                {
                    keywords.Add(cleaned);
                }
            }

            return keywords;
        }

        /// <summary>
        /// P3: 从 exploration_trail JSON 中提取探针发现的 actualLabel。
        /// 探路策略会在 trail 中记录 actual_label / labelText / cbText 字段，
        /// 表示探针实际在页面上找到的元素标签文本。
        /// 仅当探针明确找到了一个与 LLM label 不同的元素时返回，否则返回 null。
        /// </summary>
        private static string ExtractActualLabelFromTrail(string trailJson)
        {
            if (string.IsNullOrEmpty(trailJson)) return null;
            try
            {
                var trail = JArray.Parse(trailJson);
                foreach (var entry in trail)
                {
                    // 优先取 actual_label 字段（探针明确记录的"实际标签"）
                    string actualLabel = entry["actual_label"]?.ToString();
                    if (!string.IsNullOrEmpty(actualLabel)) return actualLabel;

                    // 兜底取 labelText（js-find-visible 策略记录的 combobox 关联 label）
                    string labelText = entry["labelText"]?.ToString();
                    if (!string.IsNullOrEmpty(labelText)) return labelText;
                }
            }
            catch
            {
                // 解析失败返回 null，不阻断主流程
            }
            return null;
        }

        /// <summary>
        /// Build actionable suggestion from step failure reason and action.
        /// </summary>
        private static string BuildStepSuggestion(string errorMessage, string action)
        {
            if (string.IsNullOrEmpty(errorMessage)) return "Check the step action and generated script";

            // Timeout
            if (errorMessage.Contains("timeout", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("Timeout", StringComparison.OrdinalIgnoreCase))
            {
                var suggestion = "The operation timed out. Possible causes:";
                suggestion += "\n  1. The target element did not appear on the page in time";
                suggestion += "\n  2. The page is still loading or navigating";
                suggestion += "\n  3. The element is inside an iframe or shadow DOM";
                if (!string.IsNullOrEmpty(action))
                    suggestion += $"\n  Step action was: '{action}'";
                suggestion += "\nTry: Increase timeout, add a wait-for-selector before this step, or check if a previous step left the page in an unexpected state.";
                return suggestion;
            }

            // Frontend validation
            if (errorMessage.Contains("Frontend validation failed", StringComparison.OrdinalIgnoreCase))
            {
                var colonIdx = errorMessage.IndexOf(':');
                if (colonIdx > 0)
                {
                    var fieldPart = errorMessage.Substring(0, colonIdx).Trim();
                    var errorPart = errorMessage.Substring(colonIdx + 1).Trim();
                    return $"{fieldPart}: {errorPart}. Use a unique value with {{timestamp}} or {{random}} to avoid duplicates.";
                }
            }

            // Element not found
            if (errorMessage.Contains("not found", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("no element", StringComparison.OrdinalIgnoreCase))
                return "The target element was not found. Verify the page state and locator strategy.";

            // Session lost
            if (errorMessage.Contains("session", StringComparison.OrdinalIgnoreCase) &&
                errorMessage.Contains("not exist", StringComparison.OrdinalIgnoreCase))
                return "Browser session was lost. This may be caused by a page navigation or timeout. Consider re-login.";

            return $"Review the step action '{action}' and check the generated script or MCP tool output";
        }

        /// <summary>
        /// 写入 Step 级别 DebugInfo (异常版本)
        /// </summary>
        private async Task WriteStepDebugInfoAsync(
            string runGuid, long suiteId, long testCaseId,
            int stepNo, Exception exception)
        {
            try
            {
                var entries = new List<DebugInfoEntry>();

                /* 检测基础设施崩溃：MCP Server 不可达 / 连接超时 / 进程终止 */
                if (IsInfrastructureCrash(exception))
                {
                    var crashDetail = BuildCrashDetail(exception);
                    entries.Add(DebugInfoCollector.InfrastructureCrash(
                        crashType: "MCP_SERVER_UNREACHABLE",
                        message: exception.Message,
                        detail: crashDetail,
                        testCaseId: testCaseId,
                        stepNo: stepNo,
                        runGuid: runGuid,
                        suggestion: "MCP Server (port 8002) is unreachable. " +
                                    "Check if the Python process is running. " +
                                    "Restart MCP Server if needed: cd CN_Digital_AITesting_MCPPlaywrightCMP && python main.py"));
                    LogHelper.Error(
                        $"[StepExecutor] Infrastructure crash detected: runGuid={runGuid}, Step{stepNo}, " +
                        $"error={exception.Message}");
                }

                entries.Add(DebugInfoCollector.System(
                    exception,
                    context: $"Step {stepNo} execution threw exception",
                    testCaseId: testCaseId,
                    stepNo: stepNo,
                    suggestion: "Check the exception stack trace for root cause"));

                /* P2-SideEffects: DebugInfo save fire-and-forget (user-invisible) */
                _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, entries, runGuid), "SaveDebugInfo");
            }
            catch (Exception debugEx)
            {
                var innerMsg = debugEx.InnerException?.Message ?? "(no inner)";
                LogHelper.Warn($"[StepExecutor] DebugInfo write failed (exception variant): {debugEx.Message} | Inner: {innerMsg}");
            }
        }

        /// <summary>
        /// 判断异常是否为基础设施崩溃（MCP Server 不可达、连接被拒绝、超时等）。
        /// 这些异常表明 MCP Server 进程可能已崩溃，而非单纯的脚本执行失败。
        /// </summary>
        public static bool IsInfrastructureCrash(Exception ex)
        {
            if (ex == null) return false;
            var msg = ex.Message?.ToLowerInvariant() ?? "";
            /* HttpRequestException: 连接被拒绝、DNS 解析失败 */
            if (ex is System.Net.Http.HttpRequestException) return true;
            /* TaskCanceledException: HTTP 超时（非 CancellationToken 主动取消） */
            if (ex is TaskCanceledException && !msg.Contains("cancel")) return true;
            /* InvalidOperationException from CallMcpToolWithRetry: MCP 重试耗尽 */
            if (ex is InvalidOperationException && msg.Contains("mcp tool")) return true;
            /* 关键词匹配：连接被拒绝、超时、进程已关闭 */
            return msg.Contains("connection refused")
                || msg.Contains("no connection could be made")
                || msg.Contains("target machine actively refused")
                || msg.Contains("transport connection")
                || msg.Contains("browser has been closed")
                || msg.Contains("target page, context or browser has been closed");
        }

        /// <summary>
        /// 构建崩溃详情，包含异常类型、消息、内部异常和堆栈摘要。
        /// </summary>
        private static string BuildCrashDetail(Exception ex)
        {
            var sb = new StringBuilder();
            sb.AppendLine($"Exception Type: {ex.GetType().FullName}");
            sb.AppendLine($"Message: {ex.Message}");
            if (ex.InnerException != null)
            {
                sb.AppendLine($"Inner Exception: {ex.InnerException.GetType().FullName}");
                sb.AppendLine($"Inner Message: {ex.InnerException.Message}");
            }
            if (!string.IsNullOrEmpty(ex.StackTrace))
            {
                var stackLines = ex.StackTrace.Split('\n');
                var topFrames = stackLines.Take(5).Select(l => l.Trim());
                sb.AppendLine("Stack Trace (top 5 frames):");
                foreach (var frame in topFrames)
                    sb.AppendLine($"  {frame}");
            }
            sb.AppendLine($"Timestamp: {DateTime.Now:O}");
            return sb.ToString();
        }

        private async Task<List<TestCaseVariableEntity>> GetVariableContracts(long testCaseId, long suiteId = 0)
        {
            var cacheKey = $"{testCaseId}_{suiteId}";
            if (_variableContractCache.TryGetValue(cacheKey, out var cached))
                return cached;

            var service = new TestCaseVariableService();
            var variables = await service.GetByTestCaseId(testCaseId, suiteId);
            var list = variables ?? new List<TestCaseVariableEntity>();
            _variableContractCache[cacheKey] = list;
            return list;
        }

        private async Task<string> GenerateGenPhaseTestScript(
            string currentScriptBase64, long testCaseId, long suiteId, long environmentId, int stepNo)
        {
            var allVariables = await GetVariableContracts(testCaseId, suiteId);
            if (allVariables == null || allVariables.Count == 0)
            {
                LogHelper.Warn($"[GenPhase] TestCaseId={testCaseId}, StepNo={stepNo}: no variable contracts found, skipping GenPhase");
                return null;
            }

            var variables = allVariables
                .Where(v => v.step_no == null || v.step_no == stepNo)
                .ToList();

            if (variables.Count == 0)
            {
                LogHelper.Warn($"[GenPhase] TestCaseId={testCaseId}, StepNo={stepNo}: no variables matching step_no, allVariables count={allVariables.Count}");
                return null;
            }

            LogHelper.Info($"[GenPhase] TestCaseId={testCaseId}, StepNo={stepNo}: matched {variables.Count} variables, allVariables={allVariables.Count}");

            var currentScript = SecurityHelper.Base64Decoded(currentScriptBase64);
            if (string.IsNullOrEmpty(currentScript))
                return null;

            // Diagnostic: check if currentScript contains variable-related keywords
            foreach (var v in variables.Where(v => !string.IsNullOrEmpty(v.ResolvedValue)))
            {
                string coreVal = v.ResolvedValue.Trim('\'', '"');
                if (!string.IsNullOrEmpty(coreVal))
                {
                    bool found = currentScript.Contains(coreVal);
                    LogHelper.Info($"[GenPhase] Diagnostic: ResolvedValue core=[{coreVal}] in currentScript={found}");
                }
            }

            var (previousGenPhase, previousTestScript) = await GetPreviousRunData(testCaseId, suiteId, environmentId, stepNo);

            LogHelper.Info($"[GenPhase] TestCaseId={testCaseId}, StepNo={stepNo}: previousGenPhase empty={string.IsNullOrEmpty(previousGenPhase)}, previousTestScript empty={string.IsNullOrEmpty(previousTestScript)}");

            string genPhaseScript;
            if (string.IsNullOrEmpty(previousGenPhase))
            {
                genPhaseScript = new GenPhaseProcessor().GenerateGenPhaseTestScript(currentScript, variables);
            }
            else
            {
                genPhaseScript = DiffAndGenerateGenPhase(
                    currentScript, previousGenPhase, previousTestScript, variables);
            }

            if (string.IsNullOrEmpty(genPhaseScript))
            {
                LogHelper.Warn($"[GenPhase] TestCaseId={testCaseId}, StepNo={stepNo}: GenPhase result is empty after processing");
                return null;
            }

            LogHelper.Info($"[GenPhase] TestCaseId={testCaseId}, StepNo={stepNo}: GenPhase generated, length={genPhaseScript.Length}");

            return SecurityHelper.Base64Encoded(genPhaseScript);
        }

        private async Task<(string genPhaseScript, string testScript)> GetPreviousRunData(
            long testCaseId, long suiteId, long environmentId, int stepNo)
        {
            try
            {
                var runResultService = new TestCaseRunResultService();
                /* Spec: genphase-testscript-lifecycle-closure/spec.md
                 * Query by (TestCaseId + SuiteId + EnvironmentId) so that diff only picks up
                 * previous RunResult from the same scope. A single TestCaseId can exist under
                 * multiple (SuiteId, EnvironmentId) scopes; cross-scope diff would use stale
                 * GenPhase_TestScript and produce mismatched results. */
                var param = new TestCaseRunResultListParam
                {
                    TestCaseId = testCaseId,
                    SuiteId = suiteId,
                    EnvironmentId = environmentId
                };
                var result = await runResultService.GetList(param);
                if (result == null || result.Count == 0)
                    return (null, null);

                var stepLabel = $"{stepNo}.";
                var previous = result
                    .Where(r => !string.IsNullOrEmpty(r.TestSteps)
                        && r.TestSteps.TrimStart().StartsWith(stepLabel))
                    .OrderByDescending(r => r.Id)
                    .FirstOrDefault();

                if (previous == null)
                    return (null, null);

                var genPhase = !string.IsNullOrEmpty(previous.GenPhase_TestScript)
                    ? SecurityHelper.Base64Decoded(previous.GenPhase_TestScript)
                    : null;

                var testScript = !string.IsNullOrEmpty(previous.TestScript)
                    ? SecurityHelper.Base64Decoded(previous.TestScript)
                    : null;

                return (genPhase, testScript);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[StepExecutor] GetPreviousRunData failed: testCaseId={testCaseId}, suiteId={suiteId}, environmentId={environmentId}, stepNo={stepNo}, {ex.Message}");
                return (null, null);
            }
        }

        /// <summary>
        /// 读取上一次 run 的 GenPhase_TestScript (base64 形式)，用于 locked 步骤保留原值。
        /// P-Fix-LockPreserveGenPhase: locked 步骤不应重新生成 GenPhase_TestScript，也不应被覆盖为 null。
        /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
        /// 优先用 LogicalRunGuid 查询（按三元组稳定不变），runGuid 为空或反查失败时回退到 TestCaseId 查询。
        /// </summary>
        private async Task<string> GetPreviousGenPhaseTestScriptBase64Async(string runGuid, long testCaseId, int stepNo)
        {
            try
            {
                var runResultService = new TestCaseRunResultService();

                // Spec: Option C — 优先按 LogicalRunGuid 查询
                string logicalRunGuid = null;
                if (!string.IsNullOrEmpty(runGuid))
                {
                    try
                    {
                        var runHistoryBll = new TestCaseRunHistoryEntityBLL();
                        var runHistory = await runHistoryBll.GetEntityByRunGuid(runGuid);
                        logicalRunGuid = runHistory?.Data?.LogicalRunGuid;
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Warn($"[StepExecutor] GetPreviousGenPhaseTestScriptBase64Async: resolve LogicalRunGuid failed, runGuid={runGuid}, {ex.Message}");
                    }
                }

                var param = new TestCaseRunResultListParam
                {
                    TestCaseId = testCaseId
                };
                if (!string.IsNullOrEmpty(logicalRunGuid))
                {
                    param.LogicalRunGuid = logicalRunGuid;
                }
                else
                {
                    // P-Fix-GenPhaseCrossEnvLeak: 没有 LogicalRunGuid 时直接返回 null，
                    // 不再用 TestCaseId 单字段兜底——避免跨环境/跨 Suite 的同 TestCaseId
                    // RunResult 污染本次 locked step 的 GenPhase_TestScript。
                    // 旧数据 migration 后 LogicalRunGuid 已用 NEWID() 回填，RunHistory 也会有值。
                    LogHelper.Warn(
                        $"[StepExecutor] GetPreviousGenPhaseTestScriptBase64Async: logicalRunGuid is empty, " +
                        $"skip query to avoid cross-environment pollution. runGuid={runGuid}, testCaseId={testCaseId}, stepNo={stepNo}");
                    return null;
                }

                var result = await runResultService.GetList(param);
                if (result == null || result.Count == 0)
                    return null;

                var stepLabel = $"{stepNo}.";
                var previous = result
                    .Where(r => !string.IsNullOrEmpty(r.TestSteps)
                        && r.TestSteps.TrimStart().StartsWith(stepLabel)
                        && !string.IsNullOrEmpty(r.GenPhase_TestScript))
                    .OrderByDescending(r => r.Id)
                    .FirstOrDefault();

                return previous?.GenPhase_TestScript;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[StepExecutor] GetPreviousGenPhaseTestScriptBase64Async failed: testCaseId={testCaseId}, stepNo={stepNo}, {ex.Message}");
                return null;
            }
        }

        private string DiffAndGenerateGenPhase(
            string currentScript, string previousGenPhase, string previousTestScript,
            List<TestCaseVariableEntity> variables)
        {
            if (string.IsNullOrEmpty(previousTestScript))
                return previousGenPhase;

            var currentLines = currentScript.Split('\n');
            var prevTestLines = previousTestScript.Split('\n');
            var genPhaseLines = previousGenPhase.Split('\n').ToList();
            var maxLines = Math.Max(currentLines.Length, prevTestLines.Length);

            var changedLineIndices = new HashSet<int>();

            for (int i = 0; i < maxLines; i++)
            {
                var curLine = i < currentLines.Length ? currentLines[i] : "";
                var prevLine = i < prevTestLines.Length ? prevTestLines[i] : "";

                if (curLine != prevLine)
                    changedLineIndices.Add(i);
            }

            if (changedLineIndices.Count == 0)
                return previousGenPhase;

            while (genPhaseLines.Count < currentLines.Length)
                genPhaseLines.Add("");

            var smartReplaceRegexCache = new Dictionary<string, Regex>();

            foreach (int lineIdx in changedLineIndices)
            {
                if (lineIdx >= genPhaseLines.Count)
                    continue;

                var genPhaseLine = genPhaseLines[lineIdx];
                var curRawLine = lineIdx < currentLines.Length ? currentLines[lineIdx] : "";

                bool hasAnyPlaceholder = variables.Any(v =>
                    !string.IsNullOrEmpty(v.UserVarName) &&
                    genPhaseLine.Contains($"{{{v.UserVarName}}}"));

                if (hasAnyPlaceholder && genPhaseLine == curRawLine)
                    continue;

                if (hasAnyPlaceholder)
                {
                    genPhaseLine = curRawLine;
                }

                if (string.IsNullOrWhiteSpace(genPhaseLine) && !string.IsNullOrWhiteSpace(curRawLine))
                {
                    genPhaseLine = curRawLine;
                }

                foreach (var variable in variables.Where(v => !string.IsNullOrEmpty(v.OriginalValue)))
                {
                    string placeholder = $"{{{variable.UserVarName}}}";
                    if (genPhaseLine.Contains(placeholder))
                        continue;

                    genPhaseLine = VariableReplacementHelper.SmartReplaceWithCache(
                        genPhaseLine, variable.OriginalValue, placeholder, smartReplaceRegexCache);

                    if (!genPhaseLine.Contains(placeholder) && !string.IsNullOrEmpty(variable.ResolvedValue))
                    {
                        genPhaseLine = VariableReplacementHelper.SmartReplaceWithCache(
                            genPhaseLine, variable.ResolvedValue, placeholder, smartReplaceRegexCache);
                    }
                }

                genPhaseLines[lineIdx] = genPhaseLine;
            }

            var result = string.Join("\n", genPhaseLines);

            var builtinManager = BuiltinVariableManager.Instance;
            var strategy = new CompositeReverseResolutionStrategy(builtinManager);
            result = strategy.ReverseBuiltinVariables(result, variables, null, useStepScoping: false);

            return result;
        }

        /// <summary>
        /// P-Fix-RevertToBatchLock (2026-07-20): RunAutoLockFireAndForgetAsync removed.
        /// Per-step auto-lock (2026-07-16) caused SQL connection pool starvation.
        /// Replaced by ClosedLoopService.FinalizeAsync → AutoLockPassedStepsAsync (batch lock).
        /// See ClosedLoopService.cs L247-276 for the new call site.
        /// </summary>

        /// <summary>
        /// Phase 3 Task 14: Auto-invoke View AI Analysis on step failure.
        /// Calls FailureAnalysisBLL.GetAiSuggestionAsync to obtain AI diagnosis, writes the
        /// suggestion to DebugInfoEntity (Category=AutoHeal), and marks the step for
        /// semantic_extender / locator_extender based on suggestion content.
        ///
        /// Marked internal for testability (InternalsVisibleTo YiSha.BusinessTest).
        /// Tests inject a mocked FailureAnalysisBLL (GetAiSuggestionAsync is virtual) and a
        /// mocked DebugInfoBLL (SaveDebugInfoAsync is virtual), then call this method directly
        /// to verify the AutoHeal DebugInfo entry and extender markers.
        ///
        /// Spec: harness-business-driven-pipeline Phase 3 Task 14.1-14.4
        /// </summary>
        /// <param name="testCaseId">Test case id for GetAiSuggestionAsync + DebugInfo entry</param>
        /// <param name="suiteId">Suite id for GetAiSuggestionAsync + SaveDebugInfoAsync</param>
        /// <param name="stepNo">Failed step number for DebugInfo entry + logging</param>
        /// <param name="stepExpectation">Step expectation (written to DebugInfo ExpectedValue)</param>
        /// <param name="scriptError">Step execution error (written to DebugInfo ActualValue)</param>
        /// <param name="runGuid">Run guid for SaveDebugInfoAsync + logging</param>
        internal async Task InvokeAutoAiSuggestionAsync(
            long testCaseId, long suiteId, int stepNo,
            string stepExpectation, string scriptError, string runGuid)
        {
            try
            {
                /* SubTask 14.1: invoke FailureAnalysisBLL.GetAiSuggestionAsync(testCaseId, suiteId) */
                var aiResult = await _failureAnalysisBll.GetAiSuggestionAsync(testCaseId, suiteId);
                if (aiResult?.Data == null)
                {
                    LogHelper.Info(
                        $"[AutoAiSuggestion] No AI suggestion available for TestCaseId={testCaseId}, SuiteId={suiteId}, Step{stepNo}, runGuid={runGuid} (Tag={aiResult?.Tag}, Msg={TruncateString(aiResult?.Message, 120)})");
                    return;
                }

                string whatFailed = aiResult.Data.WhatFailed ?? "";
                string whyItFailed = aiResult.Data.WhyItFailed ?? "";
                /* Prefer QuickFix (actionable), then WhyItFailed (causal chain),
                 * then legacy AiSuggestion/IssueSummary fields for backward compat */
                string suggestionText = aiResult.Data.QuickFix
                    ?? whyItFailed
                    ?? aiResult.Data.AiSuggestion
                    ?? aiResult.Data.IssueSummary
                    ?? "";

                /* SubTask 14.2: write ai_suggestion to DebugInfoEntity (Category=AutoHeal) */
                var aiEntry = new DebugInfoEntry
                {
                    Timestamp = DateTime.Now.ToString("O"),
                    TestCaseId = testCaseId,
                    StepNo = stepNo,
                    Category = "AutoHeal",
                    Severity = 0, /* Info — AI suggestion is diagnostic, not an error */
                    Message = $"[AutoAiSuggestion] Step{stepNo}: {TruncateString(suggestionText, 500)}",
                    Detail = $"WhatFailed: {TruncateString(whatFailed, 1000)}" +
                        $"\nWhyItFailed: {TruncateString(whyItFailed, 1000)}" +
                        $"\nSuggestion: {TruncateString(suggestionText, 2000)}",
                    ExpectedValue = stepExpectation,
                    ActualValue = TruncateString(scriptError, 500),
                    Suggestion = TruncateString(suggestionText, 2000)
                };

                /* SubTask 14.3: suggestion contains "re-record" → mark step for semantic_extender */
                if (suggestionText.IndexOf("re-record", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    LogHelper.Info(
                        $"[AutoAiSuggestion] Step{stepNo} marked for semantic_extender (suggestion contains 're-record'), runGuid={runGuid}");
                    aiEntry.ProviderTestCaseName = "semantic_extender";
                }
                /* SubTask 14.4: suggestion contains "locator" → mark step for locator_extender */
                else if (suggestionText.IndexOf("locator", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    LogHelper.Info(
                        $"[AutoAiSuggestion] Step{stepNo} marked for locator_extender (suggestion contains 'locator'), runGuid={runGuid}");
                    aiEntry.ProviderTestCaseName = "locator_extender";
                }

                await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> { aiEntry }, runGuid);
                LogHelper.Info(
                    $"[AutoAiSuggestion] AI suggestion written to DebugInfo for TestCaseId={testCaseId}, SuiteId={suiteId}, Step{stepNo}, runGuid={runGuid}");
            }
            catch (Exception aiEx)
            {
                /* AI suggestion failure must NOT block the main failure flow */
                LogHelper.Warn(
                    $"[AutoAiSuggestion] Failed to invoke GetAiSuggestionAsync for TestCaseId={testCaseId}, SuiteId={suiteId}, Step{stepNo}, runGuid={runGuid}: {aiEx.Message}");
            }
        }

        /// <summary>
        /// P2-SideEffects: Fire-and-forget wrapper for user-invisible side effects (trace/debug writes).
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P2.
        ///
        /// Rationale: removes 11 blocking DB writes from main step path (saves 3-6s/step).
        /// Trace/debug writes are user-invisible — they appear in DB logs but not in UI step results.
        /// All errors are caught and logged as WARN — never propagate to caller.
        ///
        /// Usage:
        ///   _ = FireAndForgetAsync(() => _executionTraceBll.WriteTraceAsync(...), "WriteTrace");
        ///   _ = FireAndForgetAsync(() => WriteStepDebugInfoAsync(...), "WriteStepDebugInfo");
        ///   _ = FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(...), "SaveDebugInfo");
        ///
        /// Why not a BackgroundTaskQueue: spec explicitly forbids it (no ordering requirement,
        /// no backpressure needed). Plain Task.Run with try/catch is sufficient.
        ///
        /// Marked internal for testability (InternalsVisibleTo YiSha.BusinessTest).
        /// Tests can await the returned Task to verify background work completes.
        /// </summary>
        /// <param name="asyncAction">Async factory producing the side effect (e.g., trace write)</param>
        /// <param name="operationName">Operation name for log message (e.g., "WriteTrace")</param>
        /// <returns>
        /// Task that completes when background work finishes. Caller discards via `_ = ...`
        /// in production. Tests can await to verify completion.
        /// </returns>
        internal Task FireAndForgetAsync(Func<Task> asyncAction, string operationName)
        {
            if (asyncAction == null) return Task.CompletedTask;
            return Task.Run(async () =>
            {
                try { await asyncAction(); }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[FireAndForget] {operationName} background failed: {ex.Message}");
                }
            });
        }
    }
}
