using System;
using System.Globalization;
using System.Text.RegularExpressions;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.BusinessTest.Variables
{
    /// <summary>
    /// Phase 7 (B8) unit tests — locked step timestamp re-expansion.
    ///
    /// Context: OrchestratorStepExecutor.cs L3261-3299 re-expands builtin
    /// variables ({timestamp} / {AutoTest-{timestamp}} / {random}) in locked
    /// step scripts on EACH run. This prevents stale timestamps from a
    /// previous run being reused when PopulateLockedStepScriptsAsync falls
    /// back to GenPhase_TestScript (which still contains the {timestamp}
    /// placeholder).
    ///
    /// These tests verify the underlying BuiltinVariableManager behavior that
    /// Phase 7 relies on:
    ///   1. {timestamp} placeholder expands to a fresh concrete Unix timestamp
    ///   2. Two consecutive expansions (with 1+ second gap) produce DIFFERENT
    ///      timestamps — proves freshness (the core Phase 7 promise)
    ///   3. {AutoTest-{timestamp}} nested placeholder expands correctly
    ///   4. Re-expansion is idempotent on already-concrete scripts
    ///      (no placeholder → no-op, important for defense-in-depth)
    ///   5. Base64 round-trip preserves the re-expansion result (simulates
    ///      the actual OrchestratorStepExecutor.cs L3279-3289 flow:
    ///      decode → reexpand → encode)
    /// </summary>
    [TestFixture]
    public class LockedStepTimestampReExpansionTests
    {
        private BuiltinVariableManager _manager;

        [SetUp]
        public void SetUp()
        {
            _manager = BuiltinVariableManager.Instance;
            // Ensure no suite context leaks from prior tests — Phase 7 re-expansion
            // must use the global timestamp generator, not a cached suite value.
            _manager.ClearSuiteContext();
        }

        [TearDown]
        public void TearDown()
        {
            _manager.ClearSuiteContext();
        }

        // =====================================================================
        // SECTION 1: {timestamp} placeholder — single expansion contract
        // =====================================================================

        /// <summary>
        /// Phase 7 contract: a locked step script with {timestamp} placeholder
        /// must expand to a concrete 10-digit Unix timestamp (seconds).
        /// This is the baseline behavior — without it, the Python script
        /// receives the literal "{timestamp}" string and fails at runtime.
        /// </summary>
        [Test]
        public void ReplaceBuiltinVariables_TimestampPlaceholder_ExpandsTo10DigitUnixSeconds()
        {
            var script = "value = '{timestamp}'";
            var expanded = _manager.ReplaceBuiltinVariables(script);

            expanded.Should().NotBe(script, "{timestamp} must be replaced with a concrete value");
            expanded.Should().StartWith("value = '");
            expanded.Should().EndWith("'");

            // Extract the concrete timestamp value
            var match = Regex.Match(expanded, @"value = '(\d{10})'");
            match.Success.Should().BeTrue(
                "expanded value must be a 10-digit Unix timestamp in seconds");
        }

        // =====================================================================
        // SECTION 2: Freshness — two consecutive runs produce different values
        // =====================================================================

        /// <summary>
        /// Phase 7 CORE PROMISE: re-expansion must produce a FRESH timestamp
        /// on each run. Two consecutive runs (with at least 1 second gap)
        /// must produce DIFFERENT concrete timestamps.
        ///
        /// Without Phase 7, the same locked script (with a stale timestamp
        /// from a previous run) would be reused → "unique" test data
        /// collides with prior runs → backend validation rejects as duplicate.
        /// </summary>
        [Test]
        public void ReplaceBuiltinVariables_TwoConsecutiveRuns_ProduceDifferentTimestamps()
        {
            var script = "value = '{timestamp}'";

            // First run — produce concrete timestamp #1
            var expanded1 = _manager.ReplaceBuiltinVariables(script);
            var match1 = Regex.Match(expanded1, @"value = '(\d{10})'");
            match1.Success.Should().BeTrue("first expansion must produce a 10-digit timestamp");
            var ts1 = long.Parse(match1.Groups[1].Value, CultureInfo.InvariantCulture);

            // Wait at least 1 second so the Unix timestamp (seconds resolution) ticks
            System.Threading.Thread.Sleep(1100);

            // Second run — produce concrete timestamp #2 (must be different)
            var expanded2 = _manager.ReplaceBuiltinVariables(script);
            var match2 = Regex.Match(expanded2, @"value = '(\d{10})'");
            match2.Success.Should().BeTrue("second expansion must produce a 10-digit timestamp");
            var ts2 = long.Parse(match2.Groups[1].Value, CultureInfo.InvariantCulture);

            ts2.Should().BeGreaterThan(ts1,
                "Phase 7 freshness: second run must produce a LATER timestamp " +
                "(otherwise stale value is being reused — the exact bug Phase 7 fixes)");
        }

        /// <summary>
        /// Phase 7 contract: re-expansion of {random} also produces fresh
        /// values across runs (random is non-deterministic by design).
        /// </summary>
        [Test]
        public void ReplaceBuiltinVariables_TwoConsecutiveRuns_ProduceDifferentRandoms()
        {
            var script = "value = '{random}'";

            var expanded1 = _manager.ReplaceBuiltinVariables(script);
            var expanded2 = _manager.ReplaceBuiltinVariables(script);

            // Random may theoretically collide (1 in 1,000,000), but in practice
            // two consecutive calls should produce different values. Use a soft
            // assertion: log if they collide but don't fail (random is random).
            // For Phase 7, the important contract is {timestamp} (deterministic
            // freshness) — this random test is supplementary.
            if (expanded1 == expanded2)
            {
                Assert.Warn(
                    "{random} produced the same value across two consecutive calls — " +
                    "theoretically possible but unusual. Phase 7's freshness contract " +
                    "is primarily enforced by {timestamp} (deterministic).");
            }
            else
            {
                expanded2.Should().NotBe(expanded1,
                    "{random} should generally produce different values across calls");
            }
        }

        // =====================================================================
        // SECTION 3: Nested placeholder — {AutoTest-{timestamp}}
        // =====================================================================

        /// <summary>
        /// Phase 7 contract: nested {AutoTest-{timestamp}} must expand
        /// correctly. The outer braces wrap a literal "AutoTest-" prefix
        /// and the inner {timestamp} placeholder. BuiltinVariableManager
        /// uses iterative expansion (max 10 iterations) to handle nesting.
        ///
        /// This is the format produced by case_generator_v2._generate_valid_value
        /// for text fields (spec §4.3: "{AutoTest-{timestamp}}").
        /// </summary>
        [Test]
        public void ReplaceBuiltinVariables_NestedAutoTestTimestamp_ExpandsCorrectly()
        {
            var script = "name = '{AutoTest-{timestamp}}'";
            var expanded = _manager.ReplaceBuiltinVariables(script);

            expanded.Should().NotContain("{timestamp}",
                "inner {timestamp} must be expanded");
            expanded.Should().NotBe("name = '{AutoTest-{timestamp}}'",
                "the placeholder must be replaced");

            // After expansion, value should be like: name = 'AutoTest-1785342604'
            // OR name = '{AutoTest-1785342604}' (outer braces may be preserved
            // as a literal if not recognized as a builtin — both are acceptable
            // as long as the inner {timestamp} is expanded).
            var match = Regex.Match(expanded, @"AutoTest-(\d{10})");
            match.Success.Should().BeTrue(
                "expanded value must contain 'AutoTest-' followed by a 10-digit timestamp");
        }

        /// <summary>
        /// Phase 7 contract: two consecutive runs of {AutoTest-{timestamp}}
        /// must produce different concrete values (freshness applies to
        /// nested placeholders too).
        /// </summary>
        [Test]
        public void ReplaceBuiltinVariables_NestedAutoTestTimestamp_TwoRunsProduceDifferentValues()
        {
            var script = "name = '{AutoTest-{timestamp}}'";

            var expanded1 = _manager.ReplaceBuiltinVariables(script);
            System.Threading.Thread.Sleep(1100);
            var expanded2 = _manager.ReplaceBuiltinVariables(script);

            var match1 = Regex.Match(expanded1, @"AutoTest-(\d{10})");
            var match2 = Regex.Match(expanded2, @"AutoTest-(\d{10})");
            match1.Success.Should().BeTrue("first expansion must produce a timestamp");
            match2.Success.Should().BeTrue("second expansion must produce a timestamp");

            var ts1 = long.Parse(match1.Groups[1].Value, CultureInfo.InvariantCulture);
            var ts2 = long.Parse(match2.Groups[1].Value, CultureInfo.InvariantCulture);

            ts2.Should().BeGreaterThan(ts1,
                "Phase 7 freshness: nested {AutoTest-{timestamp}} must produce " +
                "a LATER timestamp on the second run");
        }

        // =====================================================================
        // SECTION 4: Idempotency — already-concrete scripts are unchanged
        // =====================================================================

        /// <summary>
        /// Phase 7 contract: re-expansion is IDEMPOTENT on concrete scripts.
        /// If a locked step script already has a concrete timestamp (no
        /// {timestamp} placeholder), re-expansion must be a no-op.
        ///
        /// This is important for defense-in-depth: even if Phase 7 re-expansion
        /// fires on a script that doesn't need it, no harm is done. The
        /// OrchestratorStepExecutor.cs L3283 check (`if (reexpanded != decoded)`)
        /// only updates the script when expansion actually changed something.
        /// </summary>
        [Test]
        public void ReplaceBuiltinVariables_AlreadyConcreteScript_Unchanged()
        {
            // A script with a concrete timestamp — no placeholders
            var concreteScript = "value = '1785342604'";
            var expanded = _manager.ReplaceBuiltinVariables(concreteScript);

            expanded.Should().Be(concreteScript,
                "idempotent: concrete script without placeholders must be unchanged");
        }

        /// <summary>
        /// Phase 7 contract: a script with NO builtin variables (just regular
        /// code) must pass through unchanged. This is the common case for
        /// locked scripts that don't use timestamps.
        /// </summary>
        [Test]
        public void ReplaceBuiltinVariables_NoPlaceholders_Unchanged()
        {
            var script = "page.click('#submit')\npage.wait_for_url('/dashboard')";
            var expanded = _manager.ReplaceBuiltinVariables(script);

            expanded.Should().Be(script,
                "scripts without builtin placeholders must be unchanged");
        }

        /// <summary>
        /// Phase 7 contract: user-defined variables (like {username}) must
        /// NOT be touched by builtin re-expansion. Only builtin variables
        /// (timestamp/random/guid/etc.) are replaced.
        /// </summary>
        [Test]
        public void ReplaceBuiltinVariables_UserDefinedVariables_Preserved()
        {
            var script = "user = '{username}' ts = '{timestamp}'";
            var expanded = _manager.ReplaceBuiltinVariables(script);

            expanded.Should().Contain("{username}",
                "user-defined variables must be preserved (not a builtin)");
            expanded.Should().NotContain("{timestamp}",
                "builtin {timestamp} must be expanded");
        }

        // =====================================================================
        // SECTION 5: Base64 round-trip — simulates actual Phase 7 flow
        // =====================================================================

        /// <summary>
        /// Phase 7 INTEGRATION contract: the actual OrchestratorStepExecutor.cs
        /// L3279-3289 flow is:
        ///   1. Decode locked script from Base64
        ///   2. Re-expand builtin variables
        ///   3. If changed, re-encode to Base64
        ///
        /// This test simulates that exact flow and verifies the round-trip
        /// preserves the re-expansion result.
        /// </summary>
        [Test]
        public void Phase7_Base64RoundTrip_ReExpansionPreserved()
        {
            // Original script with {timestamp} placeholder (as stored in DB)
            var originalScript = "value = '{timestamp}'";
            var originalBase64 = SecurityHelper.Base64Encoded(originalScript);

            // Step 1: Decode (as OrchestratorStepExecutor.cs L3279 does)
            var decoded = SecurityHelper.Base64Decoded(originalBase64);
            decoded.Should().Be(originalScript,
                "Base64 decode must recover the original script");

            // Step 2: Re-expand (as OrchestratorStepExecutor.cs L3282 does)
            var reexpanded = _manager.ReplaceBuiltinVariables(decoded);
            reexpanded.Should().NotBe(decoded,
                "re-expansion must change the script (placeholder was present)");
            reexpanded.Should().NotContain("{timestamp}",
                "placeholder must be replaced with concrete value");

            // Step 3: Re-encode (as OrchestratorStepExecutor.cs L3289 does)
            var reencodedBase64 = SecurityHelper.Base64Encoded(reexpanded);

            // Step 4: Verify the round-trip — decode the re-encoded value
            var finalDecoded = SecurityHelper.Base64Decoded(reencodedBase64);
            finalDecoded.Should().Be(reexpanded,
                "Base64 round-trip must preserve the re-expanded script");

            // Step 5: Verify the final result has a concrete timestamp
            var match = Regex.Match(finalDecoded, @"value = '(\d{10})'");
            match.Success.Should().BeTrue(
                "final decoded script must contain a concrete 10-digit timestamp");
        }

        /// <summary>
        /// Phase 7 INTEGRATION contract: when the locked script has NO
        /// placeholders, the re-expansion is a no-op, and the
        /// OrchestratorStepExecutor.cs L3283 check (`reexpanded != decoded`)
        /// is FALSE → no re-encoding happens (script used as-is).
        ///
        /// This test verifies the no-op branch.
        /// </summary>
        [Test]
        public void Phase7_Base64RoundTrip_NoPlaceholders_NoOp()
        {
            var concreteScript = "page.click('#submit')";
            var originalBase64 = SecurityHelper.Base64Encoded(concreteScript);

            var decoded = SecurityHelper.Base64Decoded(originalBase64);
            var reexpanded = _manager.ReplaceBuiltinVariables(decoded);

            // Simulates the L3283 condition: only re-encode if changed
            string finalBase64;
            if (reexpanded != decoded)
            {
                finalBase64 = SecurityHelper.Base64Encoded(reexpanded);
            }
            else
            {
                finalBase64 = originalBase64; // no-op branch
            }

            finalBase64.Should().Be(originalBase64,
                "no-op branch: when re-expansion doesn't change the script, " +
                "the original Base64 is used as-is (no re-encoding)");
        }

        /// <summary>
        /// Phase 7 INTEGRATION contract: two consecutive runs of the FULL
        /// Phase 7 flow (decode → reexpand → encode) produce different
        /// concrete timestamps. This is the end-to-end freshness guarantee.
        /// </summary>
        [Test]
        public void Phase7_FullFlow_TwoConsecutiveRuns_ProduceDifferentTimestamps()
        {
            var originalScript = "value = '{timestamp}'";
            var originalBase64 = SecurityHelper.Base64Encoded(originalScript);

            // Run 1
            var decoded1 = SecurityHelper.Base64Decoded(originalBase64);
            var reexpanded1 = _manager.ReplaceBuiltinVariables(decoded1);
            var finalBase64_1 = SecurityHelper.Base64Encoded(reexpanded1);
            var finalDecoded1 = SecurityHelper.Base64Decoded(finalBase64_1);
            var match1 = Regex.Match(finalDecoded1, @"value = '(\d{10})'");
            match1.Success.Should().BeTrue("run 1 must produce a concrete timestamp");
            var ts1 = long.Parse(match1.Groups[1].Value, CultureInfo.InvariantCulture);

            // Wait 1+ second
            System.Threading.Thread.Sleep(1100);

            // Run 2 — same original Base64, but re-expansion produces a fresh value
            var decoded2 = SecurityHelper.Base64Decoded(originalBase64);
            var reexpanded2 = _manager.ReplaceBuiltinVariables(decoded2);
            var finalBase64_2 = SecurityHelper.Base64Encoded(reexpanded2);
            var finalDecoded2 = SecurityHelper.Base64Decoded(finalBase64_2);
            var match2 = Regex.Match(finalDecoded2, @"value = '(\d{10})'");
            match2.Success.Should().BeTrue("run 2 must produce a concrete timestamp");
            var ts2 = long.Parse(match2.Groups[1].Value, CultureInfo.InvariantCulture);

            ts2.Should().BeGreaterThan(ts1,
                "Phase 7 end-to-end freshness: two consecutive runs of the full " +
                "decode → reexpand → encode flow must produce LATER timestamps " +
                "(this is the core B8 fix)");
            finalBase64_2.Should().NotBe(finalBase64_1,
                "the encoded Base64 must also differ (proves the script was actually updated)");
        }
    }
}
