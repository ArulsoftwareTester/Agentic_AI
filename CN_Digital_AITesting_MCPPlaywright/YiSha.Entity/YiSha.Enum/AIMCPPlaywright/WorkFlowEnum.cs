
namespace YiSha.Enum.AIMCPPlaywright
{
    /// <summary>
    /// 工作流类型
    /// </summary>
    public enum WorkFlowEnum
    {
        AnalyzeCaseRunIssueSummary = 1,
        AnalyzeCaseProblemCategory = 2,
        RunLockedTestCase = 4,
        StandardTestCase = 8,
        GenerateTestCaseFromPRDFile = 16,
        GenerateAndRunTestCase_MCPTool = 32,
        KnowledgeBase = 64,
        IdentifyEffectOnBreakingChange = 128,
        Crawler = 256,
        OptimizeCaseArchive = 512,
        ParameterCommentsProcessing = 1024
    }
}
