using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// BLL wrapper for TestCaseValidationService.
    ///
    /// Mirrors the TestCaseVariableBLL pattern: thin wrapper that converts
    /// Service results to TData&lt;T&gt; response envelopes for Controllers.
    /// Spec: whole_case_validation Stage 6.5 — Option C (DB persist).
    /// </summary>
    public class TestCaseValidationBLL
    {
        private TestCaseValidationService testCaseValidationService = new TestCaseValidationService();

        #region Get data

        /// <summary>
        /// Get validation result for a single TestCase by TestCaseId.
        /// UI usage: case detail page "Validation" section.
        /// </summary>
        public async Task<TData<TestCaseValidationEntity>> GetByTestCaseId(long testCaseId)
        {
            TData<TestCaseValidationEntity> obj = new TData<TestCaseValidationEntity>();
            obj.Data = await testCaseValidationService.GetByTestCaseId(testCaseId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            else
            {
                // Not an error — case simply hasn't been validated by harness yet.
                obj.Tag = 1;
                obj.Message = "No validation result for this case (not yet validated by harness).";
            }
            return obj;
        }

        /// <summary>
        /// List validation results for a project (optional filter: only should-fail cases).
        /// UI usage: project-level validation dashboard.
        /// </summary>
        public async Task<TData<List<TestCaseValidationEntity>>> GetListByProjectId(long projectId, bool onlyShouldFail = false)
        {
            TData<List<TestCaseValidationEntity>> obj = new TData<List<TestCaseValidationEntity>>();
            obj.Data = await testCaseValidationService.GetListByProjectId(projectId, onlyShouldFail);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// List validation results by HarnessRunGuid.
        /// UI usage: harness run audit page — show all cases validated in a specific run.
        /// </summary>
        public async Task<TData<List<TestCaseValidationEntity>>> GetListByHarnessRunGuid(string harnessRunGuid)
        {
            TData<List<TestCaseValidationEntity>> obj = new TData<List<TestCaseValidationEntity>>();
            obj.Data = await testCaseValidationService.GetListByHarnessRunGuid(harnessRunGuid);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        #endregion

        #region Submit data

        /// <summary>
        /// UPSERT validation result by TestCaseId.
        /// Called by harness to persist Stage 6.5 whole_case_validation results.
        /// </summary>
        public async Task<TData<string>> UpsertValidationAsync(TestCaseValidationUpsertInput input)
        {
            TData<string> obj = new TData<string>();

            if (input == null || input.TestCaseId <= 0)
            {
                obj.Tag = 0;
                obj.Message = "TestCaseId is required";
                return obj;
            }

            try
            {
                var entity = new TestCaseValidationEntity
                {
                    TestCaseId = input.TestCaseId,
                    ProjectId = input.ProjectId,
                    TotalWarnings = input.TotalWarnings,
                    ShouldFail = input.ShouldFail,
                    CategoryAFailCount = input.CategoryAFailCount,
                    CategoryCountsJson = input.CategoryCountsJson ?? "{}",
                    WarningsJson = input.WarningsJson ?? "[]",
                    HarnessRunGuid = input.HarnessRunGuid,
                    ValidatedAt = input.ValidatedAt ?? DateTime.UtcNow,
                    ValidatorVersion = input.ValidatorVersion ?? "1.0.0"
                };

                var saved = await testCaseValidationService.UpsertByTestCaseIdAsync(entity);
                obj.Data = saved?.Id.ToString();
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"UpsertValidationAsync failed for TestCaseId={input.TestCaseId}: {ex.Message}", ex);
                obj.Tag = 0;
                obj.Message = ex.Message;
            }
            return obj;
        }

        /// <summary>
        /// Delete validation row by TestCaseId (soft delete).
        /// Called when a TestCase is deleted to keep 1:1 relationship consistent.
        /// </summary>
        public async Task<TData> DeleteByTestCaseId(long testCaseId)
        {
            TData obj = new TData();
            try
            {
                await testCaseValidationService.DeleteByTestCaseId(testCaseId);
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"DeleteByTestCaseId failed for TestCaseId={testCaseId}: {ex.Message}", ex);
                obj.Tag = 0;
                obj.Message = ex.Message;
            }
            return obj;
        }

        #endregion
    }
}
