using System;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P5-AdaptiveStepTimeout: Unit tests for per-step-type timeout resolution.
    ///
    /// Replaces the blanket 120s step timeout with per-type values:
    ///   navigate  = 30s
    ///   click     = 60s
    ///   fill      = 120s
    ///   verify    = 120s
    ///   recording = 2100s
    ///
    /// Each value may be overridden by STEP_TIMEOUT_{TYPE} env var.
    /// Unknown action types fall back to STEP_TIMEOUT_DEFAULT, then 120s.
    ///
    /// Spec: harness-pipeline-gap-closure Phase P5.
    /// </summary>
    [TestFixture]
    [NonParallelizable]
    public class AdaptiveStepTimeoutTests
    {
        // Env vars that ResolveStepTimeout reads; cleared before each test for isolation.
        private static readonly string[] STEP_TIMEOUT_ENV_VARS =
        {
            "STEP_TIMEOUT_NAVIGATE",
            "STEP_TIMEOUT_CLICK",
            "STEP_TIMEOUT_FILL",
            "STEP_TIMEOUT_VERIFY",
            "STEP_TIMEOUT_RECORDING",
            "STEP_TIMEOUT_DEFAULT"
        };

        [SetUp]
        public void ClearStepTimeoutEnvVars()
        {
            foreach (var name in STEP_TIMEOUT_ENV_VARS)
            {
                Environment.SetEnvironmentVariable(name, null);
            }
        }

        [TearDown]
        public void ClearStepTimeoutEnvVarsAgain()
        {
            // Defensive: also clear after each test so a forgotten finally block
            // cannot leak an override into a subsequent test.
            foreach (var name in STEP_TIMEOUT_ENV_VARS)
            {
                Environment.SetEnvironmentVariable(name, null);
            }
        }
        // ============================================================
        // Layer 1: Per-step-type default timeouts (no env var overrides)
        // ============================================================

        /// <summary>
        /// Required test: navigate action -> 60s timeout.
        /// P3-NavigateRetry raised navigate from 30s to 60s: batch-run evidence
        /// showed navigate steps hitting "Step timeout (30s)" with no chance to
        /// recover (SPA render budget). See STEP_TIMEOUTS table in
        /// OrchestratorStepExecutor.
        /// </summary>
        [Test]
        public void test_navigate_step_timeout_60s()
        {
            double result = OrchestratorStepExecutor.ResolveStepTimeout("Navigate to Home page");
            result.Should().Be(60.0, "navigate steps use the 60s budget (page load + SPA render, raised from 30s by P3-NavigateRetry)");
        }

        /// <summary>
        /// Required test: click action -> 60s timeout.
        /// </summary>
        [Test]
        public void test_click_step_timeout_60s()
        {
            double result = OrchestratorStepExecutor.ResolveStepTimeout("Click 'Save' button");
            result.Should().Be(60.0, "click steps use the moderate 60s budget (includes SPA wait)");
        }

        /// <summary>
        /// Required test: fill action -> 120s timeout.
        /// </summary>
        [Test]
        public void test_fill_step_timeout_120s()
        {
            double result = OrchestratorStepExecutor.ResolveStepTimeout("Fill 'Name' input with 'test'");
            result.Should().Be(120.0, "fill steps use the 120s budget (form input + validation)");
        }

        /// <summary>
        /// Required test: verify action -> 120s timeout.
        /// </summary>
        [Test]
        public void test_verify_step_timeout_120s()
        {
            double result = OrchestratorStepExecutor.ResolveStepTimeout("Verify table has 5 rows");
            result.Should().Be(120.0, "verify steps use the 120s budget (table scan + assertion)");
        }

        /// <summary>
        /// Required test: recording mode -> 2100s timeout, regardless of action text.
        /// </summary>
        [Test]
        public void test_recording_step_timeout_2100s()
        {
            // Recording mode ignores the action text and always uses the 2100s budget
            // (35min = 2min step + 30min recording wait).
            double result = OrchestratorStepExecutor.ResolveStepTimeout("Click 'Save' button", isRecording: true);
            result.Should().Be(2100.0, "recording mode uses the 2100s budget regardless of action type");
        }

        // ============================================================
        // Layer 2: Env var overrides
        // ============================================================

        /// <summary>
        /// Required test: STEP_TIMEOUT_NAVIGATE=45 env var overrides the table value (30s).
        /// </summary>
        [Test]
        public void test_env_var_override_takes_precedence()
        {
            try
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_NAVIGATE", "45");
                double result = OrchestratorStepExecutor.ResolveStepTimeout("Navigate to Home page");
                result.Should().Be(45.0,
                    "STEP_TIMEOUT_NAVIGATE env var must override the table default of 30s");
            }
            finally
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_NAVIGATE", null);
            }
        }

        /// <summary>
        /// Required test: unknown action type -> default 120s timeout.
        /// </summary>
        [Test]
        public void test_unknown_action_uses_default_120s()
        {
            double result = OrchestratorStepExecutor.ResolveStepTimeout("Do something");
            result.Should().Be(120.0,
                "unknown action types fall back to STEP_TIMEOUT_SECONDS (120s)");
        }

        // ============================================================
        // Layer 3: Edge cases & regression guards
        // ============================================================

        /// <summary>
        /// STEP_TIMEOUT_DEFAULT env var overrides the fallback for unknown action types.
        /// </summary>
        [Test]
        public void test_env_var_default_override_for_unknown_action()
        {
            try
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_DEFAULT", "200");
                double result = OrchestratorStepExecutor.ResolveStepTimeout("Do something weird");
                result.Should().Be(200.0,
                    "STEP_TIMEOUT_DEFAULT env var overrides the 120s fallback for unknown actions");
            }
            finally
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_DEFAULT", null);
            }
        }

        /// <summary>
        /// Invalid env var value (non-numeric) is ignored; table default is used.
        /// </summary>
        [Test]
        public void test_env_var_override_invalid_value_falls_back_to_table()
        {
            try
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_NAVIGATE", "not-a-number");
                double result = OrchestratorStepExecutor.ResolveStepTimeout("Navigate to Home page");
                result.Should().Be(60.0,
                    "invalid STEP_TIMEOUT_NAVIGATE value is ignored; table default 60s is used (P3-NavigateRetry)");
            }
            finally
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_NAVIGATE", null);
            }
        }

        /// <summary>
        /// Non-positive env var value (zero/negative) is ignored; table default is used.
        /// </summary>
        [Test]
        public void test_env_var_override_zero_or_negative_falls_back_to_table()
        {
            try
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_CLICK", "0");
                double result = OrchestratorStepExecutor.ResolveStepTimeout("Click 'Save' button");
                result.Should().Be(60.0,
                    "zero STEP_TIMEOUT_CLICK value is ignored; table default 60s is used");
            }
            finally
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_CLICK", null);
            }
        }

        /// <summary>
        /// Recording mode still honors STEP_TIMEOUT_RECORDING env var override.
        /// </summary>
        [Test]
        public void test_recording_mode_honors_env_var_override()
        {
            try
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_RECORDING", "1800");
                double result = OrchestratorStepExecutor.ResolveStepTimeout("Verify table", isRecording: true);
                result.Should().Be(1800.0,
                    "STEP_TIMEOUT_RECORDING env var overrides the 2100s recording budget");
            }
            finally
            {
                Environment.SetEnvironmentVariable("STEP_TIMEOUT_RECORDING", null);
            }
        }

        /// <summary>
        /// Empty/null action text falls back to default 120s.
        /// </summary>
        [Test]
        public void test_empty_action_uses_default_120s()
        {
            OrchestratorStepExecutor.ResolveStepTimeout("").Should().Be(120.0,
                "empty action text falls back to default 120s");
            OrchestratorStepExecutor.ResolveStepTimeout(null).Should().Be(120.0,
                "null action text falls back to default 120s");
        }

        /// <summary>
        /// ParseStepActionType returns correct normalized type for various inputs,
        /// including intent_hint.action verbs (select/type/enter -> fill).
        /// </summary>
        [Test]
        public void test_parse_step_action_type_returns_correct_types()
        {
            // NL text prefixes
            OrchestratorStepExecutor.ParseStepActionType("Navigate to Home page").Should().Be("navigate");
            OrchestratorStepExecutor.ParseStepActionType("Go to dashboard").Should().Be("navigate");
            OrchestratorStepExecutor.ParseStepActionType("Open the admin panel").Should().Be("navigate");
            OrchestratorStepExecutor.ParseStepActionType("Click 'Save' button").Should().Be("click");
            OrchestratorStepExecutor.ParseStepActionType("Fill 'Name' input").Should().Be("fill");
            OrchestratorStepExecutor.ParseStepActionType("Verify table has 5 rows").Should().Be("verify");
            OrchestratorStepExecutor.ParseStepActionType("Check the result").Should().Be("verify");
            OrchestratorStepExecutor.ParseStepActionType("Assert value is 42").Should().Be("verify");

            // intent_hint.action verbs (structured, lowercase)
            OrchestratorStepExecutor.ParseStepActionType("select").Should().Be("fill",
                "intent_hint.action='select' maps to fill timeout");
            OrchestratorStepExecutor.ParseStepActionType("type").Should().Be("fill",
                "intent_hint.action='type' maps to fill timeout");
            OrchestratorStepExecutor.ParseStepActionType("enter").Should().Be("fill",
                "intent_hint.action='enter' maps to fill timeout");
            OrchestratorStepExecutor.ParseStepActionType("navigate").Should().Be("navigate");
            OrchestratorStepExecutor.ParseStepActionType("click").Should().Be("click");
            OrchestratorStepExecutor.ParseStepActionType("fill").Should().Be("fill");
            OrchestratorStepExecutor.ParseStepActionType("verify").Should().Be("verify");

            // Unknown verbs -> default
            OrchestratorStepExecutor.ParseStepActionType("toggle").Should().Be("default");
            OrchestratorStepExecutor.ParseStepActionType("scroll").Should().Be("default");
            OrchestratorStepExecutor.ParseStepActionType("upload").Should().Be("default");
            OrchestratorStepExecutor.ParseStepActionType("Do something").Should().Be("default");
            OrchestratorStepExecutor.ParseStepActionType("").Should().Be("default");
        }

        /// <summary>
        /// Constants & table guard: STEP_TIMEOUTS has the 5 required entries with
        /// the spec-mandated default values.
        /// </summary>
        [Test]
        public void test_step_timeouts_table_has_required_entries()
        {
            // ResolveStepTimeout for each type (with no env var set) returns the spec values
            // Navigate = 60s (P3-NavigateRetry raised from 30s for SPA render budget)
            OrchestratorStepExecutor.ResolveStepTimeout("Navigate").Should().Be(60.0);
            OrchestratorStepExecutor.ResolveStepTimeout("Click").Should().Be(60.0);
            OrchestratorStepExecutor.ResolveStepTimeout("Fill").Should().Be(120.0);
            OrchestratorStepExecutor.ResolveStepTimeout("Verify").Should().Be(120.0);
            OrchestratorStepExecutor.ResolveStepTimeout("anything", isRecording: true).Should().Be(2100.0);
        }
    }
}
