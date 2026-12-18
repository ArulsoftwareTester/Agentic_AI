using System;
using System.Collections.Generic;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// spec: restore-llm-fallback-with-throttling-and-incremental-harness Task 9
    ///
    /// Unit tests for suite-level harness stage selection strategies.
    /// Covers SubTask 9.4 (suite filtering) and SubTask 9.5 (4 stage
    /// selection strategies).
    ///
    /// These tests target the PURE static methods (BuildSuiteCliArgs,
    /// BuildCaseCliArgs, BuildStageCliArgs, BuildReProbeCliArgs) which
    /// have no side effects and do NOT start subprocesses — they only
    /// construct CLI argument strings. This makes them safe to unit test
    /// without DB or Python environment.
    ///
    /// The 4 strategies (per spec "suite 级 harness 的 stage 选择策略"):
    ///   1. "harness_suite" (default): --batch <ids> → standardize + resolver
    ///   2. "reprobe_source": source_probe + runtime_census + standardize + resolver
    ///      (TWO sequential commands: project-level stages then case-level)
    ///   3. "reprecheck": --batch <ids> --include-precheck → standardize + resolver + precheck
    ///   4. "full_reharness": --full → all 8 stages (DANGEROUS — regenerates cases)
    /// </summary>
    [TestFixture]
    public class HarnessSuiteBLLTests
    {
        // ── BuildSuiteCliArgs — 4 strategies (SubTask 9.5) ──────────────────

        /// <summary>
        /// Strategy "harness_suite" (default) should produce a single command
        /// with --batch <ids> (case-level mode, skips all 8 STAGE_ORDER +
        /// case_generator, runs standardize + resolver).
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_HarnessSuite_ReturnsSingleBatchCommand()
        {
            var result = HarnessBLL.BuildSuiteCliArgs(
                "harness_suite", "testing_coworker", new long[] { 101, 102, 103 });

            result.Should().HaveCount(1, "harness_suite produces a single command");
            result[0].Should().Contain("--project testing_coworker");
            result[0].Should().Contain("--batch 101,102,103");
            result[0].Should().NotContain("--full", "harness_suite must NOT regenerate cases");
            result[0].Should().NotContain("--include-precheck", "harness_suite does not run precheck");
            result[0].Should().NotContain("--from-stage", "harness_suite does not run project-level stages");
        }

        /// <summary>
        /// Strategy null should default to "harness_suite" (per spec: "默认" = default).
        /// Note: empty string and whitespace do NOT default — they throw
        /// ArgumentException. The caller (StartSuitePipeline) is responsible
        /// for normalizing empty/whitespace to "harness_suite" via
        /// string.IsNullOrWhiteSpace before calling BuildSuiteCliArgs.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_NullStrategy_DefaultsToHarnessSuite()
        {
            var caseIds = new long[] { 1, 2 };
            var resultNull = HarnessBLL.BuildSuiteCliArgs(null, "myproj", caseIds);

            resultNull.Should().HaveCount(1);
            resultNull[0].Should().Contain("--batch 1,2");
            resultNull[0].Should().NotContain("--full");
        }

        /// <summary>
        /// Empty string and whitespace strategy should throw ArgumentException
        /// (only null defaults to "harness_suite"). The caller
        /// (StartSuitePipeline) normalizes empty/whitespace before calling.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_EmptyOrWhitespaceStrategy_ThrowsArgumentException()
        {
            var caseIds = new long[] { 1, 2 };

            Action actEmpty = () => HarnessBLL.BuildSuiteCliArgs("", "myproj", caseIds);
            actEmpty.Should().Throw<ArgumentException>()
                .WithMessage("*Unknown strategy*");

            Action actWhitespace = () => HarnessBLL.BuildSuiteCliArgs("   ", "myproj", caseIds);
            actWhitespace.Should().Throw<ArgumentException>()
                .WithMessage("*Unknown strategy*");
        }

        /// <summary>
        /// Strategy "reprobe_source" should produce TWO commands:
        ///   1. Project-level stages: source_probe + runtime_census
        ///      (--from-stage source_probe + --skip for stages 3-8)
        ///   2. Case-level stages: --batch <ids> (standardize + resolver)
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_ReprobeSource_ReturnsTwoChainedCommands()
        {
            var result = HarnessBLL.BuildSuiteCliArgs(
                "reprobe_source", "flow", new long[] { 10, 20 });

            result.Should().HaveCount(2, "reprobe_source produces TWO chained commands");

            // Command 1: project-level stages (source_probe + runtime_census).
            result[0].Should().Contain("--project flow");
            result[0].Should().Contain("--from-stage source_probe");
            // Must skip stages 3-8 (semantic_builder through import_postprocess).
            result[0].Should().Contain("--skip semantic_builder");
            result[0].Should().Contain("--skip semantic_finalize");
            result[0].Should().Contain("--skip case_generator");
            result[0].Should().Contain("--skip validation");
            result[0].Should().Contain("--skip precheck");
            result[0].Should().Contain("--skip import_postprocess");
            // Command 1 must NOT contain case-level args.
            result[0].Should().NotContain("--batch");

            // Command 2: case-level stages (standardize + resolver).
            result[1].Should().Contain("--project flow");
            result[1].Should().Contain("--batch 10,20");
            // Command 2 must NOT contain project-level stage args.
            result[1].Should().NotContain("--from-stage");
            result[1].Should().NotContain("--skip");
        }

        /// <summary>
        /// Strategy "reprecheck" should produce a single command with
        /// --batch <ids> --include-precheck (standardize + resolver + precheck).
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_Reprecheck_ReturnsBatchWithPrecheck()
        {
            var result = HarnessBLL.BuildSuiteCliArgs(
                "reprecheck", "ups", new long[] { 5 });

            result.Should().HaveCount(1, "reprecheck produces a single command");
            result[0].Should().Contain("--project ups");
            result[0].Should().Contain("--batch 5");
            result[0].Should().Contain("--include-precheck");
            result[0].Should().NotContain("--full");
            result[0].Should().NotContain("--from-stage");
        }

        /// <summary>
        /// Strategy "full_reharness" should produce a single command with
        /// --full (all 8 stages, DANGEROUS — regenerates cases).
        /// Per spec: "慎用" (use with caution).
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_FullReharness_ReturnsFullCommand()
        {
            var result = HarnessBLL.BuildSuiteCliArgs(
                "full_reharness", "oneforma", new long[] { 1, 2, 3 });

            result.Should().HaveCount(1, "full_reharness produces a single command");
            result[0].Should().Contain("--project oneforma");
            result[0].Should().Contain("--full");
            // full_reharness does NOT use --batch (runs all 8 stages for the project).
            result[0].Should().NotContain("--batch");
        }

        /// <summary>
        /// "full_reharness" should work even with empty case IDs (because it
        /// runs the full pipeline at project level, not case level).
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_FullReharness_WorksEvenWithEmptyCaseIds()
        {
            var resultEmpty = HarnessBLL.BuildSuiteCliArgs(
                "full_reharness", "oneforma", new long[] { });
            var resultNull = HarnessBLL.BuildSuiteCliArgs(
                "full_reharness", "oneforma", null);

            resultEmpty.Should().HaveCount(1);
            resultEmpty[0].Should().Contain("--full");

            resultNull.Should().HaveCount(1);
            resultNull[0].Should().Contain("--full");
        }

        // ── BuildSuiteCliArgs — strategy case insensitivity ─────────────────

        /// <summary>
        /// Strategy names should be case-insensitive (e.g., "HARNESS_SUITE"
        /// and "harness_suite" are equivalent).
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_StrategyIsCaseInsensitive()
        {
            var caseIds = new long[] { 1 };
            var upper = HarnessBLL.BuildSuiteCliArgs("HARNESS_SUITE", "proj", caseIds);
            var mixed = HarnessBLL.BuildSuiteCliArgs("Harness_Suite", "proj", caseIds);

            upper[0].Should().Be(mixed[0]);
            upper[0].Should().Contain("--batch 1");
        }

        // ── BuildSuiteCliArgs — argument validation ─────────────────────────

        /// <summary>
        /// Empty projectSlug should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_EmptyProjectSlug_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildSuiteCliArgs(
                "harness_suite", "", new long[] { 1 });
            act.Should().Throw<ArgumentException>()
                .WithMessage("*projectSlug*");
        }

        /// <summary>
        /// Null projectSlug should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_NullProjectSlug_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildSuiteCliArgs(
                "harness_suite", null, new long[] { 1 });
            act.Should().Throw<ArgumentException>()
                .WithMessage("*projectSlug*");
        }

        /// <summary>
        /// "harness_suite" strategy with empty case IDs should throw
        /// ArgumentException (requires at least one caseId).
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_HarnessSuiteWithEmptyCaseIds_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildSuiteCliArgs(
                "harness_suite", "proj", new long[] { });
            act.Should().Throw<ArgumentException>()
                .WithMessage("*harness_suite*caseId*");
        }

        /// <summary>
        /// "harness_suite" strategy with null case IDs should throw
        /// ArgumentException.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_HarnessSuiteWithNullCaseIds_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildSuiteCliArgs(
                "harness_suite", "proj", null);
            act.Should().Throw<ArgumentException>()
                .WithMessage("*harness_suite*caseId*");
        }

        /// <summary>
        /// "reprobe_source" strategy with empty case IDs should throw
        /// ArgumentException.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_ReprobeSourceWithEmptyCaseIds_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildSuiteCliArgs(
                "reprobe_source", "proj", new long[] { });
            act.Should().Throw<ArgumentException>()
                .WithMessage("*reprobe_source*caseId*");
        }

        /// <summary>
        /// "reprecheck" strategy with empty case IDs should throw
        /// ArgumentException.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_ReprecheckWithEmptyCaseIds_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildSuiteCliArgs(
                "reprecheck", "proj", new long[] { });
            act.Should().Throw<ArgumentException>()
                .WithMessage("*reprecheck*caseId*");
        }

        /// <summary>
        /// Unknown strategy should throw ArgumentException with a message
        /// listing the valid strategies.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_UnknownStrategy_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildSuiteCliArgs(
                "bogus_strategy", "proj", new long[] { 1 });
            act.Should().Throw<ArgumentException>()
                .WithMessage("*Unknown strategy*")
                .And.Message.Should().Contain("harness_suite")
                .And.Contain("reprobe_source")
                .And.Contain("reprecheck")
                .And.Contain("full_reharness");
        }

        // ── BuildCaseCliArgs (single-case harness) ──────────────────────────

        /// <summary>
        /// BuildCaseCliArgs with null/empty stages should produce default
        /// args (standardize + resolver, no --stage flag).
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_NullStages_ProducesDefaultArgs()
        {
            var result = HarnessBLL.BuildCaseCliArgs("proj", 42, null);
            result.Should().Contain("--project proj");
            result.Should().Contain("--case-id 42");
            result.Should().NotContain("--stage");
        }

        /// <summary>
        /// BuildCaseCliArgs with "standardize" stage should include --stage standardize.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_StandardizeStage_IncludesStageFlag()
        {
            var result = HarnessBLL.BuildCaseCliArgs("proj", 42, "standardize");
            result.Should().Contain("--case-id 42");
            result.Should().Contain("--stage standardize");
        }

        /// <summary>
        /// BuildCaseCliArgs with "standardize,resolver" stages should include
        /// --stage standardize,resolver.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_MultipleStages_IncludesCommaSeparatedStage()
        {
            var result = HarnessBLL.BuildCaseCliArgs("proj", 42, "standardize,resolver");
            result.Should().Contain("--stage standardize,resolver");
        }

        /// <summary>
        /// BuildCaseCliArgs with invalid stage should throw ArgumentException.
        /// Only case-level sub-stages are valid (standardize / resolver /
        /// scenario_coverage_check / quality_gate / precheck).
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_InvalidStage_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildCaseCliArgs("proj", 42, "source_probe");
            act.Should().Throw<ArgumentException>()
                .WithMessage("*Invalid stage*source_probe*");
        }

        // ── P0-1/P0-2 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec) ──

        /// <summary>
        /// P0-2: BuildCaseCliArgs with "scenario_coverage_check" stage should
        /// include --stage scenario_coverage_check.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_ScenarioCoverageCheckStage_IncludesStageFlag()
        {
            var result = HarnessBLL.BuildCaseCliArgs("proj", 42, "scenario_coverage_check");
            result.Should().Contain("--case-id 42");
            result.Should().Contain("--stage scenario_coverage_check");
        }

        /// <summary>
        /// P0-1: BuildCaseCliArgs with "quality_gate" stage should include
        /// --stage quality_gate.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_QualityGateStage_IncludesStageFlag()
        {
            var result = HarnessBLL.BuildCaseCliArgs("proj", 42, "quality_gate");
            result.Should().Contain("--case-id 42");
            result.Should().Contain("--stage quality_gate");
        }

        /// <summary>
        /// P0-2: BuildCaseCliArgs with "precheck" stage should map to the
        /// --include-precheck flag (precheck is NOT a --stage value).
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_PrecheckStage_MapsToIncludePrecheckFlag()
        {
            var result = HarnessBLL.BuildCaseCliArgs("proj", 42, "precheck");
            result.Should().Contain("--case-id 42");
            result.Should().Contain("--include-precheck");
            result.Should().NotContain("--stage precheck");
            result.Should().NotContain("--stage");
        }

        /// <summary>
        /// P0-2: BuildCaseCliArgs with mixed stages "standardize,precheck"
        /// should produce both --stage standardize and --include-precheck.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_MixedStagesWithPrecheck_ProducesStageAndFlag()
        {
            var result = HarnessBLL.BuildCaseCliArgs("proj", 42, "standardize,precheck");
            result.Should().Contain("--stage standardize");
            result.Should().Contain("--include-precheck");
            result.Should().NotContain("precheck,");
        }

        /// <summary>
        /// P0-2: BuildCaseCliArgs with the full re-harness chain
        /// "standardize,resolver,scenario_coverage_check,quality_gate,precheck"
        /// should produce the full --stage list + --include-precheck.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_FullChainWithPrecheck_ProducesFullArgs()
        {
            var result = HarnessBLL.BuildCaseCliArgs(
                "proj", 42,
                "standardize,resolver,scenario_coverage_check,quality_gate,precheck");
            result.Should().Contain("--stage standardize,resolver,scenario_coverage_check,quality_gate");
            result.Should().Contain("--include-precheck");
        }

        /// <summary>
        /// BuildCaseCliArgs with zero caseId should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_ZeroCaseId_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildCaseCliArgs("proj", 0, null);
            act.Should().Throw<ArgumentException>()
                .WithMessage("*caseId*");
        }

        /// <summary>
        /// BuildCaseCliArgs with negative caseId should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_NegativeCaseId_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildCaseCliArgs("proj", -1, null);
            act.Should().Throw<ArgumentException>()
                .WithMessage("*caseId*");
        }

        /// <summary>
        /// BuildCaseCliArgs with empty projectSlug should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildCaseCliArgs_EmptyProjectSlug_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildCaseCliArgs("", 42, null);
            act.Should().Throw<ArgumentException>()
                .WithMessage("*projectSlug*");
        }

        // ── BuildStageCliArgs (batch single-stage) ──────────────────────────

        /// <summary>
        /// BuildStageCliArgs with "standardize" should produce batch standardize args.
        /// </summary>
        [Test]
        public void BuildStageCliArgs_Standardize_ProducesBatchStandardizeArgs()
        {
            var result = HarnessBLL.BuildStageCliArgs("proj", "standardize");
            result.Should().Contain("--project proj");
            result.Should().Contain("--stage standardize");
            result.Should().NotContain("--case-id");
            result.Should().NotContain("--batch");
        }

        /// <summary>
        /// BuildStageCliArgs with "resolver" should produce batch resolver args.
        /// </summary>
        [Test]
        public void BuildStageCliArgs_Resolver_ProducesBatchResolverArgs()
        {
            var result = HarnessBLL.BuildStageCliArgs("proj", "resolver");
            result.Should().Contain("--stage resolver");
        }

        // ── P0-1/P0-2 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec) ──

        /// <summary>
        /// P0-1: BuildStageCliArgs with "quality_gate" should produce batch
        /// quality_gate args (HarnessConsole "Batch Dry-run" button).
        /// </summary>
        [Test]
        public void BuildStageCliArgs_QualityGate_ProducesBatchQualityGateArgs()
        {
            var result = HarnessBLL.BuildStageCliArgs("proj", "quality_gate");
            result.Should().Contain("--project proj");
            result.Should().Contain("--stage quality_gate");
            result.Should().NotContain("--case-id");
        }

        /// <summary>
        /// P0-2: BuildStageCliArgs with "scenario_coverage_check" should
        /// produce batch coverage-check args.
        /// </summary>
        [Test]
        public void BuildStageCliArgs_ScenarioCoverageCheck_ProducesBatchCoverageArgs()
        {
            var result = HarnessBLL.BuildStageCliArgs("proj", "scenario_coverage_check");
            result.Should().Contain("--project proj");
            result.Should().Contain("--stage scenario_coverage_check");
            result.Should().NotContain("--case-id");
        }

        /// <summary>
        /// P0-1: BuildStageCliArgs is case-insensitive AND normalizes to the
        /// canonical lowercase form (Python's CASE_LEVEL_STAGES validation is
        /// case-sensitive downstream). Note: the underscore is REQUIRED —
        /// "QualityGate" (no underscore) is NOT a fuzzy match for
        /// "quality_gate" and must be rejected.
        /// </summary>
        [Test]
        public void BuildStageCliArgs_QualityGateCaseInsensitive_NormalizesToLowercase()
        {
            var result = HarnessBLL.BuildStageCliArgs("proj", "Quality_Gate");
            result.Should().Contain("--stage quality_gate");
        }

        /// <summary>
        /// P0-1: a stage spelling without the underscore ("QualityGate") is
        /// NOT valid — case-insensitive comparison does not mean fuzzy
        /// underscore inference. Must throw rather than silently guess.
        /// </summary>
        [Test]
        public void BuildStageCliArgs_QualityGateWithoutUnderscore_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildStageCliArgs("proj", "QualityGate");
            act.Should().Throw<ArgumentException>()
                .WithMessage("*Invalid stage*");
        }

        /// <summary>
        /// BuildStageCliArgs with invalid stage should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildStageCliArgs_InvalidStage_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildStageCliArgs("proj", "case_generator");
            act.Should().Throw<ArgumentException>()
                .WithMessage("*Invalid stage*");
        }

        /// <summary>
        /// BuildStageCliArgs with null stage should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildStageCliArgs_NullStage_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildStageCliArgs("proj", null);
            act.Should().Throw<ArgumentException>()
                .WithMessage("*Invalid stage*");
        }

        /// <summary>
        /// BuildStageCliArgs with empty projectSlug should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildStageCliArgs_EmptyProjectSlug_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildStageCliArgs("", "standardize");
            act.Should().Throw<ArgumentException>()
                .WithMessage("*projectSlug*");
        }

        // ── BuildReProbeCliArgs (re-probe source) ───────────────────────────

        /// <summary>
        /// BuildReProbeCliArgs should produce args that run source_probe +
        /// runtime_census only (skip stages 3-8).
        /// </summary>
        [Test]
        public void BuildReProbeCliArgs_ProducesSourceProbeArgs()
        {
            var result = HarnessBLL.BuildReProbeCliArgs("proj");
            result.Should().Contain("--project proj");
            result.Should().Contain("--from-stage source_probe");
            result.Should().Contain("--skip semantic_builder");
            result.Should().Contain("--skip semantic_finalize");
            result.Should().Contain("--skip case_generator");
            result.Should().Contain("--skip validation");
            result.Should().Contain("--skip precheck");
            result.Should().Contain("--skip import_postprocess");
            // Must NOT contain case-level args.
            result.Should().NotContain("--batch");
            result.Should().NotContain("--case-id");
            result.Should().NotContain("--full");
        }

        /// <summary>
        /// BuildReProbeCliArgs with empty projectSlug should throw ArgumentException.
        /// </summary>
        [Test]
        public void BuildReProbeCliArgs_EmptyProjectSlug_ThrowsArgumentException()
        {
            Action act = () => HarnessBLL.BuildReProbeCliArgs("");
            act.Should().Throw<ArgumentException>()
                .WithMessage("*projectSlug*");
        }

        // ── DTO parameter classes (SubTask 9.4 filtering) ───────────────────

        /// <summary>
        /// SuiteHarnessParams should support all 4 filter fields + strategy.
        /// Verifies the DTO can be constructed and fields are settable.
        /// </summary>
        [Test]
        public void SuiteHarnessParams_AllFieldsAreSettable()
        {
            var p = new SuiteHarnessParams
            {
                SuiteId = 123,
                Strategy = "reprobe_source",
                CaseStatus = "failed",
                LlmEligible = true,
                StaleBefore = new DateTime(2026, 8, 13, 14, 30, 0, DateTimeKind.Utc),
                Tag = "smoke",
            };

            p.SuiteId.Should().Be(123);
            p.Strategy.Should().Be("reprobe_source");
            p.CaseStatus.Should().Be("failed");
            p.LlmEligible.Should().BeTrue();
            p.StaleBefore.Should().Be(new DateTime(2026, 8, 13, 14, 30, 0, DateTimeKind.Utc));
            p.Tag.Should().Be("smoke");
        }

        /// <summary>
        /// SuiteHarnessParams defaults: Strategy/CaseStatus/Tag null,
        /// LlmEligible/StaleBefore null.
        /// </summary>
        [Test]
        public void SuiteHarnessParams_DefaultsAreNull()
        {
            var p = new SuiteHarnessParams();
            p.Strategy.Should().BeNull();
            p.CaseStatus.Should().BeNull();
            p.LlmEligible.Should().BeNull();
            p.StaleBefore.Should().BeNull();
            p.Tag.Should().BeNull();
        }

        /// <summary>
        /// CaseHarnessParams should support CaseId + Stages.
        /// </summary>
        [Test]
        public void CaseHarnessParams_AllFieldsAreSettable()
        {
            var p = new CaseHarnessParams
            {
                CaseId = 999,
                Stages = "standardize,resolver",
            };
            p.CaseId.Should().Be(999);
            p.Stages.Should().Be("standardize,resolver");
        }

        /// <summary>
        /// StageHarnessParams should support ProjectId + Stage.
        /// </summary>
        [Test]
        public void StageHarnessParams_AllFieldsAreSettable()
        {
            var p = new StageHarnessParams
            {
                ProjectId = 888,
                Stage = "resolver",
            };
            p.ProjectId.Should().Be(888);
            p.Stage.Should().Be("resolver");
        }

        /// <summary>
        /// ReProbeHarnessParams should support ProjectId.
        /// </summary>
        [Test]
        public void ReProbeHarnessParams_AllFieldsAreSettable()
        {
            var p = new ReProbeHarnessParams
            {
                ProjectId = 777,
            };
            p.ProjectId.Should().Be(777);
        }

        // ── Strategy → CLI args cross-validation (spec stage selection table) ──

        /// <summary>
        /// Per spec stage selection table:
        /// "Harness Suite" (default) → standardize + resolver (skip all 8 stages)
        /// "Re-probe Source" → source_probe + runtime_census + standardize + resolver
        /// "Re-precheck After Edit" → standardize + resolver + precheck
        /// "Full Re-harness" → all 8 stages + standardize + resolver
        ///
        /// This test verifies the critical invariant: "harness_suite",
        /// "reprecheck" do NOT contain --from-stage (they don't run
        /// project-level stages), while "reprobe_source" and "full_reharness"
        /// do involve project-level execution.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_AllStrategies_RespectStageSelectionSpec()
        {
            var caseIds = new long[] { 1, 2, 3 };
            var harnessSuite = HarnessBLL.BuildSuiteCliArgs("harness_suite", "proj", caseIds);
            var reprecheck = HarnessBLL.BuildSuiteCliArgs("reprecheck", "proj", caseIds);
            var reprobeSource = HarnessBLL.BuildSuiteCliArgs("reprobe_source", "proj", caseIds);
            var fullReharness = HarnessBLL.BuildSuiteCliArgs("full_reharness", "proj", caseIds);

            // harness_suite: case-level only (no --from-stage, no --full).
            harnessSuite[0].Should().NotContain("--from-stage");
            harnessSuite[0].Should().NotContain("--full");

            // reprecheck: case-level + precheck (no --from-stage, no --full).
            reprecheck[0].Should().NotContain("--from-stage");
            reprecheck[0].Should().NotContain("--full");
            reprecheck[0].Should().Contain("--include-precheck");

            // reprobe_source: project-level (has --from-stage) + case-level.
            reprobeSource[0].Should().Contain("--from-stage source_probe");

            // full_reharness: all 8 stages (has --full).
            fullReharness[0].Should().Contain("--full");
        }

        /// <summary>
        /// Per spec: suite-level harness must NOT run stage 5 (case_generator)
        /// for "harness_suite", "reprobe_source", "reprecheck" strategies
        /// (because suite cases are already generated + validated).
        /// Only "full_reharness" runs case_generator (and it's marked DANGEROUS).
        ///
        /// This test verifies that "harness_suite", "reprobe_source", and
        /// "reprecheck" do NOT contain "--full" (which would trigger
        /// case_generator). "reprobe_source" explicitly skips case_generator
        /// via --skip case_generator.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_NonFullStrategies_DoNotRegenerateCases()
        {
            var caseIds = new long[] { 1, 2, 3 };

            // harness_suite: no --full, no case_generator.
            var harnessSuite = HarnessBLL.BuildSuiteCliArgs("harness_suite", "proj", caseIds);
            harnessSuite[0].Should().NotContain("--full");

            // reprobe_source: explicitly skips case_generator.
            var reprobeSource = HarnessBLL.BuildSuiteCliArgs("reprobe_source", "proj", caseIds);
            reprobeSource[0].Should().Contain("--skip case_generator");

            // reprecheck: no --full, no case_generator.
            var reprecheck = HarnessBLL.BuildSuiteCliArgs("reprecheck", "proj", caseIds);
            reprecheck[0].Should().NotContain("--full");

            // full_reharness: --full (DANGEROUS — regenerates cases).
            var fullReharness = HarnessBLL.BuildSuiteCliArgs("full_reharness", "proj", caseIds);
            fullReharness[0].Should().Contain("--full");
        }

        /// <summary>
        /// Verifies that case IDs are correctly joined as CSV in --batch.
        /// Single case ID should produce --batch <id> without trailing comma.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_SingleCaseId_ProducesCleanBatchArg()
        {
            var result = HarnessBLL.BuildSuiteCliArgs(
                "harness_suite", "proj", new long[] { 42 });
            result[0].Should().Contain("--batch 42");
            result[0].Should().NotContain("--batch 42,");
        }

        /// <summary>
        /// Verifies that multiple case IDs are correctly joined as CSV.
        /// </summary>
        [Test]
        public void BuildSuiteCliArgs_MultipleCaseIds_ProducesCsvBatchArg()
        {
            var result = HarnessBLL.BuildSuiteCliArgs(
                "harness_suite", "proj", new long[] { 1, 2, 3, 4, 5 });
            result[0].Should().Contain("--batch 1,2,3,4,5");
        }
    }
}
