using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright.Intent
{
    /// <summary>
    /// 意图及其关联测试步骤列表模型
    /// </summary>
    public class IntentWithMappingsListModel
    {
        /// <summary>
        /// 意图信息列表
        /// </summary>
        public List<IntentWithMappingsModel> Intents { get; set; }
        
        /// <summary>
        /// 总数
        /// </summary>
        public int TotalCount { get; set; }
    }
}
