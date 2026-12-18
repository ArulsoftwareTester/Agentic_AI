using System.ComponentModel;

namespace YiSha.Enum.AIMCPPlaywright
{
    public enum MCPToolEnum
    {
        /// <summary>
        /// Need develop to MCP tool
        /// </summary>
        [Description("Need develop to MCP tool")]
        NeeddeveloptoMCPtool = 0,
        /// <summary>
        /// Developing to MCP tool
        /// </summary>
        [Description("Developing to MCP tool")]
        DevelopingtoMCPtool = 1,
        /// <summary>
        /// Already is MCP tool
        /// </summary>
        [Description("Already is MCP tool")]
        AlreadyisMCPtool = 2,
        /// <summary>
        /// No need develop to MCP tool
        /// </summary>
        [Description("No need develop to MCP tool")]
        NoneeddeveloptoMCPtool = 3
    }
}