using System;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: repair-cases-only-pipeline-drop-gates — "IntentHint 字段契约单一来源".
    /// Lightweight reflection round-trip guard (no generic reflection framework):
    /// reflect over the IntentHint POCO properties, assign every property a
    /// non-empty sample value, run the production
    /// JSON → IntentHintParser → POCO → GetIntentHintJson round-trip, and
    /// assert every non-empty property surfaces as an output key. Catches
    /// "POCO property added without parser/serializer sync" (the D-class
    /// text/title/menu_path loss, Evidence #1) at coding time instead of as
    /// run-time warnings. The declared single source of truth is the MCP
    /// intent_hint.schema.json; the Python mirror is guarded by
    /// CMP tests/semantic_harness/test_intent_hint_contract_sync.py.
    /// </summary>
    public class IntentHintReflectionRoundTripTests
    {
        private static string SerializeStep(OrchestratorStepExecutor executor, TestStep step)
        {
            var method = typeof(OrchestratorStepExecutor).GetMethod(
                "GetIntentHintJson", BindingFlags.NonPublic | BindingFlags.Instance);
            return Assert.IsType<string>(method.Invoke(executor, new object[] { step }));
        }

        [Theory]
        [InlineData(0)]
        [InlineData(1)]
        [InlineData(2)]
        public void RuntimeContext_OnlyMobileCarriesOriginalGoalAndHistory(int platform)
        {
            var executor = new OrchestratorStepExecutor(null, null, null, null);
            typeof(OrchestratorStepExecutor).GetField("_testPlatform",
                BindingFlags.NonPublic | BindingFlags.Instance).SetValue(executor, platform);
            var historyField = typeof(OrchestratorStepExecutor).GetField("_mobileStepHistory",
                BindingFlags.NonPublic | BindingFlags.Instance);
            Assert.NotNull(historyField);
            var history = Assert.IsType<AsyncLocal<JArray>>(historyField.GetValue(executor));
            history.Value = new JArray(Enumerable.Range(1, 12).Select(i =>
                new JObject { ["step_no"] = i, ["status"] = "passed" }));
            var caseContext = Assert.IsType<AsyncLocal<JObject>>(
                typeof(OrchestratorStepExecutor).GetField("_mobileCaseContext",
                    BindingFlags.NonPublic | BindingFlags.Instance).GetValue(executor));
            caseContext.Value = new JObject
            {
                ["instructions"] = "Complete setup, then open the registered account.",
                ["expected_result"] = "Account is registered without another sign-in.",
                ["preconditions"] = "Use the existing session."
            };
            var step = new TestStep
            {
                StepNo = 13, Action = "Complete account setup",
                Expectation = "Saved confirmation is visible",
                IntentHint = "{\"action\":\"click\",\"context\":\"page\",\"target_type\":\"button\",\"label\":\"Continue\",\"expected\":true}"
            };
            var output = JObject.Parse(SerializeStep(executor, step));
            if (platform == 0)
            {
                Assert.Null(output["step_text"]);
                Assert.Null(output["step_history"]);
                Assert.Null(output["expectation"]);
                Assert.Null(output["case_context"]);
                return;
            }
            Assert.Equal(step.Action, (string)output["step_text"]);
            Assert.Equal(step.Expectation, (string)output["expectation"]);
            Assert.True(JToken.DeepEquals(caseContext.Value, output["case_context"]));
            Assert.True((bool)output["expected"]);
            var sentHistory = Assert.IsType<JArray>(output["step_history"]);
            Assert.Equal(10, sentHistory.Count);
            Assert.Equal(3, (int)sentHistory[0]["step_no"]);
        }

        [Fact]
        public async Task MobileHistory_IsIsolatedAcrossAsyncRuns()
        {
            var executor = new OrchestratorStepExecutor(null, null, null, null);
            var field = typeof(OrchestratorStepExecutor).GetField("_mobileStepHistory",
                BindingFlags.NonPublic | BindingFlags.Instance);
            Assert.NotNull(field);
            var history = Assert.IsType<AsyncLocal<JArray>>(field.GetValue(executor));
            history.Value = new JArray("parent");
            var context = Assert.IsType<AsyncLocal<JObject>>(
                typeof(OrchestratorStepExecutor).GetField("_mobileCaseContext",
                    BindingFlags.NonPublic | BindingFlags.Instance).GetValue(executor));
            context.Value = new JObject { ["instructions"] = "parent" };
            var results = await Task.WhenAll(Enumerable.Range(1, 2).Select(i => Task.Run(async () =>
            {
                history.Value = new JArray(i);
                context.Value = new JObject { ["instructions"] = $"case-{i}" };
                await Task.Yield();
                Assert.Equal($"case-{i}", (string)context.Value["instructions"]);
                return (int)history.Value[0];
            })));
            Assert.Equal(new[] { 1, 2 }, results);
            Assert.Equal("parent", (string)history.Value[0]);
            Assert.Equal("parent", (string)context.Value["instructions"]);
        }

        [Fact]
        public void MobileCaseContext_PreservesCaseGoalWhenStepExpectationIsEmpty()
        {
            var executor = new OrchestratorStepExecutor(null, null, null, null);
            typeof(OrchestratorStepExecutor).GetField("_testPlatform",
                BindingFlags.NonPublic | BindingFlags.Instance).SetValue(executor, 1);
            var context = Assert.IsType<AsyncLocal<JObject>>(
                typeof(OrchestratorStepExecutor).GetField("_mobileCaseContext",
                    BindingFlags.NonPublic | BindingFlags.Instance).GetValue(executor));
            context.Value = new JObject
            {
                ["instructions"] = "Walk the setup wizard, then inspect the registered account.",
                ["expected_result"] = "Registration completes without another credential prompt."
            };
            var output = JObject.Parse(SerializeStep(executor, new TestStep
            {
                StepNo = 6, Action = "click Continue", Expectation = "",
                IntentHint = "{\"action\":\"click\",\"context\":\"page\",\"label\":\"Continue\"}"
            }));
            Assert.Equal("", (string)output["expectation"]);
            Assert.Equal("click Continue", (string)output["step_text"]);
            Assert.Equal("Registration completes without another credential prompt.",
                (string)output["case_context"]["expected_result"]);
            Assert.Equal((string)context.Value["instructions"],
                (string)output["case_context"]["instructions"]);
        }

        /// <summary>
        /// String properties whose value is re-parsed with JToken.Parse by
        /// GetIntentHintJson — their sample must be a JSON object string.
        /// </summary>
        private static readonly string[] JsonStringProps =
        {
            nameof(IntentHint.ContainerAnchor),
            nameof(IntentHint.RecordedLocator),
        };

        /// <summary>Non-empty sample value per property type.</summary>
        private static object SampleValue(PropertyInfo p)
        {
            if (p.PropertyType == typeof(string))
            {
                return JsonStringProps.Contains(p.Name)
                    ? "{\"heading\":\"sample\"}"
                    : $"sample_{p.Name}";
            }
            if (p.PropertyType == typeof(int?)) return 3;
            if (p.PropertyType == typeof(bool?)) return true;
            if (p.PropertyType == typeof(JObject)) return new JObject { ["sample"] = "v" };
            throw new InvalidOperationException(
                $"Unhandled IntentHint property type: {p.Name} ({p.PropertyType}) — " +
                "extend SampleValue and sync IntentHintParser/GetIntentHintJson together");
        }

        /// <summary>PascalCase POCO property name → snake_case flat JSON key.</summary>
        private static string ToSnake(string name) =>
            string.Concat(name.Select((c, i) =>
                i > 0 && char.IsUpper(c)
                    ? "_" + char.ToLowerInvariant(c)
                    : char.ToLowerInvariant(c).ToString()));

        [Fact]
        public void EveryPocoProperty_SurfacesInGetIntentHintJsonOutput()
        {
            var props = typeof(IntentHint).GetProperties(BindingFlags.Public | BindingFlags.Instance);
            Assert.NotEmpty(props);

            // 1. Build the standardizer's flat intent_hint JSON: one snake_case
            //    key per POCO property, all non-empty.
            var input = new JObject();
            foreach (var p in props)
            {
                input[ToSnake(p.Name)] = JToken.FromObject(SampleValue(p));
            }

            // 2. Production parse path: TestStep.ParsedIntentHint → IntentHintParser.
            var step = new TestStep
            {
                StepNo = 1,
                Action = "click",
                IntentHint = input.ToString(Formatting.None),
            };

            // 3. Production serializer: GetIntentHintJson (private — invoked via
            //    reflection; the executor is constructible with null services).
            var executor = new OrchestratorStepExecutor(null, null, null, null);
            var method = typeof(OrchestratorStepExecutor).GetMethod(
                "GetIntentHintJson", BindingFlags.NonPublic | BindingFlags.Instance);
            Assert.NotNull(method);
            var json = Assert.IsType<string>(method.Invoke(executor, new object[] { step }));

            // 4. Assert every non-empty POCO property appears as an output key.
            var output = JObject.Parse(json);
            foreach (var p in props)
            {
                var key = ToSnake(p.Name);
                Assert.True(
                    output.ContainsKey(key),
                    $"POCO property '{p.Name}' (key '{key}') is missing from " +
                    "GetIntentHintJson output — it will be lost during the " +
                    "IntentHint → POCO → JSON round-trip (D-class contract gap). " +
                    $"Output keys: [{string.Join(", ", output.Properties().Select(q => q.Name))}]");
            }
        }
    }
}
