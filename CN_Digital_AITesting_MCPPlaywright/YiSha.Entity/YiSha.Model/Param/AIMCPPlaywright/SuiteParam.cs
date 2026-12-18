using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-12 10:25
    /// 描 述：实体查询类
    /// </summary>
    public class SuiteListParam : Pagination
    {
        public string ProjectId { get; set; }
        public string Name { get; set; }
        /// <summary>
        /// 是否需要汇总信息
        /// </summary>
        public bool Summeryinfo { get; set; } = true;
        public string TestCaseIds { get; set; }
        /// <summary>
        /// MapType过滤条件：0：更新，1：增加，2：删除，4：无变动
        /// </summary>
        public string MapType { get; set; }
        public string SuiteIds { get; set; }
        /// <summary>
        /// 环境ID
        /// </summary>
        public string EnvironmentId { get; set; }
    }
}
