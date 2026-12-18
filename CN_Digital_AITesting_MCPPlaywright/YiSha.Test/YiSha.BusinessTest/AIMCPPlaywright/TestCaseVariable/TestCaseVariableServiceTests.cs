using FluentAssertions;
using NUnit.Framework;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright.TestCaseVariable
{
    /// <summary>
    /// Unit tests for TestCaseVariableService static methods.
    /// Currently covers ShouldSkipEmptyContractOverwrite — the guard that prevents
    /// empty incoming variable lists from wiping existing DB contracts.
    /// </summary>
    [TestFixture]
    public class TestCaseVariableServiceTests
    {
        #region ShouldSkipEmptyContractOverwrite

        [Test]
        public void ShouldSkipEmptyContractOverwrite_EmptyIncomingWithExisting_ReturnsTrue()
        {
            var result = TestCaseVariableService.ShouldSkipEmptyContractOverwrite(
                incomingVariableCount: 0, existingContractCount: 3);

            result.Should().BeTrue("empty incoming should not wipe existing contracts");
        }

        [Test]
        public void ShouldSkipEmptyContractOverwrite_EmptyIncomingNoExisting_ReturnsFalse()
        {
            var result = TestCaseVariableService.ShouldSkipEmptyContractOverwrite(
                incomingVariableCount: 0, existingContractCount: 0);

            result.Should().BeFalse("nothing to wipe when both are empty");
        }

        [Test]
        public void ShouldSkipEmptyContractOverwrite_NonEmptyIncomingWithExisting_ReturnsFalse()
        {
            var result = TestCaseVariableService.ShouldSkipEmptyContractOverwrite(
                incomingVariableCount: 2, existingContractCount: 3);

            result.Should().BeFalse("non-empty incoming should proceed with overwrite");
        }

        [Test]
        public void ShouldSkipEmptyContractOverwrite_NonEmptyIncomingNoExisting_ReturnsFalse()
        {
            var result = TestCaseVariableService.ShouldSkipEmptyContractOverwrite(
                incomingVariableCount: 5, existingContractCount: 0);

            result.Should().BeFalse("non-empty incoming should proceed with insert");
        }

        [Test]
        public void ShouldSkipEmptyContractOverwrite_LargeExistingCount_ReturnsTrue()
        {
            var result = TestCaseVariableService.ShouldSkipEmptyContractOverwrite(
                incomingVariableCount: 0, existingContractCount: 100);

            result.Should().BeTrue("should protect large existing contract sets");
        }

        #endregion
    }
}
