namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 提示词常量 - 委托到 OrchestratorPromptProvider 从嵌入式资源加载
    ///
    /// 保持向后兼容: 旧的 STANDARDIZE_SYSTEM 常量仍可使用，
    /// 但实际内容从 Prompts/01-StandardizeTestSteps-System.txt 加载
    ///
    /// 提示词文件命名规则:
    ///   {序号}-{功能名称}-{角色}.txt
    ///   01-StandardizeTestSteps-System.txt    → 标准化测试步骤 System Prompt
    ///   02-GeneratePlaywrightScript-System.txt → 生成 Playwright 脚本 System Prompt
    ///   03-McpToolRouter-Agent-System.txt      → MCP 工具路由 Agent System Prompt
    /// </summary>
    internal static class OrchestratorPrompts
    {
        /// <summary>
        /// 标准化测试步骤 System Prompt
        /// 从 Prompts/01-StandardizeTestSteps-System.txt 加载
        /// </summary>
        public static string STANDARDIZE_SYSTEM => OrchestratorPromptProvider.StandardizeSystem;
    }
}
