using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using Newtonsoft.Json;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 参数依赖检查服务
    /// </summary>
    /// <remarks>
    /// 功能说明：负责检查测试用例的参数依赖关系，确保 in 参数有对应的供给方
    /// 应用场景：批量运行测试用例前的参数依赖检查
    /// </remarks>
    public class ParameterDependencyService : RepositoryFactory
    {
        #region 构造函数
        private readonly TestCaseVariableService _testCaseVariableService;
        
        /// <summary>
        /// 构造函数
        /// </summary>
        /// <param name="testCaseVariableService">测试用例变量服务</param>
        public ParameterDependencyService(TestCaseVariableService testCaseVariableService)
        {
            _testCaseVariableService = testCaseVariableService;
        }
        #endregion

        #region 获取数据
        /// <summary>
        /// 检查参数依赖
        /// </summary>
        /// <param name="testCaseIds">测试用例ID列表</param>
        /// <param name="suiteId">套件ID</param>
        /// <returns>依赖检查报告</returns>
        /// <remarks>
        /// 功能说明：检查测试用例的 in 参数是否有对应的供给方
        /// 输入：
        /// - testCaseIds：测试用例ID列表
        /// - suiteId：套件ID
        /// 输出：
        /// - 依赖检查报告，包含缺失的参数供给方
        /// 场景：批量运行测试用例前的参数依赖检查
        /// </remarks>
        public async Task<ParameterDependencyReport> CheckParameterDependencies(List<long> testCaseIds, long suiteId)
        {
            var report = new ParameterDependencyReport
            {
                TestCases = new List<TestCaseDependencyInfo>()
            };

            foreach (var testCaseId in testCaseIds)
            {
                var testCaseInfo = new TestCaseDependencyInfo
                {
                    TestCaseId = testCaseId,
                    MissingDependencies = new List<MissingDependency>()
                };

                // 获取测试用例的 in 参数
                var inVariables = await _testCaseVariableService.GetList(new TestCaseVariableListParam
                {
                    TestCaseId = testCaseId,
                    ContractType = VariableContractTypeEnum.In
                });

                foreach (var variable in inVariables)
                {
                    var hasProvider = await HasProvider(variable.UserVarName, suiteId, testCaseId, testCaseIds);
                    if (!hasProvider)
                    {
                        testCaseInfo.MissingDependencies.Add(new MissingDependency
                        {
                            VariableName = variable.UserVarName,
                            McpParamName = variable.McpParamName,
                            Reason = "Out variable provider not in selection"
                        });
                    }
                }

                report.TestCases.Add(testCaseInfo);
            }

            // 计算整体状态
            report.HasMissingDependencies = report.TestCases.Any(tc => tc.MissingDependencies.Any());
            report.TotalTestCases = testCaseIds.Count;
            report.TestCasesWithMissingDependencies = report.TestCases.Count(tc => tc.MissingDependencies.Any());

            return report;
        }

        /// <summary>
        /// 检查变量是否有供给方
        /// </summary>
        /// <param name="variableName">变量名</param>
        /// <param name="suiteId">套件ID</param>
        /// <param name="currentTestCaseId">当前测试用例ID（排除自身）</param>
        /// <returns>是否有供给方</returns>
        /// <remarks>
        /// 功能说明：检查变量是否有对应的供给方
        /// 供给方优先级：
        /// 1. 用户临时添加的变量（Source=2）
        /// 2. 其他测试用例的 out 参数（Source=1）
        /// 输入：
        /// - variableName：变量名
        /// - suiteId：套件ID
        /// - currentTestCaseId：当前测试用例ID（排除自身）
        /// 输出：
        /// - 是否有供给方
        /// </remarks>
        private async Task<bool> HasProvider(string variableName, long suiteId, long currentTestCaseId, List<long> selectedTestCaseIds)
        {
            var tempVariables = await _testCaseVariableService.GetList(new TestCaseVariableListParam
            {
                UserVarName = variableName
            });

            var hasTempVariable = tempVariables.Any(v => 
                v.SuiteId == suiteId && 
                v.Source == VariableSourceEnum.UserTemp);

            if (hasTempVariable)
            {
                return true;
            }

            var outVariables = await _testCaseVariableService.GetList(new TestCaseVariableListParam
            {
                UserVarName = variableName
            });

            var hasOutVariable = outVariables.Any(v => 
                v.SuiteId == suiteId && 
                v.ContractType == VariableContractTypeEnum.Out && 
                v.TestCaseId != currentTestCaseId &&
                selectedTestCaseIds.Contains(v.TestCaseId));

            return hasOutVariable;
        }
        #endregion

        #region 数据模型
        /// <summary>
        /// 参数依赖检查报告
        /// </summary>
        public class ParameterDependencyReport
        {
            /// <summary>
            /// 是否有缺失的依赖
            /// </summary>
            public bool HasMissingDependencies { get; set; }

            /// <summary>
            /// 总测试用例数
            /// </summary>
            public int TotalTestCases { get; set; }

            /// <summary>
            /// 有缺失依赖的测试用例数
            /// </summary>
            public int TestCasesWithMissingDependencies { get; set; }

            /// <summary>
            /// 测试用例依赖信息
            /// </summary>
            public List<TestCaseDependencyInfo> TestCases { get; set; }
        }

        /// <summary>
        /// 测试用例依赖信息
        /// </summary>
        public class TestCaseDependencyInfo
        {
            /// <summary>
            /// 测试用例ID
            /// </summary>
            [JsonConverter(typeof(StringJsonConverter))]
            public long TestCaseId { get; set; }

            /// <summary>
            /// 缺失的依赖
            /// </summary>
            public List<MissingDependency> MissingDependencies { get; set; }

            /// <summary>
            /// 是否有缺失的依赖
            /// </summary>
            public bool HasMissingDependencies => MissingDependencies.Any();
        }

        /// <summary>
        /// 缺失的依赖
        /// </summary>
        public class MissingDependency
        {
            public string VariableName { get; set; }
            public string McpParamName { get; set; }
            public string Reason { get; set; }
        }
        #endregion
    }
}