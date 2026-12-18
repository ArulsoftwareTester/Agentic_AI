using System;
using System.IO;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Tests for TestCaseResetRunningService.CleanupStaleAndReenqueueBatchAsync —
    /// the batch cleanup + re-enqueue method that solves the "stale records
    /// accumulation" problem.
    ///
    /// Uses static-source assertions (same pattern as EnqueueServiceRunningGuardTests)
    /// because TestCaseResetRunningService depends on the DB via BaseRepository and
    /// is hard to exercise without full DI + a live SQL Server. Static assertions
    /// verify the batch cleanup contract is in place and prevent regression.
    ///
    /// Contract:
    ///   1. CleanupStaleAndReenqueueBatchAsync method exists in TestCaseResetRunningService
    ///   2. Method queries stale RunHistory rows (Running + NoStart) for diagnostics
    ///   3. Method fetches ALL test cases for the project (full re-enqueue set)
    ///   4. Method builds EnqueueTestCaseRequest with ResetActiveRun=true +
    ///      CleanCurrentRunning=true + AllowNoStartUpdate=true + ResetRunTimes=true
    ///   5. Method delegates to EnqueueTestCaseBatchAsync for atomic batch processing
    ///   6. Controller endpoint CleanupStaleAndReenqueueAll exists with admin auth
    ///   7. CleanupStaleAndReenqueueInput class exists with ProjectId/EnvironmentId/SuiteId
    /// </summary>
    [TestFixture]
    public class CleanupStaleAndReenqueueTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string ResetRunningServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseResetRunningService.cs");

        private static string ControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseController.cs");

        private static string InputPath =>
            Path.Combine(RepoRoot, "YiSha.Entity", "YiSha.Model", "APIInput", "TestCase",
                "CreateTestCaseRunBatchInput.cs");

        // ============================================================
        // Test 1: CleanupStaleAndReenqueueBatchAsync method must exist
        //   in TestCaseResetRunningService with correct signature
        // ============================================================
        [Test]
        public void BatchCleanup_Method_MustExist_WithCorrectSignature()
        {
            File.Exists(ResetRunningServicePath).Should().BeTrue();
            var source = File.ReadAllText(ResetRunningServicePath);

            source.Should().Contain("public async Task<BatchEnqueueResult> CleanupStaleAndReenqueueBatchAsync(",
                "CleanupStaleAndReenqueueBatchAsync method must exist in TestCaseResetRunningService");

            // Must accept projectId, environmentId, suiteId, operator info, remoteIp
            source.Should().Contain("long projectId",
                "Method must accept projectId parameter");
            source.Should().Contain("long environmentId",
                "Method must accept environmentId parameter");
            source.Should().Contain("long suiteId",
                "Method must accept suiteId parameter");
            source.Should().Contain("string operatorUserName",
                "Method must accept operatorUserName for audit");
            source.Should().Contain("string remoteIp",
                "Method must accept remoteIp for audit");
        }

        // ============================================================
        // Test 2: Method must query stale RunHistory rows (Running + NoStart)
        //   for diagnostics — proving it detects the accumulation problem
        // ============================================================
        [Test]
        public void BatchCleanup_MustQuery_StaleRunHistoryRows()
        {
            var source = File.ReadAllText(ResetRunningServicePath);

            // Must query by RunStatus = Running + NoStart
            source.Should().Contain("TestCaseRunStatus.Running",
                "Batch cleanup must query Running status records (stale executor crashes)");
            source.Should().Contain("TestCaseRunStatus.NoStart",
                "Batch cleanup must query NoStart status records (stale never-picked-up)");

            // Must count stale records for diagnostics logging
            source.Should().Contain("staleRunningCount",
                "Batch cleanup must count stale Running records for diagnostics");
            source.Should().Contain("staleNoStartCount",
                "Batch cleanup must count stale NoStart records for diagnostics");
        }

        // ============================================================
        // Test 3: Method must fetch ALL test cases for the project
        //   (the full re-enqueue set, not just stale ones)
        // ============================================================
        [Test]
        public void BatchCleanup_MustFetch_AllTestCases_ForProject()
        {
            var source = File.ReadAllText(ResetRunningServicePath);

            // Must query TestCaseBLL.GetList with ProjectId
            source.Should().Contain("TestCaseListParam",
                "Batch cleanup must use TestCaseListParam to fetch test cases");
            source.Should().Contain("projectId.ToString()",
                "Batch cleanup must filter by projectId when fetching test cases");
        }

        // ============================================================
        // Test 4: Method must build EnqueueTestCaseRequest with ALL force flags
        //   (ResetActiveRun + CleanCurrentRunning + AllowNoStartUpdate + ResetRunTimes)
        // ============================================================
        [Test]
        public void BatchCleanup_MustSet_AllForceFlags()
        {
            var source = File.ReadAllText(ResetRunningServicePath);

            // Locate the batch cleanup method body
            var methodStart = source.IndexOf("CleanupStaleAndReenqueueBatchAsync", StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0, "Method must exist");

            var methodBody = source.Substring(methodStart);

            // Must set ResetActiveRun = true (force-reset Running rows)
            methodBody.Should().Contain("ResetActiveRun = true",
                "Batch cleanup must set ResetActiveRun=true to force-reset stuck Running rows");

            // Must set CleanCurrentRunning = true (clear ghost TestCaseCurrentRunning)
            methodBody.Should().Contain("CleanCurrentRunning = true",
                "Batch cleanup must set CleanCurrentRunning=true to clear ghost records");

            // Must set AllowNoStartUpdate = true (re-enqueue NoStart rows)
            methodBody.Should().Contain("AllowNoStartUpdate = true",
                "Batch cleanup must set AllowNoStartUpdate=true to re-enqueue NoStart rows");

            // Must set ResetRunTimes = true (fresh run counters)
            methodBody.Should().Contain("ResetRunTimes = true",
                "Batch cleanup must set ResetRunTimes=true for fresh run counters");

            // Must set TargetRunStatus = NoStart (ready for AutoJob)
            methodBody.Should().Contain("TargetRunStatus = TestCaseRunStatus.NoStart",
                "Batch cleanup must set TargetRunStatus=NoStart for AutoJob pickup");
        }

        // ============================================================
        // Test 5: Method must delegate to EnqueueTestCaseBatchAsync
        //   for atomic batch processing (not loop single enqueues)
        // ============================================================
        [Test]
        public void BatchCleanup_MustDelegate_ToEnqueueBatchAsync()
        {
            var source = File.ReadAllText(ResetRunningServicePath);

            source.Should().Contain("EnqueueTestCaseBatchAsync(requests, suiteId)",
                "Batch cleanup must delegate to EnqueueTestCaseBatchAsync for atomic batch processing");
        }

        // ============================================================
        // Test 6: Method must log audit trail with operator identity
        //   (same security requirement as single-case ResetRunning)
        // ============================================================
        [Test]
        public void BatchCleanup_MustLog_AuditTrail()
        {
            var source = File.ReadAllText(ResetRunningServicePath);

            // Must log operator identity + IP for audit
            source.Should().Contain("operatorUserName",
                "Batch cleanup must log operator username for audit");
            source.Should().Contain("remoteIp",
                "Batch cleanup must log remote IP for audit");

            // Must log stale counts for diagnostics
            source.Should().Contain("staleRunning=",
                "Batch cleanup must log staleRunning count for diagnostics");
            source.Should().Contain("staleNoStart=",
                "Batch cleanup must log staleNoStart count for diagnostics");
        }

        // ============================================================
        // Test 7: Method must validate inputs (projectId > 0, environmentId > 0)
        // ============================================================
        [Test]
        public void BatchCleanup_MustValidate_Inputs()
        {
            var source = File.ReadAllText(ResetRunningServicePath);

            source.Should().Contain("if (projectId <= 0)",
                "Batch cleanup must validate projectId > 0");
            source.Should().Contain("if (environmentId <= 0)",
                "Batch cleanup must validate environmentId > 0");
        }

        // ============================================================
        // Test 8: Controller endpoint CleanupStaleAndReenqueueAll must exist
        //   with admin auth (IsSystem == 1 check, same as ResetRunning)
        // ============================================================
        [Test]
        public void Controller_Endpoint_MustExist_WithAdminAuth()
        {
            File.Exists(ControllerPath).Should().BeTrue();
            var source = File.ReadAllText(ControllerPath);

            // Endpoint must exist
            source.Should().Contain("public async Task<TData<BatchEnqueueResult>> CleanupStaleAndReenqueueAll",
                "Controller must expose CleanupStaleAndReenqueueAll endpoint");

            // Must require admin auth (IsSystem == 1)
            source.Should().Contain("operatorUser.IsSystem != 1",
                "Controller must check IsSystem == 1 for admin authorization");

            // Must delegate to TestCaseResetRunningService
            source.Should().Contain("CleanupStaleAndReenqueueBatchAsync",
                "Controller must delegate to TestCaseResetRunningService.CleanupStaleAndReenqueueBatchAsync");
        }

        // ============================================================
        // Test 9: CleanupStaleAndReenqueueInput class must exist
        //   with ProjectId, EnvironmentId, SuiteId fields
        // ============================================================
        [Test]
        public void InputClass_MustExist_WithRequiredFields()
        {
            File.Exists(InputPath).Should().BeTrue();
            var source = File.ReadAllText(InputPath);

            source.Should().Contain("class CleanupStaleAndReenqueueInput",
                "CleanupStaleAndReenqueueInput class must exist");

            source.Should().Contain("public string ProjectId { get; set; }",
                "Input must have ProjectId field");
            source.Should().Contain("public string EnvironmentId { get; set; }",
                "Input must have EnvironmentId field");
            source.Should().Contain("public string SuiteId { get; set; }",
                "Input must have SuiteId field");
        }
    }
}
