using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    public class BaseTestCaseRunResultEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        public string RunGuid { get; set; }
        /// <summary>
        /// 逻辑运行标识：与 RunHistory.LogicalRunGuid 同值，按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变。
        /// 前端查询、locked step GenPhase 保留等"用例身份"场景使用此字段。
        /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
        /// </summary>
        [MaxLength(50)]
        public string LogicalRunGuid { get; set; }
        public string Scheme { get; set; }
        public string TestCase { get; set; }
        public string Certificate { get; set; }
        public string TestSteps { get; set; }
        public string ExpectResult { get; set; }
        public string TestScript { get; set; }
        public string ActualResult { get; set; }
        /// <summary>
        /// MCP工具调用的工具名称
        /// </summary>
        public string MCPToolCallName { get; set; }
        /// <summary>
        /// MCP工具入参JSON字符串
        /// </summary>
        public string MCPToolCallInput { get; set; }
        /// <summary>
        /// 0:不使用MCP工具调用 1:使用MCP工具调用
        /// </summary>
        public int UseMCPToolCall { get; set; }
        public string DomeFileUrl { get; set; }
        public string ScreenShortUrl { get; set; }
        /// <summary>
        /// 生成阶段的测试脚本（包含用户变量名）
        /// </summary>
        public string GenPhase_TestScript { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
        /// <summary>
        /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 2 SubTask 2.4)
        ///
        /// DiagnosticReport JSON — written by DiagnosticWorker after a case enters
        /// FailedDiagnosticPending status. Stores the 3-segment structured diagnosis
        /// produced by FailureAnalysisBLL.GetAiSuggestionAsync (the same data shown
        /// in the "View AI Analysis" modal).
        ///
        /// JSON shape:
        ///   {
        ///     "what_failed":   "[Step N] [Category] Detail\n...",
        ///     "why_it_failed": "I found the problem — Step N failed: <actual_value>",
        ///     "quick_fix":     "- Step N: <Suggestion>",
        ///     "timeline":      [...],
        ///     "dom_audit_summary": "...",
        ///     "diagnosed_at":  "2026-08-13T14:30:00Z",
        ///     "source":        "rule" | "llm",
        ///     "confidence":    0.0
        ///   }
        ///
        /// NULL = case has not entered diagnostic flow (success path or pending).
        /// Non-NULL = diagnostic worker has processed this case (status should be
        /// FailedDiagnosticReady). Frontend parses this JSON to render the
        /// diagnostic report modal.
        ///
        /// Stored on TestCaseRunResultEntity (per-step granularity would be over-
        /// engineered — the report is per-case-execution, not per-step). One case
        /// run = one DiagnosticReport. Re-runs overwrite this field with the new
        /// diagnosis (caller's responsibility to clear via the rerun flow).
        /// </summary>
        public string DiagnosticReport { get; set; }
    }
}