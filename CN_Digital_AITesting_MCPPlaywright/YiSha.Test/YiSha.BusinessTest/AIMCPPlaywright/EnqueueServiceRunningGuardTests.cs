using System;
using System.IO;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P6 (autojob-and-queue-redesign/spec.md v1.1.2):
    /// Static-source assertions for TestCaseEnqueueService Running-state guard
    /// and idempotent NoStart→NoStart path.
    ///
    /// These tests use source-code static assertions (same pattern as
    /// TripleQueryRunHistoryUpdateTests / SuiteDisplaySortOrderTests) because
    /// TestCaseEnqueueService depends on the DB via BaseRepository and is hard
    /// to exercise without full DI + a live SQL Server. Static assertions verify
    /// the P6 contract is in place and prevent regression.
    ///
    /// P6 Contract (spec v1.1.2):
    ///   1. EnqueueTestCaseRequest exposes ResetActiveRun (internal-only, default false)
    ///   2. UpdateExistingRunHistoryAsync guards Running rows — rejects re-enqueue
    ///      without ResetActiveRun=true (Tag=0, "Case is currently Running...")
    ///   3. With ResetActiveRun=true, calls CleanupCurrentRunningAsync +
    ///      CaseReentryLockRegistry.ReleaseRunLock before overwriting fields
    ///   4. Idempotent NoStart→NoStart path preserves RunResult/StartRunTime/
    ///      EndRunTime/LastStepTime/PostResult (no unconditional wipe)
    ///   5. Batch-run API paths set ForceExecution=false (rely on Running guard)
    ///   6. DetermineIfCanUpdate allows ResetActiveRun to bypass Running check
    /// </summary>
    [TestFixture]
    public class EnqueueServiceRunningGuardTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string EnqueueServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseEnqueueService.cs");

        private static string ResetRunningServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseResetRunningService.cs");

        private static string ControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseController.cs");

        // ============================================================
        // Test 1: EnqueueTestCaseRequest must expose ResetActiveRun field
        //   (default false, documented as internal-only)
        // ============================================================
        [Test]
        public void EnqueueRequest_MustExpose_ResetActiveRun_Field()
        {
            File.Exists(EnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(EnqueueServicePath);

            source.Should().Contain("public bool ResetActiveRun { get; set; }",
                "EnqueueTestCaseRequest must expose ResetActiveRun field (P6 contract)");

            // Documentation must mark it internal-only
            source.Should().Contain("Internal-only flag",
                "ResetActiveRun XML doc must mark it as internal-only");
            source.Should().Contain("TestCaseResetRunningService",
                "ResetActiveRun doc must reference the sole authorized caller");
        }

        // ============================================================
        // Test 2: Running-state guard must reject re-enqueue without ResetActiveRun
        //   AND without ForceExecution (P6.2: both must be false to reject)
        //   (Tag=0, Message="Case is currently Running...")
        // ============================================================
        [Test]
        public void RunningGuard_MustReject_Without_ResetActiveRun_Or_ForceExecution()
        {
            var source = File.ReadAllText(EnqueueServicePath);

            source.Should().Contain("if (item.RunStatus == TestCaseRunStatus.Running)",
                "UpdateExistingRunHistoryAsync must check for Running status");

            // P6.2: guard must check BOTH ResetActiveRun AND ForceExecution
            source.Should().Contain("if (!request.ResetActiveRun && !request.ForceExecution)",
                "Running guard must reject only when BOTH ResetActiveRun=false AND ForceExecution=false");

            source.Should().Contain("Case is currently Running; pass ResetActiveRun=true (admin reset) or ForceExecution=true (batch cascade) to force-reset",
                "rejection message must instruct callers to use either ResetActiveRun or ForceExecution");

            // The rejection must return Tag=0
            var guardStart = source.IndexOf("if (item.RunStatus == TestCaseRunStatus.Running)", StringComparison.Ordinal);
            guardStart.Should().BeGreaterThan(0);
            var guardEnd = source.IndexOf("string resetSource", guardStart, StringComparison.Ordinal);
            guardEnd.Should().BeGreaterThan(guardStart, "must find the end of the reject branch");
            var rejectBlock = source.Substring(guardStart, guardEnd - guardStart);
            rejectBlock.Should().Contain("Tag = 0",
                "rejection must return Tag=0 (failure)");
        }

        // ============================================================
        // Test 3: With ResetActiveRun=true OR ForceExecution=true, guard must
        //   call CleanupCurrentRunningAsync + CaseReentryLockRegistry.ReleaseRunLock
        //   and log audit trail distinguishing the source
        // ============================================================
        [Test]
        public void RunningGuard_WithForceFlags_MustCleanup_AndReleaseLock_WithAuditTrail()
        {
            var source = File.ReadAllText(EnqueueServicePath);

            // Locate the cleanup branch (after the reject branch)
            var resetBranchMarker = "string resetSource";
            var resetStart = source.IndexOf(resetBranchMarker, StringComparison.Ordinal);
            resetStart.Should().BeGreaterThan(0,
                "ResetActiveRun=true branch must exist in UpdateExistingRunHistoryAsync");

            // Find the end of the Running guard block (closing brace of the outer if)
            var guardStart = source.IndexOf("if (item.RunStatus == TestCaseRunStatus.Running)", StringComparison.Ordinal);
            // The block ends at the closing brace of the outer if — find the next
            // "bool isIdempotentNoStart" marker which follows the Running guard.
            var guardEnd = source.IndexOf("bool isIdempotentNoStart", guardStart, StringComparison.Ordinal);
            guardEnd.Should().BeGreaterThan(guardStart, "must find end of Running guard block");

            var guardBlock = source.Substring(guardStart, guardEnd - guardStart);
            guardBlock.Should().Contain("await CleanupCurrentRunningAsync(item)",
                "force-reset must call CleanupCurrentRunningAsync to stop the in-flight run");
            guardBlock.Should().Contain("CaseReentryLockRegistry.ReleaseRunLock(item.TestCaseId, item.EnvironmentId, item.SuiteId)",
                "force-reset must release the reentry lock to prevent 10min lock starvation");

            // P6.2: audit trail must distinguish admin reset vs batch cascade
            guardBlock.Should().Contain("string resetSource = request.ResetActiveRun ? \"ResetActiveRun(admin)\" : \"ForceExecution(batch-cascade)\"",
                "audit log must distinguish ResetActiveRun(admin) vs ForceExecution(batch-cascade)");
        }

        // ============================================================
        // Test 4: Idempotent NoStart→NoStart path must preserve run-state fields
        //   (RunResult/StartRunTime/EndRunTime/LastStepTime/PostResult)
        //   P6.2: Both ResetActiveRun and ForceExecution disable idempotency
        // ============================================================
        [Test]
        public void IdempotentNoStartToNoStart_MustPreserve_RunStateFields()
        {
            var source = File.ReadAllText(EnqueueServicePath);

            // The idempotency predicate
            source.Should().Contain("bool isIdempotentNoStart = item.RunStatus == TestCaseRunStatus.NoStart",
                "idempotency predicate must check existing RunStatus == NoStart");
            source.Should().Contain("request.TargetRunStatus == TestCaseRunStatus.NoStart",
                "idempotency predicate must check target RunStatus == NoStart");
            source.Should().Contain("!request.ResetActiveRun",
                "idempotency predicate must be disabled when ResetActiveRun=true (force-reset wipes state)");
            // P6.2: ForceExecution also disables idempotency
            source.Should().Contain("!request.ForceExecution",
                "idempotency predicate must be disabled when ForceExecution=true (batch cascade wipes state)");

            // The skip-clear block
            source.Should().Contain("if (!isIdempotentNoStart)",
                "clear-run-state block must be guarded by !isIdempotentNoStart");

            // The fields that must NOT be cleared on idempotent path
            var skipBlockStart = source.IndexOf("// P6: Idempotent NoStart→NoStart path — skip clearing run-state fields", StringComparison.Ordinal);
            skipBlockStart.Should().BeGreaterThan(0, "idempotent skip-clear comment must exist");
            // Match the else KEYWORD on its own line ("\n<indent>else\r") — NOT the
            // word "else" inside comments. P-Fix-DeferredReasonResidue (2026-08-31)
            // added an inline comment ("nothing else clears it") inside the
            // if-block which broke the naive IndexOf("else") lookup.
            var skipBlockEnd = source.IndexOf("\n            else", skipBlockStart, StringComparison.Ordinal);
            skipBlockEnd.Should().BeGreaterThan(skipBlockStart, "must find else branch (idempotent log)");
            var skipBlock = source.Substring(skipBlockStart, skipBlockEnd - skipBlockStart);

            skipBlock.Should().Contain("item.RunResult = TestCaseRunResult.NotRun");
            skipBlock.Should().Contain("item.PostResult = null");
            skipBlock.Should().Contain("item.StartRunTime = null");
            skipBlock.Should().Contain("item.EndRunTime = null");
            skipBlock.Should().Contain("item.LastStepTime = null");

            // The else branch must log that fields were preserved
            var elseBlock = source.Substring(skipBlockEnd, Math.Min(400, source.Length - skipBlockEnd));
            elseBlock.Should().Contain("Idempotent NoStart→NoStart",
                "else branch must log that RunResult/StartRunTime/etc were preserved");
            elseBlock.Should().Contain("preserving RunResult",
                "log message must explicitly mention preserving RunResult");
        }

        // ============================================================
        // Test 5: Batch-run API paths must set ForceExecution=false
        //   (regression guard — old code set ForceExecution=true)
        // ============================================================
        [Test]
        public void BatchRunPaths_MustSet_ForceExecution_False()
        {
            var source = File.ReadAllText(EnqueueServicePath);

            // Count occurrences of "req.ForceExecution = false"
            var falseCount = CountOccurrences(source, "req.ForceExecution = false");
            var trueCount = CountOccurrences(source, "req.ForceExecution = true");

            falseCount.Should().BeGreaterOrEqualTo(4,
                "all 4 batch-run API paths must set ForceExecution=false (P6: rely on Running guard + DetermineIfCanUpdate)");
            trueCount.Should().Be(0,
                "no batch-run path may set ForceExecution=true (regression guard)");
        }

        // ============================================================
        // Test 6: DetermineIfCanUpdate must allow ResetActiveRun to bypass
        //   Running-state check (so UpdateExistingRunHistoryAsync's guard
        //   can handle the force-reset path)
        // ============================================================
        [Test]
        public void DetermineIfCanUpdate_MustBypass_For_ResetActiveRun()
        {
            var source = File.ReadAllText(EnqueueServicePath);

            var methodStart = source.IndexOf("private (bool Allowed, string Reason) DetermineIfCanUpdate(", StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0, "DetermineIfCanUpdate method must exist");

            // Find the end of the method (next private/public method or closing brace)
            var methodEnd = source.IndexOf("private async", methodStart + 50, StringComparison.Ordinal);
            if (methodEnd < 0)
                methodEnd = source.IndexOf("public async", methodStart + 50, StringComparison.Ordinal);
            methodEnd.Should().BeGreaterThan(methodStart, "must find end of DetermineIfCanUpdate");

            var methodBody = source.Substring(methodStart, methodEnd - methodStart);

            methodBody.Should().Contain("request.ForceExecution || request.ResetActiveRun",
                "DetermineIfCanUpdate must bypass Running check when ForceExecution OR ResetActiveRun is true");
        }

        // ============================================================
        // Test 7: TestCaseResetRunningService must be the SOLE place that
        //   sets ResetActiveRun=true (permission gate)
        // ============================================================
        [Test]
        public void ResetRunningService_MustBe_Sole_Setter_Of_ResetActiveRun_True()
        {
            File.Exists(ResetRunningServicePath).Should().BeTrue(
                "TestCaseResetRunningService.cs must exist (P6.1 admin service)");
            var resetSource = File.ReadAllText(ResetRunningServicePath);

            resetSource.Should().Contain("ResetActiveRun = true",
                "TestCaseResetRunningService must set ResetActiveRun=true");

            resetSource.Should().Contain("RateLimitSeconds",
                "TestCaseResetRunningService must enforce rate limit");
            resetSource.Should().Contain("_lastResetTime",
                "TestCaseResetRunningService must track last reset time per TestCaseId");

            // Audit log must mention operator identity
            resetSource.Should().Contain("operatorUserName",
                "audit log must capture caller username");
            resetSource.Should().Contain("remoteIp",
                "audit log must capture caller IP");
        }

        // ============================================================
        // Test 8: No other code path may set ResetActiveRun=true
        //   (search the whole TestCaseEnqueueService for stray setters)
        // ============================================================
        [Test]
        public void EnqueueService_MustNot_Set_ResetActiveRun_True()
        {
            var source = File.ReadAllText(EnqueueServicePath);

            // The only valid mention is the field declaration and the guard reads.
            // A setter "= true" must NOT appear in TestCaseEnqueueService.
            source.Should().NotContain("ResetActiveRun = true",
                "TestCaseEnqueueService must never set ResetActiveRun=true — only TestCaseResetRunningService may");
            source.Should().NotContain("request.ResetActiveRun = true",
                "TestCaseEnqueueService must never flip ResetActiveRun to true on the request");
        }

        // ============================================================
        // Test 9: ResetRunning controller endpoint must check operator role
        //   (IsSystem == 1) before delegating to the service
        // ============================================================
        [Test]
        public void ResetRunning_Endpoint_MustCheck_OperatorRole()
        {
            File.Exists(ControllerPath).Should().BeTrue();
            var source = File.ReadAllText(ControllerPath);

            // The endpoint must exist
            source.Should().Contain("public async Task<TData<string>> ResetRunning(",
                "TestCaseController must expose ResetRunning endpoint (P6.1)");

            // Authorization gate: extract token, resolve operator, check IsSystem
            var endpointStart = source.IndexOf("public async Task<TData<string>> ResetRunning(", StringComparison.Ordinal);
            endpointStart.Should().BeGreaterThan(0);
            var endpointEnd = source.IndexOf("#endregion", endpointStart, StringComparison.Ordinal);
            if (endpointEnd < 0)
                endpointEnd = Math.Min(source.Length, endpointStart + 3000);
            var endpointBody = source.Substring(endpointStart, endpointEnd - endpointStart);

            endpointBody.Should().Contain("Operator.Instance.Current(token)",
                "endpoint must resolve OperatorInfo from token");
            endpointBody.Should().Contain("operatorUser.IsSystem != 1",
                "endpoint must reject non-admin callers (IsSystem != 1)");
            endpointBody.Should().Contain("Forbidden: operator role required",
                "endpoint must return 403-style message for non-admin");
            endpointBody.Should().Contain("TestCaseResetRunningService",
                "endpoint must delegate to TestCaseResetRunningService (the sole ResetActiveRun=true setter)");
        }

        // ============================================================
        // Test 10: Idempotency must be disabled when ResetActiveRun=true
        //   OR ForceExecution=true (P6.2: both force paths wipe state)
        // ============================================================
        [Test]
        public void Idempotency_MustBe_Disabled_When_Force_Flags_True()
        {
            var source = File.ReadAllText(EnqueueServicePath);

            // The predicate must include both !ResetActiveRun and !ForceExecution
            source.Should().Contain("&& !request.ResetActiveRun",
                "idempotency predicate must be disabled when ResetActiveRun=true — force-reset always wipes state");
            source.Should().Contain("&& !request.ForceExecution",
                "idempotency predicate must be disabled when ForceExecution=true — batch cascade always wipes state");
        }

        private static int CountOccurrences(string haystack, string needle)
        {
            if (string.IsNullOrEmpty(haystack) || string.IsNullOrEmpty(needle))
                return 0;
            int count = 0, index = 0;
            while ((index = haystack.IndexOf(needle, index, StringComparison.Ordinal)) >= 0)
            {
                count++;
                index += needle.Length;
            }
            return count;
        }
    }
}
