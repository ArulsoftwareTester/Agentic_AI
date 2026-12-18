using System.Threading.Tasks;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 项目知识库提供者接口 - IoC 模式，按项目动态加载知识库
    ///
    /// 用途: OrchestratorPhaseExecutor.Phase1_StandardizeAsync 调 OpenAI 标准化时，
    ///       需要注入被测项目的页面结构知识，让 AI 知道每个页面的 URL 和导航路径。
    ///
    /// 实现类:
    ///   - OneFormaKnowledgeProvider: OneForma 项目的硬编码知识库（已验证的页面结构）
    ///   - DatabaseKnowledgeProvider: 从 TermKnowledgeEntity 数据库表动态加载（通用，支持所有项目）
    ///
    /// 路由逻辑:
    ///   KnowledgeProviderFactory.GetProvider(projectName) 按项目名自动选择实现类
    ///   - "oneforma" → OneFormaKnowledgeProvider (硬编码，稳定可靠)
    ///   - 其他项目 → DatabaseKnowledgeProvider (从数据库加载，灵活可扩展)
    ///
    /// 扩展新项目:
    ///   方式1: 在数据库 TermKnowledgeEntity 表中添加该项目的页面知识（推荐，无需改代码）
    ///   方式2: 新建 IProjectKnowledgeProvider 实现类，注册到 KnowledgeProviderFactory（适合知识库特别大的项目）
    /// </summary>
    public interface IProjectKnowledgeProvider
    {
        /// <summary>
        /// 获取项目知识库文本 - 注入到标准化提示词的 {{#context#}} 占位符中
        ///
        /// 格式要求 (与 Dify 知识库格式一致):
        ///   # Page Name
        ///   ## Page Basic Information
        ///   - Page URL: https://xxx
        ///   ## Steps to Access the Page
        ///   1. Step 1
        ///   ***
        ///   # Next Page...
        /// </summary>
        /// <param name="projectId">项目ID，用于从数据库查询该项目的知识库</param>
        /// <returns>知识库文本，格式如上；如果没有知识库返回空字符串</returns>
        Task<string> GetKnowledgeAsync(long projectId);
    }
}
