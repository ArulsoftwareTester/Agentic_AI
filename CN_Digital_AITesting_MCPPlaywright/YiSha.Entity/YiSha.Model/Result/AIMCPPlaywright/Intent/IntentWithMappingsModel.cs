using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright.Intent
{
    public class IntentWithMappingsModel
    {
        /// <summary>
        /// 意图信息
        /// </summary>
        public IntentModel Intent { get; set; }
        
        /// <summary>
        /// 关联的测试步骤列表
        /// </summary>
        public List<IntentMappingModel> Mappings { get; set; }
    }
    
    public class IntentMappingModel
    {
        /// <summary>
        /// 意图映射ID
        /// </summary>
        public string Id { get; set; }
        
        /// <summary>
        /// 意图ID
        /// </summary>
        public string IntentId { get; set; }
        
        /// <summary>
        /// 测试步骤
        /// </summary>
        public string TestStep { get; set; }
        
        /// <summary>
        /// 执行顺序
        /// </summary>
        public int SortOrder { get; set; }
        
        /// <summary>
        /// 状态
        /// </summary>
        public int Status { get; set; }
    }
}
