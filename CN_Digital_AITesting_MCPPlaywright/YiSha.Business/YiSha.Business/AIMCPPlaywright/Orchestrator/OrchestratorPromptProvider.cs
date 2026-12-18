using System;
using System.IO;
using System.Reflection;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 提示词提供者 - 从嵌入式资源加载提示词文件
    ///
    /// 提示词文件位于 Prompts/ 目录，命名规则:
    ///   {序号}-{功能名称}-{角色}.txt
    ///   例如: 01-StandardizeTestSteps-System.txt
    ///
    /// 嵌入式资源路径格式:
    ///   YiSha.Business.AIMCPPlaywright.Orchestrator.Prompts.{文件名}
    /// </summary>
    internal static class OrchestratorPromptProvider
    {
        private const string ResourcePrefix =
            "YiSha.Business.AIMCPPlaywright.Orchestrator.Prompts.";

        /// <summary>
        /// 标准化测试步骤 - System Prompt
        /// 对应 Dify StandardTestCase 工作流的提示词
        /// </summary>
        public static string StandardizeSystem => LoadPrompt("01-StandardizeTestSteps-System.txt");

        /// <summary>
        /// 生成 Playwright 脚本 - System Prompt
        /// 对应 Dify AIGeneratePlaywright 工作流的提示词
        /// </summary>
        public static string GenerateScriptSystem =>
            LoadPrompt("02-GeneratePlaywrightScript-System.txt") + ForbiddenPatternsSection;

        /// <summary>
        /// 验证步骤脚本生成 System Prompt
        /// 从 Prompts/04-Verification-System.txt 加载
        /// </summary>
        public static string VerificationSystem =>
            LoadPrompt("04-Verification-System.txt") + ForbiddenPatternsSection;

        /* P-Fix-GenExecConsistency (2026-09-01): append the runtime B4 forbidden
         * patterns to every script-GENERATION system prompt, derived from the same
         * constant the runtime gate (OrchestratorStepExecutor.IsScriptBlocked)
         * enforces — the generator now knows the execution-side constraints.
         *
         * DB evidence (batch run 2026-09-01 05:46): 6/10 failures were
         * "Script blocked by B4 static security check (pattern=os.remove...)".
         * The LLM kept emitting os.remove (e.g. cleanup of test files) because no
         * prompt ever told it those calls are rejected before execution. */
        private static readonly string ForbiddenPatternsSection = BuildForbiddenPatternsSection();

        private static string BuildForbiddenPatternsSection()
        {
            var patterns = string.Join(", ",
                System.Linq.Enumerable.Select(
                    OrchestratorConstants.ForbiddenScriptPatterns, p => $"'{p.Trim()}'"));
            return "\n\n【运行时安全约束（Runtime Security Constraints — 违反即拒绝执行）】\n" +
                   "生成的脚本将在受限环境中执行，执行前会经过静态安全检查（B4）。禁止使用以下任何调用/模式，" +
                   "包含其中任意一项的脚本会被直接拒绝执行（Script blocked by B4 static security check）：\n" +
                   patterns + "\n" +
                   "替代方案：不要删除/读写本地文件或启动子进程。如需清理测试数据，使用页面自身的删除按钮/接口完成；" +
                   "如需随机性，使用 random 库；如需 JSON 输出，使用 json 库。\n";
        }

        /// <summary>
        /// VerifyIntent 解析 - System Prompt (NL → structured VerifyIntent JSON)
        /// </summary>
        public static string VerifyIntentParserSystem => LoadPrompt("05-VerifyIntent-Parser-System.txt");

        /// <summary>
        /// MCP 工具路由 Agent - System Prompt
        /// 对应 Dify Agent 节点的工具选择提示词
        /// </summary>
        public static string McpToolRouterAgentSystem => LoadPrompt("03-McpToolRouter-Agent-System.txt");

        private static string LoadPrompt(string fileName)
        {
            var resourceName = ResourcePrefix + fileName;
            var assembly = Assembly.GetExecutingAssembly();

            using var stream = assembly.GetManifestResourceStream(resourceName);
            if (stream == null)
            {
                throw new InvalidOperationException(
                    $"Prompt resource not found: {resourceName}. " +
                    $"Available resources: {string.Join(", ", assembly.GetManifestResourceNames())}");
            }

            using var reader = new StreamReader(stream);
            return reader.ReadToEnd();
        }
    }
}
