using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// TestCase whole-case validation API (Stage 6.5 Option C — DB persist).
    ///
    /// Replaces sidecar JSON file reads with DB-backed queries so the
    /// frontend UI can show validation warnings for any case, regardless of
    /// whether harness ran locally or on the server.
    ///
    /// Auth: handled by the global AuthorizeFilterAttribute (custom token
    /// filter), NOT by the standard ASP.NET Core [Authorize] attribute.
    /// Mirrors TestCaseVariableController convention.
    /// </summary>
    // P-Fix-ValidationApiPrefix: harness API controllers use the "api/" prefix
    // convention (HarnessController, HealthController, ...). Without it the
    // python artifact_persister POST /api/TestCaseValidation/Upsert returned
    // 404 for all 314 cases (bp8 rerun evidence 2026-09-21).
    [Route("api/[controller]/[action]")]
    [ApiController]
    public class TestCaseValidationController : ControllerBase
    {
        private readonly TestCaseValidationBLL testCaseValidationBLL = new TestCaseValidationBLL();

        #region Get data

        /// <summary>
        /// Get validation result for a single TestCase by TestCaseId.
        /// </summary>
        /// <param name="testCaseId">TestCase ID</param>
        /// <returns>Validation entity (null when case not yet validated)</returns>
        /// <remarks>
        /// UI usage: case detail page "Validation" section.
        /// Input: GET /TestCaseValidation/GetByTestCaseId?testCaseId=1001
        /// Output (when validated):
        /// {
        ///   "Tag": 1,
        ///   "Data": {
        ///     "Id": "2001",
        ///     "TestCaseId": "1001",
        ///     "ProjectId": "10",
        ///     "TotalWarnings": 2,
        ///     "ShouldFail": false,
        ///     "CategoryAFailCount": 0,
        ///     "CategoryCountsJson": "{\"A\":0,\"B\":1,\"C\":1,\"D\":0}",
        ///     "WarningsJson": "[{...},{...}]",
        ///     "HarnessRunGuid": "abc-123",
        ///     "ValidatedAt": "2026-08-24T10:00:00Z",
        ///     "ValidatorVersion": "1.0.0"
        ///   }
        /// }
        /// Output (when not validated):
        /// { "Tag": 1, "Message": "No validation result...", "Data": null }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetByTestCaseId(long testCaseId)
        {
            var result = await testCaseValidationBLL.GetByTestCaseId(testCaseId);
            return Ok(result);
        }

        /// <summary>
        /// List validation results by ProjectId.
        /// </summary>
        /// <param name="projectId">Project ID</param>
        /// <param name="onlyShouldFail">When true, return only cases that should fail the gate</param>
        /// <returns>Validation entity list</returns>
        /// <remarks>
        /// UI usage: project-level validation dashboard.
        /// Input: GET /TestCaseValidation/GetListByProjectId?projectId=10&amp;onlyShouldFail=false
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetListByProjectId(long projectId, bool onlyShouldFail = false)
        {
            var result = await testCaseValidationBLL.GetListByProjectId(projectId, onlyShouldFail);
            return Ok(result);
        }

        /// <summary>
        /// List validation results by HarnessRunGuid.
        /// </summary>
        /// <param name="harnessRunGuid">Harness run identifier</param>
        /// <returns>Validation entity list</returns>
        /// <remarks>
        /// UI usage: harness run audit page — show all cases validated in a
        /// specific run, for traceability and diff against previous runs.
        /// Input: GET /TestCaseValidation/GetListByHarnessRunGuid?harnessRunGuid=abc-123
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetListByHarnessRunGuid(string harnessRunGuid)
        {
            var result = await testCaseValidationBLL.GetListByHarnessRunGuid(harnessRunGuid);
            return Ok(result);
        }

        #endregion

        #region Submit data

        /// <summary>
        /// UPSERT validation result by TestCaseId (1:1).
        /// Called by harness after each case's Stage 6.5 validation completes.
        /// </summary>
        /// <param name="input">Validation upsert input</param>
        /// <returns>Operation result, Data = entity Id string</returns>
        /// <remarks>
        /// Input Body:
        /// {
        ///   "TestCaseId": 1001,
        ///   "ProjectId": 10,
        ///   "TotalWarnings": 2,
        ///   "ShouldFail": false,
        ///   "CategoryAFailCount": 0,
        ///   "CategoryCountsJson": "{\"A\":0,\"B\":1,\"C\":1,\"D\":0}",
        ///   "WarningsJson": "[{\"category\":\"B\",\"step_no\":1,\"severity\":\"WARNING\",\"message\":\"...\",\"fix_suggestion\":\"...\"}]",
        ///   "HarnessRunGuid": "abc-123",
        ///   "ValidatedAt": "2026-08-24T10:00:00Z",
        ///   "ValidatorVersion": "1.0.0"
        /// }
        /// Output:
        /// { "Tag": 1, "Message": "", "Data": "2001" }
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> Upsert([FromBody] TestCaseValidationUpsertInput input)
        {
            var result = await testCaseValidationBLL.UpsertValidationAsync(input);
            return Ok(result);
        }

        /// <summary>
        /// Delete validation row by TestCaseId (soft delete via BaseIsDelete).
        /// Called when a TestCase is deleted to keep 1:1 relationship consistent.
        /// </summary>
        /// <param name="testCaseId">TestCase ID</param>
        /// <returns>Operation result</returns>
        /// <remarks>
        /// Input: DELETE /TestCaseValidation/DeleteByTestCaseId?testCaseId=1001
        /// Output: { "Tag": 1, "Message": "" }
        /// </remarks>
        [HttpDelete]
        public async Task<IActionResult> DeleteByTestCaseId(long testCaseId)
        {
            var result = await testCaseValidationBLL.DeleteByTestCaseId(testCaseId);
            return Ok(result);
        }

        #endregion
    }
}
