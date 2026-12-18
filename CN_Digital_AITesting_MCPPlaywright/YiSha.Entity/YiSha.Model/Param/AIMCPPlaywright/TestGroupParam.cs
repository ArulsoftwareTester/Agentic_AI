using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-03-20 09:12
    /// 描 述：实体查询类
    /// </summary>
    public class TestGroupListParam : Pagination
    {
        public string ProjectId { get; set; }
        public int? Status { get; set; }
    }
}
