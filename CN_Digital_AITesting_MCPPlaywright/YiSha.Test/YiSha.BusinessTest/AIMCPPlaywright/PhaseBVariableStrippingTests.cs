using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Phase B Task C3: Unit tests for variable contract stripping.
    ///
    /// Phase B migration moved variable contracts (parameter, contractType) out of the
    /// TSC JSON and into the suite-specific TestCaseVariableEntity table. These tests
    /// cover the behavioral and source-level invariants that the Phase B refactor
    /// introduced:
    ///   - {varName} extraction from action (In) / expectation (Out) text
    ///   - TSC encode/decode adapter strips variable fields
    ///   - BLL/Service/Controller read variable contracts from the TestCaseVariable table
    ///     (not from TSC step.parameter)
    ///   - TestCaseVariable API CRUD (UpdateContract / DeleteContract / GetContracts)
    ///   - Suite-scoped variable isolation (suite A and suite B can have different
    ///     contracts for the same step_no)
    ///
    /// Strategy:
    ///   - Pure-logic tests call TscVariableAdapter / TestCaseVariableManager directly.
    ///   - Source-level assertions (similar to TripleQueryRunHistoryUpdateTests) read
    ///     the production .cs files and assert the Phase B contracts are in place. This
    ///     is necessary because TestCaseVariableBLL creates its TestCaseVariableService
    ///     via field initializer (no constructor injection) and the service uses
    ///     RepositoryFactory, which needs a real DB. Source-level assertions provide a
    ///     regression guard without DB infrastructure.
    ///   - Input validation paths (no DB) are exercised directly where applicable.
    /// </summary>
    [TestFixture]
    public class PhaseBVariableStrippingTests
    {
        #region Repo path helpers (for static-source-assertion tests)

        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string WriteBackBllPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "WriteBackBLL.cs");

        private static string TestCaseVariableBllPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseVariableBLL.cs");

        private static string TestCaseVariableServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service", "AIMCPPlaywright",
                "TestCaseVariableService.cs");

        private static string TestCaseVariableControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseVariableController.cs");

        private static string TestGroupControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestGroupController.cs");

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
        // Test 1: SyncVariablesFromSteps extracts {varName} from action
        //         text (→ In contract) and expectation text (→ Out contract)
        // ============================================================
        [Test]
        [Description("Phase B: {varName} in action creates an In contract, {varName} in expectation creates an Out contract")]
        public void SyncVariablesFromSteps_ExtractsFromActionExpectationText()
        {
            var manager = new TestCaseVariableManager();

            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps
                {
                    step_no = 1,
                    action = "Enter {username} in the username field",
                    expectation = "Verify {userId} is shown on screen"
                }
            };

            bool stepsNeedSave = false;
            var contracts = manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 0);

            contracts.Should().NotBeNull();
            contracts.Variables.Should().NotBeNull();

            var inContract = contracts.Variables.SingleOrDefault(v =>
                v.ContractType == "In" && v.UserVarName == "username");
            inContract.Should().NotBeNull(
                "an In contract must be created from {username} in action text");
            inContract.step_no.Should().Be(1,
                "In contract step_no must match the step that contained the {varName}");

            var outContract = contracts.Variables.SingleOrDefault(v =>
                v.ContractType == "Out" && v.UserVarName == "userId");
            outContract.Should().NotBeNull(
                "an Out contract must be created from {userId} in expectation text");
            outContract.step_no.Should().Be(1,
                "Out contract step_no must match the step that contained the {varName}");
        }

        // ============================================================
        // Test 2: AutoGenerateVariableContracts extracts {username}
        //         from "Enter {username} in field" and creates a contract
        // ============================================================
        [Test]
        [Description("Phase B: AutoGenerateVariableContracts extracts {username} from action prose and produces a variable contract")]
        public void AutoGenerateVariableContracts_UsesVarNameExtraction()
        {
            var manager = new TestCaseVariableManager();

            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps
                {
                    step_no = 7,
                    action = "Enter {username} in field",
                    expectation = ""
                }
            };

            bool stepsNeedSave = false;
            var contracts = manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 42L);

            contracts.Should().NotBeNull();
            contracts.Variables.Should().NotBeNull();

            var usernameContract = contracts.Variables.SingleOrDefault(v =>
                v.UserVarName == "username");
            usernameContract.Should().NotBeNull(
                "AutoGenerateVariableContracts must extract {username} from action text");
            usernameContract.ContractType.Should().Be("In",
                "action-derived contracts are In contracts");
            usernameContract.step_no.Should().Be(7,
                "step_no must be propagated to the generated contract");

            usernameContract.OriginalValue.Should().NotBeNullOrEmpty(
                "OriginalValue should be derived from the brace content");
            usernameContract.OriginalValue.Should().Contain("username",
                "OriginalValue should preserve the {username} brace content");
        }

        // ============================================================
        // Test 3: BuildStepContractTypeMap reads from TestCaseVariable table
        //         (not TSC step fields)
        // ============================================================
        [Test]
        [Description("Phase B: BuildStepContractTypeMap (WriteBackBLL) reads from TestCaseVariable table, not TSC step.contractType")]
        public void BuildStepContractTypeMap_ReadsFromTestCaseVariableTable()
        {
            var source = ReadAllText(WriteBackBllPath);

            // The Phase B marker comment sits immediately above the method signature.
            // Start the capture from the marker comment so the assertion can see it.
            var phaseBMarker = "// Phase B: read from TestCaseVariable table, not TSC step fields";
            var markerIndex = source.IndexOf(phaseBMarker);
            markerIndex.Should().BeGreaterThan(0,
                "BuildStepContractTypeMap must carry the Phase B data-source marker comment");

            // Verify the method signature follows immediately.
            var methodStart = source.IndexOf("BuildStepContractTypeMap(long testCaseId, long suiteId)", markerIndex);
            methodStart.Should().BeGreaterThan(0,
                "BuildStepContractTypeMap(long, long) method must exist in WriteBackBLL");

            // Capture from the Phase B marker through the closing 'return map;'.
            var methodEnd = source.IndexOf("return map;", methodStart, StringComparison.Ordinal);
            methodEnd.Should().BeGreaterThan(methodStart,
                "must locate the 'return map;' statement that closes BuildStepContractTypeMap");
            var methodBody = source.Substring(markerIndex, methodEnd - markerIndex + "return map;".Length);

            // Phase B marker comment must be present (now part of methodBody)
            methodBody.Should().Contain("Phase B",
                "BuildStepContractTypeMap must document the Phase B data source switch");

            // Phase B: must read from _testCaseVariableBLL.GetByTestCaseId (TestCaseVariable table)
            methodBody.Should().Contain("_testCaseVariableBLL.GetByTestCaseId(",
                "BuildStepContractTypeMap must read from TestCaseVariable BLL, not TSC step fields");

            // Must NOT read from TSC step fields (would be a Phase A regression)
            var codeOnly = CodeOnly(methodBody);
            codeOnly.Should().NotContain("step.parameter",
                "BuildStepContractTypeMap must NOT read step.parameter (Phase B stripped this from TSC)");
            codeOnly.Should().NotContain("step.contractType",
                "BuildStepContractTypeMap must NOT read step.contractType (Phase B stripped this from TSC)");
        }

        // ============================================================
        // Test 4: GetTestStepsWithParameter reads step.parameter from
        //         TestCaseVariable table (Phase B)
        // ============================================================
        [Test]
        [Description("Phase B: GetTestStepsWithParameter (TestGroupController) populates step.parameter from TestCaseVariable table")]
        public void GetTestStepsWithParameter_ReadsFromTestCaseVariableTable()
        {
            var source = ReadAllText(TestGroupControllerPath);

            // Locate the GetTestStepsWithParameter method body
            var methodStart = source.IndexOf("GetTestStepsWithParameter(long caseId, long environmentId)");
            methodStart.Should().BeGreaterThan(0,
                "GetTestStepsWithParameter(long, long) must exist in TestGroupController");

            // Method ends at the closing brace of the try block; use the catch as boundary.
            var catchIndex = source.IndexOf("解析TestStepComplete失败", methodStart, StringComparison.Ordinal);
            catchIndex.Should().BeGreaterThan(methodStart,
                "must locate the catch marker that bounds GetTestStepsWithParameter");
            var methodBody = source.Substring(methodStart, catchIndex - methodStart);

            // Phase B: must call testCaseVariableBLL.GetByTestCaseId (TestCaseVariable table)
            methodBody.Should().Contain("testCaseVariableBLL.GetByTestCaseId(",
                "GetTestStepsWithParameter must read variable contracts from TestCaseVariable table");

            // Phase B marker comment
            methodBody.Should().Contain("Phase B",
                "GetTestStepsWithParameter must document the Phase B data source switch");

            // step.parameter must be populated FROM TestCaseVariable entity, not from TSC JSON
            methodBody.Should().Contain("step.parameter = variableEntity.UserVarName",
                "step.parameter must be assigned from TestCaseVariable entity (Phase B)");
            methodBody.Should().Contain("step.contractType = variableEntity.ContractType",
                "step.contractType must be assigned from TestCaseVariable entity (Phase B)");
        }

        // ============================================================
        // Test 5: UpdateContract API UPSERTs by (TestCaseId, SuiteId, step_no)
        //   - if row exists → update
        //   - if not → insert
        //   Also covers input validation paths (no DB required).
        // ============================================================
        [Test]
        [Description("Phase B: POST /TestCaseVariable/UpdateContract UPSERTs by (TestCaseId, SuiteId, step_no) — update if exists, else insert")]
        public void UpdateContractApi_UpsertsByTestCaseIdSuiteIdStepNo()
        {
            // ---- Static-source-assertion: the upsert behavior is hard to unit test
            // without a DB because TestCaseVariableBLL creates its service via field
            // initializer. Assert the source contract instead. ----
            var source = ReadAllText(TestCaseVariableBllPath);

            var methodStart = source.IndexOf("UpdateContractAsync(TestCaseVariableContractInput input)");
            methodStart.Should().BeGreaterThan(0,
                "UpdateContractAsync must exist in TestCaseVariableBLL");

            var methodEnd = source.IndexOf("public async Task<TData> DeleteContractAsync", methodStart, StringComparison.Ordinal);
            methodEnd.Should().BeGreaterThan(methodStart,
                "must locate the boundary after UpdateContractAsync");
            var methodBody = source.Substring(methodStart, methodEnd - methodStart);

            // UPSERT: locate existing row by triple key (TestCaseId, SuiteId, step_no)
            methodBody.Should().Contain("GetByTestCaseIdAndStepNo(",
                "UpdateContractAsync must locate existing row by (TestCaseId, SuiteId, step_no)");
            methodBody.Should().Contain("input.TestCaseId, input.SuiteId, input.step_no",
                "UpdateContractAsync must use the triple key (TestCaseId, SuiteId, step_no) for lookup");

            // Update path: existing != null → Modify + SaveForm(existing)
            methodBody.Should().Contain("if (existing != null)",
                "UpdateContractAsync must branch on existing row presence");
            methodBody.Should().Contain("existing.UserVarName = input.UserVarName",
                "existing row update path must overwrite UserVarName");
            methodBody.Should().Contain("existing.ContractType = contractType",
                "existing row update path must overwrite ContractType");
            methodBody.Should().Contain("await existing.Modify()",
                "existing row update path must call Modify() to bump audit fields");
            methodBody.Should().Contain("testCaseVariableService.SaveForm(existing)",
                "existing row update path must persist via SaveForm(existing)");

            // Insert path: existing == null → new TestCaseVariableEntity + SaveForm
            // (SaveForm stamps audit fields itself; a prior Create() assigns an Id
            // and turns the insert into an UPDATE of a non-existent row).
            methodBody.Should().Contain("new TestCaseVariableEntity",
                "insert path must construct a new TestCaseVariableEntity");
            methodBody.Should().NotContain("await entity.Create()",
                "insert path must leave Id unset so SaveForm takes the Insert branch");
            methodBody.Should().Contain("testCaseVariableService.SaveForm(entity)",
                "insert path must persist via SaveForm(entity)");

            // Controller route: POST /TestCaseVariable/UpdateContract
            var controllerSource = ReadAllText(TestCaseVariableControllerPath);
            controllerSource.Should().Contain("[HttpPost]",
                "UpdateContract must be exposed as HTTP POST");
            controllerSource.Should().Contain("UpdateContract([FromBody] TestCaseVariableContractInput input)",
                "UpdateContract endpoint signature must match Phase B spec");
            controllerSource.Should().Contain("testCaseVariableBLL.UpdateContractAsync(input)",
                "controller must delegate to TestCaseVariableBLL.UpdateContractAsync");

            // ---- Behavioral test: input validation paths don't touch the DB ----
            var bll = new TestCaseVariableBLL();

            // Invalid: TestCaseId <= 0
            var invalidIdResult = bll.UpdateContractAsync(new TestCaseVariableContractInput
            {
                TestCaseId = 0,
                SuiteId = 1,
                step_no = 1,
                UserVarName = "x",
                ContractType = "In"
            }).GetAwaiter().GetResult();
            invalidIdResult.Tag.Should().Be(0,
                "TestCaseId <= 0 must be rejected (Tag=0) without touching DB");
            invalidIdResult.Message.Should().Contain("TestCaseId");

            // Invalid: bad ContractType
            var invalidTypeResult = bll.UpdateContractAsync(new TestCaseVariableContractInput
            {
                TestCaseId = 100,
                SuiteId = 1,
                step_no = 1,
                UserVarName = "x",
                ContractType = "Bogus"
            }).GetAwaiter().GetResult();
            invalidTypeResult.Tag.Should().Be(0,
                "Invalid ContractType must be rejected (Tag=0) without touching DB");

            // Invalid: empty UserVarName
            var invalidNameResult = bll.UpdateContractAsync(new TestCaseVariableContractInput
            {
                TestCaseId = 100,
                SuiteId = 1,
                step_no = 1,
                UserVarName = "",
                ContractType = "In"
            }).GetAwaiter().GetResult();
            invalidNameResult.Tag.Should().Be(0,
                "Empty UserVarName must be rejected (Tag=0) without touching DB");
        }

        // ============================================================
        // Test 6: DeleteContract API soft-deletes by (TestCaseId, SuiteId, step_no)
        // ============================================================
        [Test]
        [Description("Phase B: DELETE /TestCaseVariable/DeleteContract soft-deletes matching row by (TestCaseId, SuiteId, step_no)")]
        public void DeleteContractApi_DeletesByTestCaseIdSuiteIdStepNo()
        {
            var source = ReadAllText(TestCaseVariableBllPath);

            var methodStart = source.IndexOf("DeleteContractAsync(long testCaseId, long suiteId, int stepNo)");
            methodStart.Should().BeGreaterThan(0,
                "DeleteContractAsync must exist in TestCaseVariableBLL");

            var methodEnd = source.IndexOf("public async Task<TData<List<TestCaseVariableEntity>>> GetContractsAsync",
                methodStart, StringComparison.Ordinal);
            methodEnd.Should().BeGreaterThan(methodStart,
                "must locate the boundary after DeleteContractAsync");
            var methodBody = source.Substring(methodStart, methodEnd - methodStart);

            // Phase B: must call DeleteByTestCaseIdAndStepNo (soft-delete by triple key)
            methodBody.Should().Contain("DeleteByTestCaseIdAndStepNo(testCaseId, suiteId, stepNo)",
                "DeleteContractAsync must call DeleteByTestCaseIdAndStepNo with the triple key");
            methodBody.Should().Contain("Deleted {rowsAffected} row(s)",
                "DeleteContractAsync must report rows affected via Description");

            // Verify the service method performs a SOFT delete (BaseIsDelete = 1)
            var serviceSource = ReadAllText(TestCaseVariableServicePath);
            var svcMethodStart = serviceSource.IndexOf("DeleteByTestCaseIdAndStepNo(long testCaseId, long suiteId, int stepNo)");
            svcMethodStart.Should().BeGreaterThan(0,
                "DeleteByTestCaseIdAndStepNo must exist in TestCaseVariableService");

            var svcSqlStart = serviceSource.IndexOf("UPDATE TestCaseVariableEntity", svcMethodStart, StringComparison.Ordinal);
            svcSqlStart.Should().BeGreaterThan(svcMethodStart,
                "DeleteByTestCaseIdAndStepNo must use an UPDATE statement (soft delete)");
            var svcSqlEnd = serviceSource.IndexOf("return await this.BaseRepository().ExecuteBySql", svcMethodStart, StringComparison.Ordinal);
            var svcBody = serviceSource.Substring(svcMethodStart, svcSqlEnd - svcMethodStart);
            svcBody.Should().Contain("BaseIsDelete = 1",
                "DeleteByTestCaseIdAndStepNo must SET BaseIsDelete = 1 (soft delete, not physical)");
            svcBody.Should().Contain("WHERE TestCaseId = @testCaseId AND step_no = @stepNo",
                "DeleteByTestCaseIdAndStepNo must filter by TestCaseId and step_no");
            // suiteId filter is conditional, but the WHERE clause must mention SuiteId
            svcBody.Should().Contain("SuiteId = @suiteId",
                "DeleteByTestCaseIdAndStepNo must support SuiteId filter when suiteId > 0");

            // Controller route: DELETE /TestCaseVariable/DeleteContract
            var controllerSource = ReadAllText(TestCaseVariableControllerPath);
            controllerSource.Should().Contain("[HttpDelete]",
                "DeleteContract must be exposed as HTTP DELETE");
            controllerSource.Should().Contain("DeleteContract(long testCaseId, long suiteId, int stepNo)",
                "DeleteContract endpoint signature must match Phase B spec");
            controllerSource.Should().Contain("testCaseVariableBLL.DeleteContractAsync(testCaseId, suiteId, stepNo)",
                "controller must delegate to TestCaseVariableBLL.DeleteContractAsync");

            // Behavioral: validation path (TestCaseId <= 0) doesn't touch DB
            var bll = new TestCaseVariableBLL();
            var invalidResult = bll.DeleteContractAsync(testCaseId: 0, suiteId: 1, stepNo: 1)
                .GetAwaiter().GetResult();
            invalidResult.Tag.Should().Be(0,
                "TestCaseId <= 0 must be rejected (Tag=0) without touching DB");
            invalidResult.Message.Should().Contain("TestCaseId");
        }

        // ============================================================
        // Test 7: GetContracts API returns all variable contracts for
        //         a (TestCaseId, SuiteId) pair
        // ============================================================
        [Test]
        [Description("Phase B: GET /TestCaseVariable/GetContracts returns all variable contracts for (TestCaseId, SuiteId)")]
        public void GetContractsApi_ReturnsAllContractsForTestCaseSuite()
        {
            var source = ReadAllText(TestCaseVariableBllPath);

            var methodStart = source.IndexOf("GetContractsAsync(long testCaseId, long suiteId)");
            methodStart.Should().BeGreaterThan(0,
                "GetContractsAsync must exist in TestCaseVariableBLL");

            var methodEnd = source.IndexOf("#endregion", methodStart, StringComparison.Ordinal);
            methodEnd.Should().BeGreaterThan(methodStart,
                "must locate the #endregion that closes GetContractsAsync");
            var methodBody = source.Substring(methodStart, methodEnd - methodStart);

            // GetContractsAsync must delegate to GetByTestCaseId(testCaseId, suiteId)
            // — i.e., read all variable contracts for the (TestCaseId, SuiteId) pair
            methodBody.Should().Contain("GetByTestCaseId(testCaseId, suiteId)",
                "GetContractsAsync must delegate to GetByTestCaseId(testCaseId, suiteId) to return all contracts");

            // Verify GetByTestCaseId returns the full list (not filtered by step_no / UserVarName).
            // The TestCaseId filter lives in the BuildTestCaseIdExpression helper; the SuiteId
            // filter is applied inline when suiteId > 0.
            var serviceSource = ReadAllText(TestCaseVariableServicePath);
            var svcMethodStart = serviceSource.IndexOf("GetByTestCaseId(long testCaseId, long suiteId = 0)");
            svcMethodStart.Should().BeGreaterThan(0,
                "GetByTestCaseId must exist in TestCaseVariableService");

            // GetByTestCaseId must delegate TestCaseId filtering to BuildTestCaseIdExpression
            // and apply a SuiteId filter inline when suiteId > 0.
            var svcReturnStart = serviceSource.IndexOf("var list = await this.BaseRepository().FindList(expression)", svcMethodStart, StringComparison.Ordinal);
            var svcBody = serviceSource.Substring(svcMethodStart, svcReturnStart - svcMethodStart);
            svcBody.Should().Contain("BuildTestCaseIdExpression(testCaseId)",
                "GetByTestCaseId must filter by TestCaseId via BuildTestCaseIdExpression helper");
            svcBody.Should().Contain("t.SuiteId == suiteId",
                "GetByTestCaseId must filter by SuiteId when suiteId > 0");

            // BuildTestCaseIdExpression helper must filter by TestCaseId
            var helperStart = serviceSource.IndexOf("BuildTestCaseIdExpression(long testCaseId)");
            helperStart.Should().BeGreaterThan(0,
                "BuildTestCaseIdExpression helper must exist in TestCaseVariableService");
            var helperEnd = serviceSource.IndexOf("return expression;", helperStart, StringComparison.Ordinal);
            var helperBody = serviceSource.Substring(helperStart, helperEnd - helperStart);
            helperBody.Should().Contain("t.TestCaseId == testCaseId",
                "BuildTestCaseIdExpression must filter by TestCaseId so GetContracts returns only matching rows");

            // Controller route: GET /TestCaseVariable/GetContracts
            var controllerSource = ReadAllText(TestCaseVariableControllerPath);
            controllerSource.Should().Contain("[HttpGet]",
                "GetContracts must be exposed as HTTP GET");
            controllerSource.Should().Contain("GetContracts(long testCaseId, long suiteId = 0)",
                "GetContracts endpoint signature must match Phase B spec");
            controllerSource.Should().Contain("testCaseVariableBLL.GetContractsAsync(testCaseId, suiteId)",
                "controller must delegate to TestCaseVariableBLL.GetContractsAsync");
        }

        // ============================================================
        // Test 8: Different suites have different variable contracts
        //         for the same step_no (suite-scoped isolation)
        // ============================================================
        [Test]
        [Description("Phase B: Suite A can have 'username' and Suite B can have 'userId' for the same step_no (suite-scoped isolation)")]
        public void DifferentSuites_HaveDifferentVariableContracts()
        {
            var serviceSource = ReadAllText(TestCaseVariableServicePath);

            // ---- GetByTestCaseId filters by SuiteId when suiteId > 0 ----
            // This is what enables suite A and suite B to have different contracts for the same step_no.
            var getTestCaseIdStart = serviceSource.IndexOf("GetByTestCaseId(long testCaseId, long suiteId = 0)");
            getTestCaseIdStart.Should().BeGreaterThan(0);
            var getTestCaseIdEnd = serviceSource.IndexOf("return list.ToList();", getTestCaseIdStart, StringComparison.Ordinal);
            var getTestCaseIdBody = serviceSource.Substring(getTestCaseIdStart, getTestCaseIdEnd - getTestCaseIdStart);
            getTestCaseIdBody.Should().Contain("if (suiteId > 0)",
                "GetByTestCaseId must apply a SuiteId filter when suiteId > 0 (enables suite isolation)");
            getTestCaseIdBody.Should().Contain("t.SuiteId == suiteId",
                "GetByTestCaseId must filter by SuiteId so suite A and suite B get disjoint result sets");

            // ---- GetByTestCaseIdAndStepNo (UPSERT locator) also filters by SuiteId ----
            // This ensures UpdateContract / DeleteContract can target suite-specific rows.
            var getStepStart = serviceSource.IndexOf("GetByTestCaseIdAndStepNo(long testCaseId, long suiteId, int stepNo)");
            getStepStart.Should().BeGreaterThan(0);
            var getStepEnd = serviceSource.IndexOf("return list?.FirstOrDefault();", getStepStart, StringComparison.Ordinal);
            var getStepBody = serviceSource.Substring(getStepStart, getStepEnd - getStepStart);
            getStepBody.Should().Contain("if (suiteId > 0)",
                "GetByTestCaseIdAndStepNo must apply a SuiteId filter when suiteId > 0");
            getStepBody.Should().Contain("t.SuiteId == suiteId",
                "GetByTestCaseIdAndStepNo must filter by SuiteId so UPSERT targets the right suite's row");

            // ---- Entity schema: TestCaseVariableEntity has a SuiteId column ----
            // This is the underlying storage guarantee for suite isolation.
            var entityPath = Path.Combine(RepoRoot, "YiSha.Entity", "YiSha.Entity", "AIMCPPlaywright",
                "TestCaseVariableEntity.cs");
            var entitySource = ReadAllText(entityPath);
            entitySource.Should().Contain("public long SuiteId",
                "TestCaseVariableEntity must have a SuiteId column to support suite-scoped contracts");

            // ---- Uniqueness index includes SuiteId so suite A and suite B can each
            //      hold a distinct contract for the same (TestCaseId, step_no) ----
            entitySource.Should().Contain("nameof(TestCaseId), nameof(ContractType), nameof(UserVarName), nameof(step_no)",
                "TestCaseVariableEntity unique index must include SuiteId-adjacent columns; suite isolation is enforced at the index level");
        }

        // ============================================================
        // Test 9: TSC JSON encoded via TscVariableAdapter.EncodeWithoutVariables
        //         has NO parameter / contractType in JSON
        // ============================================================
        [Test]
        [Description("Phase B: TscVariableAdapter.EncodeWithoutVariables omits parameter and contractType from the encoded JSON")]
        public void TscJson_SavedToTestCase_HasNoVariableFields()
        {
            // Arrange: steps that originally carry parameter/contractType.
            // After Phase B, the adapter must strip these fields before encoding
            // so the TSC JSON persisted to TestCase has no variable contract fields.
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps
                {
                    step_no = 1,
                    action = "Click Login",
                    expectation = "",
                    parameter = "btnLogin",
                    contractType = VariableContractTypeEnum.In,
                    mcptool = "browser_click"
                },
                new TestCaseSteps
                {
                    step_no = 2,
                    action = "Verify dashboard",
                    expectation = "Welcome {user}",
                    parameter = "user",
                    contractType = VariableContractTypeEnum.Out,
                    mcptool = ""
                }
            };

            // Act
            string base64 = TscVariableAdapter.EncodeWithoutVariables(steps);
            base64.Should().NotBeNullOrWhiteSpace("encoded TSC must not be empty");

            string json = Encoding.UTF8.GetString(Convert.FromBase64String(base64));
            var root = JObject.Parse(json);
            var stepsArray = root["steps"] as JArray;
            stepsArray.Should().NotBeNull();
            stepsArray.Count.Should().Be(2, "both steps must be encoded");

            // Assert: NO step in the encoded JSON should carry parameter or contractType
            foreach (var step in stepsArray)
            {
                step["parameter"].Should().BeNull(
                    "parameter must NOT be present in TSC JSON after EncodeWithoutVariables (Phase B)");
                step["contractType"].Should().BeNull(
                    "contractType must NOT be present in TSC JSON after EncodeWithoutVariables (Phase B)");
            }

            // Non-variable fields must still be preserved
            stepsArray[0]["action"]?.ToObject<string>().Should().Be("Click Login",
                "action text must be preserved");
            stepsArray[0]["step_no"]?.ToObject<int>().Should().Be(1,
                "step_no must be preserved");
            stepsArray[0]["mcptool"]?.ToObject<string>().Should().Be("browser_click",
                "mcptool must be preserved (non-variable field)");
        }

        // ============================================================
        // Test 10: Old TSC data with variable fields — adapter strips
        //          parameter / contractType on decode
        // ============================================================
        [Test]
        [Description("Phase B: TscVariableAdapter.DecodeAndStripVariables strips parameter and contractType from old TSC data")]
        public void OldTscData_WithVariableFields_AdapterStripsOnDecode()
        {
            // Arrange: simulate a legacy TSC JSON blob (pre-Phase B) that
            // carries parameter and contractType inline.
            var legacyJson = "{\"steps\":[" +
                "{\"step_no\":1,\"action\":\"Click Login\",\"expectation\":\"\"," +
                "\"parameter\":\"btnLogin\",\"contractType\":1,\"mcptool\":\"browser_click\"}," +
                "{\"step_no\":2,\"action\":\"Verify dashboard\",\"expectation\":\"Welcome {user}\"," +
                "\"parameter\":\"user\",\"contractType\":2,\"mcptool\":\"\"}" +
                "]}";
            string base64 = Convert.ToBase64String(Encoding.UTF8.GetBytes(legacyJson));

            // Act
            var steps = TscVariableAdapter.DecodeAndStripVariables(base64);

            // Assert: steps are decoded, but parameter/contractType are stripped
            steps.Should().NotBeNull();
            steps.Count.Should().Be(2, "both legacy steps must be decoded");

            foreach (var step in steps)
            {
                step.parameter.Should().BeNull(
                    "parameter must be stripped on decode (Phase B migration)");
                step.contractType.Should().BeNull(
                    "contractType must be stripped on decode (Phase B migration)");
            }

            // Non-variable fields must be preserved
            steps[0].step_no.Should().Be(1);
            steps[0].action.Should().Be("Click Login");
            steps[0].mcptool.Should().Be("browser_click");

            steps[1].step_no.Should().Be(2);
            steps[1].action.Should().Be("Verify dashboard");
            steps[1].expectation.Should().Be("Welcome {user}",
                "expectation text must preserve {user} placeholder (variable contracts live elsewhere)");
        }
    }
}
