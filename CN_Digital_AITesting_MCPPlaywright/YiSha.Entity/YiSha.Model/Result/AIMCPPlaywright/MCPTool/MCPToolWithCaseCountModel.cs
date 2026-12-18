namespace YiSha.Model.Result.AIMCPPlaywright.MCPTool
{
    /// <summary>
    /// MCP Tool 信息及被引用的 case 数量
    /// </summary>
    public class MCPToolWithCaseCountModel
    {
        /// <summary>
        /// MCP Tool ID
        /// </summary>
        public string Id { get; set; }
        
        /// <summary>
        /// MCP Tool 名称
        /// </summary>
        public string Name { get; set; }
        
        /// <summary>
        /// MCP Tool 描述
        /// </summary>
        public string Description { get; set; }
        
        /// <summary>
        /// MCP Server ID
        /// </summary>
        public string MCPServerId { get; set; }
        
        /// <summary>
        /// 被引用的 case 数量
        /// </summary>
        public int CaseCount { get; set; }
        
        /// <summary>
        /// MCP Server 名称
        /// </summary>
        public string MCPServerName { get; set; }
    }
}
