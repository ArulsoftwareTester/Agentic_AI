using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// CapabilityGap — 能力缺口记录。
    /// 当 LLM 生成 intent 的 (context, action) 在 ActionCodegen 路由表中无注册 builder 时，
    /// MCP 端 fire-and-forget 上报一条记录到此表。
    /// 开发者可批量查询后一次性补全缺失的 action 实现。
    /// 创 建：CapabilityGapDetector P2
    /// 日 期：2026-07-02
    ///
    /// 步步沉淀概念映射：
    /// 本表负责：能力缺口记录（不会的能力），GapType=1 NoBuilder / 2 BuilderFailure / 3 RecordingDiscovered。
    /// 与 CapabilityLearned（学会的）形成闭环：Gap 是待解决问题清单，Learned 是已掌握能力清单。
    /// 例子：(flow, table, toggle, checkbox) 无 builder → GapType=1 NoBuilder，
    ///       开发者补全后 → Status=resolved，并沉淀到 CapabilityLearned。
    /// </summary>
    [Table("CapabilityGapEntity")]
    public class CapabilityGapEntity : BaseExtensionEntity
    {
        /// <summary>项目标识（"flow" / "wcx" / "intune" / "oneforma"）</summary>
        [MaxLength(64)]
        public string Project { get; set; }

        /// <summary>执行上下文（如 "flow_table" / "oneforma_page" / "intune_form"）</summary>
        [MaxLength(64)]
        public string Context { get; set; }

        /// <summary>LLM 请求的 action 名（如 "toggle" / "upload" / "drag"）</summary>
        [MaxLength(64)]
        public string Action { get; set; }

        /// <summary>target.type（如 "checkbox" / "file" / "row"）</summary>
        [MaxLength(64)]
        public string TargetType { get; set; }

        /// <summary>批次运行 ID（关联 BatchRunEntity）</summary>
        [MaxLength(64)]
        public string RunGuid { get; set; }

        /// <summary>intent 片段（前 256 字符，用于诊断）</summary>
        [MaxLength(256)]
        public string IntentSnippet { get; set; }

        /// <summary>该 (Project, Context, Action) 累计出现次数（upsert 累加）</summary>
        public int OccurrenceCount { get; set; }

        /// <summary>首次发现时间</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? FirstSeen { get; set; }

        /// <summary>最近一次发现时间</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? LastSeen { get; set; }

        /// <summary>状态：open（未处理）/ resolved（已修复）</summary>
        [MaxLength(16)]
        public string Status { get; set; }

        /// <summary>
        /// P3-BuilderFailure / StepwiseSedimentation: 缺口类型。
        /// 1 = NoBuilder（无 builder 注册）
        /// 2 = BuilderFailure（builder 存在但执行失败）
        /// 3 = RecordingDiscovered（录制时主动发现，Spec: stepwise-sedimentation/spec.md §3.2）
        /// 4 = CoverageGap（覆盖率缺口）
        /// 5 = FailureClassification（失败分类）
        /// 6 = OntologyGap（本体缺口）
        /// 7 = DryRunFailure（dry run 失败）
        /// 8 = LlmFallbackEligible（step 被 llm_fallback_eligible=true 标记，等待 runtime LLM fallback。Spec: llm-fallback-classifier-rule-resync Task 6）
        /// 默认 1 保持向后兼容（旧记录无此字段视为 NoBuilder）。
        /// </summary>
        public int GapType { get; set; } = 1;

        /// <summary>P3-BuilderFailure: 错误模式签名（如 "AntDesign table not visible"），用于聚合同类失败</summary>
        [MaxLength(256)]
        public string ErrorPattern { get; set; }

        /// <summary>P3-BuilderFailure: 关联的 RootCauseCode（如 TIMEOUT/STRICT_MODE），来自 executor 推断</summary>
        [MaxLength(64)]
        public string RootCauseCode { get; set; }

        /// <summary>
        /// P8-DiagRich: 失败时 LLM 生成的脚本内容（前 2000 字符）。
        /// 用途：直接看脚本哪里错（如 wait_for_load_state("load") 在 SPA 超时），
        /// 指导 template 选择器修正或 builder 重写。
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string FailedScript { get; set; }

        /// <summary>
        /// P8-DiagRich: 失败时的页面 URL（前 512 字符）。
        /// 用途：知道在哪个页面失败（如 /dashboardPage），辅助定位问题区域。
        /// </summary>
        [MaxLength(512)]
        public string PageUrl { get; set; }

        /// <summary>
        /// P8-DiagRich: 失败时的 DOM 结构化摘要（前 2000 字符）。
        /// 内容：audit-dom 抓取的 menu_items/buttons/inputs/table_headers/dropdown_labels 摘要，
        /// 如 "menus=[] buttons=[] inputs=[] tables=0 selects=0"。
        /// 用途：知道页面上有什么控件（如 OneForma 用 ofmain-* 而非 el-menu），
        /// 指导选择器扩展或 template 适配。
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string DomSummary { get; set; }

        /// <summary>
        /// P9-CascadeDetect: 是否为级联失败（前序步骤假成功导致本步骤在错误页面/状态失败）。
        /// true=级联失败（不喂给 LLM 重试，不计入统计聚合，但保留供分析）。
        /// false=独立失败（真实根因，正常聚合统计）。
        /// 检测条件：Step N 失败时，回查 Step N-1 的 nav_transition，
        ///   若 N-1 是 click button 且 URL 未变（isNoNavigationWarning）→ N 标记 cascaded。
        /// </summary>
        public bool IsCascadedFailure { get; set; } = false;

        /// <summary>
        /// P9-RootStepTrace: 真正根因步骤号。
        /// 当 IsCascadedFailure=true 时，RootStepNo 指向触发级联的步骤（即 N-1 假成功的那步）。
        /// 当 IsCascadedFailure=false 时，RootStepNo=本步骤号。
        /// 用途：统计只计 root step，避免污染；前端展示根因链路。
        /// </summary>
        public int? RootStepNo { get; set; }

        /// <summary>
        /// P9-CascadeDetect: 本步骤号（用于级联回溯）。
        /// 即使是级联失败也记录本步骤号，便于追踪链路。
        /// </summary>
        public int? StepNo { get; set; }

        /// <summary>
        /// P-TodoCollector: AI/规则生成的修复建议文本。
        /// 来源：
        ///   - GapType 1-3 (NoBuilder/BuilderFailure/RecordingDiscovered):
        ///     空（由开发者判断）
        ///   - GapType 4 (CoverageGap): "Add test cases for page '{page}' —
        ///     current coverage {component}%/{scenario}%"
        ///   - GapType 5 (FailureClassification): 来自 failure_classification_report.json
        ///     的 suggested_action 字段（如 "Inspect *.py.tpl templates..."）
        ///   - GapType 6 (OntologyGap): "Entity '{entity}' has no page in runtime
        ///     census" 等
        ///   - GapType 7 (DryRunFailure): 空（由 dry_run_report.json.failures 提供）
        /// 用途：前端 Action Items 卡片显示，指导开发者用 Trae/Cursor 修复。
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string SuggestedFix { get; set; }

        /// <summary>
        /// P-ResolvedTracking: Who resolved this gap?
        ///   "auto"   — harness pipeline auto-resolved (case passed, error did not recur)
        ///   "manual" — user clicked "Mark as Done" in ActionItems UI
        ///   "ai"     — AI coding assistant fixed + called resolve API
        /// Null when Status=open. Set when Status transitions to "resolved".
        /// </summary>
        [MaxLength(16)]
        public string ResolvedBy { get; set; }

        /// <summary>
        /// P-ResolvedTracking: When was this gap resolved?
        /// Set to current UTC time when Status transitions to "resolved".
        /// </summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? ResolvedAt { get; set; }

        /// <summary>
        /// P-ResolvedTracking: RunGuid of the run that resolved this gap.
        /// For auto-resolved: the successful run's RunGuid.
        /// For manual/ai: the RunGuid of the run in progress when user/AI resolved it (or null).
        /// Used by frontend to filter "resolved in this run" vs "resolved in previous runs".
        /// </summary>
        [MaxLength(64)]
        public string ResolvedRunGuid { get; set; }
    }
}
