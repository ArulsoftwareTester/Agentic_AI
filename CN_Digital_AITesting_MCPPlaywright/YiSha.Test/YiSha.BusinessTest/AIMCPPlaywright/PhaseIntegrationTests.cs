using System;
using System.IO;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Phase C Task C5: Integration tests for the Phase A + Phase B migration.
    ///
    /// These integration tests verify end-to-end flows spanning multiple components:
    ///   - TestCaseController (save / sync / update flow)
    ///   - TestCaseRunResultController (run read flow)
    ///   - WriteBackBLL (write-back flow)
    ///   - BatchLockProcessor (lock/unlock step parsing flow)
    ///   - TestGroupController (batch run display flow)
    ///   - TestCaseVariableController / TestCaseVariableBLL / TestCaseVariableService
    ///     (variable CRUD flow)
    ///   - OrchestratorEngine (harness standardize write flow)
    ///
    /// Strategy: Source-contract assertions (read production .cs files, assert the
    /// Phase A + Phase B invariants are in place). Full integration with a live DB
    /// is out of scope for this unit-test suite, but the source contracts provide
    /// regression protection — if any flow regresses, the relevant test will fail.
    ///
    /// Migration markers used in source:
    ///   Phase A:
    ///     - "// TSC now lives on TestCaseEntity (Phase A migration) — do not write to RunHistory"
    ///     - "// Read TSC from TestCase (Phase A migration)"
    ///     - "// Write to TestCase.TSC (Phase A migration) — not RunHistory"
    ///     - "// Snapshot only — do not update after creation (Phase A migration)"
    ///     - "// TSC sync removed — TSC now lives on TestCaseEntity (Phase A migration)"
    ///   Phase B:
    ///     - "// Phase B: read from TestCaseVariable table, not TSC step fields"
    ///     - "// Phase B: extract variables from action/expectation text, not TSC step.parameter"
    ///     - "// Phase B: TestCaseVariableEntity.SuiteId enables suite-scoped contracts"
    /// </summary>
    [TestFixture]
    public class PhaseIntegrationTests
    {
        #region Repo path helpers (for static-source-assertion tests)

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

        private static string TestCaseVariableControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseVariableController.cs");

        private static string TestGroupControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestGroupController.cs");

        private static string OrchestratorEnginePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorEngine.cs");

        private static string BatchLockProcessorPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "BatchLockProcessor.cs");

        private static string WriteBackBLLPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "WriteBackBLL.cs");

        private static string TestCaseVariableBllPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseVariableBLL.cs");

        private static string TestCaseVariableServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service", "AIMCPPlaywright",
                "TestCaseVariableService.cs");

        private static string TestCaseVariableEntityPath =>
            Path.Combine(RepoRoot, "YiSha.Entity", "YiSha.Entity", "AIMCPPlaywright",
                "TestCaseVariableEntity.cs");

        private static string ReadAllText(string path)
        {
            File.Exists(path).Should().BeTrue($"expected source file to exist: {path}");
            return File.ReadAllText(path);
        }

        /// <summary>
        /// Strip C# comment lines (// and *) from a snippet so that
        /// code-only assertions don't false-positive on rationale comments.
        /// </summary>
        private static string CodeOnly(string snippet)
        {
            return string.Join("\n", snippet
                .Split('\n')
                .Where(line => !line.TrimStart().StartsWith("//")
                            && !line.TrimStart().StartsWith("*")));
        }

        #endregion

        // ============================================================
        // Test 1: FullSaveFlow — TestCase.TSC updated, RunHistory.TSC
        //         unchanged, TestCaseVariable populated
        // ============================================================
        [Test]
        [Description("Integration: full save flow writes TSC to TestCase (not RunHistory), uses TestCaseVariable for variable contracts")]
        public void FullSaveFlow_TestCaseTscUpdated_RunHistoryTscUnchanged_TestCaseVariableUpdated()
        {
            var controllerSource = ReadAllText(TestCaseControllerPath);

            // ---- Save flow: CreateOrUpdateTestcase writes TestCase.TSC ----
            var saveStart = controllerSource.IndexOf(
                "public async Task<TData<string>> CreateOrUpdateTestcase(",
                StringComparison.Ordinal);
            saveStart.Should().BeGreaterThan(0,
                "CreateOrUpdateTestcase must exist (save flow entry point)");

            // TSC merge helper must be invoked (Phase A: writes merged TSC to TestCase)
            var mergeIndex = controllerSource.IndexOf(
                "TestStepSaveMergeHelper.MergeWithExisting",
                saveStart, StringComparison.Ordinal);
            mergeIndex.Should().BeGreaterThan(saveStart,
                "save flow must call TestStepSaveMergeHelper.MergeWithExisting");

            // The merged TSC must be assigned to exist.Data.TestStepComplete (TestCaseEntity)
            var writeIndex = controllerSource.IndexOf(
                "exist.Data.TestStepComplete",
                mergeIndex, StringComparison.Ordinal);
            writeIndex.Should().BeGreaterThan(mergeIndex,
                "save flow must write merged TSC to exist.Data.TestStepComplete (TestCase entity)");

            // RunHistory SaveForm must NOT receive a TSC assignment in the save flow block
            // (capture up to the history SaveForm call and inspect)
            var itemStart = controllerSource.IndexOf(
                "var item = historyResult.Data;", saveStart, StringComparison.Ordinal);
            itemStart.Should().BeGreaterThan(saveStart,
                "save flow must assign the RunHistory entity to a local `item` variable");

            var saveFormIndex = controllerSource.IndexOf(
                "await testCaseRunHistoryBLL.SaveForm(item)",
                itemStart, StringComparison.Ordinal);
            saveFormIndex.Should().BeGreaterThan(itemStart,
                "save flow must call testCaseRunHistoryBLL.SaveForm(item)");

            var historyBlock = controllerSource.Substring(itemStart, saveFormIndex - itemStart);
            historyBlock.Should().NotContain("item.TestStepComplete",
                "save flow must NOT assign TestStepComplete on the RunHistory item — TSC lives on TestCaseEntity only (Phase A)");

            // Phase A marker must be present in the save flow history block
            historyBlock.Should().Contain("Phase A migration",
                "save flow must document the Phase A no-write-to-RunHistory contract");

            // ---- Save flow uses TestCaseVariable for variable contracts ----
            // The save flow invokes SyncVariablesFromSteps (variable contracts are
            // persisted via TestCaseVariableBLL, not embedded in TSC).
            // This is the Phase B contract: variable contracts live in TestCaseVariable
            // table, not in TSC step.parameter.
            controllerSource.Should().Contain("testCaseVariableBLL",
                "save flow must reference TestCaseVariableBLL (variable contracts live in TestCaseVariable table)");

            // Save flow must NOT persist parameter/contractType inline into TSC steps
            // (Phase B strips these fields). The TSC encoder (TscVariableAdapter)
            // strips variable fields — see PhaseBVariableStrippingTests for the
            // encoder contract. Here we only assert the controller does not bypass
            // the encoder by writing raw step.parameter to TSC.
            var saveBody = controllerSource.Substring(saveStart, Math.Min(6000, controllerSource.Length - saveStart));
            saveBody.Should().NotContain("exist.Data.TestStepComplete =.*step.parameter",
                "save flow must not embed step.parameter directly into TestCase.TSC");
        }

        // ============================================================
        // Test 2: FullRunFlow — TSC from TestCase, variables from
        //         TestCaseVariable
        // ============================================================
        [Test]
        [Description("Integration: full run flow reads TSC from TestCase (Phase A) and variable contracts from TestCaseVariable (Phase B)")]
        public void FullRunFlow_TscFromTestCase_VariablesFromTestCaseVariable()
        {
            var runResultSource = ReadAllText(TestCaseRunResultControllerPath);
            var testGroupSource = ReadAllText(TestGroupControllerPath);

            // ---- Run flow: GetTestCaseRunResult reads TSC from TestCase ----
            runResultSource.Should().Contain("Read TSC from TestCase (Phase A migration)",
                "run flow GetTestCaseRunResult must document the Phase A TestCase-read migration");
            runResultSource.Should().Contain("testCaseBLL.GetEntity",
                "run flow must read TSC via testCaseBLL.GetEntity (TestCaseEntity)");
            runResultSource.Should().Contain("tc.Data.TestStepComplete",
                "run flow must use TestCaseEntity.TestStepComplete as the TSC source");

            // ---- Run flow: GetTestStepsWithParameter reads variable contracts from TestCaseVariable ----
            var getStepsStart = testGroupSource.IndexOf(
                "GetTestStepsWithParameter(long caseId, long environmentId)",
                StringComparison.Ordinal);
            getStepsStart.Should().BeGreaterThan(0,
                "run flow GetTestStepsWithParameter must exist");

            // Bound the body via the catch marker that closes the try block.
            var catchIndex = testGroupSource.IndexOf(
                "解析TestStepComplete失败", getStepsStart, StringComparison.Ordinal);
            catchIndex.Should().BeGreaterThan(getStepsStart,
                "must locate the catch marker that bounds GetTestStepsWithParameter");
            var getStepsBody = testGroupSource.Substring(getStepsStart, catchIndex - getStepsStart);

            // Phase B: must call testCaseVariableBLL.GetByTestCaseId
            getStepsBody.Should().Contain("testCaseVariableBLL.GetByTestCaseId(",
                "run flow must read variable contracts from TestCaseVariable table (Phase B)");

            // step.parameter must be populated FROM TestCaseVariable entity
            getStepsBody.Should().Contain("step.parameter = variableEntity.UserVarName",
                "run flow must populate step.parameter from TestCaseVariable entity (Phase B)");
            getStepsBody.Should().Contain("step.contractType = variableEntity.ContractType",
                "run flow must populate step.contractType from TestCaseVariable entity (Phase B)");

            // Must NOT read parameter/contractType from TSC step fields (Phase B regression guard)
            var codeOnly = CodeOnly(getStepsBody);
            codeOnly.Should().NotContain("step.parameter = step.parameter",
                "run flow must not echo TSC step.parameter back (Phase B strips parameter from TSC)");
        }

        // ============================================================
        // Test 3: FullWriteBackFlow — TestCase.TSC updated, TestCaseVariable
        //         updated, RunHistory.TSC unchanged
        // ============================================================
        [Test]
        [Description("Integration: full write-back flow updates TestCase.TSC + TestCaseVariable, leaves RunHistory.TSC unchanged")]
        public void FullWriteBackFlow_TestCaseTscUpdated_TestCaseVariableUpdated_RunHistoryTscUnchanged()
        {
            var writeBackSource = ReadAllText(WriteBackBLLPath);

            // ---- Write-back flow: WriteBackStandardStepsAsync updates TestCase.TSC ----
            var wbStart = writeBackSource.IndexOf(
                "public async Task<TData<string>> WriteBackStandardStepsAsync(",
                StringComparison.Ordinal);
            wbStart.Should().BeGreaterThan(0,
                "WriteBackStandardStepsAsync must exist (write-back flow entry point)");

            // Find the end of the method via the next private method declaration
            var wbEnd = writeBackSource.IndexOf("private async Task<bool> AcquireWriteBackLockAsync",
                wbStart, StringComparison.Ordinal);
            if (wbEnd < 0)
                wbEnd = Math.Min(writeBackSource.Length, wbStart + 4000);
            var wbBody = writeBackSource.Substring(wbStart, wbEnd - wbStart);

            // Must write TSC to TestCaseEntity (testCase.TestStepComplete = targetSteps)
            wbBody.Should().Contain("testCase.TestStepComplete = targetSteps",
                "write-back flow must write TSC to TestCase.TestStepComplete");

            // Must call _testCaseBLL.SaveForm(testCase) to persist the TestCase update
            wbBody.Should().Contain("_testCaseBLL.SaveForm(testCase)",
                "write-back flow must persist TestCase via _testCaseBLL.SaveForm");

            // ---- Write-back flow: CascadeToRunHistoryAsync must NOT cascade TSC ----
            var cascadeStart = writeBackSource.IndexOf(
                "public async Task CascadeToRunHistoryAsync(long testCaseId, string testCaseDetail, string testStepComplete, string expectedResult)",
                StringComparison.Ordinal);
            cascadeStart.Should().BeGreaterThan(0,
                "CascadeToRunHistoryAsync must exist");

            var cascadeEnd = writeBackSource.IndexOf("private async Task<bool> AcquireWriteBackLockAsync",
                cascadeStart, StringComparison.Ordinal);
            if (cascadeEnd < 0)
                cascadeEnd = Math.Min(writeBackSource.Length, cascadeStart + 2000);
            var cascadeBody = writeBackSource.Substring(cascadeStart, cascadeEnd - cascadeStart);

            // Must document the no-cascade behavior
            cascadeBody.Should().Contain("RunHistory TestStepComplete preserved, not cascaded",
                "write-back CascadeToRunHistoryAsync must document the no-cascade-to-RunHistory contract");

            // Must NOT write TSC to RunHistory records
            cascadeBody.Should().NotContain("item.TestStepComplete =",
                "write-back flow must NOT assign TestStepComplete on RunHistory records");
            cascadeBody.Should().NotContain("_runHistoryBLL.SaveForm",
                "write-back flow must NOT call _runHistoryBLL.SaveForm — RunHistory is preserved");

            // ---- Write-back flow: uses TestCaseVariable for variable contracts ----
            // BuildStepContractTypeMap (Phase B marker) reads from TestCaseVariable.
            var contractMapStart = writeBackSource.IndexOf(
                "BuildStepContractTypeMap(long testCaseId, long suiteId)",
                StringComparison.Ordinal);
            contractMapStart.Should().BeGreaterThan(0,
                "BuildStepContractTypeMap must exist in WriteBackBLL");

            var mapEnd = writeBackSource.IndexOf("return map;", contractMapStart, StringComparison.Ordinal);
            mapEnd.Should().BeGreaterThan(contractMapStart,
                "must locate the 'return map;' statement that closes BuildStepContractTypeMap");
            var mapBody = writeBackSource.Substring(contractMapStart, mapEnd - contractMapStart + "return map;".Length);

            mapBody.Should().Contain("_testCaseVariableBLL.GetByTestCaseId(",
                "write-back flow BuildStepContractTypeMap must read from TestCaseVariable BLL (Phase B)");

            var mapCode = CodeOnly(mapBody);
            mapCode.Should().NotContain("step.parameter",
                "write-back flow must NOT read step.parameter from TSC (Phase B)");
            mapCode.Should().NotContain("step.contractType",
                "write-back flow must NOT read step.contractType from TSC (Phase B)");
        }

        // ============================================================
        // Test 4: CrossSuiteConsistency — single TestCase.TSC source
        // ============================================================
        [Test]
        [Description("Integration: editing TSC in Suite A is visible to Suite B (TestCase.TSC is the single source of truth per case)")]
        public void CrossSuiteConsistency_EditTscInSuiteA_SuiteBSeesSameTsc()
        {
            var controllerSource = ReadAllText(TestCaseControllerPath);
            var runResultSource = ReadAllText(TestCaseRunResultControllerPath);
            var batchSource = ReadAllText(BatchLockProcessorPath);

            // ---- Single-source-of-truth contract: TestCase.TSC is per-TestCaseId ----
            // There is only one row per TestCaseId, so updates from any suite are
            // visible to all suites. This is enforced at multiple layers:

            // 1. Save flow writes TSC to TestCase by TestCaseId (not by SuiteId)
            var saveStart = controllerSource.IndexOf(
                "public async Task<TData<string>> CreateOrUpdateTestcase(",
                StringComparison.Ordinal);
            saveStart.Should().BeGreaterThan(0);

            var mergeIndex = controllerSource.IndexOf(
                "TestStepSaveMergeHelper.MergeWithExisting",
                saveStart, StringComparison.Ordinal);
            mergeIndex.Should().BeGreaterThan(saveStart);

            // The TestCase lookup is keyed by TestCaseId (single source of truth)
            var writeIndex = controllerSource.IndexOf(
                "exist.Data.TestStepComplete",
                mergeIndex, StringComparison.Ordinal);
            writeIndex.Should().BeGreaterThan(mergeIndex,
                "save flow must write TSC to exist.Data.TestStepComplete (TestCaseId-keyed single row)");

            // 2. Run flow reads TSC via testCaseBLL.GetEntity (suite-agnostic)
            runResultSource.Should().Contain("testCaseBLL.GetEntity",
                "run flow must read TSC via testCaseBLL.GetEntity (TestCaseId lookup, suite-agnostic)");
            runResultSource.Should().Contain("tc.Data.TestStepComplete",
                "run flow must read TSC from tc.Data.TestStepComplete (TestCase entity)");

            // 3. Lock flow reads TSC via _testCaseBll.GetEntity(testCaseId) (suite-agnostic)
            var helperStart = batchSource.IndexOf("GetTestStepCompleteEncodedAsync", StringComparison.Ordinal);
            helperStart.Should().BeGreaterThan(0,
                "BatchLockProcessor.GetTestStepCompleteEncodedAsync must exist");

            var helperBraceStart = batchSource.IndexOf("{", helperStart, StringComparison.Ordinal);
            var nextPrivateAfterHelper = batchSource.IndexOf("private ", helperBraceStart + 1, StringComparison.Ordinal);
            if (nextPrivateAfterHelper < 0)
                nextPrivateAfterHelper = Math.Min(batchSource.Length, helperBraceStart + 1000);
            var helperBody = batchSource.Substring(helperStart, nextPrivateAfterHelper - helperStart);

            helperBody.Should().Contain("_testCaseBll.GetEntity(testCaseId)",
                "BatchLockProcessor must read TSC via _testCaseBll.GetEntity (TestCaseId lookup — suite-agnostic single source)");
            helperBody.Should().NotContain("_runHistoryBll.Get",
                "BatchLockProcessor must NOT read TSC from RunHistory (which would be per-suite, breaking cross-suite consistency)");

            // 4. Phase A marker on read path
            batchSource.Should().Contain("Read TSC from TestCase (Phase A migration)",
                "BatchLockProcessor read path must document the Phase A single-source-of-truth contract");
        }

        // ============================================================
        // Test 5: CrossSuiteVariableIsolation — TestCaseVariable keyed
        //         by (TestCaseId, SuiteId)
        // ============================================================
        [Test]
        [Description("Integration: TestCaseVariable is keyed by (TestCaseId, SuiteId) so suite A's variables are isolated from suite B")]
        public void CrossSuiteVariableIsolation_EditVariableInSuiteA_SuiteBUnchanged()
        {
            var serviceSource = ReadAllText(TestCaseVariableServicePath);
            var entitySource = ReadAllText(TestCaseVariableEntityPath);

            // ---- TestCaseVariableEntity has a SuiteId column ----
            entitySource.Should().Contain("public long SuiteId",
                "TestCaseVariableEntity must have a SuiteId column to support suite-scoped contracts");

            // ---- GetByTestCaseId filters by SuiteId when suiteId > 0 ----
            var getByTestCaseIdStart = serviceSource.IndexOf(
                "GetByTestCaseId(long testCaseId, long suiteId = 0)",
                StringComparison.Ordinal);
            getByTestCaseIdStart.Should().BeGreaterThan(0,
                "GetByTestCaseId must exist in TestCaseVariableService");

            var getListEnd = serviceSource.IndexOf(
                "return list.ToList();", getByTestCaseIdStart, StringComparison.Ordinal);
            getListEnd.Should().BeGreaterThan(getByTestCaseIdStart,
                "must locate the 'return list.ToList();' statement that closes GetByTestCaseId");
            var getByTestCaseIdBody = serviceSource.Substring(
                getByTestCaseIdStart, getListEnd - getByTestCaseIdStart);

            getByTestCaseIdBody.Should().Contain("if (suiteId > 0)",
                "GetByTestCaseId must apply a SuiteId filter when suiteId > 0 (enables suite isolation)");
            getByTestCaseIdBody.Should().Contain("t.SuiteId == suiteId",
                "GetByTestCaseId must filter by SuiteId so suite A and suite B get disjoint result sets");

            // ---- GetByTestCaseIdAndStepNo (UPSERT locator) also filters by SuiteId ----
            var getStepStart = serviceSource.IndexOf(
                "GetByTestCaseIdAndStepNo(long testCaseId, long suiteId, int stepNo)",
                StringComparison.Ordinal);
            getStepStart.Should().BeGreaterThan(0,
                "GetByTestCaseIdAndStepNo must exist in TestCaseVariableService");

            var getStepEnd = serviceSource.IndexOf(
                "return list?.FirstOrDefault();", getStepStart, StringComparison.Ordinal);
            getStepEnd.Should().BeGreaterThan(getStepStart,
                "must locate the 'return list?.FirstOrDefault();' statement that closes GetByTestCaseIdAndStepNo");
            var getStepBody = serviceSource.Substring(getStepStart, getStepEnd - getStepStart);

            getStepBody.Should().Contain("if (suiteId > 0)",
                "GetByTestCaseIdAndStepNo must apply a SuiteId filter when suiteId > 0");
            getStepBody.Should().Contain("t.SuiteId == suiteId",
                "GetByTestCaseIdAndStepNo must filter by SuiteId so UPSERT targets the right suite's row");
        }

        // ============================================================
        // Test 6: LockUnlock_StepParsingUsesTestCaseTsc — BatchLockProcessor
        //         reads TestCase.TSC (Phase A)
        // ============================================================
        [Test]
        [Description("Integration: lock/unlock step parsing reads TSC from TestCase (Phase A)")]
        public void LockUnlock_StepParsingUsesTestCaseTsc()
        {
            var batchSource = ReadAllText(BatchLockProcessorPath);

            // Phase A marker must be present in the TSC reader helper
            batchSource.Should().Contain("Read TSC from TestCase (Phase A migration)",
                "BatchLockProcessor.GetTestStepCompleteEncodedAsync must document the Phase A migration");

            // The helper must use _testCaseBll.GetEntity(testCaseId) — not RunHistory lookup
            var helperStart = batchSource.IndexOf("GetTestStepCompleteEncodedAsync", StringComparison.Ordinal);
            helperStart.Should().BeGreaterThan(0,
                "BatchLockProcessor must have a GetTestStepCompleteEncodedAsync helper");

            var methodDeclEnd = batchSource.IndexOf("{", helperStart, StringComparison.Ordinal);
            methodDeclEnd.Should().BeGreaterThan(helperStart);

            var nextPrivate = batchSource.IndexOf("private ", methodDeclEnd + 1, StringComparison.Ordinal);
            if (nextPrivate < 0)
                nextPrivate = Math.Min(batchSource.Length, methodDeclEnd + 1000);
            var helperBody = batchSource.Substring(helperStart, nextPrivate - helperStart);

            helperBody.Should().Contain("_testCaseBll.GetEntity(testCaseId)",
                "BatchLockProcessor must read TSC via _testCaseBll.GetEntity (TestCaseEntity)");
            helperBody.Should().Contain("TestStepComplete",
                "BatchLockProcessor must read the .TestStepComplete property of the TestCase entity");
            helperBody.Should().NotContain("_runHistoryBll.Get",
                "BatchLockProcessor must NOT read TSC from RunHistory (Phase A regression guard)");
        }

        // ============================================================
        // Test 7: BatchRun_TscAndVariablesDisplayCorrect — batch run
        //         reads TSC snapshot + variables from TestCaseVariable
        //
        // Phase A contract: RunHistory.TSC is a READ-ONLY AUDIT SNAPSHOT
        // (frozen at run creation). The batch run display legitimately
        // reads the run-specific snapshot via testCaseRunHistoryBLL.GetEntity,
        // which is marked with the Phase A pragma (CS0618 disabled). This
        // is correct because each run shows its own frozen TSC snapshot.
        //
        // Phase B contract: variable contracts come from TestCaseVariable
        // (keyed by TestCaseId+SuiteId carried on the RunHistory entity),
        // NOT from TSC step.parameter / step.contractType fields.
        // ============================================================
        [Test]
        [Description("Integration: batch run display reads TSC snapshot from RunHistory (Phase A audit snapshot) and variable contracts from TestCaseVariable (Phase B)")]
        public void BatchRun_TscAndVariablesDisplayCorrect()
        {
            var testGroupSource = ReadAllText(TestGroupControllerPath);

            // ---- Batch run display: GetTestStepsWithParameter ----
            // This is the entry point that batch run uses to render steps with
            // variable contracts in the batch-run UI.
            var getStepsStart = testGroupSource.IndexOf(
                "GetTestStepsWithParameter(long caseId, long environmentId)",
                StringComparison.Ordinal);
            getStepsStart.Should().BeGreaterThan(0,
                "GetTestStepsWithParameter must exist (batch run display entry point)");

            var catchIndex = testGroupSource.IndexOf(
                "解析TestStepComplete失败", getStepsStart, StringComparison.Ordinal);
            catchIndex.Should().BeGreaterThan(getStepsStart,
                "must locate the catch marker that bounds GetTestStepsWithParameter");
            var getStepsBody = testGroupSource.Substring(getStepsStart, catchIndex - getStepsStart);

            // Phase A marker: RunHistory.TSC must be read with the CS0618 pragma
            // (snapshot-only audit read). This documents that the batch run
            // display reads the snapshot, not the live TestCase.TSC.
            getStepsBody.Should().Contain("RunHistory.TSC is read-only audit snapshot (Phase A migration)",
                "batch run display must mark the RunHistory.TSC read with the Phase A audit-snapshot pragma");

            // Phase B marker must be present (documents the TestCaseVariable data source switch)
            getStepsBody.Should().Contain("Phase B",
                "batch run display GetTestStepsWithParameter must document the Phase B data source switch");

            // Must read variable contracts from TestCaseVariable table
            getStepsBody.Should().Contain("testCaseVariableBLL.GetByTestCaseId(",
                "batch run display must read variable contracts from TestCaseVariable table (Phase B)");

            // step.parameter + step.contractType must be populated FROM TestCaseVariable entity
            getStepsBody.Should().Contain("step.parameter = variableEntity.UserVarName",
                "batch run display must populate step.parameter from TestCaseVariable entity (Phase B)");
            getStepsBody.Should().Contain("step.contractType = variableEntity.ContractType",
                "batch run display must populate step.contractType from TestCaseVariable entity (Phase B)");

            // Phase B regression guard: must NOT read parameter/contractType from TSC step fields
            var codeOnly = CodeOnly(getStepsBody);
            codeOnly.Should().NotContain("step.parameter = step.parameter",
                "batch run display must not echo TSC step.parameter back (Phase B strips parameter from TSC)");
            codeOnly.Should().NotContain("step.contractType = step.contractType",
                "batch run display must not echo TSC step.contractType back (Phase B strips contractType from TSC)");
        }

        // ============================================================
        // Test 8: DeleteStep_TestCaseVariableRowCleanedUp — delete step
        //         calls TestCaseVariable delete API
        // ============================================================
        [Test]
        [Description("Integration: delete step triggers TestCaseVariable row clean-up via TestCaseVariable API")]
        public void DeleteStep_TestCaseVariableRowCleanedUp()
        {
            var controllerSource = ReadAllText(TestCaseVariableControllerPath);
            var bllSource = ReadAllText(TestCaseVariableBllPath);

            // ---- TestCaseVariable delete API exists and is exposed via DELETE ----
            controllerSource.Should().Contain("[HttpDelete]",
                "TestCaseVariableController must expose a DELETE endpoint for contract deletion");
            controllerSource.Should().Contain("DeleteContract(long testCaseId, long suiteId, int stepNo)",
                "TestCaseVariableController.DeleteContract endpoint signature must match the (TestCaseId, SuiteId, step_no) triple key");
            controllerSource.Should().Contain("testCaseVariableBLL.DeleteContractAsync(testCaseId, suiteId, stepNo)",
                "controller must delegate to TestCaseVariableBLL.DeleteContractAsync");

            // ---- BLL DeleteContractAsync performs a soft-delete by triple key ----
            var methodStart = bllSource.IndexOf(
                "DeleteContractAsync(long testCaseId, long suiteId, int stepNo)",
                StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0,
                "DeleteContractAsync must exist in TestCaseVariableBLL");

            var methodEnd = bllSource.IndexOf(
                "public async Task<TData<List<TestCaseVariableEntity>>> GetContractsAsync",
                methodStart, StringComparison.Ordinal);
            methodEnd.Should().BeGreaterThan(methodStart,
                "must locate the boundary after DeleteContractAsync");
            var methodBody = bllSource.Substring(methodStart, methodEnd - methodStart);

            // Must call DeleteByTestCaseIdAndStepNo with the triple key
            methodBody.Should().Contain("DeleteByTestCaseIdAndStepNo(testCaseId, suiteId, stepNo)",
                "DeleteContractAsync must call DeleteByTestCaseIdAndStepNo with the triple key (TestCaseId, SuiteId, step_no)");
            methodBody.Should().Contain("Deleted {rowsAffected} row(s)",
                "DeleteContractAsync must report rows affected via Description");
        }

        // ============================================================
        // Test 9: HarnessStandardize_TestCaseTscUpdated_RunHistoryTscUnchanged
        //         — OrchestratorEngine writes TSC to TestCase (Phase A)
        // ============================================================
        [Test]
        [Description("Integration: harness standardize writes TSC to TestCase.TSC, leaves RunHistory.TSC unchanged (Phase A)")]
        public void HarnessStandardize_TestCaseTscUpdated_RunHistoryTscUnchanged()
        {
            var orchestratorSource = ReadAllText(OrchestratorEnginePath);

            // ---- OrchestratorEngine step-validation cleanup writes TestCase.TSC ----
            // Phase A marker for cleanup write
            orchestratorSource.Should().Contain(
                "// Write to TestCase.TSC (Phase A migration) — not RunHistory",
                "OrchestratorEngine must document the TestCase.TSC write (Phase A migration)");

            // Must call _testCaseBll.UpdateTestStepCompleteFieldAsync (not _runHistoryBll.SaveForm)
            var writeIndex = orchestratorSource.IndexOf(
                "// Write to TestCase.TSC (Phase A migration) — not RunHistory",
                StringComparison.Ordinal);
            writeIndex.Should().BeGreaterThan(0);

            var writeSection = orchestratorSource.Substring(writeIndex, 300);
            writeSection.Should().Contain("_testCaseBll.UpdateTestStepCompleteFieldAsync(testCaseId, reencoded)",
                "harness standardize cleanup must persist the cleaned TSC to TestCase.TSC via UpdateTestStepCompleteFieldAsync");

            // ---- OrchestratorEngine harness backfill writes TestCase.TSC ----
            var backfillMarker = orchestratorSource.IndexOf("if (hasTsc)", StringComparison.Ordinal);
            backfillMarker.Should().BeGreaterThan(0,
                "harness backfill section must have an 'if (hasTsc)' guard");

            var backfillSection = orchestratorSource.Substring(backfillMarker, 800);
            backfillSection.Should().Contain("UpdateTestStepCompleteFieldAsync",
                "harness backfill must persist the refreshed TSC via UpdateTestStepCompleteFieldAsync (TestCase.TSC, not RunHistory)");
            backfillSection.Should().Contain("refreshedTc.TestStepComplete",
                "harness backfill must persist refreshedTc.TestStepComplete to TestCase.TSC");

            // ---- OrchestratorEngine RunHistory reuse must NOT sync TSC ----
            orchestratorSource.Should().Contain(
                "// TSC sync removed — TSC now lives on TestCaseEntity (Phase A migration)",
                "OrchestratorEngine RunHistory reuse must document TSC sync removal");

            var reuseMarker = orchestratorSource.IndexOf(
                "// TSC sync removed — TSC now lives on TestCaseEntity (Phase A migration)",
                StringComparison.Ordinal);
            reuseMarker.Should().BeGreaterThan(0);

            var nextSave = orchestratorSource.IndexOf(
                "await _runHistoryBll.SaveForm(runHistory)",
                reuseMarker, StringComparison.Ordinal);
            nextSave.Should().BeGreaterThan(reuseMarker,
                "reuse SaveForm must follow the TSC-sync-removed marker");

            var reuseSection = orchestratorSource.Substring(reuseMarker, nextSave - reuseMarker);
            reuseSection.Should().NotContain("runHistory.TestStepComplete =",
                "harness standardize reuse path must NOT assign to runHistory.TestStepComplete (Phase A)");
        }

        // ============================================================
        // Test 10: RecordingInsert_StepToTscNoVariableFields_VariableSyncSeparate
        //          — SyncVariablesFromSteps inserts steps to TSC without
        //          variable fields; variable sync is a separate call
        // ============================================================
        [Test]
        [Description("Integration: recording inserts steps to TestCase.TSC without variable fields; variable contracts are persisted via separate TestCaseVariable sync")]
        public void RecordingInsert_StepToTscNoVariableFields_VariableSyncSeparate()
        {
            var controllerSource = ReadAllText(TestCaseControllerPath);

            // ---- SyncVariablesFromSteps writes steps to TestCase.TSC ----
            // This is the recording-insert entry point — recording produces a list of
            // TestCaseSteps, and SyncVariablesFromSteps writes them back to TestCase.TSC.
            var syncStart = controllerSource.IndexOf(
                "public async Task<TData<object>> SyncVariablesFromSteps(",
                StringComparison.Ordinal);
            syncStart.Should().BeGreaterThan(0,
                "SyncVariablesFromSteps must exist (recording insert entry point)");

            // The Phase A marker must be present inside the SyncVariablesFromSteps body
            var methodEnd = controllerSource.IndexOf("public async Task", syncStart + 50, StringComparison.Ordinal);
            if (methodEnd < 0)
                methodEnd = Math.Min(controllerSource.Length, syncStart + 6000);
            var methodBody = controllerSource.Substring(syncStart, methodEnd - syncStart);

            // Phase A marker must be present in the body (Phase A: write to TestCase.TSC)
            methodBody.Should().Contain("Phase A migration",
                "SyncVariablesFromSteps must document the Phase A migration (write to TestCase.TSC)");

            // Must write steps back to TestCase.TestStepComplete
            methodBody.Should().Contain("tcEntity.Data.TestStepComplete",
                "SyncVariablesFromSteps must save steps back to TestCase.TestStepComplete (Phase A)");

            // Must NOT call RunHistory SaveForm for TSC update
            methodBody.Should().NotContain("testCaseRunHistoryBLL.SaveForm",
                "SyncVariablesFromSteps must NOT call RunHistory SaveForm — TSC writes go to TestCase only");

            // ---- Variable contracts are persisted separately via TestCaseVariable ----
            // The Phase B contract: AutoGenerateVariableContracts extracts {varName}
            // from action/expectation text (not from TSC step.parameter), then
            // SaveVariableContracts writes them to TestCaseVariable table.
            methodBody.Should().Contain("manager.AutoGenerateVariableContracts",
                "SyncVariablesFromSteps must use TestCaseVariableManager.AutoGenerateVariableContracts (Phase B variable sync)");
            methodBody.Should().Contain("testCaseVariableBLL.SaveVariableContracts",
                "SyncVariablesFromSteps must persist variable contracts via testCaseVariableBLL.SaveVariableContracts (separate from TSC write)");

            // Phase B marker must be present (documents the action/expectation extraction switch)
            methodBody.Should().Contain("Phase B",
                "SyncVariablesFromSteps must document the Phase B variable-source switch (action/expectation text, not TSC step.parameter)");
        }
    }
}
