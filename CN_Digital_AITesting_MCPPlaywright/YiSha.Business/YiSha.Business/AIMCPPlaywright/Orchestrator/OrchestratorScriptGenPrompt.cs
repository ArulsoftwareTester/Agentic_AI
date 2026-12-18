namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 脚本生成提示词 - 委托到 OrchestratorPromptProvider 从嵌入式资源加载
    ///
    /// 保持向后兼容: 旧的 GENERATE_SCRIPT_SYSTEM 常量仍可使用，
    /// 但实际内容从 Prompts/02-GeneratePlaywrightScript-System.txt 加载
    /// </summary>
    internal static class OrchestratorScriptGenPrompt
    {
        /// <summary>
        /// 生成 Playwright 脚本 System Prompt
        /// 从 Prompts/02-GeneratePlaywrightScript-System.txt 加载
        /// </summary>
        public static string GENERATE_SCRIPT_SYSTEM => OrchestratorPromptProvider.GenerateScriptSystem;

        /// <summary>
        /// 验证步骤的 System Prompt，专用于生成验证(assert/verify)类型的脚本
        /// 从 Prompts/04-Verification-System.txt 加载
        /// </summary>
        public static string VERIFICATION_SYSTEM => OrchestratorPromptProvider.VerificationSystem;
    }
}
