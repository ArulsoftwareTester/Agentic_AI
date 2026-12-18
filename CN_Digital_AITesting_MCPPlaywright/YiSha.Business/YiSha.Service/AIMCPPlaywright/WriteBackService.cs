using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright.VariableReplacement;

namespace YiSha.Service.AIMCPPlaywright
{
    public class WriteBackService : RepositoryFactory
    {
        private readonly BuiltinVariableManager _builtinManager = GlobalContext.ServiceProvider?.GetService<BuiltinVariableManager>() ?? BuiltinVariableManager.Instance;

        public async Task<TData<WriteBackPreviewModel>> GetWriteBackPreviewAsync(long testCaseId, long suiteId)
        {
            var result = new TData<WriteBackPreviewModel>();

            try
            {
                var testCase = await GetTestCaseEntityAsync(testCaseId);
                if (testCase == null)
                {
                    result.Tag = 0;
                    result.Message = "Test case not found";
                    return result;
                }

                if (string.IsNullOrEmpty(testCase.TestStepComplete))
                {
                    result.Tag = 0;
                    result.Message = "Test case has no steps, write-back is not allowed";
                    return result;
                }

                List<TestCaseSteps> targetSteps = DecodeTestStepComplete(testCase.TestStepComplete);
                if (targetSteps == null || !targetSteps.Any())
                {
                    result.Tag = 0;
                    result.Message = "Test case has no steps, write-back is not allowed";
                    return result;
                }

                List<TestCaseSteps> sourceSteps = ParseTestCaseDetailToSteps(testCase.TestCaseDetail);

                var variables = await GetTestCaseVariablesAsync(testCaseId, suiteId);

                var writeBackProcessor = VariableProcessorFactory.CreateStepReverse();
                targetSteps = writeBackProcessor.ProcessStepsForWriteBack(targetSteps, variables);

                string targetTestCaseDetail = GenerateTestCaseDetailFromSteps(targetSteps);
                string targetExpectedResult = GenerateExpectedResultFromSteps(targetSteps);

                var variableMappings = BuildVariableMappings(variables, targetSteps);

                int actionChangedCount = 0;
                int expectationChangedCount = 0;
                int deterministicValuesRestoredCount = 0;
                int maxSteps = Math.Max(sourceSteps.Count, targetSteps.Count);
                for (int i = 0; i < maxSteps; i++)
                {
                    if (i < sourceSteps.Count && i < targetSteps.Count)
                    {
                        if (sourceSteps[i].action != targetSteps[i].action) actionChangedCount++;
                        if (sourceSteps[i].expectation != targetSteps[i].expectation) expectationChangedCount++;
                    }
                }

                deterministicValuesRestoredCount = variableMappings.Count(m =>
                    m.IsPreserved && !string.IsNullOrEmpty(m.ResolvedValue) && m.ResolvedValue != m.OriginalValue);

                bool hasDifferences = actionChangedCount > 0 || expectationChangedCount > 0
                    || sourceSteps.Count != targetSteps.Count;

                var preview = new WriteBackPreviewModel
                {
                    TestCaseId = testCaseId,
                    TestName = testCase.TestName,
                    SourceSteps = sourceSteps,
                    TargetSteps = targetSteps,
                    SourceTestCaseDetail = testCase.TestCaseDetail ?? string.Empty,
                    TargetTestCaseDetail = targetTestCaseDetail,
                    SourceExpectedResult = testCase.ExpectedResult ?? string.Empty,
                    TargetExpectedResult = targetExpectedResult,
                    VariableMappings = variableMappings,
                    HasDifferences = hasDifferences,
                    ChangeSummary = new WriteBackChangeSummary
                    {
                        SourceStepCount = sourceSteps.Count,
                        TargetStepCount = targetSteps.Count,
                        ActionChangedCount = actionChangedCount,
                        ExpectationChangedCount = expectationChangedCount,
                        VariablesPreservedCount = variableMappings.Count(m => m.IsPreserved),
                        DeterministicValuesRestoredCount = deterministicValuesRestoredCount
                    }
                };

                result.Tag = 1;
                result.Data = preview;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "Failed to generate write-back preview: " + ex.Message;
                LogHelper.Error(ex);
            }

            return result;
        }

        public List<TestCaseSteps> ParseTestCaseDetailToSteps(string testCaseDetail)
        {
            var steps = new List<TestCaseSteps>();

            if (string.IsNullOrEmpty(testCaseDetail))
                return steps;

            var lines = testCaseDetail.Split(new[] { "\r\n", "\r", "\n" }, StringSplitOptions.RemoveEmptyEntries);

            for (int i = 0; i < lines.Length; i++)
            {
                string line = lines[i].Trim();
                if (string.IsNullOrEmpty(line))
                    continue;

                steps.Add(new TestCaseSteps
                {
                    step_no = i + 1,
                    action = line
                });
            }

            return steps;
        }

        public string GenerateTestCaseDetailFromSteps(List<TestCaseSteps> steps)
        {
            if (steps == null || !steps.Any())
                return string.Empty;

            var lines = steps.Select((s, i) => $"{i + 1}. {s.action}");
            return string.Join("\n", lines);
        }

        public string GenerateExpectedResultFromSteps(List<TestCaseSteps> steps)
        {
            if (steps == null || !steps.Any())
                return string.Empty;

            var expectations = steps
                .Where(s => !string.IsNullOrEmpty(s.expectation))
                .Select((s, i) => $"{i + 1}. {s.expectation}");

            return expectations.Any() ? string.Join("\n", expectations) : string.Empty;
        }

        private async Task<TestCaseEntity> GetTestCaseEntityAsync(long testCaseId)
        {
            return await this.BaseRepository().FindEntity<TestCaseEntity>(testCaseId);
        }

        private async Task<List<TestCaseVariableEntity>> GetTestCaseVariablesAsync(long testCaseId, long suiteId = 0)
        {
            var expression = LinqExtensions.True<TestCaseVariableEntity>();
            expression = expression.And(v => v.TestCaseId == testCaseId);
            if (suiteId > 0)
            {
                expression = expression.And(v => v.SuiteId == suiteId);
            }
            var list = await this.BaseRepository().FindList(expression);
            return list?.ToList() ?? new List<TestCaseVariableEntity>();
        }

        private List<TestCaseSteps> DecodeTestStepComplete(string testStepComplete)
        {
            // Phase B: use TscVariableAdapter to decode + strip variable contract fields.
            try
            {
                if (SecurityHelper.IsBase64String(testStepComplete))
                {
                    return TscVariableAdapter.DecodeAndStripVariables(testStepComplete);
                }

                // Non-base64 fallback (legacy plain JSON) — parse directly and strip
                // variable contract fields so Phase B invariants hold here too.
                var testStepEntity = Newtonsoft.Json.JsonConvert.DeserializeObject<TestStepEntity>(testStepComplete);
                var steps = testStepEntity?.steps?.ToList() ?? new List<TestCaseSteps>();
                foreach (var step in steps)
                {
                    step.parameter = null;
                    step.contractType = null;
                }
                return steps;
            }
            catch (Exception ex)
            {
                LogHelper.Error("Failed to decode TestStepComplete", ex);
                return new List<TestCaseSteps>();
            }
        }

        private List<WriteBackVariableMapping> BuildVariableMappings(List<TestCaseVariableEntity> variables, List<TestCaseSteps> targetSteps)
        {
            var mappings = new List<WriteBackVariableMapping>();

            if (variables == null || !variables.Any())
                return mappings;

            foreach (var variable in variables)
            {
                if (string.IsNullOrEmpty(variable.UserVarName))
                    continue;

                string placeholder = $"{{{variable.UserVarName}}}";
                bool isPreserved = targetSteps.Any(s =>
                    (s.action?.Contains(placeholder) == true) ||
                    (s.expectation?.Contains(placeholder) == true));

                mappings.Add(new WriteBackVariableMapping
                {
                    UserVarName = variable.UserVarName,
                    OriginalValue = variable.OriginalValue ?? string.Empty,
                    ResolvedValue = variable.ResolvedValue ?? string.Empty,
                    ContractType = (int)(variable.ContractType ?? VariableContractTypeEnum.Out),
                    IsPreserved = isPreserved
                });
            }

            return mappings;
        }

        public async Task<TData<bool>> UndoWriteBackCompletedAsync(long testCaseId)
        {
            var result = new TData<bool>();

            try
            {
                var testCase = await GetTestCaseEntityAsync(testCaseId);
                if (testCase == null)
                {
                    result.Tag = 0;
                    result.Message = "Test case not found";
                    return result;
                }

                if (!testCase.IsWriteBackCompleted)
                {
                    result.Tag = 1;
                    result.Message = "WriteBack completed status is already cleared.";
                    result.Data = true;
                    return result;
                }

                testCase.IsWriteBackCompleted = false;
                await this.BaseRepository().Update(testCase);

                result.Tag = 1;
                result.Message = "WriteBack completed status cleared. You can now run from start.";
                result.Data = true;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "Failed to undo writeback completed: " + ex.Message;
                LogHelper.Error(ex);
            }

            return result;
        }

        public async Task<TData<WriteBackStatusModel>> GetWriteBackStatusAsync(long testCaseId)
        {
            var result = new TData<WriteBackStatusModel>();

            try
            {
                var testCase = await GetTestCaseEntityAsync(testCaseId);
                if (testCase == null)
                {
                    result.Tag = 0;
                    result.Message = "Test case not found";
                    return result;
                }

                result.Tag = 1;
                result.Data = new WriteBackStatusModel
                {
                    IsWriteBackCompleted = testCase.IsWriteBackCompleted,
                    HasArchive = testCase.CaseArchiveId > 0,
                    ArchiveId = testCase.CaseArchiveId
                };
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "Failed to get writeback status: " + ex.Message;
                LogHelper.Error(ex);
            }

            return result;
        }
    }

    public class WriteBackStatusModel
    {
        public bool IsWriteBackCompleted { get; set; }
        public bool HasArchive { get; set; }
        public long ArchiveId { get; set; }
    }
}
