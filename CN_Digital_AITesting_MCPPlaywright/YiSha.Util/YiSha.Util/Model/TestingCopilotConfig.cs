using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Util.Model
{
    /// <summary>
    /// TestingCopilotConfig配置文件
    /// </summary>
    public class TestingCopilotConfig
    {
        /// <summary>
        /// 使用SiteAware的鉴权key的name
        /// </summary>
        public string IdentifyEffectOnSiteAware { get; set; }
        /// <summary>
        /// 使用知识库 调用向量库 的鉴权key
        /// </summary>
        public string IdentifyEffectOnVector { get; set; }
        /// <summary>
        /// 使用 CaseArchive 的鉴权key
        /// </summary>
        public string IdentifyEffectOnCaseArchive { get; set; }
        /// <summary>
        /// 运行测试用例的鉴权key
        /// </summary>
        public string IdentifyEffectOnTestCaseRunner { get; set; }
        /// <summary>
        /// 锁定的运行测试用例的鉴权key
        /// </summary>
        public string IdentifyEffectOnLockedTestCaseRunner { get; set; }
        /// <summary>
        /// 标准测试用例的鉴权key
        /// </summary>
        public string IdentifyEffectOnStandardTestCase { get; set; }
        /// <summary>
        /// 测试用例问题分析的鉴权key
        /// </summary>
        public string IdentifyEffectOnAnalyzeTestCaseIssue { get; set; }
        /// <summary>
        /// 测试用例问题分类分析的鉴权key
        /// </summary>
        public string IdentifyEffectOnAnalyzeTestCaseCategory { get; set; }
        /// <summary>
        /// SiteAware深度限制
        /// </summary>
        public int SiteAwareLevelLimit { get; set; }
        /// <summary>
        /// CaseArchive预估处理时间
        /// </summary>
        public int CaseArchiveEstimatedProcessingTime { get; set; }
        /// <summary>
        /// Excel导入最大记录限制
        /// </summary>
        public int MaxImportRecordLimit { get; set; } = 1000;
    }
}
