using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class OrchestratorStepParserTests
    {
        [Test]
        public void ParseStandardizedSteps_ValidChineseJson_ShouldReturnCorrectSteps()
        {
            var json = "{\"steps\":[{\"step_no\":1,\"action\":\"\u6253\u5F00\u767B\u5F55\u9875\u9762\",\"expectation\":\"\u767B\u5F55\u9875\u9762\u52A0\u8F7D\u6210\u529F\"},{\"step_no\":2,\"action\":\"\u8F93\u5165\u7528\u6237\u540D\",\"expectation\":\"\u7528\u6237\u540D\u8F93\u5165\u6846\u53EF\u89C1\"}]}";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Count.Should().Be(2);
            steps[0].StepNo.Should().Be(1);
            steps[0].Action.Should().Be("\u6253\u5F00\u767B\u5F55\u9875\u9762");
            steps[0].Expectation.Should().Be("\u767B\u5F55\u9875\u9762\u52A0\u8F7D\u6210\u529F");
            steps[1].StepNo.Should().Be(2);
            steps[1].Action.Should().Be("\u8F93\u5165\u7528\u6237\u540D");
            steps[1].Expectation.Should().Be("\u7528\u6237\u540D\u8F93\u5165\u6846\u53EF\u89C1");
        }

        [Test]
        public void ParseStandardizedSteps_ValidEnglishJson_ShouldReturnCorrectSteps()
        {
            var json = "{\"steps\":[{\"step_no\":1,\"action\":\"Open login page\",\"expectation\":\"Login page loads successfully\"},{\"step_no\":2,\"action\":\"Enter username\",\"expectation\":\"Username input visible\"}]}";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Count.Should().Be(2);
            steps[0].StepNo.Should().Be(1);
            steps[0].Action.Should().Be("Open login page");
            steps[0].Expectation.Should().Be("Login page loads successfully");
            steps[1].StepNo.Should().Be(2);
            steps[1].Action.Should().Be("Enter username");
            steps[1].Expectation.Should().Be("Username input visible");
        }

        [Test]
        public void ParseStandardizedSteps_SingleStep_ShouldReturnOneStep()
        {
            var json = "{\"steps\":[{\"step_no\":1,\"action\":\"Access Dashboard page\",\"expectation\":\"Dashboard loads successfully\"}]}";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Count.Should().Be(1);
            steps[0].StepNo.Should().Be(1);
        }

        [Test]
        public void ParseStandardizedSteps_DifyFormatCompactJson_ShouldParse()
        {
            var json = "{\"steps\":[{\"step_no\":1,\"action\":\"Wait for homepage to load\",\"expectation\":\"home page load successfully, body contains 'OneForma' text\"},{\"step_no\":2,\"action\":\"Verify navigation menu visible\",\"expectation\":\"Navigation menu is displayed\"}]}";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Count.Should().Be(2);
            steps[0].Action.Should().Contain("Wait for homepage");
            steps[1].Action.Should().Contain("navigation menu");
        }

        [Test]
        public void ParseStandardizedSteps_EmptyJson_ShouldReturnEmptyList()
        {
            var json = "";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Should().BeEmpty();
        }

        [Test]
        public void ParseStandardizedSteps_NullInput_ShouldReturnEmptyList()
        {
            string json = null;
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Should().BeEmpty();
        }

        [Test]
        public void ParseStandardizedSteps_InvalidJson_ShouldReturnEmptyList()
        {
            var json = "not a json at all";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Should().BeEmpty();
        }

        [Test]
        public void ParseStandardizedSteps_MissingStepsKey_ShouldReturnEmptyList()
        {
            var json = "{\"otherKey\":[{\"step_no\":1,\"action\":\"test\"}]}";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Should().BeEmpty();
        }

        [Test]
        public void ParseStandardizedSteps_EmptyStepsArray_ShouldReturnEmptyList()
        {
            var json = "{\"steps\":[]}";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Should().BeEmpty();
        }

        [Test]
        public void ParseStandardizedSteps_MissingFields_ShouldUseDefaults()
        {
            var json = "{\"steps\":[{\"step_no\":1}]}";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Count.Should().Be(1);
            steps[0].StepNo.Should().Be(1);
            steps[0].Action.Should().Be("");
            steps[0].Expectation.Should().Be("");
        }

        [Test]
        public void ParseStandardizedSteps_UrlInAction_ShouldRetainFullUrl()
        {
            var json = "{\"steps\":[{\"step_no\":1,\"action\":\"Access xxx page url https://ch-prestg-web.oneforma2.com/webapp/pm/dashboardPage\",\"expectation\":\"xxx page loads successfully\"}]}";
            var steps = OrchestratorStepParser.ParseStandardizedSteps(json);
            steps.Count.Should().Be(1);
            steps[0].Action.Should().Contain("https://ch-prestg-web.oneforma2.com");
        }

        [Test]
        public void ParseStandardizedSteps_LargeStepCount_ShouldParseAll()
        {
            var stepsJson = new System.Text.StringBuilder();
            stepsJson.Append("{\"steps\":[");
            for (int i = 1; i <= 20; i++)
            {
                if (i > 1) stepsJson.Append(",");
                stepsJson.Append($"{{\"step_no\":{i},\"action\":\"Action {i}\",\"expectation\":\"Expectation {i}\"}}");
            }
            stepsJson.Append("]}");

            var steps = OrchestratorStepParser.ParseStandardizedSteps(stepsJson.ToString());
            steps.Count.Should().Be(20);
            steps[19].StepNo.Should().Be(20);
            steps[19].Action.Should().Be("Action 20");
        }
    }
}