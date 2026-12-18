using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 数据库知识库提供者 - 从 TermKnowledgeEntity 表动态加载项目知识库
    ///
    /// 适用场景:
    ///   - Flow、Intune、UPS 等非 OneForma 项目
    ///   - 新接入的项目（无需改代码，只需在数据库中添加知识库记录）
    ///
    /// 数据来源: TermKnowledgeEntity 表
    ///   - ProjectId: 按项目筛选
    ///   - SuiteId: 可选，按测试套件筛选（精细化知识库）
    ///   - TestCaseId: 可选，按测试用例筛选（最细粒度）
    ///   - TermKnowledge: 知识点文本（格式与 OneFormaKnowledgeProvider.CONTEXT 一致）
    ///
    /// 查询策略:
    ///   1. 先按 ProjectId + SuiteId 查（精确匹配测试套件的知识库）
    ///   2. 如果没查到，按 ProjectId 查（使用项目级通用知识库）
    ///   3. 如果还没查到，返回空字符串（AI 在无知识库情况下仍可工作，只是标准化质量可能下降）
    ///
    /// 性能说明:
    ///   - 知识库通常不大（几KB），查询延迟可忽略
    ///   - 结果按 SuiteId 优先级排序，确保最精确的知识库被使用
    /// </summary>
    internal class DatabaseKnowledgeProvider : IProjectKnowledgeProvider
    {
        private readonly TermKnowledgeBLL _termKnowledgeBll;

        public DatabaseKnowledgeProvider(TermKnowledgeBLL termKnowledgeBll = null)
        {
            _termKnowledgeBll = termKnowledgeBll ?? new TermKnowledgeBLL();
        }

        /// <summary>
        /// 从数据库加载项目知识库
        ///
        /// 查询策略: ProjectId + SuiteId → ProjectId → 空字符串
        /// </summary>
        /// <param name="projectId">项目ID</param>
        /// <param name="suiteId">测试套件ID（可选，0 表示不按套件筛选）</param>
        public async Task<string> GetKnowledgeAsync(long projectId, long suiteId = 0)
        {
            /* 第一优先级: 按 ProjectId + SuiteId 查（套件级知识库，最精确） */
            if (suiteId > 0)
            {
                var suiteResult = await _termKnowledgeBll.GetList(
                    new TermKnowledgeListParam
                    {
                        ProjectId = projectId.ToString(),
                        SuiteId = suiteId.ToString()
                    });

                if (suiteResult?.Data?.Count > 0)
                {
                    var knowledge = string.Join("\n***\n",
                        suiteResult.Data
                            .Where(k => !string.IsNullOrEmpty(k.TermKnowledge))
                            .Select(k => k.TermKnowledge));

                    if (!string.IsNullOrEmpty(knowledge))
                    {
                        LogHelper.Info(
                            $"[DatabaseKnowledgeProvider] ProjectId={projectId}, SuiteId={suiteId}, " +
                            $"loaded suite-level knowledge base, {suiteResult.Data.Count} records");
                        return knowledge;
                    }
                }
            }

            /* 第二优先级: 按 ProjectId 查（项目级通用知识库） */
            var projectResult = await _termKnowledgeBll.GetList(
                new TermKnowledgeListParam
                {
                    ProjectId = projectId.ToString()
                });

            if (projectResult?.Data?.Count > 0)
            {
                var knowledge = string.Join("\n***\n",
                    projectResult.Data
                        .Where(k => !string.IsNullOrEmpty(k.TermKnowledge))
                        .Select(k => k.TermKnowledge));

                if (!string.IsNullOrEmpty(knowledge))
                {
                    LogHelper.Info(
                        $"[DatabaseKnowledgeProvider] ProjectId={projectId}, " +
                        $"loaded project-level knowledge base, {projectResult.Data.Count} records");
                    return knowledge;
                }
            }

            /* 没有知识库 - AI 在无知识库情况下仍可工作，但标准化质量可能下降 */
            LogHelper.Warn(
                $"[DatabaseKnowledgeProvider] ProjectId={projectId} no knowledge base records found, " +
                "AI standardization will run without knowledge base assistance");
            return string.Empty;
        }

        /// <summary>
        /// IProjectKnowledgeProvider 接口实现 - 不带 suiteId 的版本
        /// </summary>
        Task<string> IProjectKnowledgeProvider.GetKnowledgeAsync(long projectId)
        {
            return GetKnowledgeAsync(projectId, suiteId: 0);
        }
    }
}
