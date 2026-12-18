using System.Collections.Generic;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 知识库提供者工厂 - 按 projectName 自动路由到对应的知识库实现
    ///
    /// 路由逻辑 (与 LoginStrategyFactory 模式一致):
    ///   "oneforma" → OneFormaKnowledgeProvider (硬编码，稳定可靠)
    ///   其他项目   → DatabaseKnowledgeProvider (从数据库加载，灵活可扩展)
    ///
    /// 为什么 OneForma 用硬编码:
    ///   - OneForma 是最早接入的项目，页面结构经过大量测试验证
    ///   - 硬编码避免了数据库查询延迟
    ///   - 作为基线参考，其他项目参照此格式在数据库中维护
    ///
    /// 扩展新项目:
    ///   方式1 (推荐): 在数据库 TermKnowledgeEntity 表中添加该项目的页面知识，无需改代码
    ///   方式2: 新建 IProjectKnowledgeProvider 实现类，注册到 _providers 字典中
    /// </summary>
    public static class KnowledgeProviderFactory
    {
        /// <summary>
        /// 项目名 → 知识库提供者的映射
        /// key: 项目名 (小写，用于不区分大小写匹配)
        /// value: 对应的 IProjectKnowledgeProvider 实例
        /// </summary>
        private static readonly Dictionary<string, IProjectKnowledgeProvider> _providers =
            new Dictionary<string, IProjectKnowledgeProvider>(System.StringComparer.OrdinalIgnoreCase)
            {
                /* OneForma: 使用硬编码知识库，页面结构已验证 */
                { "oneforma", new OneFormaKnowledgeProvider() }
            };

        /// <summary>
        /// 默认提供者 - 从数据库加载，适用于所有未在 _providers 中注册的项目
        /// </summary>
        private static readonly DatabaseKnowledgeProvider _defaultProvider = new DatabaseKnowledgeProvider();

        /// <summary>
        /// 根据 projectName 获取对应的知识库提供者
        ///
        /// 路由逻辑:
        ///   1. 先在 _providers 字典中查找精确匹配
        ///   2. 如果没找到，使用 DatabaseKnowledgeProvider（从数据库加载）
        /// </summary>
        /// <param name="projectName">项目名称 (如 "oneforma", "flow", "intune", "ups")</param>
        /// <returns>对应的知识库提供者实例</returns>
        public static IProjectKnowledgeProvider GetProvider(string projectName)
        {
            if (!string.IsNullOrEmpty(projectName) && _providers.ContainsKey(projectName))
            {
                return _providers[projectName];
            }

            /* 未注册的项目 → 从数据库加载知识库 */
            return _defaultProvider;
        }
    }
}
