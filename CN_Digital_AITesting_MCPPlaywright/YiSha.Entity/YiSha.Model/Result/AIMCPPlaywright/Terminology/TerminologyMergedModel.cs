namespace YiSha.Model.Result.AIMCPPlaywright.Terminology
{
    /// <summary>
    /// 术语合并模型（包含术语库和意图数据）
    /// </summary>
    public class TerminologyMergedModel
    {
        /// <summary>
        /// 数据ID
        /// </summary>
        public string Id { get; set; }
        
        /// <summary>
        /// 项目ID
        /// </summary>
        public string ProjectId { get; set; }
        
        /// <summary>
        /// 单词/意图名称
        /// </summary>
        public string Word { get; set; }
        
        /// <summary>
        /// 解释/测试步骤
        /// </summary>
        public string Explaination { get; set; }
        
        /// <summary>
        /// 首字符
        /// </summary>
        public string FirstChar { get; set; }
        
        /// <summary>
        /// MCP工具
        /// </summary>
        public string MCPTool { get; set; }
        
        /// <summary>
        /// 是否为意图数据
        /// </summary>
        public bool IsIntent { get; set; }
        
        /// <summary>
        /// 关联的意图ID（仅当IsIntent为true时有效）
        /// </summary>
        public string IntentId { get; set; }
        
        /// <summary>
        /// 用例ID（仅当IsIntent为true时有效）
        /// </summary>
        public string TestcaseId { get; set; }
        
        /// <summary>
        /// 关联的套件名称（仅当IsIntent为true时有效）
        /// </summary>
        public string SuiteName { get; set; }
    }
}
