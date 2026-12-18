namespace YiSha.Model.Result.AIMCPPlaywright.MCPTool
{
    /// <summary>
    /// MCP Tool 截图信息（包含 Tool 详情）
    /// </summary>
    public class MCPToolScreenshotWithDetailsModel
    {
        /// <summary>
        /// ID
        /// </summary>
        public string Id { get; set; }
        
        /// <summary>
        /// MCP Tool ID
        /// </summary>
        public string MCPToolId { get; set; }
        
        /// <summary>
        /// 截图
        /// </summary>
        public string Screenshoot { get; set; }
        
        /// <summary>
        /// 备注
        /// </summary>
        public string Comments { get; set; }
        
        /// <summary>
        /// MCP Tool 名称
        /// </summary>
        public string ToolName { get; set; }
        
        /// <summary>
        /// MCP Tool 描述
        /// </summary>
        public string Description { get; set; }
    }
}
