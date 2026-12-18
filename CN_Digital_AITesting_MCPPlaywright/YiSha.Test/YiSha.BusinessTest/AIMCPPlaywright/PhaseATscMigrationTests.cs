using System;
using System.IO;
using System.Linq;
using System.Reflection;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Phase A TSC storage migration: RunHistory.TSC is now a read-only audit snapshot.
    /// TSC writes/reads have been migrated to TestCaseEntity.TSC.
    ///
    /// These tests use source-code static assertions (like TripleQueryRunHistoryUpdateTests
    /// and LockRunGuidUpdateTests) because the migrated code lives in TestCaseController,
    /// TestCaseRunResultController, OrchestratorEngine, BatchLockProcessor, and WriteBackBLL —
    /// most of which require full DI / DB setup to exercise at runtime. Static assertions
    /// verify the migration is in place and prevent regression.
    ///
    /// Migration markers used in source (Phase A migration):
    ///   - "// TSC now lives on TestCaseEntity (Phase A migration)"
    ///   - "// Read TSC from TestCase (Phase A migration)"
    ///   - "// Write to TestCase.TSC (Phase A migration) — not RunHistory"
    ///   - "// Snapshot only — do not update after creation (Phase A migration)"
    ///   - "// TSC sync removed — TSC now lives on TestCaseEntity (Phase A migration)"
    ///   - "#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)"
    /// </summary>
    [TestFixture]
    public class PhaseATscMigrationTests
    {
        // Up 5 levels from bin/Debug/net8.0 returns to the repository root
        // (CN_Digital_AITesting_MCPPlaywright).
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string TestCaseControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseController.cs");

        private static string TestCaseRunResultControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseRunResultController.cs");

        private static string OrchestratorEnginePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorEngine.cs");

        private static string BatchLockProcessorPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "BatchLockProcessor.cs");

        private static string WriteBackBLLPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "WriteBackBLL.cs");

        private static string RunHistoryFactoryPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "RunHistoryFactory.cs");

        // ============================================================
        // Test 1: CreateOrUpdateTestcase must NOT update RunHistory.TSC
        // ============================================================
        [Test]
        public void CreateOrUpdateTestcase_DoesNotUpdateRunHistoryTsc()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            // Locate CreateOrUpdateTestcase method body
            var methodStart = source.IndexOf("public async Task<TData<string>> CreateOrUpdateTestcase(", StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0, "CreateOrUpdateTestcase method must exist");

            // The Phase A migration marker must be present in the history update section
            var phaseACommentIndex = source.IndexOf(
                "TSC now lives on TestCaseEntity (Phase A migration) — do not write to RunHistory",
                methodStart, StringComparison.Ordinal);
            phaseACommentIndex.Should().BeGreaterThan(methodStart,
                "CreateOrUpdateTestcase history update section must document the Phase A no-write contract");

            // Inspect the entire history update block: from `var item = historyResult.Data;`
            // (the assignment of the RunHistory entity to a local variable) to the SaveForm call.
            // The history entity (item) must NOT receive a TestStepComplete assignment anywhere
            // in this block — TSC lives on TestCaseEntity only (Phase A).
            var itemStart = source.IndexOf("var item = historyResult.Data;", methodStart, StringComparison.Ordinal);
            itemStart.Should().BeGreaterThan(methodStart,
                "history update section must assign the RunHistory entity to `item`");

            var saveFormIndex = source.IndexOf("await testCaseRunHistoryBLL.SaveForm(item)",
                itemStart, StringComparison.Ordinal);
            saveFormIndex.Should().BeGreaterThan(itemStart,
                "history SaveForm call must follow the `var item = historyResult.Data;` assignment");

            var historyBlock = source.Substring(itemStart, saveFormIndex - itemStart);
            historyBlock.Should().NotContain("item.TestStepComplete",
                "CreateOrUpdateTestcase must NOT assign TestStepComplete on the RunHistory item — TSC lives on TestCaseEntity only");
        }

        // ============================================================
        // Test 2: CreateOrUpdateTestcase must update TestCase.TSC
        // ============================================================
        [Test]
        public void CreateOrUpdateTestcase_UpdatesTestCaseTsc()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            var methodStart = source.IndexOf("public async Task<TData<string>> CreateOrUpdateTestcase(", StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0);

            var methodBody = source.Substring(methodStart, Math.Min(4000, source.Length - methodStart));

            // TSC must be merged and written to the TestCase entity (exist.Data.TestStepComplete)
            methodBody.Should().Contain("TestStepSaveMergeHelper.MergeWithExisting",
                "CreateOrUpdateTestcase must merge incoming steps into the existing TSC");
            methodBody.Should().Contain("exist.Data.TestStepComplete",
                "CreateOrUpdateTestcase must write the merged TSC to the TestCase entity");
        }

        // ============================================================
        // Test 3: SyncVariablesFromSteps must NOT update RunHistory.TSC
        // ============================================================
        [Test]
        public void SyncVariablesFromSteps_DoesNotUpdateRunHistoryTsc()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            var methodStart = source.IndexOf("public async Task<TData<object>> SyncVariablesFromSteps(", StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0, "SyncVariablesFromSteps method must exist");

            // Find the method end via the next public async method declaration
            // (SyncVariablesFromSteps ends before GetVariableContracts).
            var methodEnd = source.IndexOf("public async Task", methodStart + 50, StringComparison.Ordinal);
            if (methodEnd < 0)
                methodEnd = Math.Min(source.Length, methodStart + 6000);

            var methodBody = source.Substring(methodStart, methodEnd - methodStart);

            // Phase A marker must be present
            methodBody.Should().Contain("Phase A migration",
                "SyncVariablesFromSteps must document the Phase A migration");

            // Must write the merged steps back to TestCase.TestStepComplete
            methodBody.Should().Contain("tcEntity.Data.TestStepComplete",
                "SyncVariablesFromSteps must save steps back to TestCase.TestStepComplete");

            // Must NOT save RunHistory records' TSC (no SaveForm call writing TSC to RunHistory)
            // (testCaseRunHistoryBLL.SaveForm should not appear in this method's body at all)
            methodBody.Should().NotContain("testCaseRunHistoryBLL.SaveForm",
                "SyncVariablesFromSteps must NOT call testCaseRunHistoryBLL.SaveForm — TSC writes go to TestCase only");
        }

        // ============================================================
        // Test 4: UpdateTestStepComplete must NOT sync RunHistory.TSC
        // ============================================================
        [Test]
        public void UpdateTestStepComplete_DoesNotSyncRunHistoryTsc()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            var methodStart = source.IndexOf("public async Task<TData<int>> UpdateTestStepComplete(", StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0, "UpdateTestStepComplete method must exist");

            // Find the method end via the next [HttpPost] or method marker
            var nextMarker = source.IndexOf("[HttpPost]", methodStart + 50, StringComparison.Ordinal);
            if (nextMarker < 0)
                nextMarker = source.Length;

            var methodBody = source.Substring(methodStart, nextMarker - methodStart);

            // Phase A marker must be present in either the XML doc comment OR the inline
            // comment. The XML doc uses "Phase A TSC migration:" while the inline comment
            // uses "TSC now lives on TestCaseEntity (Phase A migration)". Either form is valid.
            methodBody.Should().Contain("Phase A migration",
                "UpdateTestStepComplete must document the Phase A migration rationale");

            // Must update TestCase.TSC directly via the new SQL-update path
            methodBody.Should().Contain("testCaseBLL.UpdateTestStepCompleteFieldAsync",
                "UpdateTestStepComplete must update TestCase.TSC via UpdateTestStepCompleteFieldAsync");

            // Must NOT call RunHistory.SaveForm to cascade TSC
            methodBody.Should().NotContain("testCaseRunHistoryBLL.SaveForm",
                "UpdateTestStepComplete must NOT call RunHistory.SaveForm — TSC no longer cascades to RunHistory");
            methodBody.Should().NotContain("testCaseRunHistoryBLL.GetEntity",
                "UpdateTestStepComplete must NOT re-query RunHistory — TSC write goes directly to TestCase");
        }

        // ============================================================
        // Test 5: GetTestCaseRunResult must read TSC from TestCase
        // ============================================================
        [Test]
        public void GetTestCaseRunResult_ReturnsTestCaseTsc()
        {
            File.Exists(TestCaseRunResultControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseRunResultControllerPath);

            // Phase A marker: "Read TSC from TestCase (Phase A migration)"
            source.Should().Contain("Read TSC from TestCase (Phase A migration)",
                "GetTestCaseRunResult code path must document that TSC is now read from TestCase");

            // Must call testCaseBLL.GetEntity to read TSC from the TestCase entity
            source.Should().Contain("testCaseBLL.GetEntity",
                "GetTestCaseRunResult must read TSC via testCaseBLL.GetEntity (TestCaseEntity.TestStepComplete)");

            // The Read-TSC-from-TestCase path must reference tc.Data.TestStepComplete
            source.Should().Contain("tc.Data.TestStepComplete",
                "GetTestCaseRunResult must use TestCaseEntity.TestStepComplete as the source");
        }

        // ============================================================
        // Test 5b: after a run, GetTestCaseRunResult must prefer TestCase.TSC
        // over the frozen RunHistory.TSC snapshot
        // ============================================================
        [Test]
        public void GetTestCaseRunResult_RanCase_PrefersTestCaseTscOverRunHistorySnapshot()
        {
            File.Exists(TestCaseRunResultControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseRunResultControllerPath);

            var marker = source.IndexOf("P-Fix-StaleRunHistorySteps", StringComparison.Ordinal);
            marker.Should().BeGreaterThan(0, "the ran-case branch must document the read-order fix");

            var testCaseRead = source.IndexOf(
                "testCaseBLL.GetEntity(testCaseEntity.Data.TestCaseId)", marker, StringComparison.Ordinal);
            var snapshotRead = source.IndexOf(
                "SecurityHelper.Base64Decoded(testCaseEntity.Data.TestStepComplete)", marker, StringComparison.Ordinal);

            testCaseRead.Should().BeGreaterThan(marker, "TestCase.TSC must be read in the ran-case branch");
            snapshotRead.Should().BeGreaterThan(testCaseRead,
                "RunHistory.TSC snapshot may only be a fallback after TestCase.TSC");

            var tcBlock = source.Substring(testCaseRead, snapshotRead - testCaseRead);
            tcBlock.Should().Contain("output.TestStepsOptimized = true",
                "TestCase.TSC read must set TestStepsOptimized so the RunResult loop does not reload the snapshot");

            var loopSnapshot = source.IndexOf(
                "SecurityHelper.Base64Decoded(testCaseEntity.Data.TestStepComplete)", snapshotRead + 1, StringComparison.Ordinal);
            loopSnapshot.Should().BeGreaterThan(snapshotRead, "RunResult loop snapshot read must still exist");
            source.IndexOf("StepEntity != null && output.Steps == null", loopSnapshot, StringComparison.Ordinal)
                .Should().BeGreaterThan(loopSnapshot,
                    "RunResult loop must not overwrite steps already loaded from TestCase.TSC");
        }

        // ============================================================
        // Test 6: BatchLockProcessor must read TSC from TestCase
        // ============================================================
        [Test]
        public void BatchLockProcessor_ReadsTestCaseTsc()
        {
            File.Exists(BatchLockProcessorPath).Should().BeTrue();
            var source = File.ReadAllText(BatchLockProcessorPath);

            // Phase A marker in the TSC reader helper
            source.Should().Contain("Read TSC from TestCase (Phase A migration)",
                "BatchLockProcessor.GetTestStepCompleteEncodedAsync must document the Phase A migration");

            // Must use _testCaseBll.GetEntity(testCaseId) — not RunHistory lookup
            var helperStart = source.IndexOf("GetTestStepCompleteEncodedAsync", StringComparison.Ordinal);
            helperStart.Should().BeGreaterThan(0,
                "BatchLockProcessor must have a GetTestStepCompleteEncodedAsync helper");

            // Extract the entire method body by finding the matching closing brace.
            // The method is private async Task<string> GetTestStepCompleteEncodedAsync(...).
            var methodDeclEnd = source.IndexOf("{", helperStart, StringComparison.Ordinal);
            methodDeclEnd.Should().BeGreaterThan(helperStart);
            // The next method declaration appears right after this method's closing brace.
            // We can find the entire method body by locating the next `private` keyword.
            var nextPrivate = source.IndexOf("private ", methodDeclEnd + 1, StringComparison.Ordinal);
            if (nextPrivate < 0)
                nextPrivate = Math.Min(source.Length, methodDeclEnd + 1000);
            var helperBody = source.Substring(helperStart, nextPrivate - helperStart);

            helperBody.Should().Contain("_testCaseBll.GetEntity(testCaseId)",
                "BatchLockProcessor must read TSC via _testCaseBll.GetEntity (TestCaseEntity)");
            helperBody.Should().Contain("TestStepComplete",
                "BatchLockProcessor must read the .TestStepComplete property of the TestCase entity");
            helperBody.Should().NotContain("_runHistoryBll.Get",
                "BatchLockProcessor must NOT read TSC from RunHistory");
        }

        // ============================================================
        // Test 7: OrchestratorEngine step validation must read TSC from TestCase
        // ============================================================
        [Test]
        public void OrchestratorEngine_StepValidation_ReadsTestCaseTsc()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            // The validation block must read TSC from inputs["testStepComplete"]
            // which itself is sourced from tc.TestStepComplete (Phase A marker).
            source.Should().Contain("// Read TSC from TestCase (Phase A migration)",
                "OrchestratorEngine must document that inputs[\"testStepComplete\"] comes from TestCase");

            // The inputs["testStepComplete"] assignment must reference tc.TestStepComplete
            source.Should().Contain("[\"testStepComplete\"] = tc.TestStepComplete",
                "OrchestratorEngine must populate inputs[\"testStepComplete\"] from tc.TestStepComplete (TestCase entity)");

            // Step validator must consume the inputs["testStepComplete"] value
            source.Should().Contain("inputs.GetValueOrDefault(\"testStepComplete\"",
                "Step validator must read TSC from inputs[\"testStepComplete\"] (TestCase-sourced)");
        }

        // ============================================================
        // Test 8: OrchestratorEngine RunHistory creation must snapshot TSC
        // ============================================================
        [Test]
        public void OrchestratorEngine_RunHistoryCreation_SnapshotsTsc()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            // The new RunHistory creation block must copy TSC at creation time (snapshot)
            source.Should().Contain("// Snapshot only — do not update after creation (Phase A migration)",
                "OrchestratorEngine.RunHistory creation must document snapshot-only behavior");

            // And must actually assign TestStepComplete = tc.TestStepComplete in that snapshot block
            var snapshotIndex = source.IndexOf(
                "// Snapshot only — do not update after creation (Phase A migration)",
                StringComparison.Ordinal);
            snapshotIndex.Should().BeGreaterThan(0);

            var snapshotSection = source.Substring(snapshotIndex, 500);
            snapshotSection.Should().Contain("TestStepComplete = tc.TestStepComplete",
                "RunHistory creation must snapshot tc.TestStepComplete into runHistory.TestStepComplete");
        }

        // ============================================================
        // Test 9: OrchestratorEngine RunHistory reuse must NOT sync TSC
        // ============================================================
        [Test]
        public void OrchestratorEngine_RunHistoryReuse_DoesNotSyncTsc()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            // The reuse section must document TSC sync removal
            source.Should().Contain(
                "// TSC sync removed — TSC now lives on TestCaseEntity (Phase A migration)",
                "OrchestratorEngine.RunHistory reuse must document TSC sync removal");

            // Inspect the reuse block — between the Phase A comment and the next SaveForm
            var reuseMarker = source.IndexOf(
                "// TSC sync removed — TSC now lives on TestCaseEntity (Phase A migration)",
                StringComparison.Ordinal);
            reuseMarker.Should().BeGreaterThan(0);

            var nextSave = source.IndexOf("await _runHistoryBll.SaveForm(runHistory)",
                reuseMarker, StringComparison.Ordinal);
            nextSave.Should().BeGreaterThan(reuseMarker,
                "reuse SaveForm must follow the TSC-sync-removed marker");

            var reuseSection = source.Substring(reuseMarker, nextSave - reuseMarker);
            reuseSection.Should().NotContain("runHistory.TestStepComplete =",
                "RunHistory reuse must NOT assign to runHistory.TestStepComplete");
        }

        // ============================================================
        // Test 10: OrchestratorEngine step validation cleanup writes to TestCase.TSC
        // ============================================================
        [Test]
        public void OrchestratorEngine_StepValidationCleanup_WritesTestCaseTsc()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            // Phase A marker for cleanup write
            source.Should().Contain(
                "// Write to TestCase.TSC (Phase A migration) — not RunHistory",
                "OrchestratorEngine step-validation cleanup must document TestCase.TSC write");

            // Must call _testCaseBll.UpdateTestStepCompleteFieldAsync (not _runHistoryBll.SaveForm)
            var writeIndex = source.IndexOf(
                "// Write to TestCase.TSC (Phase A migration) — not RunHistory",
                StringComparison.Ordinal);
            writeIndex.Should().BeGreaterThan(0);

            var writeSection = source.Substring(writeIndex, 300);
            writeSection.Should().Contain("_testCaseBll.UpdateTestStepCompleteFieldAsync(testCaseId, reencoded)",
                "Step validation cleanup must persist the cleaned TSC to TestCase.TSC");
        }

        // ============================================================
        // Test 11: OrchestratorEngine harness backfill writes to TestCase.TSC
        // ============================================================
        [Test]
        public void OrchestratorEngine_HarnessBackfill_WritesTestCaseTsc()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            // There must be a Phase A write-to-TestCase marker in the harness backfill block
            source.Should().Contain(
                "// Write to TestCase.TSC (Phase A migration) — not RunHistory",
                "OrchestratorEngine harness backfill must document TestCase.TSC write");

            // The harness backfill section (Task 15.2 completion block) must call
            // _testCaseBll.UpdateTestStepCompleteFieldAsync(testCaseId, refreshedTc.TestStepComplete)
            var backfillMarker = source.IndexOf("if (hasTsc)", StringComparison.Ordinal);
            backfillMarker.Should().BeGreaterThan(0,
                "harness backfill section must have an 'if (hasTsc)' guard");

            var backfillSection = source.Substring(backfillMarker, 800);
            backfillSection.Should().Contain("UpdateTestStepCompleteFieldAsync",
                "harness backfill must persist the refreshed TSC via UpdateTestStepCompleteFieldAsync");
            backfillSection.Should().Contain("refreshedTc.TestStepComplete",
                "harness backfill must persist refreshedTc.TestStepComplete to TestCase.TSC");
        }

        // ============================================================
        // Test 12: WriteBackBLL.CascadeToRunHistoryAsync must NOT cascade TSC
        // ============================================================
        [Test]
        public void WriteBackBLL_DoesNotCascadeTscToRunHistory()
        {
            File.Exists(WriteBackBLLPath).Should().BeTrue();
            var source = File.ReadAllText(WriteBackBLLPath);

            var methodStart = source.IndexOf(
                "public async Task CascadeToRunHistoryAsync(long testCaseId, string testCaseDetail, string testStepComplete, string expectedResult)",
                StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0,
                "WriteBackBLL.CascadeToRunHistoryAsync must exist");

            // Find the method end via the next private/public method declaration that follows
            // CascadeToRunHistoryAsync (e.g., AcquireWriteBackLockAsync).
            var methodEnd = source.IndexOf("private async Task<bool> AcquireWriteBackLockAsync",
                methodStart, StringComparison.Ordinal);
            if (methodEnd < 0)
                methodEnd = Math.Min(source.Length, methodStart + 2000);

            var methodBody = source.Substring(methodStart, methodEnd - methodStart);

            // Must document that RunHistory is preserved (not cascaded)
            methodBody.Should().Contain("RunHistory TestStepComplete preserved, not cascaded",
                "CascadeToRunHistoryAsync must document the no-cascade behavior");

            // Must NOT write TSC to RunHistory records
            methodBody.Should().NotContain("item.TestStepComplete =",
                "WriteBackBLL must NOT assign TestStepComplete on RunHistory records");
            methodBody.Should().NotContain("history.TestStepComplete =",
                "WriteBackBLL must NOT assign TestStepComplete on RunHistory records");

            // Must NOT call RunHistory SaveForm for TSC update (only _batchLockProcessor.ConsolidateAsync)
            methodBody.Should().NotContain("_runHistoryBLL.SaveForm",
                "WriteBackBLL must NOT call _runHistoryBLL.SaveForm — RunHistory is preserved");
        }

        // ============================================================
        // Test 13: Integration test — same case in two suites sees updated TSC
        // SKIPPED: This test requires a live database with two suites sharing the
        // same TestCaseEntity (one case can appear in multiple suites via suite
        // membership, but TestCaseEntity.TSC is a single source of truth per case).
        // Verifying cross-suite visibility requires a full DB + DI integration test
        // setup that is out of scope for this unit-test suite. The Phase A migration
        // guarantees this behavior because TSC is now read from TestCaseEntity (one
        // row per case) instead of per-suite RunHistory records — see tests
        // CreateOrUpdateTestcase_UpdatesTestCaseTsc and GetTestCaseRunResult_ReturnsTestCaseTsc
        // for the source-code guarantees that enforce the single-source-of-truth property.
        // ============================================================
        [Test]
        [Ignore("Integration test — requires live DB + multi-suite setup. Phase A single-source-of-truth (TestCaseEntity.TSC) is enforced via source-code static assertions in tests #2 and #5.")]
        public void SameCaseInTwoSuites_EditInSuiteA_SuiteBSeesUpdatedTsc()
        {
            // Pseudo-test (skipped):
            // 1. Insert TestCaseEntity (id=T1) with TSC="v1"
            // 2. Add T1 to SuiteA and SuiteB
            // 3. POST /TestCase/CreateOrUpdateTestcase with id=T1, SuiteId=SuiteA, Steps="v2"
            // 4. GET /TestCaseRunResult?TestCaseId=T1&SuiteId=SuiteB → must return TSC="v2"
            //
            // Phase A contract: TestCaseEntity.TSC is the single source of truth — there is
            // only one row per TestCaseId, so updates from any suite are visible to all suites.
            Assert.Pass("Skipped — see Ignore reason for rationale.");
        }

        // ============================================================
        // Test 14: Library case (SuiteId=0) TSC is readable and editable
        // ============================================================
        [Test]
        public void LibraryCase_SuiteIdZero_TscReadableEditable()
        {
            File.Exists(BatchLockProcessorPath).Should().BeTrue();
            File.Exists(TestCaseControllerPath).Should().BeTrue();

            var batchSource = File.ReadAllText(BatchLockProcessorPath);
            var controllerSource = File.ReadAllText(TestCaseControllerPath);

            // Read path: BatchLockProcessor.GetTestStepCompleteEncodedAsync(testCaseId, suiteId)
            // must not depend on suiteId — it only uses _testCaseBll.GetEntity(testCaseId),
            // so suiteId=0 (library case, no suite) returns the TestCase.TSC unchanged.
            var helperStart = batchSource.IndexOf("GetTestStepCompleteEncodedAsync", StringComparison.Ordinal);
            helperStart.Should().BeGreaterThan(0);

            // Extract the entire method body (helperStart to the next `private` keyword).
            var helperBraceStart = batchSource.IndexOf("{", helperStart, StringComparison.Ordinal);
            var nextPrivateAfterHelper = batchSource.IndexOf("private ", helperBraceStart + 1, StringComparison.Ordinal);
            if (nextPrivateAfterHelper < 0)
                nextPrivateAfterHelper = Math.Min(batchSource.Length, helperBraceStart + 1000);
            var helperBody = batchSource.Substring(helperStart, nextPrivateAfterHelper - helperStart);

            helperBody.Should().Contain("_testCaseBll.GetEntity(testCaseId)",
                "Library case (SuiteId=0) read path must not require a suite — GetEntity(testCaseId) is suite-agnostic");
            helperBody.Should().NotContain("_runHistoryBll.GetEntity(",
                "Library case read path must not depend on RunHistory (which requires a suite for triple query)");

            // Write path: TestCaseController.UpdateTestStepComplete(caseId, body, environmentId, suiteId)
            // uses testCaseBLL.UpdateTestStepCompleteFieldAsync(caseId, ...) — a direct SQL update
            // on TestCaseEntity keyed by caseId alone, so suiteId="" / "0" is fine.
            var updateStart = controllerSource.IndexOf(
                "public async Task<TData<int>> UpdateTestStepComplete(",
                StringComparison.Ordinal);
            updateStart.Should().BeGreaterThan(0);

            var updateEnd = controllerSource.IndexOf("return result;", updateStart, StringComparison.Ordinal);
            updateEnd.Should().BeGreaterThan(updateStart);
            var updateBody = controllerSource.Substring(updateStart, updateEnd - updateStart + 1);

            updateBody.Should().Contain("testCaseBLL.UpdateTestStepCompleteFieldAsync(caseId,",
                "Library case write path must use UpdateTestStepCompleteFieldAsync (suite-agnostic SQL update on TestCaseEntity)");
            updateBody.Should().NotContain("testCaseRunHistoryBll.GetEntity(",
                "Library case write path must not require a RunHistory lookup (which would need a suite for triple query)");
        }

        // ============================================================
        // Test 15: RunHistoryFactory snapshot behavior — TSC is copied at creation only
        // (Update existing RunHistoryFactoryTests with explicit snapshot verification.)
        // The factory exposes a single creation method (CreateFromTestCaseEntity) that
        // copies TSC at creation; there must be NO instance method that updates TSC
        // after creation (the snapshot is immutable post-creation).
        // ============================================================
        [Test]
        public void RunHistoryFactoryTests_SnapshotBehavior()
        {
            File.Exists(RunHistoryFactoryPath).Should().BeTrue();
            var source = File.ReadAllText(RunHistoryFactoryPath);

            // The factory must document that RunHistory.TSC is a read-only audit snapshot
            source.Should().Contain("RunHistory.TSC is read-only audit snapshot",
                "RunHistoryFactory must document the snapshot-only behavior on the TestStepComplete assignment");

            // The factory must copy TSC at creation (snapshot)
            source.Should().Contain("testStepComplete ?? entity.TestStepComplete",
                "RunHistoryFactory.CreateFromTestCaseEntity must snapshot TSC at creation time");

            // Reflect over RunHistoryFactory: only CreateFromTestCaseEntity must be public;
            // there must be NO public Update*/Set*TestStepComplete* method (immutable post-creation)
            var factoryType = typeof(RunHistoryFactory);
            var publicMethods = factoryType.GetMethods(BindingFlags.Public | BindingFlags.Static | BindingFlags.Instance | BindingFlags.DeclaredOnly);

            // Must have the CreateFromTestCaseEntity method
            publicMethods.Should().Contain(m => m.Name == "CreateFromTestCaseEntity",
                "RunHistoryFactory must expose CreateFromTestCaseEntity");

            // Must NOT have any method whose name suggests writing/updating TSC post-creation
            var tscWriters = publicMethods
                .Where(m => m.Name.IndexOf("Update", StringComparison.OrdinalIgnoreCase) >= 0
                         || m.Name.IndexOf("Set", StringComparison.OrdinalIgnoreCase) >= 0
                         || m.Name.IndexOf("Save", StringComparison.OrdinalIgnoreCase) >= 0)
                .Where(m => m.Name.IndexOf("TestStepComplete", StringComparison.OrdinalIgnoreCase) >= 0
                         || m.Name.IndexOf("Tsc", StringComparison.OrdinalIgnoreCase) >= 0)
                .ToList();
            tscWriters.Should().BeEmpty(
                "RunHistoryFactory must not expose any Update/Set/Save TestStepComplete method — snapshot is immutable post-creation");
        }

        // ============================================================
        // Test 16 (bonus): RunHistory.TSC property must be marked [Obsolete]
        //   (compiler-enforced read-only audit snapshot)
        // ============================================================
        [Test]
        public void RunHistoryEntity_TscProperty_IsMarkedObsolete()
        {
            // The TestCaseRunHistoryEntity.TestStepComplete property must carry [Obsolete]
            // so the compiler warns on any post-creation write (CS0618). This is the
            // enforcement mechanism for the Phase A "read-only audit snapshot" contract.
            var property = typeof(TestCaseRunHistoryEntity)
                .GetProperty("TestStepComplete", BindingFlags.Public | BindingFlags.Instance);

            property.Should().NotBeNull("TestCaseRunHistoryEntity.TestStepComplete must exist");

            var obsoleteAttr = property.GetCustomAttributes(typeof(ObsoleteAttribute), inherit: false)
                .OfType<ObsoleteAttribute>()
                .FirstOrDefault();
            obsoleteAttr.Should().NotBeNull(
                "TestCaseRunHistoryEntity.TestStepComplete must be marked [Obsolete] to enforce the Phase A read-only-audit-snapshot contract");
            obsoleteAttr!.Message.Should().Contain("Phase A migration",
                "Obsolete message must reference the Phase A migration rationale");
        }
    }
}
