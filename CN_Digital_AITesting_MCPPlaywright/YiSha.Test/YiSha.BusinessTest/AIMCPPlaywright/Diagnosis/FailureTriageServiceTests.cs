using System;
using System.Collections.Generic;
using System.Text;
using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Diagnosis;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright.Diagnosis
{
    /// <summary>
    /// Spec: harness-generic-hardening-and-diagnostic-skills (P2 — skill
    /// auto-trigger, execution stage).
    ///
    /// Unit tests for the decode-first triage core (skill
    /// batch-run-failure-triage, auto-invoked by FailureAnalysisBLL for every
    /// failed case and by DiagnosticWorker when the closed-loop flag is on).
    ///
    /// Row formats verified against production DB (2026-09-03):
    ///   - TestSteps  : "2. fill 'Volume' input with value 'x'"
    ///   - ActualResult: base64 JSON {status, error, intent_hint{label,value,...}}
    ///
    /// The pure core Triage(rows, intentHintsJson) needs no DB. DB wrapper
    /// (TriageAsync) follows the same source-contract style as
    /// DiagnosticWorkerTests (worker news up BLLs, not injected).
    /// </summary>
    [TestFixture]
    public class FailureTriageServiceTests
    {
        // ── helpers ─────────────────────────────────────────────────────

        private static string EncodeActual(object payload)
        {
            return Convert.ToBase64String(
                Encoding.UTF8.GetBytes(JsonConvert.SerializeObject(payload)));
        }

        private static TestCaseRunResultEntity MakeRow(
            long id,
            string testSteps,
            string actualResult,
            string testScript = null)
        {
            return new TestCaseRunResultEntity
            {
                Id = id,
                TestSteps = testSteps,
                ActualResult = actualResult,
                TestScript = testScript,
            };
        }

        private static string MakeHints(params (int stepNo, string label)[] hints)
        {
            var arr = new JArray();
            foreach (var (stepNo, label) in hints)
            {
                arr.Add(new JObject
                {
                    ["StepNo"] = stepNo,
                    ["Action"] = "fill",
                    ["Target"] = new JObject { ["label"] = label },
                });
            }
            return arr.ToString();
        }

        // ── happy-path decode of the production format ──────────────────

        [Test]
        public void Triage_ProductionFormat_ExtractsStepActionAndError()
        {
            // Real DealForce row shape: TestSteps carries the step text,
            // ActualResult is base64 JSON with error + intent_hint.
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "1. navigate 'menu' menu_item", EncodeActual(
                    new { status = "passed", navigated = true })),
                MakeRow(2, "2. fill 'Volume' input with value 'AutoTest-1788386957'", EncodeActual(
                    new
                    {
                        status = "failed",
                        error = "Input 'Volume' not found",
                        intent_hint = new
                        {
                            context = "form",
                            action = "fill",
                            target_type = "input",
                            label = "Volume",
                            value = "AutoTest-1788386957",
                        },
                    })),
            };

            var report = FailureTriageService.Triage(rows, null);

            report.DecodeOk.Should().BeTrue();
            report.FailedStepNo.Should().Be(2);
            report.ActionText.Should().Contain("fill 'Volume' input with value");
            report.FailureExcerpt.Should().Be("Input 'Volume' not found");
            report.LabelMismatch.Should().BeFalse();
            report.Category.Should().Be("element_not_found");
            report.IntentHint.Should().NotBeNull();
            // form-context element-not-found → form-open hypothesis present
            report.RootCauseHypotheses.Should().Contain(
                h => h.Contains("form-open"));
        }

        [Test]
        public void Triage_PassingRowsOnly_NoFailureFound()
        {
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "1. navigate 'menu' menu_item", EncodeActual(
                    new { status = "passed" })),
            };

            var report = FailureTriageService.Triage(rows, null);

            report.RootCauseHypotheses.Should().Contain(
                h => h.Contains("No RunResult row with a failure message"));
        }

        // ── label mismatch (the DealForce 9/3 incident replay) ──────────

        [Test]
        public void Triage_HintLabelIsFillValue_DetectsExtractionBug()
        {
            // Incident signature: the runtime hint label is the fill VALUE
            // ("John Doe") instead of the field label ("Name").
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "2. fill 'Name' input with value 'John Doe'", EncodeActual(
                    new
                    {
                        status = "failed",
                        error = "Input 'John Doe' not found (timeout after 60s)",
                        intent_hint = new
                        {
                            context = "form",
                            action = "fill",
                            label = "John Doe",
                            value = "John Doe",
                        },
                    })),
            };

            var report = FailureTriageService.Triage(rows, null);

            report.LabelMismatch.Should().BeTrue();
            report.Category.Should().Be("label_mismatch");
            report.RootCauseHypotheses[0].Should().Contain("Label extraction bug");
            report.RootCauseHypotheses[0].Should().Contain("John Doe");
        }

        [Test]
        public void Triage_HintLabelMatchesActionLabel_NoMismatch()
        {
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "2. fill 'Volume' input with value 'abc'", EncodeActual(
                    new
                    {
                        status = "failed",
                        error = "element not found",
                        intent_hint = new { context = "form", label = "Volume", value = "abc" },
                    })),
            };

            var report = FailureTriageService.Triage(rows, null);

            report.LabelMismatch.Should().BeFalse();
            report.Category.Should().Be("element_not_found");
        }

        [Test]
        public void Triage_HarnessFillFormat_ExtractsLabelFromTail()
        {
            // Harness action format: value quoted first, label last.
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "3. Fill 'John Doe' into the input field with label or placeholder 'Name'", EncodeActual(
                    new
                    {
                        status = "failed",
                        error = "input not found",
                        intent_hint = new { label = "Name", value = "John Doe" },
                    })),
            };

            var report = FailureTriageService.Triage(rows, null);

            report.LabelMismatch.Should().BeFalse();
        }

        // ── timeout is a symptom, not the root cause ────────────────────

        [Test]
        public void Triage_Timeout_CategoryIsTimeoutWithSymptomWarning()
        {
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "3. click 'Confirm & Continue →' button", EncodeActual(
                    new { status = "failed", error = "step timed out after 60000ms" })),
            };

            var report = FailureTriageService.Triage(rows, null);

            report.Category.Should().Be("timeout");
            report.RootCauseHypotheses.Should().Contain(
                h => h.Contains("SYMPTOM"));
        }

        // ── missing intent hint (harness gap) ───────────────────────────

        [Test]
        public void Triage_NoHintAnywhere_FlagsHarnessGap()
        {
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "3. fill 'Name' input with value 'x'", EncodeActual(
                    new { status = "failed", error = "element not found" })),
            };

            var report = FailureTriageService.Triage(rows, null);

            report.HintMissing.Should().BeTrue();
            report.IntentHint.Should().BeNull();
            report.RootCauseHypotheses.Should().Contain(
                h => h.Contains("no IntentHint"));
        }

        // ── legacy / robustness ─────────────────────────────────────────

        [Test]
        public void Triage_LegacyPlainTextFailure_StillTriages()
        {
            // Old rows may carry plain text (not base64 JSON) failures.
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "2. click 'Save' button", "Error: button 'Save' not found"),
            };

            var report = FailureTriageService.Triage(rows, null);

            report.DecodeOk.Should().BeTrue();
            report.FailedStepNo.Should().Be(2);
            report.ActionText.Should().Contain("click 'Save' button");
            report.Category.Should().Be("element_not_found");
        }

        [Test]
        public void Triage_EmptyInputs_NoCrash()
        {
            var report = FailureTriageService.Triage(null, null);
            report.DecodeOk.Should().BeFalse();
            report.ActionText.Should().BeEmpty();
            report.RootCauseHypotheses.Should().NotBeEmpty();
        }

        [Test]
        public void Triage_CorruptBase64Actual_FallsBackGracefully()
        {
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "1. click 'Save'", "!!!not-base64-nor-json!!!"),
            };

            var report = FailureTriageService.Triage(rows, null);

            // Corrupt payload without failure markers → no failing row found.
            report.RootCauseHypotheses.Should().NotBeEmpty();
        }

        [Test]
        public void Triage_DbHintSuppliesRecordedLocator_EvidenceExposed()
        {
            string hints = new JArray
            {
                new JObject
                {
                    ["StepNo"] = 1,
                    ["Action"] = "click",
                    ["Target"] = new JObject
                    {
                        ["label"] = "Save",
                        ["recorded_locator"] = "button[data-testid='save']",
                        ["container_anchor"] = "#modal-root",
                    },
                },
            }.ToString();
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "1. click 'Save' button", EncodeActual(
                    new { status = "failed", error = "element not found" })),
            };

            var report = FailureTriageService.Triage(rows, hints);

            report.RootCauseHypotheses.Should().Contain(
                h => h.Contains("recorded_locator"));
            var hint = JObject.FromObject(report.IntentHint);
            hint["recorded_locator"].Value<string>()
                .Should().Be("button[data-testid='save']");
        }

        [Test]
        public void Triage_DbHintNumberingDrift_DoesNotFalsePositiveMismatch()
        {
            // DB IntentHints step numbering can drift from execution rows
            // (harness step 2 = form-open click; execution step 2 = fill).
            // The label cross-check must use ONLY the embedded runtime hint,
            // so a drifting DB hint can never fabricate a label_mismatch.
            string hints = MakeHints((2, "+ New Reference"));
            var rows = new List<TestCaseRunResultEntity>
            {
                MakeRow(1, "2. fill 'Volume' input with value 'x'", EncodeActual(
                    new
                    {
                        status = "failed",
                        error = "Input 'Volume' not found",
                        intent_hint = new { label = "Volume", value = "x" },
                    })),
            };

            var report = FailureTriageService.Triage(rows, hints);

            report.LabelMismatch.Should().BeFalse();
        }

        // ── source contract: DiagnosticWorker embeds the triage ─────────

        [Test]
        public void BuildDiagnosticReportJson_EmbedsTriageField()
        {
            var caseRow = new TestCaseRunHistoryEntity
            {
                RunGuid = "rg-t", TestCaseId = 1, SuiteId = 1,
            };
            var triage = new FailureTriageReport
            {
                DecodeOk = true,
                Category = "label_mismatch",
                FailedStepNo = 2,
                LabelMismatch = true,
            };

            string json = YiSha.Business.AutoJob.AIMCPPlaywright.DiagnosticWorker
                .BuildDiagnosticReportJson(null, caseRow, triage);

            var jobj = JObject.Parse(json);
            jobj["triage"]["category"].Value<string>().Should().Be("label_mismatch");
            jobj["triage"]["failed_step_no"].Value<int>().Should().Be(2);
            jobj["triage"]["label_mismatch"].Value<bool>().Should().BeTrue();
        }

        [Test]
        public void BuildDiagnosticReportJson_NullTriage_OmitsFieldGracefully()
        {
            var caseRow = new TestCaseRunHistoryEntity
            {
                RunGuid = "rg-t2", TestCaseId = 1, SuiteId = 1,
            };

            string json = YiSha.Business.AutoJob.AIMCPPlaywright.DiagnosticWorker
                .BuildDiagnosticReportJson(null, caseRow);

            var jobj = JObject.Parse(json);
            // Null triage serializes as null — legacy shape stays parseable.
            (jobj["triage"]?.Type ?? JTokenType.Null).Should().Be(JTokenType.Null);
        }
    }
}
