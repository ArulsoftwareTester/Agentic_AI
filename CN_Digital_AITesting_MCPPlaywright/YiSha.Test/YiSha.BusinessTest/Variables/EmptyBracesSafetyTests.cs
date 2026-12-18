using NUnit.Framework;
using FluentAssertions;
using YiSha.Service.AIMCPPlaywright;
using System.Collections.Generic;

namespace YiSha.BusinessTest
{
    [TestFixture]
    public class EmptyBracesSafetyTests
    {
        [Test]
        public void ReplaceVariables_EmptyBraces_IgnoresEmptyBraces()
        {
            var variables = new Dictionary<string, string> { { "btnname", "submit" } };
            var result = VariableReplacementHelper.ReplaceVariables("text {} text {btnname} text", variables);
            result.Should().Be("text {} text submit text");
        }

        [Test]
        public void ReplaceVariables_SpaceOnlyBraces_IgnoresSpaceBraces()
        {
            var variables = new Dictionary<string, string> { { "btnname", "submit" } };
            var result = VariableReplacementHelper.ReplaceVariables("text { } text {btnname} text", variables);
            result.Should().Be("text { } text submit text");
        }

        [Test]
        public void ReplaceAllPlaceholders_EmptyBraces_NotMatched()
        {
            var result = VariableReplacementHelper.ReplaceAllPlaceholders("text {} text", "REPLACED");
            result.Should().Be("text {} text");
        }

        [Test]
        public void ReplaceAllPlaceholders_SpaceOnlyBraces_NotMatched()
        {
            var result = VariableReplacementHelper.ReplaceAllPlaceholders("text { } text", "REPLACED");
            result.Should().Be("text { } text");
        }

        [Test]
        public void ReplaceAllPlaceholders_ValidPlaceholder_Matched()
        {
            var result = VariableReplacementHelper.ReplaceAllPlaceholders("text {btnname} text", "REPLACED");
            result.Should().Be("text REPLACED text");
        }

        [Test]
        public void BuiltinVariableManager_DetectBuiltinVariables_EmptyBraces_NotDetected()
        {
            var manager = BuiltinVariableManager.Instance;
            var result = manager.DetectBuiltinVariables("text {} text");
            result.Should().BeEmpty();
        }

        [Test]
        public void BuiltinVariableManager_DetectBuiltinVariables_SpaceOnlyBraces_NotDetected()
        {
            var manager = BuiltinVariableManager.Instance;
            var result = manager.DetectBuiltinVariables("text { } text");
            result.Should().BeEmpty();
        }

        [Test]
        public void BuiltinVariableManager_ReplaceBuiltinVariables_EmptyBraces_Unchanged()
        {
            var manager = BuiltinVariableManager.Instance;
            var result = manager.ReplaceBuiltinVariables("text {} text");
            result.Should().Be("text {} text");
        }

        [Test]
        public void BuiltinVariableManager_ReplaceBuiltinVariables_SpaceOnlyBraces_Unchanged()
        {
            var manager = BuiltinVariableManager.Instance;
            var result = manager.ReplaceBuiltinVariables("text { } text");
            result.Should().Be("text { } text");
        }

        [Test]
        public void Mixed_EmptyBracesAndValidPlaceholders_OnlyValidReplaced()
        {
            var variables = new Dictionary<string, string> { { "btnname", "submit" } };
            var result = VariableReplacementHelper.ReplaceVariables("click {} {btnname} { }", variables);
            result.Should().Be("click {} submit { }");
        }
    }
}
