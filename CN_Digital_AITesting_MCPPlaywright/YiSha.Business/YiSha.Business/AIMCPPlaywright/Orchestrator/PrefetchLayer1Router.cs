using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Layer1 预取路由器 — IntentHint 直接预构造（Task 3: 移除 LLM 调用）
    ///
    /// Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 3
    ///
    /// 设计变更（Task 3）：
    ///   旧设计 — Layer1 通过 LLM Function Calling 提前为下一步路由（2s 超时）。
    ///           问题：LLM 路由本身耗时 2-6s 超过 2s 超时；LLM 配额耗尽时仍需等待。
    ///   新设计 — Layer1 直接读 caller 传入的 IntentHint JSON，包装为 MCP args
    ///           （{ "intent": hintJson }），ToolName 固定为 STRUCTURED_INTENT_TOOL。
    ///           不调 LLM，即时返回（100ms 超时足够）。
    ///
    /// 复用 Task 2 的 IntentHint JSON 构造逻辑：
    ///   - Caller (OrchestratorStepExecutor) 通过 GetIntentHintJson(nextStep) 构建 hintJson
    ///   - 9 个 Inject*FromHint 函数在消费时由 OrchestratorStepExecutor 应用
    ///     （与 Task 2 的 ExecuteViaIntentHintDirectAsync 一致）
    ///   - 本类只负责包装 + 必填字段校验，不重复 Inject 逻辑
    ///
    /// 4 层纵深防御 - 层级 1（架构层 DI 隔离）保留：
    ///   本类只注入 IToolDefinitionProvider（窄接口），不注入 OrchestratorMcpService，
    ///   物理上无法调用任何碰 browser session 的方法。
    ///
    /// 性能收益（Task 3 后）：
    ///   - Layer1 即时返回（< 1ms），不再受 LLM 路由 2-6s 延迟影响
    ///   - 不消耗 LLM 配额（每 case 省 5-10 次 LLM 调用）
    ///   - 命中率从 33%（LLM 超时 miss）提升到接近 100%（IntentHint 完整即命中）
    ///
    /// 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md
    /// </summary>
    internal class PrefetchLayer1Router
    {
        private readonly OrchestratorOpenAiService _openAiService;
        private readonly IToolDefinitionProvider _toolDefProvider;

        /// <summary>
        /// 构造函数 — 接收 LLM 服务 + 工具定义提供者
        ///
        /// Task 3 后 _openAiService 和 _toolDefProvider 不再被 RouteAsync 使用，
        /// 但保留构造签名以维持向后兼容（现有 DI 注册和单元测试不破坏）。
        /// 架构层 DI 隔离防御仍由 IToolDefinitionProvider 窄接口提供。
        /// </summary>
        /// <param name="openAiService">OpenAI 服务（Task 3 后不再使用，保留以维持兼容）</param>
        /// <param name="toolDefProvider">
        /// 工具定义提供者（窄接口，Task 3 后不再使用，保留以维持兼容）
        /// </param>
        public PrefetchLayer1Router(
            OrchestratorOpenAiService openAiService,
            IToolDefinitionProvider toolDefProvider)
        {
            _openAiService = openAiService
                ?? throw new ArgumentNullException(nameof(openAiService));
            _toolDefProvider = toolDefProvider
                ?? throw new ArgumentNullException(nameof(toolDefProvider));
        }

        /// <summary>
        /// Layer1 预取 — IntentHint 直接预构造（Task 3: 不调 LLM）
        ///
        /// 输入：nextStep（下一步）+ intentHintJson（caller 预构建的 IntentHint JSON）
        /// 输出：PrefetchLayer1Result（toolName + toolArgs，IsHit=true 表示命中）
        ///
        /// 关键设计（Task 3）：
        ///   - 不调 LLM Function Calling，直接用 IntentHint JSON 包装为 MCP args
        ///   - ToolName 固定为 STRUCTURED_INTENT_TOOL（与 Task 2 一致）
        ///   - 必填字段校验：action / target_type / context / label 任一为空 → miss
        ///   - 消费时由 OrchestratorStepExecutor 应用 9 个 Inject*FromHint 函数
        ///   - 100% 不碰 browser session（架构层保证）
        ///
        /// 异常路径：
        ///   - OperationCanceledException：Step N 失败取消，正常返回 IsHit=false
        ///   - 其他异常：记录日志，返回 IsHit=false（降级到正常生成）
        /// </summary>
        public async Task<PrefetchLayer1Result> RouteAsync(
            string stepAction,
            int nextStepNo,
            string caseContextJson = null,
            string intentHintJson = null,
            string semanticMemoryJson = null,
            CancellationToken ct = default)
        {
            var stepLabel = $"Step{nextStepNo}";

            try
            {
                /* Task 3: 提前检查取消状态 — Step N 失败取消时正常返回 miss，
                 * 不抛异常（与旧 LLM 路径捕获 OperationCanceledException 行为一致）。
                 * 新实现不调 LLM/网络 I/O，不会自然抛 OperationCanceledException，
                 * 必须显式检查 ct.IsCancellationRequested。 */
                if (ct.IsCancellationRequested)
                {
                    LogHelper.Info(
                        $"[PrefetchLayer1-IntentDirect] {stepLabel}: CANCELED (Step N failed)");
                    return new PrefetchLayer1Result { StepNo = nextStepNo, IsHit = false };
                }

                /* Task 3: IntentHint 缺失 → miss（让主流程走 LLM） */
                if (string.IsNullOrEmpty(intentHintJson))
                {
                    LogHelper.Info(
                        $"[PrefetchLayer1-IntentDirect] {stepLabel}: MISS (no IntentHint JSON)");
                    return new PrefetchLayer1Result { StepNo = nextStepNo, IsHit = false };
                }

                /* 必填字段校验：action / target_type / context / label 都必须非空
                 * （与 Task 2 ExecuteViaIntentHintDirectAsync 的 gate 一致）
                 * 任一字段缺失 → miss（让主流程走 LLM 兜底） */
                if (!HasRequiredIntentFields(intentHintJson))
                {
                    LogHelper.Info(
                        $"[PrefetchLayer1-IntentDirect] {stepLabel}: MISS (missing required fields)");
                    return new PrefetchLayer1Result { StepNo = nextStepNo, IsHit = false };
                }

                /* 构建 MCP args — 与 Task 2 ExecuteViaIntentHintDirectAsync L1724-L1727 一致。
                 * 9 个 Inject*FromHint 函数由消费方（OrchestratorStepExecutor）应用，
                 * 本类只负责包装，不重复 Inject 逻辑。 */
                var args = new Dictionary<string, object>
                {
                    { "intent", intentHintJson }
                };

                LogHelper.Info(
                    $"[PrefetchLayer1-IntentDirect] {stepLabel}: preconstructed IntentHint JSON for next step");

                return new PrefetchLayer1Result
                {
                    StepNo = nextStepNo,
                    ToolName = OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    ToolArgs = args,
                    IsHit = true
                };
            }
            catch (OperationCanceledException)
            {
                /* Step N 失败取消，正常返回 miss */
                LogHelper.Info(
                    $"[PrefetchLayer1-IntentDirect] {stepLabel}: CANCELED (Step N failed)");
                return new PrefetchLayer1Result { StepNo = nextStepNo, IsHit = false };
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[PrefetchLayer1-IntentDirect] {stepLabel}: EXCEPTION {ex.Message}");
                return new PrefetchLayer1Result { StepNo = nextStepNo, IsHit = false };
            }
        }

        /// <summary>
        /// 校验 IntentHint JSON 是否包含全部必填字段
        /// （action / target_type / context / label 都必须非空）。
        ///
        /// 与 Task 2 ExecuteViaIntentHintDirectAsync L1699-L1702 的 gate 一致。
        /// </summary>
        private static bool HasRequiredIntentFields(string intentHintJson)
        {
            try
            {
                var intent = JObject.Parse(intentHintJson);
                return !string.IsNullOrEmpty(intent.Value<string>("action"))
                    && !string.IsNullOrEmpty(intent.Value<string>("target_type"))
                    && !string.IsNullOrEmpty(intent.Value<string>("context"))
                    && !string.IsNullOrEmpty(intent.Value<string>("label"));
            }
            catch
            {
                /* JSON 解析失败 → 视为字段不完整 */
                return false;
            }
        }
    }
}
