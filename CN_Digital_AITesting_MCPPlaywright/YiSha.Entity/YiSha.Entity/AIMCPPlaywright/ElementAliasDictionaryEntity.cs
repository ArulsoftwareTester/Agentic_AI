using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// 元素别名字典 (EAD) — 存储测试人员输入的术语与实际 UI 标签的映射关系。
    /// 用于 auto-healing：当 LLM 路由的 label 与实际页面 label 不一致时，通过本表硬覆盖。
    /// 创 建：auto-healing
    /// 日 期：2026-06-23
    /// </summary>
    [Table("ElementAliasDictionaryEntity")]
    public class ElementAliasDictionaryEntity : BaseExtensionEntity
    {
        /// <summary>项目 ID（隔离不同项目的术语映射）</summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// 测试人员输入的别名（自然语言 case 中的术语，如 "Templates"）。
        /// 与 ProjectId 组成唯一索引。
        /// </summary>
        [MaxLength(200)]
        public string Alias { get; set; }

        /// <summary>
        /// 实际 UI 标签文本（如 "Select profile type"）。
        /// 硬覆盖时替换 IntentHint.Label。
        /// </summary>
        [MaxLength(200)]
        public string ActualLabel { get; set; }

        /// <summary>
        /// 上下文（页面/blade 名，如 "Create configuration policy"）。
        /// 用于多页面同名词的区分；为空表示全局适用。
        /// </summary>
        [MaxLength(200)]
        public string Context { get; set; }

        /// <summary>
        /// DOM 签名 JSON：{role, classes, aria_pattern}。
        /// 用于 P4 结构化相似度匹配，避免同 label 不同控件误匹配。
        /// </summary>
        [MaxLength(1000)]
        public string DomSignature { get; set; }

        /// <summary>
        /// P-Fix-ContainerAnchor: container anchor JSON captured by the recorder.
        /// Contains {heading, heading_tag, card_class, card_selector} for locating
        /// no-label controls (e.g., shadcn Switch) inside a card/section container.
        /// When non-empty, Orchestrator injects it into IntentHint.semantic_locator
        /// so MCP templates can use Playwright Chained Locators to find the element.
        /// </summary>
        [MaxLength(1000)]
        public string ContainerAnchorJson { get; set; }

        /// <summary>命中次数（LLM 路由时查询到本记录的次数）</summary>
        public int HitCount { get; set; }

        /// <summary>成功次数（硬覆盖后步骤执行成功的次数）</summary>
        public int SuccessCount { get; set; }

        /// <summary>失败次数（硬覆盖后步骤执行失败的次数）</summary>
        public int FailureCount { get; set; }

        /// <summary>
        /// 是否人工录入：1=是（高置信度），0=否（自动学习，需多次验证）。
        /// 决定 P1 分级置信度的硬覆盖策略。
        /// </summary>
        public int IsManual { get; set; }

        /// <summary>来源：manual=人工录入，auto_learn=自动学习，llm_suggest=LLM 建议</summary>
        [MaxLength(20)]
        public string Source { get; set; }

        /// <summary>备注（人工录入时可填写说明）</summary>
        [MaxLength(500)]
        public string Remark { get; set; }
    }
}
