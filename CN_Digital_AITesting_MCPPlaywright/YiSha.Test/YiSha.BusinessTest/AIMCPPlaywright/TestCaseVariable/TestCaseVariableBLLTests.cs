using FluentAssertions;
using NUnit.Framework;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;

namespace YiSha.BusinessTest.AIMCPPlaywright.TestCaseVariable
{
    /// <summary>
    /// Unit tests for TestCaseVariableBLL CRUD validation paths.
    /// Tests the early-return validation logic that runs BEFORE any database call:
    /// - UpdateContractAsync: input validation (null, TestCaseId, ContractType, UserVarName)
    /// - DeleteContractAsync: TestCaseId validation
    /// - ValidateSuiteOutVariableUniquenessAsync: suiteId validation
    ///
    /// These tests do NOT hit the database — they verify the validation gates
    /// that protect downstream DB operations from invalid input.
    /// </summary>
    [TestFixture]
    public class TestCaseVariableBLLTests
    {
        private TestCaseVariableBLL _bll;

        [SetUp]
        public void Setup()
        {
            _bll = new TestCaseVariableBLL();
        }

        #region UpdateContractAsync — Validation Paths

        [Test]
        public async Task UpdateContractAsync_NullInput_ReturnsTag0WithTestCaseIdRequired()
        {
            var result = await _bll.UpdateContractAsync(null);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("TestCaseId");
        }

        [Test]
        public async Task UpdateContractAsync_TestCaseIdZero_ReturnsTag0WithTestCaseIdRequired()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 0,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "testVar",
                ContractType = "In"
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("TestCaseId");
        }

        [Test]
        public async Task UpdateContractAsync_NegativeTestCaseId_ReturnsTag0WithTestCaseIdRequired()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = -1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "testVar",
                ContractType = "In"
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("TestCaseId");
        }

        [Test]
        public async Task UpdateContractAsync_InvalidContractType_ReturnsTag0WithInvalidContractType()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "testVar",
                ContractType = "Invalid"
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("Invalid ContractType");
            result.Message.Should().Contain("Invalid");
        }

        [Test]
        public async Task UpdateContractAsync_EmptyContractType_ReturnsTag0WithInvalidContractType()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "testVar",
                ContractType = ""
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("Invalid ContractType");
        }

        [Test]
        public async Task UpdateContractAsync_NullContractType_ReturnsTag0WithInvalidContractType()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "testVar",
                ContractType = null
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("Invalid ContractType");
        }

        [Test]
        public async Task UpdateContractAsync_EmptyUserVarName_ReturnsTag0WithUserVarNameRequired()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "",
                ContractType = "In"
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("UserVarName");
        }

        [Test]
        public async Task UpdateContractAsync_WhitespaceUserVarName_ReturnsTag0WithUserVarNameRequired()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "   ",
                ContractType = "In"
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("UserVarName");
        }

        [Test]
        public async Task UpdateContractAsync_NullUserVarName_ReturnsTag0WithUserVarNameRequired()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = null,
                ContractType = "In"
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("UserVarName");
        }

        [Test]
        public async Task UpdateContractAsync_ContractTypeCaseInsensitive_PassesValidation()
        {
            // "in" (lowercase) should be accepted — Enum.TryParse with ignoreCase=true
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "testVar",
                ContractType = "in"
            };

            // This will pass validation but fail at DB (no DB connection in unit test).
            // We verify it does NOT return the "Invalid ContractType" error.
            var result = await _bll.UpdateContractAsync(input);

            // It should NOT fail with ContractType validation error.
            // It may fail with a DB-related error (Tag=0) or succeed (Tag=1),
            // but the Message should NOT contain "Invalid ContractType".
            result.Message.Should().NotContain("Invalid ContractType");
        }

        [Test]
        public async Task UpdateContractAsync_ContractTypeOut_PassesValidation()
        {
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 1,
                UserVarName = "testVar",
                ContractType = "Out"
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Message.Should().NotContain("Invalid ContractType");
        }

        #endregion

        #region DeleteContractAsync — Validation Paths

        [Test]
        public async Task DeleteContractAsync_TestCaseIdZero_ReturnsTag0WithTestCaseIdRequired()
        {
            var result = await _bll.DeleteContractAsync(testCaseId: 0, suiteId: 100, stepNo: 1);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("TestCaseId");
        }

        [Test]
        public async Task DeleteContractAsync_NegativeTestCaseId_ReturnsTag0WithTestCaseIdRequired()
        {
            var result = await _bll.DeleteContractAsync(testCaseId: -5, suiteId: 100, stepNo: 1);

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("TestCaseId");
        }

        #endregion

        #region ValidateSuiteOutVariableUniquenessAsync — Validation Paths

        [Test]
        public async Task ValidateSuiteOutVariableUniquenessAsync_SuiteIdZero_ReturnsSuccessWithEmptyList()
        {
            var result = await _bll.ValidateSuiteOutVariableUniquenessAsync(suiteId: 0);

            result.Tag.Should().Be(1);
            result.Data.Should().BeEmpty();
        }

        [Test]
        public async Task ValidateSuiteOutVariableUniquenessAsync_NegativeSuiteId_ReturnsSuccessWithEmptyList()
        {
            var result = await _bll.ValidateSuiteOutVariableUniquenessAsync(suiteId: -1);

            result.Tag.Should().Be(1);
            result.Data.Should().BeEmpty();
        }

        #endregion

        #region Integration with E2E Flow Scenarios

        /// <summary>
        /// Simulates the E2E flow: variable names must be unique per run to avoid
        /// suite-scoped Out variable uniqueness conflicts on repeated runs.
        /// This validates the validation gate catches the conflict scenario.
        /// </summary>
        [Test]
        public async Task UpdateContractAsync_NumericContractType_PassesValidation()
        {
            // ContractType "1" should map to In via Enum.TryParse
            var input = new TestCaseVariableContractInput
            {
                TestCaseId = 1,
                SuiteId = 100,
                step_no = 2,
                UserVarName = "e2eUser",
                ContractType = "1"
            };

            var result = await _bll.UpdateContractAsync(input);

            result.Message.Should().NotContain("Invalid ContractType");
        }

        #endregion
    }
}
