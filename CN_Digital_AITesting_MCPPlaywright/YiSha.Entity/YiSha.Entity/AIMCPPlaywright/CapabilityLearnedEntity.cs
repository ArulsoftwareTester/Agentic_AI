using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// CapabilityLearned — 能力沉淀记录（"系统学会了什么"）。
    /// 与 CapabilityGap 表对应：Learned = 已解决的能力，Gap = 待解决的缺口。
    /// 录制时写入（Source=recording），执行时 fast-path 查询命中后 HitCount++ / Confidence 提升。
    /// 创 建：StepwiseSedimentation Task 1
    /// 日 期：2026-07-08
    /// Spec: stepwise-sedimentation/spec.md §3.1
    ///
    /// 步步沉淀概念映射：
    /// 本表负责：能力沉淀（学会的能力），与 CapabilityGap（不会的）形成闭环。
    /// 记录 (Project, Context, Action, TargetType) → Selector 的映射，录制时积累，
    /// 执行时 fast-path 命中后跳过 LLM 重生成，Confidence 随成功次数提升。
    /// 例子：(oneforma, form, fill, input) → ".el-form .el-input__inner"（Confidence=0.85, HitCount=3）
    /// </summary>
    [Table("CapabilityLearnedEntity")]
    public class CapabilityLearnedEntity : BaseExtensionEntity
    {
        /// <summary>项目标识（"flow" / "oneforma" / "ups"）</summary>
        [MaxLength(64)]
        public string Project { get; set; }

        /// <summary>执行上下文（如 "form" / "table" / "page" / "modal"）</summary>
        [MaxLength(64)]
        public string Context { get; set; }

        /// <summary>操作类型（如 "fill" / "click" / "select" / "navigate"）</summary>
        [MaxLength(64)]
        public string Action { get; set; }

        /// <summary>目标元素类型（如 "input" / "button" / "checkbox" / "menu_item"）</summary>
        [MaxLength(64)]
        public string TargetType { get; set; }

        /// <summary>实际 selector（如 ".el-button.login-btn"）</summary>
        [MaxLength(512)]
        public string Selector { get; set; }

        /// <summary>
        /// md5(selector)[:8]，用于唯一索引（防线 3）。
        /// 唯一索引：Project + Context + Action + TargetType + SelectorHash
        /// Spec: stepwise-sedimentation/spec.md §7.3
        /// </summary>
        [MaxLength(16)]
        public string SelectorHash { get; set; }

        /// <summary>IntentHint JSON（完整，含 semantic_locator）</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string IntentHintJson { get; set; }

        /// <summary>元素特征 JSON（tag/id/class/text/aria-label）</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string ElementFeatures { get; set; }

        /// <summary>
        /// Template 片段建议（P1，可选）。
        /// 录制时发现新操作类型（无 builder）→ 生成 template 片段建议，供开发者参考。
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string TemplateSnippet { get; set; }

        /// <summary>
        /// 置信度：0.7（录制初始）→ 0.85（执行成功 1 次）→ 1.0（执行成功 3 次，上限）
        /// → 0.4（执行失败 1 次）→ &lt; 0.3 标记 stale（不再用于 fast-path）
        /// </summary>
        public decimal Confidence { get; set; }

        /// <summary>能力来源：recording / probe / manual / execution</summary>
        [MaxLength(32)]
        public string Source { get; set; }

        /// <summary>被执行 fast-path 命中的次数（执行成功后 ++）</summary>
        public int HitCount { get; set; }

        /// <summary>
        /// 录制时重复发现的次数（防线 3 upsert 累加）。
        /// 同一元素被多次录制时，唯一索引冲突 → OccurrenceCount++ + LastUsedAt 更新。
        /// </summary>
        public int OccurrenceCount { get; set; }

        /// <summary>最后一次被命中的时间（录制也算一次使用）</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? LastUsedAt { get; set; }

        /// <summary>状态：active（可用）/ stale（执行失败后降级，不再用于 fast-path）</summary>
        [MaxLength(16)]
        public string Status { get; set; }

        /// <summary>
        /// P5 (v6 Spec): Template hash — SHA-256 of shared_ui_helpers.py.tpl + all
        /// loaded project templates at MCP startup (truncated to first 64 hex chars).
        ///
        /// Purpose: kill "developer A edits template, developer B's case fails on
        /// FastPath hit" interference. When template content changes, the hash
        /// changes, so existing CapabilityLearned records (with old hash) no longer
        /// match the FastPath query — they're treated as MISS and fall through to
        /// LLM routing, then re-sedimented with the new hash on success.
        ///
        /// Match semantics (see CapabilityLearnedService.QueryAsync):
        ///   - stored.TemplateHash == current.TemplateHash → match (same template version)
        ///   - stored.TemplateHash == "" or null → match (wildcard, backward compat
        ///     for pre-P5 records — they always hit once, then get re-sedimented
        ///     with the new hash on success)
        ///   - stored.TemplateHash != current.TemplateHash → MISS (template changed)
        ///
        /// Nullable for backward compat: existing 54 records are backfilled to ""
        /// by the EF migration, so they match as wildcards until next re-sediment.
        ///
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
        /// </summary>
        [MaxLength(64)]
        public string TemplateHash { get; set; }
    }
}
