using FluentAssertions;
using NUnit.Framework;
using System.Collections.Generic;
using System.Linq;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright.TestCaseVariable
{
    /// <summary>
    /// Unit tests for TestCaseVariableManager pure-logic methods.
    /// Covers: variable extraction, auto-generation, contract update, name validation,
    /// and suite-level Out variable conflict detection.
    /// These methods do NOT require a database connection.
    /// </summary>
    [TestFixture]
    public class TestCaseVariableManagerTests
    {
        private TestCaseVariableManager _manager;

        [SetUp]
        public void Setup()
        {
            _manager = new TestCaseVariableManager();
        }

        #region ExtractVariablesFromSteps

        [Test]
        public void ExtractVariablesFromSteps_ActionWithSingleVar_ReturnsVarName()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Enter {username} in the field" }
            };

            var result = _manager.ExtractVariablesFromSteps(steps);

            result.Should().Contain("username");
            result.Count.Should().Be(1);
        }

        [Test]
        public void ExtractVariablesFromSteps_ExpectationWithVar_ReturnsVarName()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Click login", expectation = "Welcome {username}" }
            };

            var result = _manager.ExtractVariablesFromSteps(steps);

            result.Should().Contain("username");
        }

        [Test]
        public void ExtractVariablesFromSteps_ParameterWithVar_ReturnsVarName()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Click", parameter = "{userId}" }
            };

            var result = _manager.ExtractVariablesFromSteps(steps);

            result.Should().Contain("userId");
        }

        [Test]
        public void ExtractVariablesFromSteps_MultipleVarsAcrossFields_ReturnsAll()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Enter {username}", expectation = "Shows {welcomeMsg}" },
                new TestCaseSteps { step_no = 2, action = "Enter {password}", parameter = "{token}" }
            };

            var result = _manager.ExtractVariablesFromSteps(steps);

            result.Should().Contain(new[] { "username", "welcomeMsg", "password", "token" });
            result.Count.Should().Be(4);
        }

        [Test]
        public void ExtractVariablesFromSteps_NoVars_ReturnsEmptyList()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Click the button", expectation = "Button is clicked" }
            };

            var result = _manager.ExtractVariablesFromSteps(steps);

            result.Should().BeEmpty();
        }

        [Test]
        public void ExtractVariablesFromSteps_EmptySteps_ReturnsEmptyList()
        {
            var result = _manager.ExtractVariablesFromSteps(new List<TestCaseSteps>());

            result.Should().BeEmpty();
        }

        #endregion

        #region AutoGenerateVariableContracts

        [Test]
        public void AutoGenerateVariableContracts_StepsWithVars_GeneratesInAndOutContracts()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 2, action = "Enter {e2eUser} in the username field", expectation = "Username field is filled" },
                new TestCaseSteps { step_no = 5, action = "Verify the dashboard", expectation = "Dashboard shows welcome message with {e2eUser}" }
            };
            bool stepsNeedSave = false;

            var result = _manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 100);

            result.Variables.Should().NotBeEmpty();
            // {e2eUser} appears in step 2 action (→ In) and step 5 expectation (→ Out)
            var inContracts = result.Variables.Where(v => v.ContractType == "In").ToList();
            var outContracts = result.Variables.Where(v => v.ContractType == "Out").ToList();
            inContracts.Should().Contain(v => v.UserVarName == "e2eUser");
            outContracts.Should().Contain(v => v.UserVarName == "e2eUser");
        }

        [Test]
        public void AutoGenerateVariableContracts_StepWithMultipleVars_GeneratesAllContracts()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Enter {username} and {password}", expectation = "Shows {welcomeMsg}" }
            };
            bool stepsNeedSave = false;

            var result = _manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 100);

            var varNames = result.Variables.Select(v => v.UserVarName).ToList();
            varNames.Should().Contain(new[] { "username", "password", "welcomeMsg" });
        }

        [Test]
        public void AutoGenerateVariableContracts_StepNoIsCorrectlyAssigned()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 3, action = "Enter {varA}", expectation = "Shows {varB}" }
            };
            bool stepsNeedSave = false;

            var result = _manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 100);

            result.Variables.Should().Contain(v => v.UserVarName == "varA" && v.step_no == 3 && v.ContractType == "In");
            result.Variables.Should().Contain(v => v.UserVarName == "varB" && v.step_no == 3 && v.ContractType == "Out");
        }

        [Test]
        public void AutoGenerateVariableContracts_OriginalValueIsExtracted()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Enter {username} in the field", expectation = "Field filled" }
            };
            bool stepsNeedSave = false;

            var result = _manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 100);

            var usernameContract = result.Variables.First(v => v.UserVarName == "username");
            usernameContract.OriginalValue.Should().NotBeNullOrEmpty();
        }

        [Test]
        public void AutoGenerateVariableContracts_DuplicateVarInSameStep_DeduplicatesByTypedKey()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Enter {username} and {username}", expectation = "Shows {username}" }
            };
            bool stepsNeedSave = false;

            var result = _manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 100);

            // Same var name + same contract type + same step_no → deduplicated
            var inUsername = result.Variables.Where(v => v.UserVarName == "username" && v.ContractType == "In").ToList();
            inUsername.Should().HaveCount(1);
        }

        [Test]
        public void AutoGenerateVariableContracts_NoVars_ReturnsEmptyVariables()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Click the button", expectation = "Button clicked" }
            };
            bool stepsNeedSave = false;

            var result = _manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 100);

            result.Variables.Should().BeEmpty();
        }

        [Test]
        public void AutoGenerateVariableContracts_SameVarInMultipleSteps_GeneratesPerStepContracts()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 2, action = "Enter {e2eUser}", expectation = "Filled" },
                new TestCaseSteps { step_no = 5, action = "Verify", expectation = "Shows {e2eUser}" }
            };
            bool stepsNeedSave = false;

            var result = _manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId: 100);

            // e2eUser appears as In (step 2) and Out (step 5) — different typed keys
            result.Variables.Should().Contain(v => v.UserVarName == "e2eUser" && v.ContractType == "In" && v.step_no == 2);
            result.Variables.Should().Contain(v => v.UserVarName == "e2eUser" && v.ContractType == "Out" && v.step_no == 5);
        }

        #endregion

        #region UpdateVariableContracts

        [Test]
        public void UpdateVariableContracts_InVariableWithEmptyOriginalValue_UpdatesFromStep()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 2, action = "Enter {username} in the field" }
            };
            var variables = new List<VariableContract>
            {
                new VariableContract { UserVarName = "username", ContractType = "In", OriginalValue = "", step_no = null }
            };

            _manager.UpdateVariableContracts(testCaseId: 1, variables, extractedVariables: null, steps);

            variables[0].OriginalValue.Should().NotBeNullOrEmpty("In variable OriginalValue should be populated from step text");
            variables[0].step_no.Should().Be(2);
        }

        [Test]
        public void UpdateVariableContracts_OutVariableWithEmptyOriginalValue_UpdatesFromStep()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 5, action = "Verify", expectation = "Dashboard shows {welcomeMsg}" }
            };
            var variables = new List<VariableContract>
            {
                new VariableContract { UserVarName = "welcomeMsg", ContractType = "Out", OriginalValue = "", step_no = null }
            };

            _manager.UpdateVariableContracts(testCaseId: 1, variables, extractedVariables: null, steps);

            variables[0].OriginalValue.Should().NotBeNullOrEmpty("Out variable OriginalValue should be populated from step text");
            variables[0].step_no.Should().Be(5);
        }

        [Test]
        public void UpdateVariableContracts_PreservesExistingOriginalValue()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Enter {username}" }
            };
            var variables = new List<VariableContract>
            {
                new VariableContract { UserVarName = "username", ContractType = "In", OriginalValue = "{existingValue}", step_no = 1 }
            };

            _manager.UpdateVariableContracts(testCaseId: 1, variables, extractedVariables: null, steps);

            variables[0].OriginalValue.Should().Be("{existingValue}", "Existing OriginalValue should not be overwritten");
        }

        [Test]
        public void UpdateVariableContracts_VariableNotInSteps_KeepsOriginalValues()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Click button" }
            };
            var variables = new List<VariableContract>
            {
                new VariableContract { UserVarName = "missingVar", ContractType = "In", OriginalValue = "{missingVar}", step_no = 7 }
            };

            _manager.UpdateVariableContracts(testCaseId: 1, variables, extractedVariables: null, steps);

            variables[0].OriginalValue.Should().Be("{missingVar}");
            variables[0].step_no.Should().Be(7, "step_no should not change when variable is not found in steps");
        }

        [Test]
        public void UpdateVariableContracts_SetsStepNoWhenMissing()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 3, action = "Enter {varA}" }
            };
            var variables = new List<VariableContract>
            {
                new VariableContract { UserVarName = "varA", ContractType = "In", OriginalValue = "", step_no = null }
            };

            _manager.UpdateVariableContracts(testCaseId: 1, variables, extractedVariables: null, steps);

            variables[0].step_no.Should().Be(3);
        }

        #endregion

        #region IsValidVariableName

        [Test]
        public void IsValidVariableName_ValidAlphaName_ReturnsTrue()
        {
            TestCaseVariableManager.IsValidVariableName("username").Should().BeTrue();
        }

        [Test]
        public void IsValidVariableName_AlphanumericName_ReturnsTrue()
        {
            TestCaseVariableManager.IsValidVariableName("var1").Should().BeTrue();
        }

        [Test]
        public void IsValidVariableName_NameWithUnderscore_ReturnsTrue()
        {
            TestCaseVariableManager.IsValidVariableName("user_name").Should().BeTrue();
        }

        [Test]
        public void IsValidVariableName_NameStartingWithUnderscore_ReturnsTrue()
        {
            TestCaseVariableManager.IsValidVariableName("_private").Should().BeTrue();
        }

        [Test]
        public void IsValidVariableName_Null_ReturnsFalse()
        {
            TestCaseVariableManager.IsValidVariableName(null).Should().BeFalse();
        }

        [Test]
        public void IsValidVariableName_EmptyString_ReturnsFalse()
        {
            TestCaseVariableManager.IsValidVariableName("").Should().BeFalse();
        }

        [Test]
        public void IsValidVariableName_NameStartingWithDigit_ReturnsFalse()
        {
            TestCaseVariableManager.IsValidVariableName("1var").Should().BeFalse();
        }

        [Test]
        public void IsValidVariableName_NameWithSpecialChars_ReturnsFalse()
        {
            TestCaseVariableManager.IsValidVariableName("user-name").Should().BeFalse();
            TestCaseVariableManager.IsValidVariableName("user@name").Should().BeFalse();
            TestCaseVariableManager.IsValidVariableName("user.name").Should().BeFalse();
        }

        [Test]
        public void IsValidVariableName_NameExceeding64Chars_ReturnsFalse()
        {
            var longName = new string('a', 65);
            TestCaseVariableManager.IsValidVariableName(longName).Should().BeFalse();
        }

        [Test]
        public void IsValidVariableName_NameExactly64Chars_ReturnsTrue()
        {
            var name64 = new string('a', 64);
            TestCaseVariableManager.IsValidVariableName(name64).Should().BeTrue();
        }

        #endregion

        #region ValidateVariableConflicts

        [Test]
        public void ValidateVariableConflicts_NewUserTempNoConflict_ReturnsSuccess()
        {
            var variables = new List<GlobalVariableInfo>
            {
                new GlobalVariableInfo { UserVarName = "newVar", Source = (int)VariableSourceEnum.UserTemp }
            };
            var existingOutVars = new List<OutVariableInfo>();

            var result = _manager.ValidateVariableConflicts(variables, existingOutVars, suiteId: 100);

            result.IsSuccess.Should().BeTrue();
        }

        [Test]
        public void ValidateVariableConflicts_NewUserTempConflictsWithExistingOut_ReturnsFailure()
        {
            var variables = new List<GlobalVariableInfo>
            {
                new GlobalVariableInfo { UserVarName = "existingVar", Source = (int)VariableSourceEnum.UserTemp }
            };
            var existingOutVars = new List<OutVariableInfo>
            {
                new OutVariableInfo { UserVarName = "existingVar", TestCaseId = 1 }
            };

            var result = _manager.ValidateVariableConflicts(variables, existingOutVars, suiteId: 100);

            result.IsSuccess.Should().BeFalse();
            result.Message.Should().Contain("existingVar");
        }

        [Test]
        public void ValidateVariableConflicts_ExistingVariableInDb_TreatedAsUpdate_SkipsConflictCheck()
        {
            var variables = new List<GlobalVariableInfo>
            {
                new GlobalVariableInfo { UserVarName = "existingVar", Source = (int)VariableSourceEnum.UserTemp }
            };
            var existingOutVars = new List<OutVariableInfo>
            {
                new OutVariableInfo { UserVarName = "existingVar", TestCaseId = 1 }
            };
            var allVariables = new List<TestCaseVariableEntity>
            {
                new TestCaseVariableEntity
                {
                    SuiteId = 100,
                    UserVarName = "existingVar",
                    TestCaseId = 0,
                    Source = VariableSourceEnum.UserTemp
                }
            };

            var result = _manager.ValidateVariableConflicts(variables, existingOutVars, suiteId: 100, allVariables);

            result.IsSuccess.Should().BeTrue("Update operations skip conflict detection");
        }

        [Test]
        public void ValidateVariableConflicts_NewTestCaseOutConflictsWithDifferentCase_ReturnsFailure()
        {
            var variables = new List<GlobalVariableInfo>
            {
                new GlobalVariableInfo
                {
                    UserVarName = "sharedVar",
                    Source = (int)VariableSourceEnum.TestCaseOut,
                    TestCaseId = 2
                }
            };
            var existingOutVars = new List<OutVariableInfo>
            {
                new OutVariableInfo { UserVarName = "sharedVar", TestCaseId = 1 }
            };

            var result = _manager.ValidateVariableConflicts(variables, existingOutVars, suiteId: 100);

            result.IsSuccess.Should().BeFalse();
            result.Message.Should().Contain("sharedVar");
        }

        [Test]
        public void ValidateVariableConflicts_NewTestCaseOutSameCaseSameName_ReturnsSuccess()
        {
            var variables = new List<GlobalVariableInfo>
            {
                new GlobalVariableInfo
                {
                    UserVarName = "myVar",
                    Source = (int)VariableSourceEnum.TestCaseOut,
                    TestCaseId = 1
                }
            };
            var existingOutVars = new List<OutVariableInfo>
            {
                new OutVariableInfo { UserVarName = "myVar", TestCaseId = 1 }
            };

            var result = _manager.ValidateVariableConflicts(variables, existingOutVars, suiteId: 100);

            result.IsSuccess.Should().BeTrue("Same case Out variable is not a conflict");
        }

        [Test]
        public void ValidateVariableConflicts_DuplicateUserTempInRequest_ReturnsFailure()
        {
            var variables = new List<GlobalVariableInfo>
            {
                new GlobalVariableInfo { UserVarName = "dupVar", Source = (int)VariableSourceEnum.UserTemp },
                new GlobalVariableInfo { UserVarName = "dupVar", Source = (int)VariableSourceEnum.UserTemp }
            };
            var existingOutVars = new List<OutVariableInfo>();

            var result = _manager.ValidateVariableConflicts(variables, existingOutVars, suiteId: 100);

            result.IsSuccess.Should().BeFalse();
            result.Message.Should().Contain("duplicated");
        }

        [Test]
        public void ValidateVariableConflicts_EmptyUserVarName_Skipped()
        {
            var variables = new List<GlobalVariableInfo>
            {
                new GlobalVariableInfo { UserVarName = "", Source = (int)VariableSourceEnum.UserTemp }
            };
            var existingOutVars = new List<OutVariableInfo>();

            var result = _manager.ValidateVariableConflicts(variables, existingOutVars, suiteId: 100);

            result.IsSuccess.Should().BeTrue("Empty UserVarName should be skipped");
        }

        [Test]
        public void ValidateVariableConflicts_EmptyVariables_ReturnsSuccess()
        {
            var result = _manager.ValidateVariableConflicts(
                new List<GlobalVariableInfo>(),
                new List<OutVariableInfo>(),
                suiteId: 100);

            result.IsSuccess.Should().BeTrue();
        }

        #endregion

        #region ExtractOutVariables

        [Test]
        public void ExtractOutVariables_FiltersBySuiteAndContractType()
        {
            var allVariables = new List<TestCaseVariableEntity>
            {
                new TestCaseVariableEntity { SuiteId = 100, ContractType = VariableContractTypeEnum.Out, TestCaseId = 1, UserVarName = "outVar1" },
                new TestCaseVariableEntity { SuiteId = 100, ContractType = VariableContractTypeEnum.In, TestCaseId = 1, UserVarName = "inVar1" },
                new TestCaseVariableEntity { SuiteId = 200, ContractType = VariableContractTypeEnum.Out, TestCaseId = 2, UserVarName = "outVar2" },
                new TestCaseVariableEntity { SuiteId = 100, ContractType = VariableContractTypeEnum.Out, TestCaseId = 0, UserVarName = "globalVar" }
            };

            var result = _manager.ExtractOutVariables(allVariables, suiteId: 100);

            result.Should().HaveCount(1);
            result.First().UserVarName.Should().Be("outVar1");
            result.First().TestCaseId.Should().Be(1);
        }

        [Test]
        public void ExtractOutVariables_NoMatchingVariables_ReturnsEmpty()
        {
            var allVariables = new List<TestCaseVariableEntity>
            {
                new TestCaseVariableEntity { SuiteId = 200, ContractType = VariableContractTypeEnum.Out, TestCaseId = 1, UserVarName = "outVar1" }
            };

            var result = _manager.ExtractOutVariables(allVariables, suiteId: 100);

            result.Should().BeEmpty();
        }

        #endregion

        #region ReplaceVariablesInSteps

        [Test]
        public void ReplaceVariablesInSteps_ReplacesPlaceholdersWithValues()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Enter {username} in the field", expectation = "Shows {welcomeMsg}" }
            };
            var values = new Dictionary<string, string>
            {
                { "username", "admin" },
                { "welcomeMsg", "Hello admin" }
            };

            var result = _manager.ReplaceVariablesInSteps(steps, values);

            result[0].action.Should().Be("Enter admin in the field");
            result[0].expectation.Should().Be("Shows Hello admin");
        }

        [Test]
        public void ReplaceVariablesInSteps_NoMatchingValue_KeepsPlaceholder()
        {
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = "Enter {missingVar}" }
            };
            var values = new Dictionary<string, string>();

            var result = _manager.ReplaceVariablesInSteps(steps, values);

            result[0].action.Should().Contain("{missingVar}");
        }

        [Test]
        public void ReplaceVariablesInSteps_DoesNotModifyOriginalSteps()
        {
            var originalAction = "Enter {username}";
            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { step_no = 1, action = originalAction }
            };
            var values = new Dictionary<string, string> { { "username", "admin" } };

            var result = _manager.ReplaceVariablesInSteps(steps, values);

            steps[0].action.Should().Be(originalAction, "Original step should not be modified");
            result[0].action.Should().Be("Enter admin");
        }

        #endregion
    }
}
