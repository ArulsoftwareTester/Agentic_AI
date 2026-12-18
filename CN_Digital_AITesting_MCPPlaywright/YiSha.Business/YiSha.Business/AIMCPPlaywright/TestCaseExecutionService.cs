using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 测试用例执行上下文
    /// </summary>
    /// <remarks>
    /// 调试模式说明：
    /// - DebugMode = 0：正常模式，不使用全局变量池
    /// - DebugMode = 1：调试模式，全局变量生效，可以固化变量
    /// </remarks>
    public class TestCaseExecutionContext
    {
        /// <summary>
        /// 测试用例ID
        /// </summary>
        public long TestCaseId { get; set; }

        /// <summary>
        /// 套件ID
        /// </summary>
        public long SuiteId { get; set; }

        /// <summary>
        /// 环境ID
        /// </summary>
        public long EnvironmentId { get; set; }

        /// <summary>
        /// 项目ID
        /// </summary>
        public long ProjectId { get; set; }

        /// <summary>
        /// 执行类型
        /// </summary>
        public TestCaseExecutionType ExecutionType { get; set; }

        /// <summary>
        /// 是否为Lock模式
        /// </summary>
        public bool IsLockQuery { get; set; }

        /// <summary>
        /// 调试模式：0=正常模式，1=调试模式
        /// </summary>
        /// <remarks>
        /// - 0（正常模式）：不使用全局变量池，只使用 OriginalValue
        /// - 1（调试模式）：全局变量生效，可以固化变量
        /// </remarks>
        public byte DebugMode { get; set; }

        /// <summary>
        /// 变量契约JSON
        /// </summary>
        public string VariableContracts { get; set; }

        /// <summary>
        /// 标准化步骤列表
        /// </summary>
        public List<TestCaseSteps> TestStepComplete { get; set; }

        /// <summary>
        /// 旧的标准化步骤列表（用于变化检测）
        /// </summary>
        public List<TestCaseSteps> OldTestStepComplete { get; set; }

        /// <summary>
        /// 屏幕名称
        /// </summary>
        public string ScreenName { get; set; }
    }

    /// <summary>
    /// 测试用例执行类型
    /// </summary>
    public enum TestCaseExecutionType
    {
        /// <summary>
        /// 从头开始运行
        /// </summary>
        RunFromStart = 0,

        /// <summary>
        /// 从标准化步骤运行
        /// </summary>
        RunFromStandard = 1,

        /// <summary>
        /// Lock模式运行
        /// </summary>
        Lock = 2
    }

    /// <summary>
    /// 测试用例执行服务 - 统一入口
    /// </summary>
    /// <remarks>
    /// 架构图：
    /// 
    /// +-------------------------------------------------------------------------------------------------+
    /// |                              测试用例执行统一架构                                           |
    /// +-------------------------------------------------------------------------------------------------+
    /// 
    ///  +-------------------------------------------------------------------------------------+    
    ///  |                         TestCaseExecutionService                                    |    
    ///  |                              (统一入口)                                              |    
    ///  +-------------------------------------------------------------------------------------+    
    ///                                            |                                                
    ///            +------------------------------+------------------------------+                
    ///            ▼                              ▼                              ▼                
    ///  +--------------------+    +--------------------+    +--------------------+  
    ///  |  CreateRunHistory |    | ProcessVariable    |    |  ExecuteTestCase   |  
    ///  |    (创建历史)      |--->|   Replacement     |--->|    (执行测试)       |  
    ///  +--------------------+    |    (变量替换)      |    +--------------------+  
    ///                              +--------------------+                         
    ///                                            |                                                
    ///            +------------------------------+------------------------------+                
    ///            ▼                              ▼                              ▼                
    ///  +--------------------+    +--------------------+    +--------------------+  
    ///  |    RunFromStart    |    |  RunFromStandard   |    |       Lock         |  
    ///  |     (从头开始)     |    |    (标准步骤)      |    |      (锁定)        |  
    ///  +--------------------+    +--------------------+    +--------------------+  
    /// 
    ///  +-------------------------------------------------------------------------------------+
    ///  |                              DebugMode 控制逻辑                                        |
    ///  +-------------------------------------------------------------------------------------+
    ///  |  DebugMode = 0 (正常模式)：                                                               |
    ///  |    - 只使用 OriginalValue                                                             |
    ///  |    - 不允许用户自由添加全局变量                                                        |
    ///  |    - 全局变量池中的变量来源于 Case 设定的变量契约                                        |
    ///  |                                                                                       |
    ///  |  DebugMode = 1 (调试模式)：                                                              |
    ///  |    - 全局变量生效                                                                     |
    ///  |    - 可以固化变量                                                                     |
    ///  |    - 允许用户自由添加和修改全局变量                                                     |
    ///  +-------------------------------------------------------------------------------------+
    /// 
    /// 流程说明：
    /// 1. CreateRunHistory   - 创建运行历史记录
    /// 2. ProcessVariable    - 根据 ExecutionType 路由，处理变量替换
    /// 3. ExecuteTestCase    - 执行测试用例
    /// 
    /// 执行类型路由：
    /// - RunFromStart  ：从头开始执行，先标准化再执行
    /// - RunFromStandard：从标准化步骤开始执行
    /// - Lock          ：使用 Lock 脚本执行
    /// 
    /// DebugMode 控制逻辑：
    /// - DebugMode = 0 (正常模式)：只使用 OriginalValue，不允许用户自由添加全局变量
    ///   （全局变量池中的变量来源于 Case 设定的变量契约）
    /// - DebugMode = 1 (调试模式)：全局变量生效，可以固化变量
    ///   （允许用户自由添加和修改全局变量）
    /// 
    /// 变量替换流程：
    /// 1. 获取输入变量（In 参数）
    /// 2. 根据 ExecutionType 路由到不同的处理方法
    /// 3. 根据 DebugMode 决定是否使用全局变量池
    /// 4. 执行变量替换
    /// 5. 返回替换后的 Base64 编码结果
    /// </remarks>
    public class TestCaseExecutionService
    {
        private readonly IConfiguration _configuration;
        private readonly TestCaseVariableService _variableService;

        public TestCaseExecutionService(IConfiguration configuration)
        {
            _configuration = configuration;
            _variableService = new TestCaseVariableService();
        }

        /// <summary>
        /// 执行测试用例
        /// </summary>
        /// <param name="context">执行上下文</param>
        /// <returns>执行结果</returns>
        public async Task<TData<TestCaseRunHistoryEntity>> Execute(TestCaseExecutionContext context)
        {
            try
            {
                // 1. 创建运行历史
                var historyEntity = await CreateRunHistory(context);
                if (historyEntity == null)
                {
                    return new TData<TestCaseRunHistoryEntity> { Tag = 0, Message = "创建运行历史失败" };
                }

                // 2. 变量替换处理
                var replacedTestStep = await ProcessVariableReplacement(historyEntity, context);
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                historyEntity.TestStepComplete = replacedTestStep;
#pragma warning restore CS0618

                // 3. 执行测试用例（由调用方负责）
                return new TData<TestCaseRunHistoryEntity> { Tag = 1, Data = historyEntity };
            }
            catch (Exception ex)
            {
                LogHelper.Error("执行测试用例失败", ex);
                return new TData<TestCaseRunHistoryEntity> { Tag = 0, Message = ex.Message };
            }
        }

        /// <summary>
        /// 创建运行历史
        /// </summary>
        private async Task<TestCaseRunHistoryEntity> CreateRunHistory(TestCaseExecutionContext context)
        {
            var testCaseBLL = new TestCaseBLL();
            var testCaseEntity = await testCaseBLL.GetEntity(context.TestCaseId);
            if (testCaseEntity.Data == null)
            {
                return null;
            }

            var historyEntity = RunHistoryFactory.CreateFromTestCaseEntity(
                testCaseEntity.Data,
                context.EnvironmentId,
                context.SuiteId,
                ScreenNameEnum.Single,
                testStepComplete: null,
                projectId: context.ProjectId,
                isLockQuery: context.IsLockQuery);

            return historyEntity;
        }

        /// <summary>
        /// 处理变量替换
        /// 
        /// 【核心设计原则】
        /// Run From Start = 标准化 + Run From Standard
        /// 不管从哪里启动，Run From Start 都会先把 Case 标准化，然后执行 Run From Standard
        /// 
        /// 【执行模式数据源】
        /// - Lock 模式：不在这里进行变量替换
        ///   Lock 模式的脚本执行在 PostTestCaseToAIAgentJob 中处理
        ///   那里会从 LockTestCaseQueryEntity 获取 GenPhase_TestScript 并用全局变量替换
        /// - RunFromStandard/RunFromStart：使用 TestStepComplete
        ///   数据来源：TestCaseEntity.TestStepComplete
        ///   数据格式：JSON 格式的步骤列表，包含自然语言描述
        /// 
        /// 【GenPhase_TestScript vs TestStepComplete】
        /// - GenPhase_TestScript：每个步骤的 Python 脚本模板（by step）
        /// - TestStepComplete：标准化后的步骤列表（JSON 格式）
        /// - 两者是不同层级的数据，不能混用
        /// 
        /// 【调用 VariableReplacementHelper 逻辑】
        /// - Lock 模式：跳过变量替换，使用原始 TestStepComplete
        /// - RunFromStandard/RunFromStart：传入 TestCaseExecutionType.RunFromStandard + testStepComplete
        ///   → VariableReplacementHelper 使用 ReplaceVariablesInJson 替换 JSON 中的变量值
        /// </summary>
        private async Task<string> ProcessVariableReplacement(TestCaseRunHistoryEntity historyEntity, TestCaseExecutionContext context)
        {
            YiSha.Service.AIMCPPlaywright.VariableReplacementHelper.TestCaseExecutionType executionType;
            string genPhaseScript = null;
            
            switch (context.ExecutionType)
            {
                case TestCaseExecutionType.Lock:
                    // 【修复】Lock 模式不在这里进行变量替换
                    // Lock 模式的脚本执行在 PostTestCaseToAIAgentJob 中处理
                    // 那里会从 LockTestCaseQueryEntity 获取 GenPhase_TestScript 并用全局变量替换
                    executionType = YiSha.Service.AIMCPPlaywright.VariableReplacementHelper.TestCaseExecutionType.RunFromStandard;
                    LogHelper.Info($"Lock模式: 跳过变量替换，使用原始 TestStepComplete");
                    break;
                default:
                    // RunFromStart 和 RunFromStandard 统一使用 RunFromStandard
                    // Run From Start 会先标准化，标准化后执行 Run From Standard
                    executionType = YiSha.Service.AIMCPPlaywright.VariableReplacementHelper.TestCaseExecutionType.RunFromStandard;
                    break;
            }

            var (processedTestSteps, deterministicMapping) = await YiSha.Service.AIMCPPlaywright.VariableReplacementHelper.ProcessTestCaseVariables(
                executionType,
                context.TestCaseId,
                context.SuiteId,
                context.IsLockQuery,
                context.TestStepComplete != null ? Newtonsoft.Json.JsonConvert.SerializeObject(context.TestStepComplete) : string.Empty,
                historyEntity.TestCaseDetail,
                genPhaseScript,
                _configuration);

            return processedTestSteps;
        }

        /// <summary>
        /// 处理从头开始运行
        /// </summary>
        private async Task<string> ProcessRunFromStart(TestCaseRunHistoryEntity historyEntity, TestCaseExecutionContext context)
        {
            // 已被统一处理方法替代
            return await ProcessVariableReplacement(historyEntity, context);
        }

        /// <summary>
        /// 处理从标准化步骤运行
        /// </summary>
        private async Task<string> ProcessRunFromStandard(TestCaseRunHistoryEntity historyEntity, TestCaseExecutionContext context)
        {
            // 已被统一处理方法替代
            return await ProcessVariableReplacement(historyEntity, context);
        }

        /// <summary>
        /// 处理Lock模式
        /// </summary>
        private async Task<string> ProcessLock(TestCaseRunHistoryEntity historyEntity, TestCaseExecutionContext context)
        {
            // 已被统一处理方法替代
            return await ProcessVariableReplacement(historyEntity, context);
        }

        /// <summary>
        /// 获取输入变量
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID</param>
        /// <param name="isLockQuery">是否为Lock模式</param>
        /// <param name="debugMode">调试模式：0=正常模式，1=调试模式</param>
        /// <returns>输入变量字典</returns>
        /// <remarks>
        /// Both normal and debug mode prioritize the variable pool, falling back to OriginalValue when the pool returns no value.
        /// </remarks>
        private async Task<Dictionary<string, string>> GetInputVariables(long testCaseId, long suiteId, bool isLockQuery, byte debugMode)
        {
            var inputVariables = new Dictionary<string, string>();
            var variables = await _variableService.GetByTestCaseId(testCaseId, suiteId);

            if (variables != null)
            {
                foreach (var variable in variables)
                {
                    if (variable.ContractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(variable.UserVarName))
                    {
                        string value = !string.IsNullOrEmpty(variable.ResolvedValue) ? variable.ResolvedValue : variable.OriginalValue;

                        LogHelper.Info($"[{(debugMode == 1 ? "调试模式" : "正常模式")}] 获取变量: {variable.UserVarName} = {value}");

                        if (!string.IsNullOrEmpty(value))
                        {
                            inputVariables[variable.UserVarName] = value;
                        }
                    }
                }
            }

            return inputVariables;
        }

        private string Base64Encode(string content)
        {
            if (string.IsNullOrEmpty(content))
                return content;
            byte[] bytes = System.Text.Encoding.UTF8.GetBytes(content);
            return Convert.ToBase64String(bytes);
        }

        private string Base64Decode(string base64String)
        {
            if (string.IsNullOrEmpty(base64String))
                return base64String;
            byte[] bytes = Convert.FromBase64String(base64String);
            return System.Text.Encoding.UTF8.GetString(bytes);
        }
    }
}