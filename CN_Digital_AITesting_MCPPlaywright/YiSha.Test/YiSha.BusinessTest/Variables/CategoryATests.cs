using NUnit.Framework;
using FluentAssertions;
using YiSha.Service.AIMCPPlaywright;
using System.Collections.Generic;

namespace YiSha.BusinessTest
{
    [TestFixture]
    public class CategoryATests
    {
        [TestCase("click submit button", "click submit button", TestName = "A-001_NoVars_Unchanged")]
        [TestCase("navigate to login page", "navigate to login page", TestName = "A-002_NoVars_Unchanged")]
        [TestCase("verify the dashboard is displayed", "verify the dashboard is displayed", TestName = "A-003_NoVars_Unchanged")]
        [TestCase("wait for page to load completely", "wait for page to load completely", TestName = "A-004_NoVars_Unchanged")]
        [TestCase("scroll down to the bottom of the page", "scroll down to the bottom of the page", TestName = "A-005_NoVars_Unchanged")]
        [TestCase("take a screenshot of the current view", "take a screenshot of the current view", TestName = "A-006_NoVars_Unchanged")]
        [TestCase("close the browser window", "close the browser window", TestName = "A-007_NoVars_Unchanged")]
        [TestCase("refresh the current page", "refresh the current page", TestName = "A-008_NoVars_Unchanged")]
        [TestCase("maximize the browser window", "maximize the browser window", TestName = "A-009_NoVars_Unchanged")]
        [TestCase("switch to the newly opened tab", "switch to the newly opened tab", TestName = "A-010_NoVars_Unchanged")]
        public void A1_NoVariables_StepTextUnchanged(string input, string expected)
        {
            var variables = new Dictionary<string, string>();
            var result = VariableReplacementHelper.ReplaceVariables(input, variables);
            result.Should().Be(expected);
        }

        [TestCase("click {btnname}", "btnname", "submit", "click submit", TestName = "A-011_SingleUserVar_Replaced")]
        [TestCase("navigate to {url}", "url", "https://example.com", "navigate to https://example.com", TestName = "A-012_SingleUserVar_Replaced")]
        [TestCase("enter {username} in the username field", "username", "admin", "enter admin in the username field", TestName = "A-013_SingleUserVar_Replaced")]
        [TestCase("type {password} into the password box", "password", "P@ssw0rd", "type P@ssw0rd into the password box", TestName = "A-014_SingleUserVar_Replaced")]
        [TestCase("select {option} from the dropdown list", "option", "United States", "select United States from the dropdown list", TestName = "A-015_SingleUserVar_Replaced")]
        [TestCase("search for {searchterm} in the search bar", "searchterm", "laptop", "search for laptop in the search bar", TestName = "A-016_SingleUserVar_Replaced")]
        [TestCase("upload the file {filename}", "filename", "report.pdf", "upload the file report.pdf", TestName = "A-017_SingleUserVar_Replaced")]
        [TestCase("verify {errormsg} is shown on screen", "errormsg", "Invalid credentials", "verify Invalid credentials is shown on screen", TestName = "A-018_SingleUserVar_Replaced")]
        [TestCase("click the {linktext} link", "linktext", "Learn More", "click the Learn More link", TestName = "A-019_SingleUserVar_Replaced")]
        [TestCase("wait for {elementname} to appear", "elementname", "success modal", "wait for success modal to appear", TestName = "A-020_SingleUserVar_Replaced")]
        [TestCase("fill {email} in the email field", "email", "user@example.com", "fill user@example.com in the email field", TestName = "A-051_SingleUserVar_Email")]
        [TestCase("enter {phone} in the phone field", "phone", "1234567890", "enter 1234567890 in the phone field", TestName = "A-052_SingleUserVar_Phone")]
        [TestCase("type {address} into the address box", "address", "123 Main St", "type 123 Main St into the address box", TestName = "A-053_SingleUserVar_Address")]
        [TestCase("select {country} from the country list", "country", "Canada", "select Canada from the country list", TestName = "A-054_SingleUserVar_Country")]
        [TestCase("click the {tabname} tab", "tabname", "Settings", "click the Settings tab", TestName = "A-055_SingleUserVar_Tab")]
        [TestCase("open the {dialogname} dialog", "dialogname", "Confirmation", "open the Confirmation dialog", TestName = "A-056_SingleUserVar_Dialog")]
        [TestCase("switch to {framename} frame", "framename", "main-content", "switch to main-content frame", TestName = "A-057_SingleUserVar_Frame")]
        [TestCase("drag {item} to cart", "item", "Product A", "drag Product A to cart", TestName = "A-058_SingleUserVar_DragItem")]
        [TestCase("set {quantity} items", "quantity", "3", "set 3 items", TestName = "A-059_SingleUserVar_Quantity")]
        [TestCase("choose {color} from palette", "color", "blue", "choose blue from palette", TestName = "A-060_SingleUserVar_Color")]
        public void A2_SingleUserVariable_Replaced(string input, string varName, string varValue, string expected)
        {
            var variables = new Dictionary<string, string> { { varName, varValue } };
            var result = VariableReplacementHelper.ReplaceVariables(input, variables);
            result.Should().Be(expected);
        }

        [TestCase("datetime", true, TestName = "A-021_BuiltinDatetime_IsRecognized")]
        [TestCase("date", true, TestName = "A-022_BuiltinDate_IsRecognized")]
        [TestCase("time", true, TestName = "A-023_BuiltinTime_IsRecognized")]
        [TestCase("timestamp", true, TestName = "A-024_BuiltinTimestamp_IsRecognized")]
        [TestCase("timestamp_ms", true, TestName = "A-025_BuiltinTimestampMs_IsRecognized")]
        [TestCase("guid", true, TestName = "A-026_BuiltinGuid_IsRecognized")]
        [TestCase("uuid", true, TestName = "A-027_BuiltinUuid_IsRecognized")]
        [TestCase("random", true, TestName = "A-028_BuiltinRandom_IsRecognized")]
        [TestCase("random_6", true, TestName = "A-029_BuiltinRandom6_IsRecognized")]
        [TestCase("notabuiltin", false, TestName = "A-030_NonBuiltin_NotRecognized")]
        public void A3_SingleBuiltinVariable_IsRecognized(string varName, bool expected)
        {
            var manager = BuiltinVariableManager.Instance;
            manager.IsBuiltinVariable(varName).Should().Be(expected);
        }

        [TestCase("click {btnname} at {datetime}", "btnname", "submit", TestName = "A-031_UserPlusBuiltin_Combined")]
        [TestCase("navigate to {url} on {date}", "url", "https://example.com", TestName = "A-032_UserPlusBuiltin_Combined")]
        [TestCase("enter {username} at {time}", "username", "admin", TestName = "A-033_UserPlusBuiltin_Combined")]
        [TestCase("upload {filename} with id {timestamp}", "filename", "report.pdf", TestName = "A-034_UserPlusBuiltin_Combined")]
        [TestCase("verify {errormsg} with trace {guid}", "errormsg", "Invalid input", TestName = "A-035_UserPlusBuiltin_Combined")]
        [TestCase("search {searchterm} with ref {uuid}", "searchterm", "laptop", TestName = "A-036_UserPlusBuiltin_Combined")]
        [TestCase("select {option} and random {random}", "option", "USA", TestName = "A-037_UserPlusBuiltin_Combined")]
        [TestCase("login as {username} at {timestamp_ms}", "username", "testuser", TestName = "A-038_UserPlusBuiltin_Combined")]
        [TestCase("click {btnname} with nonce {random_6}", "btnname", "confirm", TestName = "A-039_UserPlusBuiltin_Combined")]
        [TestCase("submit {formname} on {date} at {time}", "formname", "registration", TestName = "A-040_UserPlusBuiltin_Combined")]
        public void A4_UserPlusBuiltin_Combined(string input, string varName, string varValue)
        {
            var variables = new Dictionary<string, string> { { varName, varValue } };
            var afterUserReplace = VariableReplacementHelper.ReplaceVariables(input, variables);
            afterUserReplace.Should().NotContain($"{{{varName}}}");
            var manager = BuiltinVariableManager.Instance;
            var afterBuiltinReplace = manager.ReplaceBuiltinVariables(afterUserReplace);
            afterBuiltinReplace.Should().NotContain("{datetime}").And.NotContain("{date}")
                .And.NotContain("{time}").And.NotContain("{timestamp}")
                .And.NotContain("{timestamp_ms}").And.NotContain("{guid}")
                .And.NotContain("{uuid}").And.NotContain("{random}")
                .And.NotContain("{random_6}");
        }

        [TestCase("deploy {pn}", "pn", "project-{datetime}", "deploy project-", TestName = "A-041_CompositeVar_UserFirstThenBuiltin")]
        [TestCase("open {appurl}", "appurl", "https://{date}.example.com", "open https://", TestName = "A-042_CompositeVar_UserContainsBuiltin")]
        [TestCase("run {taskname}", "taskname", "job-{timestamp}", "run job-", TestName = "A-043_CompositeVar_UserContainsTimestamp")]
        [TestCase("check {reportid}", "reportid", "rpt-{guid}", "check rpt-", TestName = "A-044_CompositeVar_UserContainsGuid")]
        [TestCase("load {resname}", "resname", "res-{random_6}", "load res-", TestName = "A-045_CompositeVar_UserContainsRandom6")]
        [TestCase("visit {site}", "site", "site-{date}-{time}", "visit site-", TestName = "A-046_CompositeVar_UserContainsMultipleBuiltin")]
        [TestCase("create {item}", "item", "item-{uuid}", "create item-", TestName = "A-047_CompositeVar_UserContainsUuid")]
        [TestCase("fetch {endpoint}", "endpoint", "api-{timestamp_ms}", "fetch api-", TestName = "A-048_CompositeVar_UserContainsTimestampMs")]
        [TestCase("generate {code}", "code", "code-{random}", "generate code-", TestName = "A-049_CompositeVar_UserContainsRandom")]
        [TestCase("process {batchid}", "batchid", "batch-{datetime}", "process batch-", TestName = "A-050_CompositeVar_UserContainsDatetime")]
        public void A5_CompositeVariable_UserFirstThenBuiltin(string input, string varName, string varValue, string expectedPrefix)
        {
            var variables = new Dictionary<string, string> { { varName, varValue } };
            var afterUserReplace = VariableReplacementHelper.ReplaceVariables(input, variables);
            afterUserReplace.Should().StartWith(expectedPrefix);
            var manager = BuiltinVariableManager.Instance;
            var afterBuiltinReplace = manager.ReplaceBuiltinVariables(afterUserReplace);
            afterBuiltinReplace.Should().NotContain("{datetime}").And.NotContain("{date}")
                .And.NotContain("{time}").And.NotContain("{timestamp}")
                .And.NotContain("{timestamp_ms}").And.NotContain("{guid}")
                .And.NotContain("{uuid}").And.NotContain("{random}")
                .And.NotContain("{random_6}");
        }
    }
}
