using FluentAssertions;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.BusinessTest
{
    [TestFixture]
    public class BuiltinVariablePreservationTests
    {
        private readonly TestCaseVariableManager _manager;
        private readonly TestCaseService _testCaseService;
        private readonly BuiltinVariableManager _builtinManager;

        public BuiltinVariablePreservationTests()
        {
            _manager = new TestCaseVariableManager();
            _testCaseService = new TestCaseService();
            _builtinManager = BuiltinVariableManager.Instance;
        }

        [Test]
        public void ExtractFirstVariableFromText_CompositeTemplateWithBuiltinVariable_ExtractsBraceContent()
        {
            // Arrange
            string text = "AutoTest-{datetime}";

            // Act
            string result = _manager.ExtractFirstVariableFromText(text, _testCaseService, _builtinManager);

            // Assert: ExtractBraceContents("AutoTest-{datetime}") → ["datetime"]
            result.Should().Be("datetime");
        }

        [Test]
        public void ExtractFirstVariableFromText_PureBuiltinVariable_ExtractsBraceContent()
        {
            // Arrange
            string text = "{datetime}";

            // Act
            string result = _manager.ExtractFirstVariableFromText(text, _testCaseService, _builtinManager);

            // Assert: ExtractBraceContents("{datetime}") → ["datetime"]
            result.Should().Be("datetime");
        }

        [Test]
        public void ExtractFirstVariableFromText_NestedBuiltinInOutVariable_ExtractsOuterBraceContent()
        {
            // Arrange
            string text = "Enter {AutoJob {date}} in the 'Job Post Title' text box";

            // Act
            string result = _manager.ExtractFirstVariableFromText(text, _testCaseService, _builtinManager);

            // Assert: ExtractBraceContents extracts outer braces → "AutoJob {date}"
            // OriginalValue should be "AutoJob {date}", ResolvedValue = "AutoJob2026-05-17"
            result.Should().Be("AutoJob {date}");
        }

        [Test]
        public void ExtractFirstVariableFromText_RegularVariable_ReturnsVariableName()
        {
            // Arrange
            string text = "{username}";

            // Act
            string result = _manager.ExtractFirstVariableFromText(text, _testCaseService, _builtinManager);

            // Assert
            result.Should().Be("username");
        }

        [Test]
        public void ExtractFirstVariableFromText_TextWithoutVariables_ReturnsNull()
        {
            // Arrange
            string text = "Plain text without variables";

            // Act
            string result = _manager.ExtractFirstVariableFromText(text, _testCaseService, _builtinManager);

            // Assert
            result.Should().BeNull();
        }

        [Test]
        public void ExtractFirstVariableFromText_EmptyString_ReturnsNull()
        {
            // Arrange
            string text = string.Empty;

            // Act
            string result = _manager.ExtractFirstVariableFromText(text, _testCaseService, _builtinManager);

            // Assert
            result.Should().BeNull();
        }

        [Test]
        public void ExtractFirstVariableFromText_NullInput_ReturnsNull()
        {
            // Arrange
            string text = null;

            // Act
            string result = _manager.ExtractFirstVariableFromText(text, _testCaseService, _builtinManager);

            // Assert
            result.Should().BeNull();
        }
    }
}
