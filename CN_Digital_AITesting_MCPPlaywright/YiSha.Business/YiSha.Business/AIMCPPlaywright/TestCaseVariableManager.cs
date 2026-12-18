using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Model.APIInput.TestCase;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 测试用例变量管理器
    /// </summary>
    /// <remarks>
    /// 功能说明：提供变量管理的公共方法，供多个Controller调用
    /// 使用场景：
    /// - SuiteController.SaveGlobalVariable
    /// - TestCaseController.CreateTestCaseStandardRun
    /// 
    /// 设计原则：
    /// - 每个方法职责单一，不超过50行
    /// - 方法命名清晰，语义化
    /// - 完整的异常处理和日志记录
    /// </remarks>
    public class TestCaseVariableManager
    {
        #region 变量冲突检测

        /// <summary>
        /// 验证变量冲突
        /// </summary>
        /// <param name="variables">待保存的变量列表</param>
        /// <param name="testCaseOutVariables">Out参数变量列表</param>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="allVariables">数据库中所有变量（用于判断是否为更新操作）</param>
        /// <returns>验证结果</returns>
        /// <remarks>
        /// 功能说明：验证变量冲突
        /// 冲突范围：整个 Suite 内不允许出现重名的 Out 变量
        /// 业务规则：
        /// 1. 更新操作（变量已存在于数据库）：允许修改 OriginalValue，不检测同名冲突
        /// 2. 新建操作（变量不存在于数据库）：
        ///    a. UserTemp（source=2）：不能与 Suite 内任何 Out 参数同名
        ///    b. TestCaseOut（source=1）：不能与 Suite 内不同 Case 的 Out 参数同名
        /// 
        /// 场景清单：
        /// ┌──────────────────────────────────────────────────────────────────────────┐
        /// │ # │ 场景                              │ 操作类型 │ 预期结果           │
        /// ├──────────────────────────────────────────────────────────────────────────┤
        /// │ 1 │ 编辑已有 TestCaseOut 变量的值       │ 更新     │ ✅ 允许            │
        /// │ 2 │ 编辑已有 UserTemp 变量的值          │ 更新     │ ✅ 允许            │
        /// │ 3 │ 编辑同一 Case 同一步骤的 Out 变量值 │ 更新     │ ✅ 允许            │
        /// │ 4 │ 新建 UserTemp 与已有 Out 同名       │ 新建     │ ❌ 报冲突          │
        /// │ 5 │ 新建 TestCaseOut 与不同 Case Out 同名│ 新建   │ ❌ 报冲突          │
        /// │ 6 │ 新建 UserTemp 与已有 UserTemp 同名  │ 新建     │ ❌ 报冲突          │
        /// │ 7 │ 新建 TestCaseOut 无同名冲突         │ 新建     │ ✅ 允许            │
        /// │ 8 │ 新建 UserTemp 无同名冲突            │ 新建     │ ✅ 允许            │
        /// │ 9 │ 空 UserVarName                     │ -        │ ⏭ 跳过            │
        /// └──────────────────────────────────────────────────────────────────────────┘
        /// </remarks>
        public ValidationResult ValidateVariableConflicts(
            List<GlobalVariableInfo> variables, 
            List<OutVariableInfo> testCaseOutVariables, 
            long suiteId,
            List<TestCaseVariableEntity> allVariables = null)
        {
            foreach (var variable in variables)
            {
                if (string.IsNullOrEmpty(variable.UserVarName))
                {
                    continue;
                }

                bool isUpdate = allVariables != null && IsExistingVariableInDb(suiteId, variable, allVariables);
                if (isUpdate)
                {
                    LogHelper.Info($"变量 '{variable.UserVarName}' 已存在，判定为更新操作，跳过冲突检测");
                    continue;
                }

                if (variable.Source == (int)VariableSourceEnum.UserTemp)
                {
                    bool hasConflict = testCaseOutVariables
                        .Any(v => string.Equals(v.UserVarName, variable.UserVarName, System.StringComparison.OrdinalIgnoreCase));
                    if (hasConflict)
                    {
                        return ValidationResult.Failure(
                            $"Variable '{variable.UserVarName}' conflicts with an existing variable in this Suite. Please rename it.");
                    }

                    var incomingUserTemps = variables
                        .Where(v => v.Source == (int)VariableSourceEnum.UserTemp && !string.IsNullOrEmpty(v.UserVarName))
                        .Select(v => v.UserVarName.ToLower())
                        .ToList();
                    var currentLower = variable.UserVarName.ToLower();
                    if (incomingUserTemps.Count(n => n == currentLower) > 1)
                    {
                        return ValidationResult.Failure(
                            $"Variable '{variable.UserVarName}' is duplicated in the request. Please use a unique name.");
                    }
                }
                else if (variable.Source == (int)VariableSourceEnum.TestCaseOut && variable.TestCaseId.HasValue)
                {
                    bool hasConflict = testCaseOutVariables
                        .Any(v => string.Equals(v.UserVarName, variable.UserVarName, System.StringComparison.OrdinalIgnoreCase)
                               && v.TestCaseId != variable.TestCaseId.Value);
                    if (hasConflict)
                    {
                        return ValidationResult.Failure(
                            $"Variable '{variable.UserVarName}' conflicts with an existing variable in this Suite. Please rename it.");
                    }
                }
            }
            
            return ValidationResult.Success();
        }

        /// <summary>
        /// 判断变量是否已存在于数据库
        /// </summary>
        private bool IsExistingVariableInDb(long suiteId, GlobalVariableInfo variable, List<TestCaseVariableEntity> allVariables)
        {
            if (variable.Source == (int)VariableSourceEnum.UserTemp)
            {
                return allVariables.Any(v => 
                    v.SuiteId == suiteId && 
                    string.Equals(v.UserVarName, variable.UserVarName, System.StringComparison.OrdinalIgnoreCase) &&
                    v.TestCaseId == 0 && 
                    v.Source == VariableSourceEnum.UserTemp);
            }
            else if (variable.Source == (int)VariableSourceEnum.TestCaseOut && variable.TestCaseId.HasValue)
            {
                return allVariables.Any(v => 
                    v.SuiteId == suiteId && 
                    string.Equals(v.UserVarName, variable.UserVarName, System.StringComparison.OrdinalIgnoreCase) &&
                    v.TestCaseId == variable.TestCaseId.Value);
            }
            return false;
        }

        /// <summary>
        /// 提取Out参数变量
        /// </summary>
        /// <param name="allVariables">所有变量</param>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>Out参数变量列表</returns>
        /// <remarks>
        /// 功能说明：从所有变量中提取指定Suite的Out参数变量
        /// </remarks>
        public List<OutVariableInfo> ExtractOutVariables(
            List<TestCaseVariableEntity> allVariables, 
            long suiteId)
        {
            return allVariables
                .Where(v => v.SuiteId == suiteId && 
                            v.ContractType == VariableContractTypeEnum.Out && 
                            v.TestCaseId > 0)
                .Select(v => new OutVariableInfo
                {
                    TestCaseId = v.TestCaseId,
                    StepNo = v.step_no,
                    UserVarName = v.UserVarName
                })
                .ToList();
        }

        #endregion

        #region 变量保存

        /// <summary>
        /// 查找已存在的变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="variable">变量信息</param>
        /// <param name="allVariables">所有变量</param>
        /// <returns>已存在的变量实体（可能为null）</returns>
        /// <remarks>
        /// 功能说明：根据变量来源和变量名查找已存在的变量
        /// 查找规则：
        /// - 用户临时变量（source=2）：匹配 SuiteId + UserVarName + TestCaseId==0 + Source==UserTemp
        /// - TestCaseOut（source=1）：匹配 SuiteId + UserVarName + TestCaseId
        /// </remarks>
        public TestCaseVariableEntity FindExistingVariable(
            long suiteId, 
            GlobalVariableInfo variable, 
            List<TestCaseVariableEntity> allVariables)
        {
            // 用户临时变量（source=2）
            if (variable.Source == (int)VariableSourceEnum.UserTemp)
            {
                return allVariables.FirstOrDefault(v => 
                    v.SuiteId == suiteId && 
                    v.UserVarName == variable.UserVarName &&
                    v.TestCaseId == 0 && 
                    v.Source == VariableSourceEnum.UserTemp &&
                    v.step_no == variable.StepNo);
            }
            // TestCaseOut（source=1）
            else if (variable.Source == (int)VariableSourceEnum.TestCaseOut && variable.TestCaseId.HasValue)
            {
                return allVariables.FirstOrDefault(v => 
                    v.SuiteId == suiteId && 
                    v.UserVarName == variable.UserVarName &&
                    v.TestCaseId == variable.TestCaseId.Value &&
                    v.step_no == variable.StepNo);
            }
            
            return null;
        }

        /// <summary>
        /// 保存单个变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="variable">变量信息</param>
        /// <param name="allVariables">所有变量</param>
        /// <param name="testCaseVariableBLL">TestCaseVariableBLL实例</param>
        /// <returns>Task</returns>
        /// <remarks>
        /// 功能说明：保存单个变量到数据库
        /// 处理逻辑：
        /// - 用户临时变量（source=2）：
        ///   - 已存在：更新值和来源
        ///   - 不存在：创建新的临时变量
        /// - TestCaseOut（source=1）：
        ///   - 已存在：更新当前值，设置VariableState=UserOverridden
        ///   - 不存在：创建新的变量记录
        /// </remarks>
        public async Task SaveSingleVariableAsync(
            long suiteId, 
            GlobalVariableInfo variable, 
            List<TestCaseVariableEntity> allVariables,
            TestCaseVariableBLL testCaseVariableBLL)
        {
            // 查找是否已存在相同的变量
            TestCaseVariableEntity existingVariable = FindExistingVariable(suiteId, variable, allVariables);
            
            // 用户临时变量（source=2）
            if (variable.Source == (int)VariableSourceEnum.UserTemp)
            {
                if (existingVariable != null)
                {
                    // 更新值和来源
                    existingVariable.OriginalValue = variable.Value;
                    existingVariable.Source = VariableSourceEnum.UserTemp;
                    await testCaseVariableBLL.SaveForm(existingVariable);
                    LogHelper.Info($"更新用户临时变量: SuiteId={suiteId}, UserVarName={variable.UserVarName}");
                }
                else
                {
                    // 创建新的临时变量
                    await testCaseVariableBLL.SaveGlobalVariable(suiteId, variable.UserVarName, variable.Value);
                    LogHelper.Info($"创建用户临时变量: SuiteId={suiteId}, UserVarName={variable.UserVarName}");
                }
            }
            // TestCaseOut（source=1）
            else if (variable.Source == (int)VariableSourceEnum.TestCaseOut)
            {
                if (existingVariable != null)
                {
                    var resolvedValueService = new YiSha.Business.AIMCPPlaywright.VariableResolvedValueService();
                    await resolvedValueService.UpdateVariableFromPopupAsync(existingVariable, variable.Value, testCaseVariableBLL);
                    LogHelper.Info($"更新TestCaseOut变量: SuiteId={suiteId}, TestCaseId={variable.TestCaseId}, UserVarName={variable.UserVarName}");
                }
                else
                {
                    var newVariable = new TestCaseVariableEntity
                    {
                        SuiteId = suiteId,
                        TestCaseId = variable.TestCaseId ?? 0,
                        UserVarName = variable.UserVarName,
                        OriginalValue = variable.Value,
                        ResolvedValue = null,
                        ContractType = VariableContractTypeEnum.Out,
                        Source = VariableSourceEnum.TestCaseOut,
                        VariableState = VariableStateEnum.UserOverridden,
                        step_no = variable.StepNo
                    };
                    await testCaseVariableBLL.SaveForm(newVariable);
                    LogHelper.Info($"创建TestCaseOut变量: SuiteId={suiteId}, TestCaseId={variable.TestCaseId}, UserVarName={variable.UserVarName}");
                }
            }
        }

        /// <summary>
        /// 保存变量到数据库
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="variables">变量列表</param>
        /// <param name="testCaseVariableBLL">TestCaseVariableBLL实例</param>
        /// <returns>Task</returns>
        /// <remarks>
        /// 功能说明：批量保存变量到数据库
        /// 执行步骤：
        /// 1. 获取Suite对应的所有变量
        /// 2. 遍历变量列表
        /// 3. 调用SaveSingleVariableAsync保存每个变量
        /// </remarks>
        public async Task SaveVariablesToDatabaseAsync(
            long suiteId, 
            List<GlobalVariableInfo> variables,
            TestCaseVariableBLL testCaseVariableBLL)
        {
            // 获取Suite对应的所有变量
            var allVariables = await testCaseVariableBLL.GetList(new TestCaseVariableListParam());
            
            // 遍历变量列表
            foreach (var variable in variables)
            {
                if (string.IsNullOrEmpty(variable.UserVarName))
                {
                    continue;
                }
                
                await SaveSingleVariableAsync(suiteId, variable, allVariables.Data, testCaseVariableBLL);
            }
            
            LogHelper.Info($"批量保存变量完成: SuiteId={suiteId}, Count={variables.Count}");
        }

        #endregion

        #region 变量契约自动生成

        /// <summary>
        /// Auto-generate variable contracts from test steps
        /// </summary>
        /// <param name="steps">Standardized test step list</param>
        /// <returns>Auto-generated variable contracts</returns>
        /// <remarks>
        /// Function: Scan each step's action/expectation/parameter for {VarName} placeholders,
        ///           and generate VariableContract entries with OriginalValue and step_no.
        /// Logic:
        /// 1. For each step, extract the first variable from action, then expectation, as OriginalValue
        /// 2. If no variable found in text but parameter exists, use parameter as OriginalValue
        /// 3. Scan action/expectation/parameter for all {VarName} placeholders (excluding builtins)
        /// 4. Deduplicate by UserVarName across all steps
        /// </remarks>
        public YiSha.Model.APIInput.TestCase.VariableContracts AutoGenerateVariableContracts(
            List<TestCaseSteps> steps,
            ref bool stepsNeedSave,
            long suiteId = 0)
        {
            stepsNeedSave = false;
            var testCaseService = new YiSha.Service.AIMCPPlaywright.TestCaseService();
            var builtinManager = BuiltinVariableManager.Instance;
            var autoContracts = new YiSha.Model.APIInput.TestCase.VariableContracts
            {
                Variables = new List<YiSha.Model.APIInput.TestCase.VariableContract>()
            };

            var seenTypedKeys = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            // Phase B: use {varName} extraction from text, not TSC step.parameter.
            // step.parameter and step.contractType are stripped from TSC (Phase B
            // migration); variable contracts now live in TestCaseVariableEntity.
            // For each step, scan action text (→ In contracts) and expectation text
            // (→ Out contracts) for {varName} placeholders and create a contract entry
            // per occurrence. Builtins and invalid names are skipped.
            foreach (var step in steps)
            {
                AddContractsFromStepText(step.action, step.step_no, "In", testCaseService, builtinManager, seenTypedKeys, autoContracts);
                AddContractsFromStepText(step.expectation, step.step_no, "Out", testCaseService, builtinManager, seenTypedKeys, autoContracts);
            }

            return autoContracts;
        }

        /// <summary>
        /// Scan a single step field (action or expectation) for {varName} placeholders
        /// and append a VariableContract entry for each. Phase B: this is the primary
        /// (and only) source of auto-generated variable contracts.
        /// </summary>
        private void AddContractsFromStepText(
            string text,
            int stepNo,
            string contractType,
            YiSha.Service.AIMCPPlaywright.TestCaseService testCaseService,
            BuiltinVariableManager builtinManager,
            HashSet<string> seenTypedKeys,
            YiSha.Model.APIInput.TestCase.VariableContracts autoContracts)
        {
            if (string.IsNullOrEmpty(text)) return;

            var foundVars = testCaseService.ExtractVariablesFromText(text);
            if (foundVars == null) return;

            foreach (var rawVarName in foundVars)
            {
                if (builtinManager.IsBuiltinVariable(rawVarName)) continue;

                if (!IsValidVariableName(rawVarName))
                {
                    LogHelper.Warn(
                        $"AutoGenerateVariableContracts: Extracted '{rawVarName}' is not a valid variable name, skipping. Step={stepNo}");
                    continue;
                }

                var typedKey = contractType + "_" + rawVarName + "_" + stepNo;
                if (seenTypedKeys.Contains(typedKey)) continue;
                seenTypedKeys.Add(typedKey);

                var originalValue = ExtractOriginalValueFromStep(rawVarName, text, null, testCaseService, builtinManager, contractType == "Out");
                LogHelper.Info($"AutoGenerateVariableContracts: {contractType}变量 {rawVarName} Step={stepNo} OriginalValue={originalValue}");

                autoContracts.Variables.Add(new YiSha.Model.APIInput.TestCase.VariableContract
                {
                    ContractType = contractType,
                    UserVarName = rawVarName,
                    step_no = stepNo,
                    OriginalValue = originalValue
                });
            }
        }

        #endregion

        #region 变量契约处理

        /// <summary>
        /// 从步骤中提取变量值
        /// </summary>
        /// <param name="testStepComplete">标准化步骤列表</param>
        /// <returns>变量值列表</returns>
        /// <remarks>
        /// 功能说明：从自然语言中提取 {XXX} 内容
        /// 提取范围：action、expectation、parameter
        /// </remarks>
        public List<string> ExtractVariablesFromSteps(List<TestCaseSteps> testStepComplete)
        {
            var extractedVariables = new List<string>();
            var testCaseService = new YiSha.Service.AIMCPPlaywright.TestCaseService();
            
            foreach (var step in testStepComplete)
            {
                // 从action中提取
                if (!string.IsNullOrEmpty(step.action))
                {
                    var actionVariables = testCaseService.ExtractVariablesFromText(step.action);
                    extractedVariables.AddRange(actionVariables);
                }
                
                // 从expectation中提取
                if (!string.IsNullOrEmpty(step.expectation))
                {
                    var expectationVariables = testCaseService.ExtractVariablesFromText(step.expectation);
                    extractedVariables.AddRange(expectationVariables);
                }
                
                // 从parameter中提取
                if (!string.IsNullOrEmpty(step.parameter))
                {
                    var parameterVariables = testCaseService.ExtractVariablesFromText(step.parameter);
                    extractedVariables.AddRange(parameterVariables);
                }
            }
            
            LogHelper.Info($"从步骤中提取变量: Count={extractedVariables.Count}");
            return extractedVariables;
        }

        /// <summary>
        /// 更新变量契约
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="variables">变量契约列表</param>
        /// <param name="extractedVariables">提取的变量值（已废弃，保留参数兼容）</param>
        /// <param name="testStepComplete">标准化步骤列表</param>
        /// <remarks>
        /// 功能说明：更新变量契约中的OriginalValue和step_no
        /// 处理逻辑：
        /// - 从步骤的 parameter 字段获取 UserVarName
        /// - 从步骤的 action/expectation 中提取 {} 里的内容作为 OriginalValue
        /// - 建立 UserVarName → OriginalValue 的映射
        /// - step_no：从步骤列表中获取
        /// </remarks>
        public void UpdateVariableContracts(
            long testCaseId,
            List<VariableContract> variables,
            List<string> extractedVariables,
            List<TestCaseSteps> testStepComplete)
        {
            var testCaseService = new YiSha.Service.AIMCPPlaywright.TestCaseService();
            var builtinManager = BuiltinVariableManager.Instance;

            var mapping = BuildStepVariableMapping(testStepComplete, testCaseService, builtinManager);
            ApplyMappingToContracts(testCaseId, variables, mapping);
        }

        private class StepVariableMapping
        {
            public Dictionary<string, string> TypedKeyToOriginalValue { get; set; } = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            public Dictionary<string, int> TypedKeyToStepNo { get; set; } = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            public Dictionary<string, string> VarNameToOriginalValue { get; set; } = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            public Dictionary<string, int> VarNameToStepNo { get; set; } = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            public Dictionary<string, HashSet<VariableContractTypeEnum>> VarNameToContractTypes { get; set; } = new Dictionary<string, HashSet<VariableContractTypeEnum>>(StringComparer.OrdinalIgnoreCase);
        }

        private StepVariableMapping BuildStepVariableMapping(
            List<TestCaseSteps> testStepComplete,
            YiSha.Service.AIMCPPlaywright.TestCaseService testCaseService,
            BuiltinVariableManager builtinManager)
        {
            var mapping = new StepVariableMapping();

            foreach (var step in testStepComplete)
            {
                var userVarName = step.parameter;
                if (string.IsNullOrEmpty(userVarName))
                {
                    AddMappingsFromStepText(step, testCaseService, builtinManager, mapping);
                    continue;
                }

                if (!IsValidVariableName(userVarName.Trim()))
                {
                    LogHelper.Warn($"BuildStepVariableMapping: step.parameter '{userVarName}' is not a valid variable name, skipping. Step={step.step_no}");
                    continue;
                }

                if (step.contractType.HasValue)
                {
                    if (!mapping.VarNameToContractTypes.TryGetValue(userVarName, out var contractTypes))
                    {
                        contractTypes = new HashSet<VariableContractTypeEnum>();
                        mapping.VarNameToContractTypes[userVarName] = contractTypes;
                    }
                    contractTypes.Add(step.contractType.Value);

                    var typedStepKey = BuildTypedVariableKey(step.contractType.Value, userVarName);
                    mapping.TypedKeyToStepNo[typedStepKey] = step.step_no;
                }

                mapping.VarNameToStepNo[userVarName] = step.step_no;

                var originalValue = ExtractOriginalValueFromStep(userVarName, step.action, step.expectation, testCaseService, builtinManager);
                if (!string.IsNullOrEmpty(originalValue))
                {
                    mapping.VarNameToOriginalValue[userVarName] = originalValue;

                    if (step.contractType.HasValue)
                    {
                        var typedKey = BuildTypedVariableKey(step.contractType.Value, userVarName);
                        mapping.TypedKeyToOriginalValue[typedKey] = originalValue;
                        mapping.TypedKeyToStepNo[typedKey] = step.step_no;
                        LogHelper.Info($"建立映射: ContractType={step.contractType.Value}, UserVarName={userVarName}, OriginalValue={originalValue}, step_no={step.step_no}");
                    }
                    else
                    {
                        LogHelper.Info($"建立映射(无ContractType): UserVarName={userVarName}, OriginalValue={originalValue}, step_no={step.step_no}");
                    }
                }
            }

            return mapping;
        }

        private void AddMappingsFromStepText(
            TestCaseSteps step,
            YiSha.Service.AIMCPPlaywright.TestCaseService testCaseService,
            BuiltinVariableManager builtinManager,
            StepVariableMapping mapping)
        {
            var extractedVarNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            if (!string.IsNullOrEmpty(step.action))
            {
                var actionVars = testCaseService.ExtractVariablesFromText(step.action);
                if (actionVars != null)
                {
                    foreach (var v in actionVars)
                    {
                        if (!builtinManager.IsBuiltinVariable(v))
                        {
                            extractedVarNames.Add(v);
                        }
                    }
                }
            }

            if (!string.IsNullOrEmpty(step.expectation))
            {
                var expectationVars = testCaseService.ExtractVariablesFromText(step.expectation);
                if (expectationVars != null)
                {
                    foreach (var v in expectationVars)
                    {
                        if (!builtinManager.IsBuiltinVariable(v))
                        {
                            extractedVarNames.Add(v);
                        }
                    }
                }
            }

            foreach (var varName in extractedVarNames)
            {
                if (mapping.VarNameToStepNo.ContainsKey(varName))
                {
                    continue;
                }

                if (!IsValidVariableName(varName))
                {
                    LogHelper.Warn(
                        $"AddMappingsFromStepText: Extracted '{varName}' is not a valid variable name, skipping. Step={step.step_no}");
                    continue;
                }

                if (step.contractType.HasValue)
                {
                    if (!mapping.VarNameToContractTypes.TryGetValue(varName, out var contractTypes))
                    {
                        contractTypes = new HashSet<VariableContractTypeEnum>();
                        mapping.VarNameToContractTypes[varName] = contractTypes;
                    }
                    contractTypes.Add(step.contractType.Value);

                    var typedStepKey = BuildTypedVariableKey(step.contractType.Value, varName);
                    if (!mapping.TypedKeyToStepNo.ContainsKey(typedStepKey))
                    {
                        mapping.TypedKeyToStepNo[typedStepKey] = step.step_no;
                    }
                }

                mapping.VarNameToStepNo[varName] = step.step_no;

                var originalValue = ExtractOriginalValueFromStep(varName, step.action, step.expectation, testCaseService, builtinManager);

                if (!string.IsNullOrEmpty(originalValue))
                {
                    mapping.VarNameToOriginalValue[varName] = originalValue;
                }

                if (step.contractType.HasValue)
                {
                    var typedKey = BuildTypedVariableKey(step.contractType.Value, varName);
                    if (!mapping.TypedKeyToOriginalValue.ContainsKey(typedKey) && !string.IsNullOrEmpty(originalValue))
                    {
                        mapping.TypedKeyToOriginalValue[typedKey] = originalValue;
                    }
                    LogHelper.Info($"建立映射(从文本提取): ContractType={step.contractType.Value}, UserVarName={varName}, OriginalValue={originalValue ?? string.Empty}, step_no={step.step_no}");
                }
                else
                {
                    LogHelper.Info($"建立映射(从文本提取,无ContractType): UserVarName={varName}, OriginalValue={originalValue ?? string.Empty}, step_no={step.step_no}");
                }
            }
        }

        private void ApplyMappingToContracts(
            long testCaseId,
            List<VariableContract> variables,
            StepVariableMapping mapping)
        {
            foreach (var variable in variables)
            {
                if (string.IsNullOrEmpty(variable.UserVarName))
                {
                    continue;
                }

                if (!System.Enum.TryParse(variable.ContractType, true, out VariableContractTypeEnum contractType))
                {
                    LogHelper.Warn($"测试用例 {testCaseId} 变量 {variable.UserVarName} 的契约类型 {variable.ContractType} 无效");
                    continue;
                }

                var typedKey = BuildTypedVariableKey(contractType, variable.UserVarName);
                var shouldFallbackByVarName = ShouldFallbackByVarName(variable.UserVarName, mapping.VarNameToContractTypes);

                if (contractType == VariableContractTypeEnum.In)
                {
                    if (string.IsNullOrEmpty(variable.OriginalValue))
                    {
                        if (mapping.VarNameToOriginalValue.TryGetValue(variable.UserVarName, out var inOrigValue) && !string.IsNullOrEmpty(inOrigValue))
                        {
                            variable.OriginalValue = inOrigValue;
                            LogHelper.Info($"更新测试用例 {testCaseId} In变量 {variable.UserVarName} 的OriginalValue为: {variable.OriginalValue}");
                        }
                    }
                }
                else
                {
                    var hasTypedOriginalValue = mapping.TypedKeyToOriginalValue.TryGetValue(typedKey, out var originalValue);

                    if (string.IsNullOrEmpty(variable.OriginalValue) &&
                        (hasTypedOriginalValue ||
                        (shouldFallbackByVarName && mapping.VarNameToOriginalValue.TryGetValue(variable.UserVarName, out originalValue))))
                    {
                        variable.OriginalValue = originalValue;
                        LogHelper.Info($"更新测试用例 {testCaseId} Out变量 {variable.UserVarName} 的OriginalValue为: {originalValue}");
                    }
                    else if (string.IsNullOrEmpty(variable.OriginalValue))
                    {
                        LogHelper.Warn($"测试用例 {testCaseId} Out变量 {variable.UserVarName} 在步骤映射中未找到且无已有OriginalValue");
                    }
                    else
                    {
                        LogHelper.Info($"测试用例 {testCaseId} Out变量 {variable.UserVarName} 在步骤映射中未找到，保留已有OriginalValue: {variable.OriginalValue}");
                    }
                }

                var hasTypedStepNo = mapping.TypedKeyToStepNo.TryGetValue(typedKey, out var stepNo);
                if (hasTypedStepNo ||
                    (shouldFallbackByVarName && mapping.VarNameToStepNo.TryGetValue(variable.UserVarName, out stepNo)))
                {
                    if (variable.step_no == null || variable.step_no == 0)
                    {
                        variable.step_no = stepNo;
                        LogHelper.Info($"为测试用例 {testCaseId} 变量 {variable.UserVarName} 设置step_no: {stepNo}");
                    }
                }
            }
        }
        
        /// <summary>
        /// 从文本中提取第一个 {} 里的内容
        /// </summary>
        /// <param name="text">文本内容</param>
        /// <param name="testCaseService">TestCaseService实例</param>
        /// <param name="builtinManager">内置变量管理器</param>
        /// <returns>第一个变量值（{}内的内容）</returns>
        public string ExtractFirstVariableFromText(
            string text,
            YiSha.Service.AIMCPPlaywright.TestCaseService testCaseService,
            BuiltinVariableManager builtinManager)
        {
            if (string.IsNullOrEmpty(text))
            {
                return null;
            }

            var braceContents = testCaseService.ExtractBraceContents(text);
            if (braceContents != null && braceContents.Any())
            {
                return braceContents.First();
            }

            var compositeValue = ExtractCompositeVariableTemplate(text);
            if (!string.IsNullOrEmpty(compositeValue))
            {
                return compositeValue;
            }
            
            var variables = testCaseService.ExtractVariablesFromText(text);
            if ((variables == null || variables.Count == 0) &&
                (text.Contains("{{") || text.Contains("}}")))
            {
                var normalizedText = text.Replace("{{", "{").Replace("}}", "}");
                variables = testCaseService.ExtractVariablesFromText(normalizedText);
            }

            if (variables != null && variables.Count > 0)
            {
                foreach (var varName in variables)
                {
                    if (!builtinManager.IsBuiltinVariable(varName))
                    {
                        return varName;
                    }
                }
            }
            
            return null;
        }

        private string ExtractCompositeVariableTemplate(string text)
        {
            if (string.IsNullOrEmpty(text))
            {
                return null;
            }

            // 兼容前端复合写法：{{A}{B}{C}} -> A{B}{C}
            var match = Regex.Match(text, @"\{\{(.+?)\}\}");
            if (!match.Success || match.Groups.Count < 2)
            {
                return null;
            }

            var wrappedContent = "{" + match.Groups[1].Value + "}";
            var parts = Regex.Matches(wrappedContent, @"\{([^{}]+)\}")
                .Cast<Match>()
                .Where(m => m.Groups.Count > 1)
                .Select(m => m.Groups[1].Value.Trim())
                .Where(v => !string.IsNullOrEmpty(v))
                .ToList();

            if (!parts.Any())
            {
                return null;
            }

            var firstPart = parts.First();
            var restPart = string.Concat(parts.Skip(1).Select(v => $"{{{v}}}"));
            return firstPart + restPart;
        }

        private string BuildTypedVariableKey(VariableContractTypeEnum contractType, string userVarName)
        {
            return $"{(int)contractType}:{userVarName?.Trim()}";
        }

        public static bool IsValidVariableName(string name)
        {
            if (string.IsNullOrEmpty(name)) return false;
            if (name.Length > 64) return false;
            if (!char.IsLetter(name[0]) && name[0] != '_') return false;
            foreach (char c in name)
            {
                if (!char.IsLetterOrDigit(c) && c != '_') return false;
            }
            return true;
        }

        public string ExtractOriginalValueFromStep(string userVarName, string action, string expectation, YiSha.Service.AIMCPPlaywright.TestCaseService testCaseService, BuiltinVariableManager builtinManager, bool isOutVariable = true)
        {
            foreach (var text in new[] { action, expectation })
            {
                if (string.IsNullOrEmpty(text)) continue;
                string result = ExtractFirstBraceGroup(text);
                if (!string.IsNullOrEmpty(result))
                {
                    return result;
                }
            }

            return "{" + userVarName + "}";
        }

        private static string ExtractFirstBraceGroup(string text)
        {
            /* Design contract: step action text may contain {{X}} as a variable placeholder
             * boundary. The outer {{}} marks the variable; inner X may include builtin
             * placeholders like {random} or {timestamp}. Return the ENTIRE outermost brace
             * group verbatim — preserve both single-brace {X} and double-brace {{X}} forms.
             *
             * P-Fix-DoubleBracePreserve: previously this method skipped {{ and }} as if they
             * were Python f-string escapes, which stripped one brace layer and corrupted
             * OriginalValue (e.g., {{random}} → null → fallback to {userVarName}). That
             * behavior was wrong for NL step text — {{}} here is a variable boundary, not
             * a Python escape. Track depth by counting all { and } characters. */
            int depth = 0;
            int start = -1;
            for (int i = 0; i < text.Length; i++)
            {
                if (text[i] == '{')
                {
                    if (depth == 0) start = i;
                    depth++;
                }
                else if (text[i] == '}')
                {
                    if (depth > 0)
                    {
                        depth--;
                        if (depth == 0 && start >= 0)
                        {
                            return text.Substring(start, i - start + 1);
                        }
                    }
                }
            }
            return null;
        }

        private static readonly System.Text.RegularExpressions.Regex TimestampPattern = new System.Text.RegularExpressions.Regex(
            @"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", System.Text.RegularExpressions.RegexOptions.Compiled);

        private static bool LooksLikeResolvedValue(string content)
        {
            if (string.IsNullOrEmpty(content)) return false;
            if (IsValidVariableName(content)) return false;
            if (TimestampPattern.IsMatch(content)) return true;
            if (content.Length > 64) return true;
            if (content.Contains(' ') && content.Any(char.IsDigit)) return true;
            if (content.Any(c => c == ':' && char.IsDigit(c))) return true;
            return false;
        }

        private bool ShouldFallbackByVarName(
            string userVarName,
            Dictionary<string, HashSet<VariableContractTypeEnum>> varNameToContractTypes)
        {
            if (string.IsNullOrWhiteSpace(userVarName))
            {
                return false;
            }

            if (!varNameToContractTypes.TryGetValue(userVarName, out var contractTypes))
            {
                // 历史步骤里没有 contractType 信息，允许回退
                return true;
            }

            // 只有单一 ContractType 时，变量名匹配不歧义，可回退
            return contractTypes.Count <= 1;
        }

        #endregion

        #region 变量替换

        /// <summary>
        /// 获取In参数变量
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="testCaseVariableBLL">TestCaseVariableBLL实例</param>
        /// <returns>In参数变量列表</returns>
        /// <remarks>
        /// 功能说明：从数据库获取指定测试用例的In参数变量
        /// </remarks>
        public async Task<List<TestCaseVariableEntity>> GetInParameterVariablesAsync(
            long testCaseId,
            TestCaseVariableBLL testCaseVariableBLL)
        {
            var inVariables = await testCaseVariableBLL.GetList(new TestCaseVariableListParam
            {
                TestCaseId = testCaseId,
                ContractType = VariableContractTypeEnum.In
            });
            
            LogHelper.Info($"获取测试用例 {testCaseId} 的In参数变量: Count={inVariables.Data?.Count ?? 0}");
            return inVariables.Data;
        }

        /// <summary>
        /// 从变量池获取变量值
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="inVariables">In参数变量列表</param>
        /// <returns>变量值字典</returns>
        /// <remarks>
        /// 功能说明：从全局变量池获取In参数的变量值
        /// </remarks>
        public async Task<Dictionary<string, string>> GetVariableValuesFromPoolAsync(
            long suiteId,
            long testCaseId,
            List<TestCaseVariableEntity> inVariables)
        {
            var variableValues = new Dictionary<string, string>();
            
            foreach (var variable in inVariables)
            {
                var value = !string.IsNullOrEmpty(variable.ResolvedValue) ? variable.ResolvedValue : variable.OriginalValue;
                
                if (!string.IsNullOrEmpty(value))
                {
                    variableValues[variable.UserVarName] = value;
                }
            }
            
            LogHelper.Info($"从DB获取变量值: SuiteId={suiteId}, TestCaseId={testCaseId}, Count={variableValues.Count}");
            return variableValues;
        }

        /// <summary>
        /// 替换步骤中的变量占位符
        /// </summary>
        /// <param name="testStepComplete">标准化步骤列表</param>
        /// <param name="variableValues">变量值字典</param>
        /// <returns>替换后的步骤列表</returns>
        /// <remarks>
        /// 功能说明：替换自然语言中的变量占位符
        /// 替换范围：action、expectation、parameter
        /// </remarks>
        public List<TestCaseSteps> ReplaceVariablesInSteps(
            List<TestCaseSteps> testStepComplete,
            Dictionary<string, string> variableValues)
        {
            return ReplaceDeterministicAndUserVariablesInSteps(testStepComplete, variableValues, null);
        }

        /// <summary>
        /// 替换确定性变量和用户变量，并记录确定性变量的映射
        /// </summary>
        /// <param name="testStepComplete">标准化步骤列表</param>
        /// <param name="variableValues">变量值字典</param>
        /// <param name="deterministicValueToNameMapping">确定性变量值→变量名的映射（输出参数）</param>
        /// <returns>替换后的步骤列表</returns>
        /// <remarks>
        /// 功能说明：替换确定性变量和用户变量，并记录确定性变量的映射
        /// 替换范围：action、expectation、parameter
        /// 场景：Run From Standard时，需要记录确定性变量的映射，
        ///       以便后续SmartReplace算法将值还原为{变量名}
        /// </remarks>
        public List<TestCaseSteps> ReplaceDeterministicAndUserVariablesInSteps(
            List<TestCaseSteps> testStepComplete,
            Dictionary<string, string> variableValues,
            Dictionary<string, string> deterministicValueToNameMapping)
        {
            var testCaseService = new YiSha.Service.AIMCPPlaywright.TestCaseService();
            var replacedSteps = new List<TestCaseSteps>();
            
            foreach (var step in testStepComplete)
            {
                var newStep = new TestCaseSteps
                {
                    step_no = step.step_no,
                    action = step.action,
                    expectation = step.expectation,
                    parameter = step.parameter
                };
                
                if (deterministicValueToNameMapping != null)
                {
                    if (!string.IsNullOrEmpty(newStep.action))
                    {
                        newStep.action = testCaseService.ReplaceDeterministicAndUserVariablesInNaturalLanguage(newStep.action, variableValues, deterministicValueToNameMapping);
                    }
                    if (!string.IsNullOrEmpty(newStep.expectation))
                    {
                        newStep.expectation = testCaseService.ReplaceDeterministicAndUserVariablesInNaturalLanguage(newStep.expectation, variableValues, deterministicValueToNameMapping);
                    }
                    if (!string.IsNullOrEmpty(newStep.parameter))
                    {
                        newStep.parameter = testCaseService.ReplaceDeterministicAndUserVariablesInNaturalLanguage(newStep.parameter, variableValues, deterministicValueToNameMapping);
                    }
                }
                else
                {
                    if (!string.IsNullOrEmpty(newStep.action))
                    {
                        newStep.action = testCaseService.ReplaceVariablesInNaturalLanguage(newStep.action, variableValues);
                    }
                    if (!string.IsNullOrEmpty(newStep.expectation))
                    {
                        newStep.expectation = testCaseService.ReplaceVariablesInNaturalLanguage(newStep.expectation, variableValues);
                    }
                    if (!string.IsNullOrEmpty(newStep.parameter))
                    {
                        newStep.parameter = testCaseService.ReplaceVariablesInNaturalLanguage(newStep.parameter, variableValues);
                    }
                }
                
                replacedSteps.Add(newStep);
            }
            
            LogHelper.Info($"替换步骤中的变量: Count={replacedSteps.Count}");
            return replacedSteps;
        }

        #endregion
    }
}
