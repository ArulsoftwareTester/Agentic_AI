using System;
using System.IO;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-TripleQuery: All RunHistory/RunResult updates MUST use the
    /// (TestCaseId, EnvironmentId, SuiteId) triple identity — NOT TestCaseId alone.
    ///
    /// Root cause: GetTestcase reads RunHistory by triple identity, but several
    /// write paths used GetLatestByTestCaseId (ignores EnvironmentId and SuiteId).
    /// When a case has multiple RunHistory records across different suite/env
    /// combinations, the write updated the wrong record → data inconsistency
    /// (deleted steps reappeared, cross-suite RunGuid pollution, etc.).
    ///
    /// These tests use source-code static assertions (like LockRunGuidUpdateTests)
    /// because the buggy code lives in TestCaseController which is hard to unit
    /// test without full DI setup. Static assertions verify the fix is in place
    /// and prevent regression.
    /// </summary>
    [TestFixture]
    public class TripleQueryRunHistoryUpdateTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string TestCaseControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseController.cs");

        private static string OrchestratorEnginePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorEngine.cs");

        private static string TestCaseCreateOrUpdateInputPath =>
            Path.Combine(RepoRoot, "YiSha.Entity", "YiSha.Model", "APIInput", "Suite",
                "TestCaseCreateOrUpdateInput.cs");

        // ============================================================
        // Test 1: CreateOrUpdateTestcase must use triple query
        //   (NOT GetLatestByTestCaseId)
        // ============================================================
        [Test]
        public void CreateOrUpdateTestcase_ShouldUseTripleQuery_ForRunHistoryUpdate()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            // The fix: CreateOrUpdateTestcase section must call GetEntity with 3 args
            source.Should().Contain("P-Fix-TripleQuery: Update RunHistory by (TestCaseId, EnvironmentId, SuiteId)",
                "CreateOrUpdateTestcase must document the triple query fix");

            source.Should().Contain("testCaseRunHistoryBLL.GetEntity(",
                "CreateOrUpdateTestcase must use GetEntity (triple) not GetLatestByTestCaseId");

            // Must parse histEnvId and histSuiteId from entity input
            source.Should().Contain("histEnvId",
                "CreateOrUpdateTestcase must parse EnvironmentId from input");
            source.Should().Contain("histSuiteId",
                "CreateOrUpdateTestcase must parse SuiteId from input");

            // Reverse: the old GetLatestByTestCaseId call should NOT appear in the
            // CreateOrUpdateTestcase triple query section (excluding comments).
            var tripleSection = source.Substring(source.IndexOf("P-Fix-TripleQuery: Update RunHistory"));
            tripleSection.Length.Should().BeGreaterThan(100,
                "triple query section should have substantive content");
            // Remove comment lines to avoid false positives from rationale comments.
            var tripleCodeOnly = string.Join("\n", tripleSection
                .Split('\n')
                .Where(line => !line.TrimStart().StartsWith("//")
                            && !line.TrimStart().StartsWith("*")));
            tripleCodeOnly.Should().NotContain("GetLatestByTestCaseId",
                "CreateOrUpdateTestcase triple query section must NOT fall back to GetLatestByTestCaseId");
        }

        // ============================================================
        // Test 2: CreateOrUpdateTestcase must respect IsLockQuery guard
        //   (do not update TestCase.TestStepComplete when suite IsLockQuery=true)
        //
        // Phase A migration: RunHistory.TestStepComplete is no longer updated
        // (see Test 15 below). The IsLockQuery guard now protects the
        // TestCase.TestStepComplete update (the new TSC master). The guard
        // variable was renamed from `item.IsLockQuery` to `isLockedForSuite`
        // to reflect that the lock state is read from the suite's RunHistory
        // (historyResult.Data.IsLockQuery) rather than the case itself.
        // ============================================================
        [Test]
        public void CreateOrUpdateTestcase_ShouldRespectIsLockQueryGuard_InTripleSection()
        {
            var source = File.ReadAllText(TestCaseControllerPath);

            var tripleSection = source.Substring(source.IndexOf("P-Fix-TripleQuery: Update RunHistory"));
            tripleSection.Should().Contain("isLockedForSuite",
                "triple query section must read suite lock state into isLockedForSuite (Phase A renamed guard)");
            tripleSection.Should().Contain("if (!isLockedForSuite)",
                "triple query section must guard TestCase.TestStepComplete update with isLockedForSuite check");
        }

        // ============================================================
        // Test 15: RunHistory.TSC must NOT be updated (Phase A regression guard)
        //
        // Phase A migration: TSC now lives on TestCaseEntity only.
        // RunHistory.TestStepComplete is a read-only audit snapshot.
        // The old code assigned `item.TestStepComplete = ...` inside the
        // `if (!item.IsLockQuery)` block (where `item` is the RunHistory
        // entity). Phase A removed that assignment entirely.
        //
        // This test asserts the RunHistory.TSC update is gone and the
        // Phase A migration comment is in place. It replaces the previous
        // assertion that "RunHistory.TSC IS updated" — which is no longer
        // true after Phase A.
        // ============================================================
        [Test]
        public void TripleQueryRunHistoryUpdateTests_TscAssertionRemoved()
        {
            var source = File.ReadAllText(TestCaseControllerPath);
            File.Exists(TestCaseControllerPath).Should().BeTrue();

            var tripleSection = source.Substring(source.IndexOf("P-Fix-TripleQuery: Update RunHistory"));
            tripleSection.Length.Should().BeGreaterThan(100,
                "triple query section should have substantive content");

            // Phase A: RunHistory entity (item) must NOT have TestStepComplete assigned
            var codeOnly = string.Join("\n", tripleSection
                .Split('\n')
                .Where(line => !line.TrimStart().StartsWith("//")
                            && !line.TrimStart().StartsWith("*")));
            codeOnly.Should().NotContain("item.TestStepComplete =",
                "Phase A: RunHistory.TestStepComplete must NOT be assigned (it's a read-only audit snapshot now)");

            // Phase A migration comment must be present in the triple section
            tripleSection.Should().Contain("Phase A migration",
                "triple query section must document the Phase A migration (TSC moved to TestCaseEntity)");

            // The new TSC master is TestCaseEntity (exist.Data.TestStepComplete)
            codeOnly.Should().Contain("exist.Data.TestStepComplete =",
                "Phase A: TSC must be updated on TestCaseEntity (exist.Data), not RunHistory (item)");
        }

        // ============================================================
        // Test 3: CreateOrUpdateTestcase must use MergeWithExisting
        //   (preserves intent_hint, lockedStepScript, record_intenthint)
        // ============================================================
        [Test]
        public void CreateOrUpdateTestcase_ShouldUseMergeWithExisting_InTripleSection()
        {
            var source = File.ReadAllText(TestCaseControllerPath);

            var tripleSection = source.Substring(source.IndexOf("P-Fix-TripleQuery: Update RunHistory"));
            tripleSection.Should().Contain("TestStepSaveMergeHelper.MergeWithExisting",
                "triple query section must use MergeWithExisting to preserve intent_hint and other metadata");
        }

        // ============================================================
        // Test 4: CancelRunTestcase must NOT re-query RunResult by TestCaseId
        //   (old code: GetLatestByTestCaseId → cross-suite RunGuid pollution)
        // ============================================================
        [Test]
        public void CancelRunTestcase_ShouldNotRequeryRunResultByTestCaseId()
        {
            var source = File.ReadAllText(TestCaseControllerPath);

            // The fix: CancelRunTestcase section must have the P-Fix-TripleQuery comment
            source.Should().Contain("P-Fix-TripleQuery: Do NOT re-query RunResult by TestCaseId alone",
                "CancelRunTestcase must document why it no longer re-queries latest RunResult");

            // The old code should be removed: no GetLatestByTestCaseId call in the
            // CancelRunTestcase method body.
            var cancelMethodStart = source.IndexOf("CancelRunTestcase([FromBody]");
            cancelMethodStart.Should().BeGreaterThan(0, "CancelRunTestcase method must exist");
            var cancelMethodEnd = source.IndexOf("return new TData { Tag = 1, Message = \"测试用例取消运行成功\" }", cancelMethodStart);
            cancelMethodEnd.Should().BeGreaterThan(cancelMethodStart,
                "CancelRunTestcase method end must be found");

            var cancelBody = source.Substring(cancelMethodStart, cancelMethodEnd - cancelMethodStart);
            cancelBody.Should().NotContain("testCaseRunResultBLL.GetLatestByTestCaseId",
                "CancelRunTestcase must NOT re-query RunResult by TestCaseId (causes cross-suite RunGuid pollution)");
        }

        // ============================================================
        // Test 5: CancelRunTestcase must query RunHistory by triple
        //   (NOT binary TestCaseId + EnvironmentId)
        // ============================================================
        [Test]
        public void CancelRunTestcase_ShouldQueryRunHistoryByTriple_NotBinary()
        {
            var source = File.ReadAllText(TestCaseControllerPath);

            // Find the CancelRunTestcase method body
            var cancelMethodStart = source.IndexOf("public async Task<TData> CancelRunTestcase");
            cancelMethodStart.Should().BeGreaterThan(0, "CancelRunTestcase method must exist");

            var cancelMethodEnd = source.IndexOf("return new TData { Tag = 1, Message = \"测试用例取消运行成功\" }", cancelMethodStart);
            var cancelBody = source.Substring(cancelMethodStart, cancelMethodEnd - cancelMethodStart);

            // Must pass cancelSuiteId (the third arg) to GetEntity
            cancelBody.Should().Contain("cancelSuiteId",
                "CancelRunTestcase must parse SuiteId from input and pass to GetEntity");

            cancelBody.Should().Contain("testCaseRunHistoryBLL.GetEntity(",
                "CancelRunTestcase must use GetEntity (triple) not binary query");

            // Must pass 3 args (testCaseId, environmentId, cancelSuiteId)
            cancelBody.Should().Contain("input.TestCaseId.ParseToLong(), input.EnvironmentId.ParseToLong(), cancelSuiteId",
                "CancelRunTestcase must pass all 3 identity fields to GetEntity");
        }

        // ============================================================
        // Test 6: CancelRunTestcaseInput must have SuiteId field
        // ============================================================
        [Test]
        public void CancelRunTestcaseInput_ShouldHaveSuiteIdField()
        {
            var source = File.ReadAllText(TestCaseControllerPath);

            // Find the CancelRunTestcaseInput class
            var classStart = source.IndexOf("public class CancelRunTestcaseInput");
            classStart.Should().BeGreaterThan(0, "CancelRunTestcaseInput class must exist");

            // Find the next class or region marker after this class to bound the search.
            var markers = new[] { "public class", "#endregion", "[HttpPost]" };
            int nextClassOrRegion = -1;
            foreach (var marker in markers)
            {
                var idx = source.IndexOf(marker, classStart + 50);
                if (idx > 0 && (nextClassOrRegion < 0 || idx < nextClassOrRegion))
                    nextClassOrRegion = idx;
            }
            nextClassOrRegion.Should().BeGreaterThan(classStart,
                "must find a boundary after CancelRunTestcaseInput class");
            var classBody = source.Substring(classStart, nextClassOrRegion - classStart);

            classBody.Should().Contain("SuiteId",
                "CancelRunTestcaseInput must have SuiteId field for triple query");
            classBody.Should().Contain("P-Fix-TripleQuery",
                "SuiteId field must document the triple query rationale");
        }

        // ============================================================
        // Test 7: TestCaseCreateOrUpdateInput must have EnvironmentId field
        // ============================================================
        [Test]
        public void TestCaseCreateOrUpdateInput_ShouldHaveEnvironmentIdField()
        {
            File.Exists(TestCaseCreateOrUpdateInputPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseCreateOrUpdateInputPath);

            source.Should().Contain("EnvironmentId",
                "TestCaseCreateOrUpdateInput must have EnvironmentId field for triple query");
            source.Should().Contain("P-Fix-TripleQuery",
                "EnvironmentId field must document the triple query rationale");
        }

        // ============================================================
        // Test 8: OrchestratorEngine previous-failure query must use triple
        //   (NOT GetLatestByTestCaseId)
        // ============================================================
        [Test]
        public void OrchestratorEngine_PreviousFailureQuery_ShouldUseTriple()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            // The fix: previous failure section must use GetList with triple
            source.Should().Contain("P-Fix-TripleQuery: Query previous failure by (TestCaseId, EnvironmentId, SuiteId)",
                "OrchestratorEngine must document the triple query fix for previous failure");

            source.Should().Contain("_runHistoryBll.GetList(",
                "OrchestratorEngine must use GetList (triple) for previous failure query");

            // Must include EnvironmentId and SuiteId in the param
            var tripleSection = source.Substring(source.IndexOf("P-Fix-TripleQuery: Query previous failure"));
            tripleSection.Should().Contain("EnvironmentId = environmentId",
                "previous failure query must filter by EnvironmentId");
            tripleSection.Should().Contain("SuiteId = suiteId",
                "previous failure query must filter by SuiteId");

            // Must exclude the current run (h.Id != runHistory.Id)
            tripleSection.Should().Contain("h.Id != runHistory.Id",
                "previous failure query must exclude the current run");
        }

        // ============================================================
        // Test 9: OrchestratorEngine must NOT use GetLatestByTestCaseId
        //   for previous failure (regression guard)
        // ============================================================
        [Test]
        public void OrchestratorEngine_PreviousFailureQuery_ShouldNotUseGetLatestByTestCaseId()
        {
            var source = File.ReadAllText(OrchestratorEnginePath);

            // Find the previous failure section
            var tripleStart = source.IndexOf("P-Fix-TripleQuery: Query previous failure");
            tripleStart.Should().BeGreaterThan(0, "triple query fix must exist");

            // Find the end of the try block: the catch block that logs
            // "Failed to retrieve previous failure info"
            var catchLogMarker = "Failed to retrieve previous failure info";
            var catchLogStart = source.IndexOf(catchLogMarker, tripleStart);
            catchLogStart.Should().BeGreaterThan(tripleStart,
                "catch block log marker must exist after try block");

            // tryBody = from tripleStart to the catch log marker
            var tryBody = source.Substring(tripleStart, catchLogStart - tripleStart);
            // Remove comment lines (lines starting with // or *) to avoid false positives
            // from the P-Fix comment block that mentions "GetLatestByTestCaseId" as rationale.
            var codeOnly = string.Join("\n", tryBody
                .Split('\n')
                .Where(line => !line.TrimStart().StartsWith("//")
                            && !line.TrimStart().StartsWith("*")));
            codeOnly.Should().NotContain("GetLatestByTestCaseId",
                "previous failure query must NOT use GetLatestByTestCaseId (regression guard)");
        }

        // ============================================================
        // Test 10: IntentHint must not be polluted when deleting steps
        //   (MergeWithExisting must preserve intent_hint for surviving steps
        //   and NOT carry over intent_hint from deleted steps)
        // ============================================================
        [Test]
        public void MergeWithExisting_WhenStepDeleted_ShouldNotCarryIntentHintFromDeletedStep()
        {
            // This is a behavioral test using TestStepSaveMergeHelper directly.
            // Scenario: existing has step 1, 2, 3 with intent_hints.
            // Incoming (after user deletes step 2) has only step 1, 3.
            // Result: step 1 and 3 keep their intent_hint; step 2 is gone (no pollution).
            var existing = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new { step_no = 1, action = "Click Login", intent_hint = new { context = "page", action = "click" } },
                        new { step_no = 2, action = "Click Settings", intent_hint = new { context = "menu", action = "click" } },
                        new { step_no = 3, action = "Verify dashboard", intent_hint = new { context = "table", action = "verify" } }
                    }
                }));

            var incoming = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new { step_no = 1, action = "Click Login" },
                        new { step_no = 3, action = "Verify dashboard" }
                    }
                }));

            var merged = YiSha.Business.AIMCPPlaywright.Orchestrator.TestStepSaveMergeHelper
                .MergeWithExisting(existing, incoming);
            var root = Newtonsoft.Json.Linq.JObject.Parse(
                YiSha.Util.SecurityHelper.Base64Decoded(merged));

            var steps = root["steps"] as Newtonsoft.Json.Linq.JArray;
            steps.Should().NotBeNull();
            steps.Count.Should().Be(2, "step 2 should be deleted, only 1 and 3 remain");

            // Step 1 keeps its intent_hint
            var step1 = steps[0];
            step1["step_no"]?.ToObject<int>().Should().Be(1);
            step1["intent_hint"]?.Should().NotBeNull(
                "step 1 intent_hint must be preserved from existing");
            step1["intent_hint"]["context"]?.ToObject<string>().Should().Be("page");

            // Step 3 keeps its intent_hint (NOT polluted by deleted step 2)
            var step3 = steps[1];
            step3["step_no"]?.ToObject<int>().Should().Be(3);
            step3["intent_hint"]?.Should().NotBeNull(
                "step 3 intent_hint must be preserved from existing");
            step3["intent_hint"]["context"]?.ToObject<string>().Should().Be("table",
                "step 3 intent_hint must NOT be polluted by deleted step 2's 'menu' context");
        }

        // ============================================================
        // Test 11: IntentHint must not be polluted when reordering steps
        //   (step_no is the identity key, not array position)
        // ============================================================
        [Test]
        public void MergeWithExisting_WhenStepReordered_ShouldMatchByStepNo_NotArrayPosition()
        {
            var existing = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new { step_no = 1, action = "Click A", intent_hint = new { label = "A" } },
                        new { step_no = 2, action = "Click B", intent_hint = new { label = "B" } }
                    }
                }));

            // Incoming: step 2 first, then step 1 (reordered)
            var incoming = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new { step_no = 2, action = "Click B" },
                        new { step_no = 1, action = "Click A" }
                    }
                }));

            var merged = YiSha.Business.AIMCPPlaywright.Orchestrator.TestStepSaveMergeHelper
                .MergeWithExisting(existing, incoming);
            var root = Newtonsoft.Json.Linq.JObject.Parse(
                YiSha.Util.SecurityHelper.Base64Decoded(merged));

            var steps = root["steps"] as Newtonsoft.Json.Linq.JArray;
            steps.Should().NotBeNull();

            // First step in array is step_no=2, should have label=B (not label=A)
            var firstStep = steps[0];
            firstStep["step_no"]?.ToObject<int>().Should().Be(2);
            firstStep["intent_hint"]?["label"]?.ToObject<string>().Should().Be("B",
                "intent_hint must match by step_no, not array position");

            // Second step in array is step_no=1, should have label=A
            var secondStep = steps[1];
            secondStep["step_no"]?.ToObject<int>().Should().Be(1);
            secondStep["intent_hint"]?["label"]?.ToObject<string>().Should().Be("A",
                "intent_hint must match by step_no, not array position");
        }

        // ============================================================
        // Test 12: IntentHint must be cleared when action text changes
        //   (stale intent_hint for old action must not persist)
        // ============================================================
        [Test]
        public void MergeWithExisting_WhenActionTextChanged_ShouldClearStaleVerifyIntentHint()
        {
            var existing = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new
                        {
                            step_no = 1,
                            action = "Verify status badge green color",
                            expectation = "",
                            intent_hint = new { context = "badge", value = "green" }
                        }
                    }
                }));

            var incoming = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new { step_no = 1, action = "Verify status badge red color", expectation = "" }
                    }
                }));

            var merged = YiSha.Business.AIMCPPlaywright.Orchestrator.TestStepSaveMergeHelper
                .MergeWithExisting(existing, incoming);
            var root = Newtonsoft.Json.Linq.JObject.Parse(
                YiSha.Util.SecurityHelper.Base64Decoded(merged));

            var hint = root["steps"]?[0]?["intent_hint"] as Newtonsoft.Json.Linq.JObject;
            hint.Should().NotBeNull();
            // value field (color-specific) should be cleared because verify text changed
            hint["value"].Should().BeNull(
                "stale color value must be cleared when verify text changes");
        }

        // ============================================================
        // Test 13: record_intenthint must be cleared when action changes
        //   (recorder-captured selectors are for the OLD action)
        // ============================================================
        [Test]
        public void MergeWithExisting_WhenActionTextChanged_ShouldClearRecordIntentHint()
        {
            var recordHintJson = "{\"action\":\"click\",\"target\":{"
                + "\"semantic_locator\":{\"recorded_locator\":"
                + "{\"css_selector\":\"button.old\"}}}}";
            var existing = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new
                        {
                            step_no = 1,
                            action = "Click 'Old' button",
                            expectation = "",
                            record_intenthint = recordHintJson
                        }
                    }
                }));

            var incoming = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new { step_no = 1, action = "Click 'New' button", expectation = "" }
                    }
                }));

            var merged = YiSha.Business.AIMCPPlaywright.Orchestrator.TestStepSaveMergeHelper
                .MergeWithExisting(existing, incoming);
            var root = Newtonsoft.Json.Linq.JObject.Parse(
                YiSha.Util.SecurityHelper.Base64Decoded(merged));

            root["steps"]?[0]?["record_intenthint"].Should().BeNull(
                "record_intenthint must be cleared when action text changes — recorder data is stale");
        }

        // ============================================================
        // Test 14: lockedStepScript must be preserved when action unchanged
        //   (lock scripts are expensive to regenerate, must survive save)
        // ============================================================
        [Test]
        public void MergeWithExisting_WhenActionUnchanged_ShouldPreserveLockedStepScript()
        {
            var existing = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new
                        {
                            step_no = 1,
                            action = "Click Submit",
                            expectation = "",
                            lockedStepScript = "base64encoded script here"
                        }
                    }
                }));

            var incoming = YiSha.Util.SecurityHelper.Base64Encoded(
                Newtonsoft.Json.JsonConvert.SerializeObject(new
                {
                    steps = new[]
                    {
                        new { step_no = 1, action = "Click Submit", expectation = "" }
                    }
                }));

            var merged = YiSha.Business.AIMCPPlaywright.Orchestrator.TestStepSaveMergeHelper
                .MergeWithExisting(existing, incoming);
            var root = Newtonsoft.Json.Linq.JObject.Parse(
                YiSha.Util.SecurityHelper.Base64Decoded(merged));

            root["steps"]?[0]?["lockedStepScript"]?.ToObject<string>().Should().Be(
                "base64encoded script here",
                "lockedStepScript must be preserved when action text is unchanged");
        }
    }
}
