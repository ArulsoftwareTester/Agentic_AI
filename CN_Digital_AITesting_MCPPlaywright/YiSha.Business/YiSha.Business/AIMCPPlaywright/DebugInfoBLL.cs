using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.DebugInfo;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    public class DebugInfoBLL
    {
        private DebugInfoService _debugInfoService = new DebugInfoService();

        #region Get Data
        public async Task<TData<List<DebugInfoEntry>>> GetSuiteDebugInfoAsync(long suiteId, int maxLevel, bool isAdmin)
        {
            TData<List<DebugInfoEntry>> obj = new TData<List<DebugInfoEntry>>();
            var entities = await _debugInfoService.GetList(suiteId);
            var entries = EntityToEntry(entities);
            obj.Data = DebugInfoLevelHelper.FilterByLevel(entries, maxLevel, isAdmin);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<DebugInfoEntry>>> GetTestCaseDebugInfoAsync(long testCaseId, long suiteId, int maxLevel, bool isAdmin)
        {
            TData<List<DebugInfoEntry>> obj = new TData<List<DebugInfoEntry>>();
            var entities = await _debugInfoService.GetList(suiteId, testCaseId);
            var entries = EntityToEntry(entities);
            obj.Data = DebugInfoLevelHelper.FilterByLevel(entries, maxLevel, isAdmin);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<DebugInfoEntry>>> GetRunDebugInfoByGuidAsync(string runGuid)
        {
            TData<List<DebugInfoEntry>> obj = new TData<List<DebugInfoEntry>>();
            var entities = await _debugInfoService.GetRunDebugInfoByGuid(runGuid);
            var entries = EntityToEntry(entities);
            obj.Data = entries;
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            LogHelper.Debug($"GetRunDebugInfoByGuidAsync: RunGuid={runGuid}, Entries={entries.Count}");
            return obj;
        }

        public async Task<TData<int>> GetUnreadCountAsync(long suiteId, int maxLevel, bool isAdmin)
        {
            TData<int> obj = new TData<int>();
            obj.Data = await _debugInfoService.GetUnreadCount(suiteId, maxLevel, isAdmin);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region Submit Data
        public virtual async Task SaveDebugInfoAsync(long suiteId, List<DebugInfoEntry> entries, string runGuid = null)
        {
            if (entries == null || entries.Count == 0) return;
            var entities = EntryToEntity(entries, suiteId, runGuid);
            await _debugInfoService.SaveList(entities);
            LogHelper.Debug($"SaveDebugInfoAsync: SuiteId={suiteId}, RunGuid={runGuid ?? "(null)"}, Entries={entries.Count}, Errors={entries.Count(e => e.Severity >= (int)DebugInfoSeverity.Error)}");
        }

        public async Task MarkAsReadAsync(List<long> entryIds)
        {
            await _debugInfoService.MarkAsRead(entryIds);
        }

        public async Task ClearSuiteDebugInfoAsync(long suiteId)
        {
            await _debugInfoService.ClearSuiteDebugInfo(suiteId);
        }

        public async Task ClearTestCaseDebugInfoAsync(long testCaseId, long suiteId)
        {
            await _debugInfoService.ClearTestCaseDebugInfo(testCaseId, suiteId);
        }

        /// <summary>
        /// P-Fix-DebugCleanupByRunGuid: soft-delete all DebugInfo entries of one
        /// RunGuid, immune to SuiteId drift (see DebugInfoService).
        /// </summary>
        public async Task ClearDebugInfoByRunGuidAsync(string runGuid)
        {
            await _debugInfoService.ClearDebugInfoByRunGuid(runGuid);
        }

        public async Task CleanupOldEntriesAsync(int retentionDays = 7)
        {
            await _debugInfoService.CleanupOldEntries(retentionDays);
        }
        #endregion

        #region Mapping
        private List<DebugInfoEntry> EntityToEntry(List<DebugInfoEntity> entities)
        {
            return entities.Select(e => new DebugInfoEntry
            {
                Id = e.Id.Value,
                Timestamp = e.BaseCreateTime?.ToString("O") ?? DateTime.Now.ToString("O"),
                TestCaseId = e.TestCaseId,
                TestCaseName = e.TestCaseName,
                StepNo = e.StepNo,
                Category = System.Enum.GetName(typeof(DebugInfoCategory), e.Category) ?? e.Category.ToString(),
                Severity = e.Severity,
                Message = e.Message,
                Detail = e.Detail,
                ExpectedValue = e.ExpectedValue,
                ActualValue = e.ActualValue,
                ProviderTestCaseName = e.ProviderTestCaseName,
                ProviderStepNo = e.ProviderStepNo,
                Suggestion = e.Suggestion,
                StackTrace = e.StackTrace,
                RunGuid = e.RunGuid
            }).ToList();
        }

        private List<DebugInfoEntity> EntryToEntity(List<DebugInfoEntry> entries, long suiteId, string runGuid)
        {
            return entries.Select(e => new DebugInfoEntity
            {
                SuiteId = suiteId,
                TestCaseId = e.TestCaseId,
                TestCaseName = e.TestCaseName,
                StepNo = e.StepNo,
                Category = int.TryParse(e.Category, out int cat) ? cat :
                           System.Enum.TryParse<DebugInfoCategory>(e.Category, out var catEnum) ? (int)catEnum : 5,
                Severity = e.Severity,
                Message = e.Message,
                Detail = e.Detail,
                ExpectedValue = e.ExpectedValue,
                ActualValue = e.ActualValue,
                ProviderTestCaseName = e.ProviderTestCaseName,
                ProviderStepNo = e.ProviderStepNo,
                Suggestion = e.Suggestion,
                StackTrace = e.StackTrace,
                RunGuid = runGuid,
                IsRead = false
            }).ToList();
        }
        #endregion
    }
}
