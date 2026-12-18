using System;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-07-07 15:39
    /// 描 述：实体查询类
    /// </summary>
    public class TermKnowledgeListParam : Pagination
    {
        public string ProjectId { get; set; }
        public string? KnowledgeName { get; set; }
        public string? SuiteId { get; set; }
        public string? TestcaseName { get; set; }
        public DateTime? StareCreateTime { get; set; }
        public DateTime? EndCreateTime { get; set; }
    }
}
