using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using FluentAssertions;
using Newtonsoft.Json;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright.SmartHint
{
    /// <summary>
    /// Unit tests for SmartHintBLL pure logic (threshold decision + JSON parsing).
    /// Spec: ghost-intent-hint-and-smart-tips/spec.md §"Ghost Intent Hint".
    ///
    /// The threshold decision logic was extracted into BuildGhostHintFromMaps so
    /// it is testable without DB/mocks. The JSON helper BuildActionSummary is
    /// internal static for the same reason.
    ///
    /// Spec: unify-harness-update-flow-and-promote-intenthint Decision 4 —
    /// ParseIntentHintMap and DecodeTestStepComplete helpers were DELETED (legacy
    /// TSC intent_hint parsing removed). IntentHints DB column is the single
    /// source of truth; BuildIntentHintMapFromDbAsync reads it (covered by
    /// integration tests, not this pure-logic unit test file).
    ///
    /// Coverage:
    ///   - Threshold: 3+ failures with IntentHint -> showGhost=true
    ///   - Threshold: 2 failures (below) -> showGhost=false
    ///   - Threshold: 3 failures but step not in latestFailedSteps -> false
    ///   - Threshold: 3 failures but empty IntentHint -> false
    ///   - Multiple qualifying steps -> returns first ascending failed step
    ///   - ConsecutiveStepFailures = failureMap[stepNo].Count
    ///   - Null inputs -> showGhost=false
    ///   - BuildActionSummary: full, partial, empty, unparseable
    /// </summary>
    [TestFixture]
    public class SmartHintBLLTests
    {
        // ---- BuildGhostHintFromMaps: threshold decision logic ----

        [Test]
        public void BuildGhostHintFromMaps_AtThreshold_WithIntentHint_ShouldShowGhost()
        {
            /* Scenario: step 3 failed in 3 runs, latest run also failed step 3,
             * and step 3 has a non-empty IntentHint -> showGhost=true. */
            var failureMap = new Dictionary<int, HashSet<string>>
            {
                { 3, new HashSet<string> { "rg-1", "rg-2", "rg-3" } }
            };
            var intentHintMap = new Dictionary<int, string>
            {
                { 3, "{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Login\"}" }
            };
            var latestFailedSteps = new List<int> { 3 };

            var result = SmartHintBLL.BuildGhostHintFromMaps(failureMap, intentHintMap, latestFailedSteps);

            result.ShowGhost.Should().BeTrue("step 3 failed 3 times (>= threshold) with a non-empty IntentHint");
            result.FailedStepNo.Should().Be(3);
            result.ConsecutiveStepFailures.Should().Be(3);
            result.IntentHint.Should().NotBeNullOrEmpty();
            result.HumanMessage.Should().NotBeNullOrEmpty();
            result.ActionSummary.Should().StartWith("Attempting: click");
        }

        [Test]
        public void BuildGhostHintFromMaps_BelowThreshold_ShouldNotShowGhost()
        {
            /* Scenario: step 3 failed only 2 times (< threshold=3) -> no ghost. */
            var failureMap = new Dictionary<int, HashSet<string>>
            {
                { 3, new HashSet<string> { "rg-1", "rg-2" } }
            };
            var intentHintMap = new Dictionary<int, string>
            {
                { 3, "{\"action\":\"click\"}" }
            };
            var latestFailedSteps = new List<int> { 3 };

            var result = SmartHintBLL.BuildGhostHintFromMaps(failureMap, intentHintMap, latestFailedSteps);

            result.ShowGhost.Should().BeFalse("2 failures is below the threshold of 3");
        }

        [Test]
        public void BuildGhostHintFromMaps_AtThreshold_ButStepNotInLatestFailed_ShouldNotShowGhost()
        {
            /* Scenario: step 3 failed 3 times historically, but the latest run
             * failed step 5 (not 3) -> no ghost for step 3 (only surface for
             * currently-failed steps). */
            var failureMap = new Dictionary<int, HashSet<string>>
            {
                { 3, new HashSet<string> { "rg-1", "rg-2", "rg-3" } }
            };
            var intentHintMap = new Dictionary<int, string>
            {
                { 3, "{\"action\":\"click\"}" }
            };
            var latestFailedSteps = new List<int> { 5 }; // step 5 failed, not 3

            var result = SmartHintBLL.BuildGhostHintFromMaps(failureMap, intentHintMap, latestFailedSteps);

            result.ShowGhost.Should().BeFalse("ghost only surfaces for steps that failed in the latest run");
        }

        [Test]
        public void BuildGhostHintFromMaps_AtThreshold_ButEmptyIntentHint_ShouldNotShowGhost()
        {
            /* Scenario: step 3 failed 3 times, latest run failed step 3, but
             * step 3 has no IntentHint in TestStepComplete -> no ghost. */
            var failureMap = new Dictionary<int, HashSet<string>>
            {
                { 3, new HashSet<string> { "rg-1", "rg-2", "rg-3" } }
            };
            var intentHintMap = new Dictionary<int, string>(); // step 3 missing
            var latestFailedSteps = new List<int> { 3 };

            var result = SmartHintBLL.BuildGhostHintFromMaps(failureMap, intentHintMap, latestFailedSteps);

            result.ShowGhost.Should().BeFalse("empty IntentHint should not surface a ghost");
        }

        [Test]
        public void BuildGhostHintFromMaps_MultipleQualifyingSteps_ReturnsFirstAscending()
        {
            /* Scenario: steps 5 and 3 both failed 3+ times. latestFailedSteps is
             * ascending [3, 5]. The first qualifying step in ascending order is 3. */
            var failureMap = new Dictionary<int, HashSet<string>>
            {
                { 5, new HashSet<string> { "rg-1", "rg-2", "rg-3" } },
                { 3, new HashSet<string> { "rg-1", "rg-2", "rg-3" } }
            };
            var intentHintMap = new Dictionary<int, string>
            {
                { 3, "{\"action\":\"fill\"}" },
                { 5, "{\"action\":\"click\"}" }
            };
            var latestFailedSteps = new List<int> { 3, 5 };

            var result = SmartHintBLL.BuildGhostHintFromMaps(failureMap, intentHintMap, latestFailedSteps);

            result.ShowGhost.Should().BeTrue();
            result.FailedStepNo.Should().Be(3, "ascending order means step 3 is checked before step 5");
        }

        [Test]
        public void BuildGhostHintFromMaps_AboveThreshold_ConsecutiveCountReflectsActualFailures()
        {
            /* Scenario: step 2 failed in 5 runs (above threshold). The
             * ConsecutiveStepFailures field should report 5, not 3. */
            var failureMap = new Dictionary<int, HashSet<string>>
            {
                { 2, new HashSet<string> { "rg-1", "rg-2", "rg-3", "rg-4", "rg-5" } }
            };
            var intentHintMap = new Dictionary<int, string>
            {
                { 2, "{\"action\":\"click\"}" }
            };
            var latestFailedSteps = new List<int> { 2 };

            var result = SmartHintBLL.BuildGhostHintFromMaps(failureMap, intentHintMap, latestFailedSteps);

            result.ShowGhost.Should().BeTrue();
            result.ConsecutiveStepFailures.Should().Be(5, "should reflect actual count, not the threshold");
        }

        [Test]
        public void BuildGhostHintFromMaps_NullInputs_ShouldReturnEmpty()
        {
            SmartHintBLL.BuildGhostHintFromMaps(null, new Dictionary<int, string>(), new List<int>())
                .ShowGhost.Should().BeFalse("null failureMap should not throw");
            SmartHintBLL.BuildGhostHintFromMaps(new Dictionary<int, HashSet<string>>(), null, new List<int>())
                .ShowGhost.Should().BeFalse("null intentHintMap should not throw");
            SmartHintBLL.BuildGhostHintFromMaps(new Dictionary<int, HashSet<string>>(), new Dictionary<int, string>(), null)
                .ShowGhost.Should().BeFalse("null latestFailedSteps should not throw");
        }

        [Test]
        public void BuildGhostHintFromMaps_EmptyInputs_ShouldReturnEmpty()
        {
            var result = SmartHintBLL.BuildGhostHintFromMaps(
                new Dictionary<int, HashSet<string>>(),
                new Dictionary<int, string>(),
                new List<int>());

            result.ShowGhost.Should().BeFalse("no failures -> no ghost");
        }

        // ---- BuildActionSummary: summary building ----

        [Test]
        public void BuildActionSummary_FullHint_ShouldIncludeAllFields()
        {
            var hint = "{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Login\",\"context\":\"page\"}";

            var summary = SmartHintBLL.BuildActionSummary(hint);

            summary.Should().Be("Attempting: click button Login in page context");
        }

        [Test]
        public void BuildActionSummary_PartialHint_ShouldSkipEmptyFields()
        {
            var hint = "{\"action\":\"fill\",\"target_type\":\"input\"}";

            var summary = SmartHintBLL.BuildActionSummary(hint);

            summary.Should().Be("Attempting: fill input", "label and context are empty so they are skipped");
        }

        [Test]
        public void BuildActionSummary_EmptyOrNull_ShouldReturnEmpty()
        {
            SmartHintBLL.BuildActionSummary(null).Should().BeEmpty();
            SmartHintBLL.BuildActionSummary("").Should().BeEmpty();
            SmartHintBLL.BuildActionSummary("   ").Should().BeEmpty();
        }

        [Test]
        public void BuildActionSummary_InvalidJson_ShouldReturnFallbackMessage()
        {
            var summary = SmartHintBLL.BuildActionSummary("not json {{{");
            summary.Should().Be("Attempting: (unparseable intent)");
        }
    }
}
