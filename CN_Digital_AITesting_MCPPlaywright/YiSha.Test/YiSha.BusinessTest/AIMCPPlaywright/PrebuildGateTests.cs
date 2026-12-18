using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-PrebuildGate (2026-08-30): import_prebuild TSC must gate execution.
    ///
    /// Context:
    ///   OrchestratorEngine gated needsStandardization on runMode=="start"
    ///   only, so standard-mode batch runs executed import_prebuild TSC
    ///   as-is. Evidence (2026-08-30 15:03 batch): 3/10 boundary cases ran
    ///   with source="import_prebuild" steps — natural-language actions +
    ///   degenerate intent_hints ({"action":"click"} on a Fill step) → LLM
    ///   fallback clicked with no target → SELECT_NO_EFFECT.
    ///
    /// Fix:
    ///   needsStandardization = runMode == "start"
    ///       || IsTscPrebuildPlaceholder(tc.TestStepComplete);
    ///
    ///   A prebuild placeholder is re-standardized via harness delegation
    ///   (Task 15.2) regardless of run mode; on harness failure the case
    ///   aborts with harness_not_run instead of executing garbage hints.
    ///
    /// These tests pin the gate predicate: what TSC payload counts as a
    /// prebuild placeholder (the exact marker written by case_importer.py
    /// Task 2.1: {"steps": [...], "source": "import_prebuild"}).
    /// </summary>
    [TestFixture]
    public class PrebuildGateTests
    {
        private static string B64(string json) =>
            SecurityHelper.Base64Encoded(json);

        [Test]
        public void ImportPrebuildMarker_Base64Encoded_IsDetected()
        {
            var payload = "{\"steps\":[{\"step_no\":1,\"action\":\"Fill 'Search' with boundary value\"}],\"source\":\"import_prebuild\"}";
            OrchestratorEngine.IsTscPrebuildPlaceholder(B64(payload)).Should().BeTrue(
                "case_importer writes this exact marker and the gate must catch it");
        }

        [Test]
        public void ImportPrebuildMarker_PlainJson_IsDetected()
        {
            var payload = "{\"steps\":[],\"source\":\"import_prebuild\"}";
            OrchestratorEngine.IsTscPrebuildPlaceholder(payload).Should().BeTrue(
                "plain (non-base64) JSON with the marker must also be caught");
        }

        [Test]
        public void HarnessStandardizeSource_IsNotPlaceholder()
        {
            var payload = "{\"steps\":[{\"step_no\":1,\"action\":\"fill 'Search' input with value 'x'\"}],\"source\":\"harness_standardize\"}";
            OrchestratorEngine.IsTscPrebuildPlaceholder(B64(payload)).Should().BeFalse(
                "harness-standardized TSC must execute without re-standardization");
        }

        [Test]
        public void MissingSourceField_IsNotPlaceholder()
        {
            var payload = "{\"steps\":[{\"step_no\":1,\"action\":\"Click 'Save'\"}]}";
            OrchestratorEngine.IsTscPrebuildPlaceholder(B64(payload)).Should().BeFalse(
                "legacy TSC without a source field is not an import placeholder");
        }

        [Test]
        public void NullOrEmpty_IsNotPlaceholder()
        {
            OrchestratorEngine.IsTscPrebuildPlaceholder(null).Should().BeFalse();
            OrchestratorEngine.IsTscPrebuildPlaceholder(string.Empty).Should().BeFalse();
        }

        [Test]
        public void GarbageString_IsNotPlaceholder_DoesNotThrow()
        {
            var act = () => OrchestratorEngine.IsTscPrebuildPlaceholder("<<<not json>>>");
            act.Should().NotThrow("a corrupt TSC must not crash the gate");
            OrchestratorEngine.IsTscPrebuildPlaceholder("<<<not json>>>").Should().BeFalse();
        }

        [Test]
        public void StepsArrayPayload_FromTodayBatch_IsDetected()
        {
            // Exact shape of the failing 2026-08-30 cases (#2/#5/#8)
            var payload = new StringBuilder();
            payload.Append("{\"steps\":[");
            payload.Append("{\"step_no\":1,\"action\":\"Select 'Testing Coworker' in project navigator\"},");
            payload.Append("{\"step_no\":2,\"action\":\"Click 'Capability Insights' menu item\"},");
            payload.Append("{\"step_no\":3,\"action\":\"Fill 'Search action / selector / target' with boundary value: month 13\"},");
            payload.Append("{\"step_no\":4,\"action\":\"Verify search results are filtered\"},");
            payload.Append("{\"step_no\":5,\"action\":\"Click 'Clear' button\"}");
            payload.Append("],\"source\":\"import_prebuild\"}");

            OrchestratorEngine.IsTscPrebuildPlaceholder(B64(payload.ToString())).Should().BeTrue(
                "the exact TSC shape from the failing batch must trigger the gate");
        }
    }

    /// <summary>
    /// P-Fix-EmptyTscStandardModeGate (2026-09-25): an EMPTY TSC must gate
    /// execution in EVERY run mode, mirroring the prebuild gate above.
    ///
    /// Context:
    ///   needsStandardization was gated on runMode=="start" or prebuild
    ///   placeholder only. Standard/lock mode batch runs with EMPTY
    ///   TestStepComplete fell straight through to CaseExecutionOrchestrator's
    ///   "not standardized JSON" early-fail without harness delegation.
    ///   Evidence: batch 8b1c117c — 17 cases (15 standard + 2 lock) all with
    ///   TSC=EMPTY + IntentHintObtainedAt=NULL, while the 40 lock control
    ///   cases with non-empty TSC all executed.
    ///
    /// Fix:
    ///   ComputeNeedsStandardization(runMode, tsc) = runMode=="start"
    ///       || IsTscPrebuildPlaceholder(tsc)
    ///       || string.IsNullOrWhiteSpace(tsc);
    ///
    ///   Empty-TSC cases route into Task 15.2 harness delegation; on harness
    ///   failure they abort with harness_not_run (honest error) instead of
    ///   "not standardized JSON".
    /// </summary>
    [TestFixture]
    public class EmptyTscStandardModeGateTests
    {
        private static string B64(string json) =>
            SecurityHelper.Base64Encoded(json);

        private static string StdJson(int steps) =>
            "{\"steps\":[" + string.Join(",",
                Enumerable.Range(1, steps).Select(i =>
                    $"{{\"step_no\":{i},\"action\":\"click 'Save'\"}}")) + "]}";

        [Test]
        public void StandardMode_EmptyTsc_NeedsStandardization()
        {
            OrchestratorEngine.ComputeNeedsStandardization("standard", string.Empty)
                .Should().BeTrue("empty TSC in standard mode previously caused " +
                    "'not standardized JSON' early-fail (batch 8b1c117c M family)");
        }

        [Test]
        public void StandardMode_NullTsc_NeedsStandardization()
        {
            OrchestratorEngine.ComputeNeedsStandardization("standard", null)
                .Should().BeTrue("NULL TSC is the exact DB state of the 17 M-family cases");
        }

        [Test]
        public void StandardMode_WhitespaceTsc_NeedsStandardization()
        {
            OrchestratorEngine.ComputeNeedsStandardization("standard", "   ")
                .Should().BeTrue("whitespace-only TSC decodes to empty and must match " +
                    "CheckTestStepCompleteIsStandardized's Trim semantics");
        }

        [Test]
        public void LockMode_EmptyTsc_NeedsStandardization()
        {
            OrchestratorEngine.ComputeNeedsStandardization("lock", string.Empty)
                .Should().BeTrue("the 2 lock-mode M-family cases must also be gated");
        }

        [Test]
        public void StartMode_AnyTsc_NeedsStandardization()
        {
            OrchestratorEngine.ComputeNeedsStandardization("start", string.Empty)
                .Should().BeTrue();
            OrchestratorEngine.ComputeNeedsStandardization("start", B64(StdJson(3)))
                .Should().BeTrue("Run From Start always re-standardizes");
        }

        [Test]
        public void StandardMode_PrebuildPlaceholder_NeedsStandardization()
        {
            var payload = "{\"steps\":[],\"source\":\"import_prebuild\"}";
            OrchestratorEngine.ComputeNeedsStandardization("standard", B64(payload))
                .Should().BeTrue("prebuild gate behavior must be preserved");
        }

        [Test]
        public void StandardMode_StandardizedTsc_DoesNotNeedStandardization()
        {
            OrchestratorEngine.ComputeNeedsStandardization("standard", B64(StdJson(5)))
                .Should().BeFalse("fresh standardized cases must keep the Task 8 " +
                    "skip-LLM fast path (zero behavior change)");
        }

        [Test]
        public void LockMode_StandardizedTsc_DoesNotNeedStandardization()
        {
            OrchestratorEngine.ComputeNeedsStandardization("lock", B64(StdJson(5)))
                .Should().BeFalse("lock control cases (40/40 non-empty TSC in batch " +
                    "8b1c117c) must keep executing without re-standardization");
        }
    }
}
