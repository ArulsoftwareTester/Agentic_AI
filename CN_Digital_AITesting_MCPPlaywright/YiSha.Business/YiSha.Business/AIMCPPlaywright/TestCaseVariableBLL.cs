using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    public class TestCaseVariableBLL
    {
        private TestCaseVariableService testCaseVariableService = new TestCaseVariableService();
        private TestCaseBLL testCaseBLL = new TestCaseBLL();

        #region 获取数据
        public async Task<TData<List<TestCaseVariableEntity>>> GetList(TestCaseVariableListParam param)
        {
            TData<List<TestCaseVariableEntity>> obj = new TData<List<TestCaseVariableEntity>>();
            obj.Data = await testCaseVariableService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestCaseVariableEntity>> GetEntity(long id)
        {
            TData<TestCaseVariableEntity> obj = new TData<TestCaseVariableEntity>();
            obj.Data = await testCaseVariableService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData<List<TestCaseVariableEntity>>> GetByTestCaseId(long testCaseId, long suiteId = 0)
        {
            TData<List<TestCaseVariableEntity>> obj = new TData<List<TestCaseVariableEntity>>();
            obj.Data = await testCaseVariableService.GetByTestCaseId(testCaseId, suiteId);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<List<TestCaseVariableEntity>> GetBySuiteId(long suiteId, VariableContractTypeEnum? contractType = null)
        {
            return await testCaseVariableService.GetBySuiteId(suiteId, contractType);
        }

        /// <summary>
        /// UPSERT 单条变量契约（Phase B Task B7.1）
        /// 按 (TestCaseId, SuiteId, step_no) 定位行：存在则更新 UserVarName / ContractType，否则插入新行。
        /// </summary>
        /// <param name="input">契约输入</param>
        /// <returns>操作结果，Data 返回实体 Id 字符串</returns>
        public async Task<TData<string>> UpdateContractAsync(TestCaseVariableContractInput input)
        {
            TData<string> obj = new TData<string>();

            if (input == null || input.TestCaseId <= 0)
            {
                obj.Tag = 0;
                obj.Message = "TestCaseId is required";
                return obj;
            }

            VariableContractTypeEnum contractType;
            if (!System.Enum.TryParse<VariableContractTypeEnum>(input.ContractType, true, out contractType)
                || !System.Enum.IsDefined(typeof(VariableContractTypeEnum), contractType))
            {
                obj.Tag = 0;
                obj.Message = $"Invalid ContractType value: {input.ContractType}";
                return obj;
            }

            if (string.IsNullOrWhiteSpace(input.UserVarName))
            {
                obj.Tag = 0;
                obj.Message = "UserVarName is required";
                return obj;
            }

            try
            {
                var existing = await testCaseVariableService.GetByTestCaseIdAndStepNo(
                    input.TestCaseId, input.SuiteId, input.step_no);

                if (existing != null)
                {
                    existing.SuiteId = input.SuiteId > 0 ? input.SuiteId : existing.SuiteId;
                    existing.UserVarName = input.UserVarName;
                    existing.ContractType = contractType;
                    existing.step_no = input.step_no;
                    await existing.Modify();
                    await testCaseVariableService.SaveForm(existing);
                    obj.Data = existing.Id.ParseToString();
                }
                else
                {
                    var entity = new TestCaseVariableEntity
                    {
                        TestCaseId = input.TestCaseId,
                        SuiteId = input.SuiteId,
                        step_no = input.step_no,
                        UserVarName = input.UserVarName,
                        ContractType = contractType
                    };
                    // Id must stay unset: the service branches Insert/Update on Id
                    // and calls entity.Create() itself on the Insert branch.
                    await testCaseVariableService.SaveForm(entity);
                    obj.Data = entity.Id.ParseToString();
                }
                obj.Tag = 1;
            }
            catch (System.Exception ex)
            {
                LogHelper.Error($"UpdateContractAsync failed for TestCaseId={input.TestCaseId}, step_no={input.step_no}: {ex.Message}", ex);
                obj.Tag = 0;
                obj.Message = ex.Message;
            }
            return obj;
        }

        /// <summary>
        /// 删除单条变量契约（Phase B Task B7.2）
        /// 按 (TestCaseId, SuiteId, step_no) 删除匹配行（软删除 BaseIsDelete=1）。
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID（&lt;=0 时不参与筛选）</param>
        /// <param name="stepNo">步骤序号</param>
        /// <returns>操作结果</returns>
        public async Task<TData> DeleteContractAsync(long testCaseId, long suiteId, int stepNo)
        {
            TData obj = new TData();
            if (testCaseId <= 0)
            {
                obj.Tag = 0;
                obj.Message = "TestCaseId is required";
                return obj;
            }
            try
            {
                var rowsAffected = await testCaseVariableService.DeleteByTestCaseIdAndStepNo(testCaseId, suiteId, stepNo);
                obj.Tag = 1;
                obj.Description = $"Deleted {rowsAffected} row(s)";
            }
            catch (System.Exception ex)
            {
                LogHelper.Error($"DeleteContractAsync failed for TestCaseId={testCaseId}, step_no={stepNo}: {ex.Message}", ex);
                obj.Tag = 0;
                obj.Message = ex.Message;
            }
            return obj;
        }

        /// <summary>
        /// 获取指定 (TestCaseId, SuiteId) 的全部变量契约（Phase B Task B7.3）
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID（&lt;=0 时不参与筛选）</param>
        /// <returns>变量契约列表</returns>
        public async Task<TData<List<TestCaseVariableEntity>>> GetContractsAsync(long testCaseId, long suiteId)
        {
            return await GetByTestCaseId(testCaseId, suiteId);
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestCaseVariableEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCaseVariableService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCaseVariableService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> SaveVariableContracts(long testCaseId, long suiteId, string variableContracts)
        {
            TData obj = new TData();
            await testCaseVariableService.SaveVariableContracts(testCaseId, suiteId, variableContracts);
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// Save variable contracts with step-based extraction and optional auto-generation
        /// </summary>
        /// <param name="testCaseId">Test case ID</param>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="steps">Standardized test step list</param>
        /// <param name="existingContracts">Existing variable contracts JSON string</param>
        /// <param name="autoGenerate">Whether to auto-generate missing variable contracts</param>
        /// <remarks>
        /// Function: Orchestrator method that combines ExtractVariablesFromSteps + UpdateVariableContracts
        ///           + optional AutoGenerateVariableContracts + SaveVariableContracts into a single flow.
        /// Flow:
        /// 1. If steps are available, extract variables and update contracts from steps
        /// 2. If autoGenerate=true, merge auto-generated contracts into existing contracts (dedup by UserVarName)
        /// 3. Call UpdateVariableContracts to sync OriginalValue and step_no from steps
        /// 4. Persist the final contracts via SaveVariableContracts
        /// Error handling: Step processing errors are caught and logged; SaveVariableContracts is always attempted
        /// Guard (P0): when autoGenerate=true with empty existingContracts, skip if DB already has
        /// contracts — Batch Run must not rebuild OriginalValue from step prose and overwrite
        /// user-configured TestCaseVariableEntity rows.
        /// </remarks>
        public async Task<TData> SaveVariableContractsFromStepsAsync(
            long testCaseId,
            long suiteId,
            List<TestCaseSteps> steps,
            string existingContracts,
            bool autoGenerate = false)
        {
            TData obj = new TData();

            if (suiteId <= 0)
            {
                obj.Tag = 1;
                return obj;
            }

            if (string.IsNullOrEmpty(existingContracts) && !autoGenerate)
            {
                obj.Tag = 1;
                return obj;
            }

            /* P0: Batch Run / empty-payload autoGenerate must not wipe or rewrite configured contracts.
             * Frontend-supplied existingContracts still proceeds (explicit save / merge path). */
            if (autoGenerate && string.IsNullOrEmpty(existingContracts))
            {
                var dbContracts = await testCaseVariableService.GetByTestCaseId(testCaseId, suiteId);
                if (dbContracts != null && dbContracts.Count > 0)
                {
                    LogHelper.Info(
                        $"[SaveVariableContractsFromStepsAsync] Skip auto-generate overwrite: " +
                        $"TestCaseId={testCaseId}, SuiteId={suiteId}, ExistingCount={dbContracts.Count}");
                    obj.Tag = 1;
                    return obj;
                }
            }

            // Check if test case is locked
            var testCaseEntity = await testCaseBLL.GetEntity(testCaseId);
            if (testCaseEntity.Data != null && testCaseEntity.Data.IsLockQuery)
            {
                // For locked test cases, skip variable extraction and contract update
                // The locked script will be handled separately in the job
                LogHelper.Info($"测试用例 {testCaseId} 已锁定，跳过变量契约更新");
                
                try
                {
                    await testCaseVariableService.SaveVariableContracts(testCaseId, suiteId, existingContracts);
                    LogHelper.Info($"测试用例 {testCaseId} 变量契约保存成功");
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"SaveVariableContracts failed in orchestrator for TestCaseId {testCaseId}: {ex.Message}", ex);
                }
                
                obj.Tag = 1;
                return obj;
            }

            if (steps != null && steps.Count > 0)
            {
                try
                {
                    var manager = new TestCaseVariableManager();
                    // 变量提取使用当前步骤，OriginalValue提取优先使用原始步骤
                    var extractedVariables = manager.ExtractVariablesFromSteps(steps);

                    LogHelper.Info($"[SaveVariableContractsFromStepsAsync] TestCaseId={testCaseId}, StepsCount={steps?.Count ?? 0}, StepsWithParameter={steps?.Count(s => !string.IsNullOrEmpty(s.parameter)) ?? 0}");
                    foreach (var s in steps ?? Enumerable.Empty<TestCaseSteps>())
                    {
                        if (!string.IsNullOrEmpty(s.parameter))
                        {
                            LogHelper.Info($"[SaveVariableContractsFromStepsAsync] TestCaseId={testCaseId}, Step {s.step_no}: parameter='{s.parameter}', contractType={s.contractType}");
                        }
                    }

                    VariableContracts variableContractsObj;
                    if (!string.IsNullOrEmpty(existingContracts))
                    {
                        variableContractsObj = Newtonsoft.Json.JsonConvert.DeserializeObject<VariableContracts>(existingContracts);
                    }
                    else
                    {
                        variableContractsObj = new VariableContracts { Variables = new List<VariableContract>() };
                    }

                    if (variableContractsObj != null && variableContractsObj.Variables != null)
                    {
                        if (autoGenerate)
                        {
                            bool stepsNeedSave = false;
                            var autoContracts = manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId);
                            if (stepsNeedSave)
                            {
                                LogHelper.Info($"[SaveVariableContractsFromStepsAsync] Steps were restored from polluted placeholders, saving back to TestCase. TestCaseId={testCaseId}");
                            }
                            if (autoContracts?.Variables != null && autoContracts.Variables.Count > 0)
                            {
                                var existingTypedKeys = new HashSet<string>(
                                    variableContractsObj.Variables
                                        .Where(v => !string.IsNullOrEmpty(v.UserVarName) && !string.IsNullOrEmpty(v.ContractType))
                                        .Select(v => v.ContractType + "_" + v.UserVarName + "_" + (v.step_no ?? 0)),
                                    StringComparer.OrdinalIgnoreCase);
                                var frontendCount = variableContractsObj.Variables.Count;

                                foreach (var autoVar in autoContracts.Variables)
                                {
                                    if (string.IsNullOrEmpty(autoVar.UserVarName)) continue;
                                    var typedKey = autoVar.ContractType + "_" + autoVar.UserVarName + "_" + (autoVar.step_no ?? 0);
                                    if (!existingTypedKeys.Contains(typedKey))
                                    {
                                        variableContractsObj.Variables.Add(autoVar);
                                        existingTypedKeys.Add(typedKey);
                                    }
                                }

                                var supplementedCount = variableContractsObj.Variables.Count - frontendCount;
                                LogHelper.Info($"测试用例 {testCaseId} 合并自动生成变量契约完成，前端提供={frontendCount}，自动补充={supplementedCount}");
                            }
                        }

                        // 更新变量契约时使用原始步骤提取 OriginalValue
                        manager.UpdateVariableContracts(testCaseId, variableContractsObj.Variables, extractedVariables, steps);
                        existingContracts = Newtonsoft.Json.JsonConvert.SerializeObject(variableContractsObj);
                        LogHelper.Info($"测试用例 {testCaseId} 变量契约更新完成，共 {variableContractsObj.Variables.Count} 个变量");

                        /* Avoid calling Save with Variables=[] which would orphan-delete existing DB contracts
                         * (seen in Run Standard when standardized steps lost parameter before sync fix). */
                        if (variableContractsObj.Variables.Count == 0)
                        {
                            LogHelper.Warn(
                                $"测试用例 {testCaseId} 变量契约更新结果为空，跳过 SaveVariableContracts 以免清空已有契约");
                            obj.Tag = 1;
                            return obj;
                        }
                    }
                    else
                    {
                        LogHelper.Warn($"测试用例 {testCaseId} 变量契约解析失败");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"SaveVariableContractsFromStepsAsync failed for TestCaseId {testCaseId}: {ex.Message}", ex);
                    obj.Tag = 0;
                    obj.Message = $"Variable contract processing failed: {ex.Message}";
                    return obj;
                }
            }
            else
            {
                LogHelper.Warn($"测试用例 {testCaseId} 没有有效的测试步骤，跳过变量契约更新");
            }

            try
            {
                await testCaseVariableService.SaveVariableContracts(testCaseId, suiteId, existingContracts);
                LogHelper.Info($"测试用例 {testCaseId} 变量契约保存成功");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"SaveVariableContracts failed in orchestrator for TestCaseId {testCaseId}: {ex.Message}", ex);
            }

            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// 保存全局临时变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="userVarName">用户变量名</param>
        /// <param name="value">变量值</param>
        /// <returns>操作结果</returns>
        /// <remarks>
        /// 功能说明：保存用户临时添加的全局变量（source=2），用于Debug模式
        /// 实现步骤：
        /// 1. 创建一个新的 TestCaseVariableEntity 实体
        /// 2. 设置相关字段：SuiteId、ContractType、UserVarName、OriginalValue、Source等
        /// 3. 保存到数据库
        /// 输入：
        /// - suiteId：Suite的ID
        /// - userVarName：用户变量名
        /// - value：变量值
        /// 输出：
        /// - TData对象：包含操作结果
        /// </remarks>
        public async Task<TData> SaveGlobalVariable(long suiteId, string userVarName, string value)
        {
            TData obj = new TData();
            
            // 创建临时变量实体
            var entity = new TestCaseVariableEntity
            {
                SuiteId = suiteId,
                TestCaseId = 0, // 表示没有关联的测试用例
                ContractType = VariableContractTypeEnum.Out, // 临时变量视为Out参数
                UserVarName = userVarName,
                OriginalValue = value,
                Source = VariableSourceEnum.UserTemp // 用户临时添加的变量
            };
            
            await testCaseVariableService.SaveForm(entity);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        public async Task<string> EnrichVariableContractsAsync(long testCaseId, string variableContracts)
        {
            if (string.IsNullOrEmpty(variableContracts) || testCaseId <= 0)
            {
                return variableContracts;
            }

            var steps = await DecodeStepsFromDbAsync(testCaseId);
            if (steps == null || !steps.Any())
            {
                return variableContracts;
            }

            return EnrichVariableContractsFromSteps(testCaseId, variableContracts, steps);
        }

        public async Task<List<TestCaseSteps>> DecodeStepsFromDbAsync(long testCaseId)
        {
            var testCaseEntity = await testCaseBLL.GetEntity(testCaseId);
            if (testCaseEntity.Data == null)
            {
                return null;
            }
            return DecodeStepsFromDbAsyncWithEntity(testCaseEntity.Data);
        }

        private List<TestCaseSteps> DecodeStepsFromDbAsyncWithEntity(TestCaseEntity testCaseEntity)
        {
            if (testCaseEntity == null || string.IsNullOrEmpty(testCaseEntity.TestStepComplete))
            {
                return null;
            }

            var testStepComplete = testCaseEntity.TestStepComplete;
            var isBase64 = YiSha.Util.SecurityHelper.IsBase64String(testStepComplete);
            LogHelper.Info($"[DecodeStepsFromDbAsyncWithEntity] TestCaseId={testCaseEntity.Id}, IsBase64={isBase64}, Length={testStepComplete.Length}");

            string jsonContent = testStepComplete;
            if (isBase64)
            {
                try
                {
                    jsonContent = YiSha.Util.SecurityHelper.Base64Decoded(testStepComplete);
                }
                catch (FormatException)
                {
                    jsonContent = testStepComplete;
                }
            }

            try
            {
                var testStepEntity = Newtonsoft.Json.JsonConvert.DeserializeObject<TestStepEntity>(jsonContent);
                if (testStepEntity?.steps != null && testStepEntity.steps.Any())
                {
                    var stepsWithParam = testStepEntity.steps.Count(s => !string.IsNullOrEmpty(s.parameter));
                    LogHelper.Info($"[DecodeStepsFromDbAsyncWithEntity] TestCaseId={testCaseEntity.Id}, JSON parse OK, StepsCount={testStepEntity.steps.Count}, StepsWithParameter={stepsWithParam}");
                    return testStepEntity.steps.ToList();
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"DecodeStepsFromDbAsyncWithEntity: TestCaseId={testCaseEntity.Id}, Failed to decode TestStepComplete: {ex.Message}");
                return new List<TestCaseSteps>();
            }

            return ParsePlainTextSteps(testStepComplete);
        }

        private List<TestCaseSteps> ParsePlainTextSteps(string text)
        {
            if (string.IsNullOrEmpty(text)) return null;

            var steps = new List<TestCaseSteps>();
            var matches = System.Text.RegularExpressions.Regex.Matches(text, @"(\d+)\.\s*(.+?)(?=\s+\d+\.|$)");

            foreach (System.Text.RegularExpressions.Match match in matches)
            {
                if (!int.TryParse(match.Groups[1].Value, out int stepNo)) continue;
                var action = match.Groups[2].Value.Trim();
                if (string.IsNullOrEmpty(action)) continue;

                steps.Add(new TestCaseSteps
                {
                    step_no = stepNo,
                    action = action,
                    expectation = null,
                    parameter = null,
                    mcptool = null,
                    contractType = null
                });
            }

            return steps.Any() ? steps : null;
        }

        private string EnrichVariableContractsFromSteps(long testCaseId, string variableContracts, List<TestCaseSteps> steps)
        {
            if (string.IsNullOrEmpty(variableContracts) || steps == null || !steps.Any())
            {
                return variableContracts;
            }

            var variableContractsObj = Newtonsoft.Json.JsonConvert.DeserializeObject<VariableContracts>(variableContracts);
            if (variableContractsObj?.Variables == null || !variableContractsObj.Variables.Any())
            {
                return variableContracts;
            }

            var manager = new TestCaseVariableManager();
            var extractedVariables = manager.ExtractVariablesFromSteps(steps);
            try
            {
                manager.UpdateVariableContracts(testCaseId, variableContractsObj.Variables, extractedVariables, steps);
            }
            catch (System.Exception ex)
            {
                LogHelper.Error($"EnrichVariableContractsFromSteps: UpdateVariableContracts failed for testCaseId={testCaseId}", ex);
            }

            var hasParameter = steps.Any(s => !string.IsNullOrEmpty(s.parameter));
            if (!hasParameter)
            {
                EnrichVariableContractsFromPlainText(variableContractsObj.Variables, steps);
            }

            return Newtonsoft.Json.JsonConvert.SerializeObject(variableContractsObj);
        }

        private void EnrichVariableContractsFromPlainText(List<VariableContract> variables, List<TestCaseSteps> steps)
        {
            var builtinManager = BuiltinVariableManager.Instance;
            var testCaseService = new TestCaseService();

            var stepVariableMap = new List<(int StepNo, string VariableName, string OriginalValue)>();
            foreach (var step in steps)
            {
                var textToSearch = step.action ?? "";
                var braceContents = testCaseService.ExtractVariablesFromText(textToSearch);
                if (braceContents == null || !braceContents.Any()) continue;

                foreach (var content in braceContents)
                {
                    if (builtinManager.IsBuiltinVariable(content)) continue;
                    stepVariableMap.Add((step.step_no, content, "{" + content + "}"));
                }
            }

            var usedIndices = new HashSet<int>();
            foreach (var variable in variables)
            {
                if (!string.IsNullOrEmpty(variable.OriginalValue)) continue;
                if (string.IsNullOrEmpty(variable.UserVarName)) continue;

                for (int i = 0; i < stepVariableMap.Count; i++)
                {
                    if (usedIndices.Contains(i)) continue;
                    var sv = stepVariableMap[i];
                    variable.OriginalValue = sv.OriginalValue;
                    usedIndices.Add(i);
                    LogHelper.Info($"EnrichVariableContractsFromPlainText: UserVarName={variable.UserVarName}, OriginalValue={sv.OriginalValue}, step_no={sv.StepNo}");
                    break;
                }
            }
        }
        #endregion

        #region Suite级Out变量唯一性校验
        public class DuplicateOutVariableInfo
        {
            public string UserVarName { get; set; }
            public List<DuplicateOutVariableDetail> Duplicates { get; set; } = new List<DuplicateOutVariableDetail>();
        }

        public class DuplicateOutVariableDetail
        {
            public long TestCaseId { get; set; }
            public string TestCaseName { get; set; }
            public int? StepNo { get; set; }
        }

        public async Task<TData<List<DuplicateOutVariableInfo>>> ValidateSuiteOutVariableUniquenessAsync(long suiteId)
        {
            var result = new TData<List<DuplicateOutVariableInfo>>();

            if (suiteId <= 0)
            {
                result.Tag = 1;
                result.Data = new List<DuplicateOutVariableInfo>();
                return result;
            }

            var allOutVars = await testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.Out);
            if (allOutVars == null || !allOutVars.Any())
            {
                result.Tag = 1;
                result.Data = new List<DuplicateOutVariableInfo>();
                return result;
            }

            var duplicates = allOutVars
                .Where(v => !string.IsNullOrEmpty(v.UserVarName))
                .GroupBy(v => v.UserVarName, StringComparer.OrdinalIgnoreCase)
                .Where(g => g.Count() > 1)
                .Select(g => new DuplicateOutVariableInfo
                {
                    UserVarName = g.Key,
                    Duplicates = g.Select(v => new DuplicateOutVariableDetail
                    {
                        TestCaseId = v.TestCaseId,
                        StepNo = v.step_no
                    }).ToList()
                }).ToList();

            if (duplicates.Any())
            {
                var details = string.Join("; ", duplicates.Select(d =>
                    $"'{d.UserVarName}' used by cases: {string.Join(", ", d.Duplicates.Select(x => $"Case{x.TestCaseId}(step{x.StepNo})"))}"));
                result.Tag = 0;
                result.Message = $"Duplicate Out variables in Suite: {details}";
                result.Data = duplicates;
                return result;
            }

            result.Tag = 1;
            result.Data = new List<DuplicateOutVariableInfo>();
            return result;
        }
        #endregion
    }
}