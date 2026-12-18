using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// ElementAliasDictionary 查询参数
    /// 创 建：auto-healing
    /// 日 期：2026-06-23
    /// </summary>
    public class ElementAliasDictionaryListParam : Pagination
    {
        /// <summary>项目 ID（必填，隔离不同项目）</summary>
        public string ProjectId { get; set; }

        /// <summary>别名（模糊匹配）</summary>
        public string Alias { get; set; }

        /// <summary>实际标签（模糊匹配）</summary>
        public string ActualLabel { get; set; }

        /// <summary>上下文（精确匹配，可空）</summary>
        public string Context { get; set; }

        /// <summary>来源过滤：manual/auto_learn/llm_suggest</summary>
        public string Source { get; set; }

        /// <summary>是否仅人工录入</summary>
        public int? IsManual { get; set; }
    }

    /// <summary>
    /// Smart Match 请求参数（P2.5）：测试人员输入 alias，系统返回候选匹配。
    /// </summary>
    public class ElementAliasSmartMatchParam
    {
        /// <summary>项目 ID</summary>
        public string ProjectId { get; set; }

        /// <summary>测试人员输入的别名</summary>
        public string Alias { get; set; }

        /// <summary>上下文（页面/blade，可空）</summary>
        public string Context { get; set; }

        /// <summary>是否返回 DomSignature 相似度匹配（P4）</summary>
        public bool IncludeDomSignature { get; set; }

        /// <summary>DomSignature JSON（IncludeDomSignature=true 时使用）</summary>
        public string DomSignature { get; set; }
    }

    /// <summary>
    /// 自动学习上报参数（P3）：执行器探路成功后上报。
    /// </summary>
    public class ElementAliasAutoLearnParam
    {
        public string ProjectId { get; set; }
        public string Alias { get; set; }
        public string ActualLabel { get; set; }
        public string Context { get; set; }
        public string DomSignature { get; set; }
        /// <summary>失败类型：label_mismatch=LLM 标签与实际不一致</summary>
        public string FailureType { get; set; }

        /// <summary>
        /// P-Fix-ContainerAnchor: container anchor JSON from recorded step.
        /// When a recorded step with container_anchor succeeds, this is written
        /// to EAD so future hand-written NL steps can use the same anchor.
        /// </summary>
        public string ContainerAnchorJson { get; set; }
    }
}
