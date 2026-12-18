using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    public class VariableResolvedValueService
    {
        private readonly BuiltinVariableManager _builtinManager = BuiltinVariableManager.Instance;

        public bool NeedsResolvedValue(string originalValue)
        {
            if (string.IsNullOrEmpty(originalValue)) return false;
            return _builtinManager.DetectBuiltinVariables(originalValue).Count > 0;
        }

        public string ResolveBuiltinVariables(string originalValue)
        {
            if (!NeedsResolvedValue(originalValue)) return null;
            return _builtinManager.ReplaceBuiltinVariables(originalValue);
        }

        public string GetEffectiveValue(string originalValue, string resolvedValue)
        {
            return !string.IsNullOrEmpty(resolvedValue) ? resolvedValue : originalValue;
        }

        public async Task UpdateVariableFromPopupAsync(
            TestCaseVariableEntity existingVariable,
            string newValue,
            TestCaseVariableBLL bll)
        {
            if (existingVariable == null) throw new ArgumentNullException(nameof(existingVariable));
            if (bll == null) throw new ArgumentNullException(nameof(bll));

            existingVariable.OriginalValue = newValue;
            existingVariable.ResolvedValue = null;
            existingVariable.VariableState = VariableStateEnum.UserOverridden;
            await bll.SaveForm(existingVariable);
            LogHelper.Info($"UpdateVariableFromPopup: {existingVariable.UserVarName} OriginalValue={newValue}, ResolvedValue=null");
        }

        public async Task ClearAllResolvedValuesAsync(long testCaseId, TestCaseVariableBLL bll)
        {
            if (bll == null) throw new ArgumentNullException(nameof(bll));

            var variablesResult = await bll.GetList(new TestCaseVariableListParam
            {
                TestCaseId = testCaseId
            });

            if (variablesResult?.Data != null)
            {
                foreach (var variable in variablesResult.Data)
                {
                    if (!string.IsNullOrEmpty(variable.ResolvedValue))
                    {
                        variable.ResolvedValue = null;
                        await bll.SaveForm(variable);
                    }
                }
            }
            LogHelper.Info($"ClearAllResolvedValues: TestCaseId={testCaseId}");
        }

        public async Task ResetVariablesAsync(
            long suiteId,
            List<TestCaseVariableEntity> suiteVariables,
            TestCaseVariableBLL bll)
        {
            if (suiteVariables == null) throw new ArgumentNullException(nameof(suiteVariables));
            if (bll == null) throw new ArgumentNullException(nameof(bll));

            foreach (var variable in suiteVariables)
            {
                if (variable.Source.HasValue && variable.Source.Value == VariableSourceEnum.UserTemp)
                {
                    await bll.DeleteForm(variable.Id.ToString());
                    LogHelper.Info($"ResetVariables: deleted UserTemp variable {variable.UserVarName}");
                }
                else if (variable.Source.HasValue && variable.Source.Value == VariableSourceEnum.TestCaseOut)
                {
                    if (variable.VariableState == VariableStateEnum.UserOverridden)
                    {
                        await bll.DeleteForm(variable.Id.ToString());
                        LogHelper.Info($"ResetVariables: deleted UserOverridden variable {variable.UserVarName}");
                    }
                    else if (variable.VariableState == VariableStateEnum.AutoAssigned)
                    {
                        variable.ResolvedValue = null;
                        variable.VariableState = VariableStateEnum.WaitingForInput;
                        await bll.SaveForm(variable);
                        LogHelper.Info($"ResetVariables: reset AutoAssigned variable {variable.UserVarName}");
                    }
                }
            }
        }

    }
}
