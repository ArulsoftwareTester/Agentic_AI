using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-10-22 14:23
    /// 描 述：实体查询类
    /// </summary>
    public class BreakingChangeAndTestCaseMappingListParam
    {
        public long BreakingChangeID { get; set; }
        /// <summary>
        /// 测试用例ID关联TestCaseEntity.ID
        /// </summary>
        public long TestCaseID { get; set; }
        /// <summary>
        /// 影响
        /// </summary>
        public string Effect { get; set; }
        /// <summary>
        /// 状态（Open、Close）
        /// </summary>
        public string Status { get; set; }
        /// <summary>
        /// 类型     (增删改)更新0、删除1、新增2
        /// </summary>
        public string Type { get; set; }
        /// <summary>
        /// TestCaseEntity表的ID列表
        /// </summary>
        public List<string> TestCaseIdList { get; set; }
    }
}
