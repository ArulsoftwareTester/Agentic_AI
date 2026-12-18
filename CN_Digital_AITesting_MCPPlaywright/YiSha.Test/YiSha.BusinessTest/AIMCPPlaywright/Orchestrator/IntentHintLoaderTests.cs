using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// IntentHintLoader unit tests — Spec: unify-harness-update-flow-and-promote-intenthint (Task 6).
    ///
    /// The legacy "legacy_llm" and "legacy_file" modes have been removed. The
    /// loader always operates in db mode. When IntentHints is NULL/empty, the
    /// case is not found, or quality validation fails, the loader returns
    /// SourceEmpty (caller converts to harness_not_run).
    ///
    /// Coverage matrix:
    ///   - IsDbSource: always true regardless of feature flag (db mode always on)
    ///   - db mode happy path: overrides step.IntentHint with DB Target JSON,
    ///     preserves RecordIntentHint (immutability), matches steps by StepNo,
    ///     returns "db"
    ///   - db mode returns SourceEmpty: case not found / NULL IntentHints /
    ///     empty string / invalid JSON / empty array / BLL throws / quality
    ///     check fails — step.IntentHint stays untouched in all empty cases
    ///   - db mode edge cases: StepNo <= 0 skipped, null Target skipped, empty
    ///     serialized Target skipped, steps not in DB entries keep original
    /// </summary>
    [TestFixture]
    public class IntentHintLoaderTests
    {
        private Mock<TestCaseService> _serviceMock;
        private IntentHintBLL _bll;

        [SetUp]
        public void Setup()
        {
            _serviceMock = new Mock<TestCaseService>();
            _bll = new IntentHintBLL(_serviceMock.Object);
        }

        // ── Helpers ───────────────────────────────────────────────────────────

        /// <summary>
        /// Build a serialized IntentHintEntry[] JSON string. Each entry has a
        /// flat-format Target (context/action/target_type/label) so it can be
        /// directly compared against step.IntentHint after ApplyDbIntentHintsAsync.
        /// </summary>
        private static string BuildIntentHintsJson(params int[] stepNos)
        {
            var entries = new List<IntentHintEntry>();
            foreach (var stepNo in stepNos)
            {
                entries.Add(new IntentHintEntry
                {
                    StepNo = stepNo,
                    Action = "click",
                    Target = new JObject
                    {
                        ["context"] = "page",
                        ["action"] = "click",
                        ["target_type"] = "button",
                        ["label"] = $"Button{stepNo}",
                    },
                    LlmFallbackEligible = false,
                    Source = "harness_standardize",
                });
            }
            return JsonConvert.SerializeObject(entries);
        }

        private static TestCaseEntity BuildEntityWithIntentHints(string intentHintsJson, DateTime? obtainedAt = null, bool llmEligible = false)
        {
            return new TestCaseEntity
            {
                Id = 100,
                IntentHints = intentHintsJson,
                IntentHintObtainedAt = obtainedAt ?? new DateTime(2026, 8, 13, 14, 30, 0, DateTimeKind.Utc),
                LlmFallbackEligible = llmEligible,
            };
        }

        /// <summary>
        /// Build a list of TestStep with the given StepNo values and a sentinel
        /// IntentHint value so we can detect whether ApplyDbIntentHintsAsync
        /// overwrote it. RecordIntentHint is set to a distinct sentinel to verify
        /// the immutability contract.
        /// </summary>
        private static List<TestStep> BuildSteps(params int[] stepNos)
        {
            return stepNos.Select(n => new TestStep
            {
                StepNo = n,
                Action = $"action-{n}",
                IntentHint = $"original-hint-{n}",
                RecordIntentHint = $"recorded-hint-{n}",
            }).ToList();
        }

        private static TData<TestCaseEntity> TDataOk(TestCaseEntity entity) => new TData<TestCaseEntity> { Tag = 1, Data = entity };
        private static TData<TestCaseEntity> TDataFail(string message) => new TData<TestCaseEntity> { Tag = 0, Message = message };

        // ── IsDbSource (Spec Task 6: always true) ─────────────────────────────

        [Test]
        public void IsDbSource_FlagDb_ReturnsTrue()
        {
            var loader = new IntentHintLoader("db", _bll);
            loader.IsDbSource.Should().BeTrue();
        }

        [Test]
        public void IsDbSource_AnyFlag_AlwaysTrue_Task6_LegacyLlmRemoved()
        {
            // Spec Task 6: legacy_llm mode removed — IsDbSource is always true
            // regardless of the flag value (flag is ignored).
            new IntentHintLoader("legacy_llm", _bll).IsDbSource.Should().BeTrue();
            new IntentHintLoader("LEGACY_LLM", _bll).IsDbSource.Should().BeTrue();
            new IntentHintLoader((string)null, _bll).IsDbSource.Should().BeTrue();
            new IntentHintLoader("", _bll).IsDbSource.Should().BeTrue();
            new IntentHintLoader("   ", _bll).IsDbSource.Should().BeTrue();
            new IntentHintLoader("unknown_source", _bll).IsDbSource.Should().BeTrue();
        }

        // ── ApplyDbIntentHintsAsync — empty / null steps ──────────────────────

        [Test]
        public async Task Apply_EmptySteps_ReturnsSourceEmpty_NoDbCall()
        {
            // Arrange — db mode but empty steps: early return, no DB call
            var loader = new IntentHintLoader("db", _bll);
            var steps = new List<TestStep>();

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert
            source.Should().Be(IntentHintLoader.SourceEmpty);
            _serviceMock.Verify(s => s.GetEntity(It.IsAny<long>()), Times.Never);
        }

        [Test]
        public async Task Apply_NullSteps_ReturnsSourceEmpty_NoDbCall()
        {
            // Arrange — null steps list (defensive)
            var loader = new IntentHintLoader("db", _bll);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(null, 100);

            // Assert
            source.Should().Be(IntentHintLoader.SourceEmpty);
            _serviceMock.Verify(s => s.GetEntity(It.IsAny<long>()), Times.Never);
        }

        // ── ApplyDbIntentHintsAsync — db mode happy path ──────────────────────

        [Test]
        public async Task Apply_DbMode_ValidIntentHints_OverridesIntentHint_ReturnsDb()
        {
            // Arrange — DB has IntentHints for steps 1 and 2
            var json = BuildIntentHintsJson(1, 2);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — source=db, step.IntentHint overridden with Target JSON
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
            steps[0].IntentHint.Should().Contain("\"target_type\":\"button\"");
            steps[1].IntentHint.Should().Contain("\"label\":\"Button2\"");
        }

        [Test]
        public async Task Apply_DbMode_PreservesRecordIntentHint_ImmutabilityContract()
        {
            // Arrange — RecordIntentHint must NEVER be overwritten by DB IntentHints.
            var json = BuildIntentHintsJson(1);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — RecordIntentHint untouched
            steps[0].RecordIntentHint.Should().Be("recorded-hint-1");
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
            steps[0].IntentHint.Should().NotBe("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_StepNotInDbEntries_KeepsOriginalIntentHint()
        {
            // Arrange — DB has IntentHints only for step 1; step 2 should keep original
            var json = BuildIntentHintsJson(1);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
            steps[1].IntentHint.Should().Be("original-hint-2");
        }

        [Test]
        public async Task Apply_DbMode_MultipleStepsMatchedByStepNo()
        {
            // Arrange — 3 steps in DB, 3 steps in parsed list, all match by StepNo
            var json = BuildIntentHintsJson(1, 2, 3);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2, 3);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — all 3 steps updated
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
            steps[1].IntentHint.Should().Contain("\"label\":\"Button2\"");
            steps[2].IntentHint.Should().Contain("\"label\":\"Button3\"");
        }

        [Test]
        public async Task Apply_DbMode_CaseInsensitiveFlag_WorksWithUppercaseDB()
        {
            // Arrange — flag="DB" (uppercase) should still trigger db mode
            var json = BuildIntentHintsJson(1);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("DB", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
        }

        // ── ApplyDbIntentHintsAsync — db mode returns SourceEmpty ─────────────

        [Test]
        public async Task Apply_DbMode_CaseNotFound_ReturnsSourceEmpty_DoesNotTouchIntentHint()
        {
            // Arrange — BLL returns Tag=0 (case not found / DB error)
            _serviceMock
                .Setup(s => s.GetEntity(999))
                .ReturnsAsync((TestCaseEntity)null);
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 999);

            // Assert — SourceEmpty, step.IntentHint untouched
            source.Should().Be(IntentHintLoader.SourceEmpty);
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_NullIntentHints_ReturnsSourceEmpty()
        {
            // Arrange — IntentHints column is NULL (case not yet harnessed).
            // Spec Task 6: returns SourceEmpty (not legacy_file, not LLM fallback).
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(null));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert
            source.Should().Be(IntentHintLoader.SourceEmpty);
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_EmptyStringIntentHints_ReturnsSourceEmpty()
        {
            // Arrange — IntentHints column is empty string
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(""));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert
            source.Should().Be(IntentHintLoader.SourceEmpty);
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_InvalidJson_ReturnsSourceEmpty()
        {
            // Arrange — IntentHints column contains malformed JSON
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints("not valid json {{{"));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — parse failure caught, returns SourceEmpty
            source.Should().Be(IntentHintLoader.SourceEmpty);
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_EmptyArrayIntentHints_ReturnsSourceEmpty()
        {
            // Arrange — IntentHints is "[]" (valid empty array, no entries)
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints("[]"));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — empty entries array → SourceEmpty
            source.Should().Be(IntentHintLoader.SourceEmpty);
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_BllThrows_ReturnsSourceEmpty()
        {
            // Arrange — BLL throws (e.g. DB connection failure)
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ThrowsAsync(new InvalidOperationException("DB connection refused"));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — exception caught, returns SourceEmpty
            source.Should().Be(IntentHintLoader.SourceEmpty);
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        // ── ApplyDbIntentHintsAsync — db mode edge cases ──────────────────────

        [Test]
        public async Task Apply_DbMode_EntriesWithStepNoZero_Skipped()
        {
            // Arrange — entry with StepNo=0 is invalid, should be skipped.
            var entries = new List<IntentHintEntry>
            {
                new IntentHintEntry
                {
                    StepNo = 0,  // invalid
                    Action = "click",
                    Target = new JObject { ["action"] = "click", ["target_type"] = "button", ["label"] = "InvalidStep0" },
                },
                new IntentHintEntry
                {
                    StepNo = 1,
                    Action = "click",
                    Target = new JObject { ["action"] = "click", ["target_type"] = "button", ["label"] = "Button1" },
                },
            };
            var json = JsonConvert.SerializeObject(entries);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — step 1 applied, step 0 entry skipped (no crash)
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
        }

        [Test]
        public async Task Apply_DbMode_EntriesWithNullTarget_Skipped()
        {
            // Arrange — entry with null Target is filtered out by Where clause.
            var entries = new List<IntentHintEntry>
            {
                new IntentHintEntry
                {
                    StepNo = 1,
                    Action = "click",
                    Target = null,  // null Target filtered out
                },
                new IntentHintEntry
                {
                    StepNo = 2,
                    Action = "click",
                    Target = new JObject { ["action"] = "click", ["target_type"] = "button", ["label"] = "Button2" },
                },
            };
            var json = JsonConvert.SerializeObject(entries);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — step 1 keeps original (null Target skipped), step 2 applied
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Be("original-hint-1");
            steps[1].IntentHint.Should().Contain("\"label\":\"Button2\"");
        }

        [Test]
        public async Task Apply_DbMode_StepsWithStepNoZero_Skipped()
        {
            // Arrange — parsed step with StepNo=0 should be skipped (no match attempt)
            var json = BuildIntentHintsJson(1);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = new List<TestStep>
            {
                new TestStep { StepNo = 0, Action = "invalid", IntentHint = "original-0", RecordIntentHint = "rec-0" },
                new TestStep { StepNo = 1, Action = "click", IntentHint = "original-1", RecordIntentHint = "rec-1" },
            };

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — step 0 keeps original, step 1 applied
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Be("original-0");
            steps[1].IntentHint.Should().Contain("\"label\":\"Button1\"");
        }

        [Test]
        public async Task Apply_DbMode_LlmFallbackEligibleReflectedInSourceDb_ReturnsDb()
        {
            // Arrange — case-level LlmFallbackEligible=true (any step eligible).
            var json = BuildIntentHintsJson(1);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json, llmEligible: true));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — source is still "db" regardless of LlmFallbackEligible
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
        }

        // ── Task 1: Per-step LlmFallbackEligible propagation ─────────────────

        /// <summary>
        /// Build IntentHints JSON with per-step LlmFallbackEligible control.
        /// Steps listed in eligibleStepNos get LlmFallbackEligible=true.
        /// </summary>
        private static string BuildIntentHintsJsonEligible(int[] allStepNos, int[] eligibleStepNos)
        {
            var eligibleSet = new HashSet<int>(eligibleStepNos);
            var entries = new List<IntentHintEntry>();
            foreach (var stepNo in allStepNos)
            {
                entries.Add(new IntentHintEntry
                {
                    StepNo = stepNo,
                    Action = "click",
                    Target = new JObject
                    {
                        ["context"] = "page",
                        ["action"] = "click",
                        ["target_type"] = "button",
                        ["label"] = $"Button{stepNo}",
                    },
                    LlmFallbackEligible = eligibleSet.Contains(stepNo),
                    Source = "harness_standardize",
                });
            }
            return JsonConvert.SerializeObject(entries);
        }

        [Test]
        public async Task Apply_DbMode_PerStepLlmFallbackEligibleTrue_PropagatesToTestStep()
        {
            var json = BuildIntentHintsJsonEligible(new[] { 1, 2 }, new[] { 1 });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2);

            // Act
            await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — per-step flag propagated correctly
            steps[0].LlmFallbackEligible.Should().BeTrue("step 1 has LlmFallbackEligible=true in DB");
            steps[1].LlmFallbackEligible.Should().BeFalse("step 2 has LlmFallbackEligible=false in DB");
        }

        [Test]
        public async Task Apply_DbMode_PerStepLlmFallbackEligibleDefaultFalse_WhenNotInDb()
        {
            var json = BuildIntentHintsJsonEligible(new[] { 1 }, new[] { 1 });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2); // step 2 not in DB

            // Act
            await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert
            steps[0].LlmFallbackEligible.Should().BeTrue();
            steps[1].LlmFallbackEligible.Should().BeFalse("step 2 not in DB, keeps default false");
        }

        [Test]
        public async Task Apply_DbMode_AllStepsEligibleTrue_AllPropagated()
        {
            var json = BuildIntentHintsJsonEligible(new[] { 1, 2, 3 }, new[] { 1, 2, 3 });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2, 3);

            // Act
            await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert
            steps.Should().AllSatisfy(s => s.LlmFallbackEligible.Should().BeTrue());
        }

        [Test]
        public void TestStep_LlmFallbackEligible_DefaultIsFalse()
        {
            var step = new TestStep();
            step.LlmFallbackEligible.Should().BeFalse("default is false per spec Task 1");
        }

        [Test]
        public async Task Apply_DbMode_PartialMatch_OnlyMatchingStepsUpdated()
        {
            // Arrange — DB has steps 1,3; parsed steps are 1,2,3,4.
            var json = BuildIntentHintsJson(1, 3);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2, 3, 4);

            // Act
            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert
            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");  // matched
            steps[1].IntentHint.Should().Be("original-hint-2");              // not in DB
            steps[2].IntentHint.Should().Contain("\"label\":\"Button3\"");  // matched
            steps[3].IntentHint.Should().Be("original-hint-4");              // not in DB
            // RecordIntentHint immutable for all
            steps[0].RecordIntentHint.Should().Be("recorded-hint-1");
            steps[1].RecordIntentHint.Should().Be("recorded-hint-2");
            steps[2].RecordIntentHint.Should().Be("recorded-hint-3");
            steps[3].RecordIntentHint.Should().Be("recorded-hint-4");
        }

        // ── IConfiguration constructor ───────────────────────────────────────

        [Test]
        public void Constructor_FromConfiguration_AlwaysDb_Task6()
        {
            // Arrange — IConfiguration (config keys removed in Task 6)
            var configMock = new Mock<Microsoft.Extensions.Configuration.IConfiguration>();

            // Act
            var loader = new IntentHintLoader(configMock.Object);

            // Assert — always db regardless of config
            loader.IsDbSource.Should().BeTrue();
        }

        [Test]
        public void Constructor_FromNullConfiguration_AlwaysDb_Task6()
        {
            // Arrange — null IConfiguration (defensive, shouldn't crash)
            // Act
            var loader = new IntentHintLoader((Microsoft.Extensions.Configuration.IConfiguration)null);

            // Assert — always db
            loader.IsDbSource.Should().BeTrue();
        }

        // ── Source constants contract ─────────────────────────────────────────

        [Test]
        public void SourceDb_Constant_IsLowerCaseDb()
        {
            IntentHintLoader.SourceDb.Should().Be("db");
        }

        [Test]
        public void SourceEmpty_Constant_IsLowerCaseEmpty()
        {
            // Contract: the "empty" source value signals NULL/empty IntentHints
            // or quality-check failure (caller converts to harness_not_run).
            IntentHintLoader.SourceEmpty.Should().Be("empty");
        }

        // ── Bug E: variableReplacer parameter (timestamp placeholder fix) ────

        /// <summary>
        /// Build IntentHints JSON with {timestamp} in the Target value field,
        /// simulating DB data populated at harness time (before runtime values exist).
        /// </summary>
        private static string BuildIntentHintsJsonWithTimestamp(int stepNo)
        {
            var entries = new List<IntentHintEntry>
            {
                new IntentHintEntry
                {
                    StepNo = stepNo,
                    Action = "fill",
                    Target = new JObject
                    {
                        ["context"] = "form",
                        ["action"] = "fill",
                        ["target_type"] = "input",
                        ["label"] = "Test Case ID",
                        ["value"] = "AutoTest-{timestamp}",
                    },
                    LlmFallbackEligible = false,
                    Source = "harness_standardize",
                },
            };
            return JsonConvert.SerializeObject(entries);
        }

        [Test]
        public async Task Apply_DbMode_VariableReplacer_ReplacesTimestampInIntentHint()
        {
            var json = BuildIntentHintsJsonWithTimestamp(1);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            Func<string, string> replacer = content =>
                content?.Replace("{timestamp}", "1786891183");

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100, replacer);

            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("AutoTest-1786891183");
            steps[0].IntentHint.Should().NotContain("{timestamp}");
        }

        [Test]
        public async Task Apply_DbMode_NoVariableReplacer_KeepsTimestampPlaceholder_BackwardCompat()
        {
            var json = BuildIntentHintsJsonWithTimestamp(1);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("AutoTest-{timestamp}");
        }

        [Test]
        public async Task Apply_DbMode_VariableReplacer_IdempotentWhenNoPlaceholders()
        {
            var json = BuildIntentHintsJson(1);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            Func<string, string> replacer = content =>
                content?.Replace("{timestamp}", "1786891183");

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100, replacer);

            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
        }

        [Test]
        public async Task Apply_DbMode_VariableReplacer_HandlesUserVariables()
        {
            var entries = new List<IntentHintEntry>
            {
                new IntentHintEntry
                {
                    StepNo = 1,
                    Action = "fill",
                    Target = new JObject
                    {
                        ["context"] = "form",
                        ["action"] = "fill",
                        ["target_type"] = "input",
                        ["label"] = "Job Name",
                        ["value"] = "{hq_job}-{timestamp}",
                    },
                    LlmFallbackEligible = false,
                    Source = "harness_standardize",
                },
            };
            var json = JsonConvert.SerializeObject(entries);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            Func<string, string> replacer = content =>
                content?.Replace("{hq_job}", "TestingJob").Replace("{timestamp}", "1786891183");

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100, replacer);

            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("TestingJob-1786891183");
            steps[0].IntentHint.Should().NotContain("{hq_job}");
            steps[0].IntentHint.Should().NotContain("{timestamp}");
        }

        // ── P-Fix-DnaAwareQuality: DNA-aware quality check ───────────────────
        // Spec: intent-hint-dna-reference-mandate
        //
        // ValidateIntentHintQuality (private, called from ApplyDbIntentHintsAsync)
        // exempts entries with a non-empty dna_id from the target.type and
        // label/value required-field checks. On failure, the loader returns
        // SourceEmpty (Spec Task 6: no LLM fallback).

        /// <summary>
        /// Build IntentHints JSON where each step's Target carries a top-level
        /// dna_id (mirrors the harness-generated intent_hint shape for "select"
        /// actions like project_selector).
        /// </summary>
        private static string BuildIntentHintsJsonDna(
            int stepNo,
            string action = "select",
            string dnaId = "project_selector",
            bool withDnaParams = false,
            bool withFallbackEadAlias = false,
            string label = null,
            string target_type = null,
            string value = null,
            bool? wait_navigation = null)
        {
            var target = new JObject
            {
                ["context"] = "page",
                ["action"] = action,
                ["dna_id"] = dnaId,
            };
            if (withDnaParams)
            {
                target["dna_params"] = new JObject
                {
                    ["target_text_pattern"] = "Testing Coworker",
                    ["project_name"] = "Testing Coworker",
                };
            }
            if (withFallbackEadAlias)
            {
                target["fallback_ead_alias"] = "TC-ProjectSelector-Dropdown";
            }
            if (label != null) target["label"] = label;
            if (target_type != null) target["target_type"] = target_type;
            if (value != null) target["value"] = value;
            if (wait_navigation.HasValue) target["wait_navigation"] = wait_navigation.Value;

            var entry = new IntentHintEntry
            {
                StepNo = stepNo,
                Action = action,
                Target = target,
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            return JsonConvert.SerializeObject(new List<IntentHintEntry> { entry });
        }

        [Test]
        public async Task Apply_DbMode_DnaIdOnly_NoTargetType_NoLabel_PassesQualityCheck_ReturnsDb()
        {
            var json = BuildIntentHintsJsonDna(1, dnaId: "project_selector");
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb,
                "dna_id present → target.type and label/value checks are exempt");
            steps[0].IntentHint.Should().Contain("\"dna_id\":\"project_selector\"");
        }

        [Test]
        public async Task Apply_DbMode_DnaIdWithDnaParams_RealProjectSelectorShape_PassesQualityCheck()
        {
            var json = BuildIntentHintsJsonDna(
                stepNo: 1,
                dnaId: "project_selector",
                withDnaParams: true,
                withFallbackEadAlias: true);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"dna_id\":\"project_selector\"");
            steps[0].IntentHint.Should().Contain("\"target_text_pattern\":\"Testing Coworker\"");
            steps[0].IntentHint.Should().Contain("\"fallback_ead_alias\":\"TC-ProjectSelector-Dropdown\"");
        }

        [Test]
        public async Task Apply_DbMode_DnaIdWithLabel_NoTargetType_PassesQualityCheck()
        {
            var json = BuildIntentHintsJsonDna(
                stepNo: 1,
                dnaId: "save_button",
                label: "Save");
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"dna_id\":\"save_button\"");
            steps[0].IntentHint.Should().Contain("\"label\":\"Save\"");
        }

        [Test]
        public async Task Apply_DbMode_DnaIdButActionMissing_FailsQualityCheck_ReturnsSourceEmpty()
        {
            // dna_id does NOT exempt the action-required check.
            var target = new JObject
            {
                ["context"] = "page",
                ["dna_id"] = "project_selector",
            };
            var entry = new IntentHintEntry
            {
                StepNo = 1,
                Action = null,
                Target = target,
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { entry });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — action still required; returns SourceEmpty (no LLM fallback)
            source.Should().Be(IntentHintLoader.SourceEmpty,
                "dna_id does NOT exempt action-required check");
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_DnaIdNavigateWithoutWaitNavigation_FailsQualityCheck()
        {
            var json = BuildIntentHintsJsonDna(
                stepNo: 1,
                action: "navigate",
                dnaId: "home_dashboard_link");
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — navigate step still requires wait_navigation; SourceEmpty
            source.Should().Be(IntentHintLoader.SourceEmpty,
                "dna_id does NOT exempt navigate wait_navigation check");
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_MixedDnaPassAndLegacyFail_SkipsFailedStepOnly_ReturnsDb()
        {
            // P-Fix-QualityGatePerStepSkip (2026-09-24): policy changed from
            // all-or-nothing to per-step skip. Previously any failing entry
            // returned SourceEmpty and dropped the whole case's hints; now
            // only the failing step is skipped and good steps keep DB hints.
            // step 1 has dna_id (passes), step 2 lacks dna_id + target_type (fails).
            var entries = new List<IntentHintEntry>
            {
                new IntentHintEntry
                {
                    StepNo = 1,
                    Action = "select",
                    Target = new JObject
                    {
                        ["context"] = "page",
                        ["action"] = "select",
                        ["dna_id"] = "project_selector",
                    },
                    LlmFallbackEligible = false,
                    Source = "harness_standardize",
                },
                new IntentHintEntry
                {
                    StepNo = 2,
                    Action = "click",
                    Target = new JObject
                    {
                        ["context"] = "page",
                        ["action"] = "click",
                        // no dna_id, no target_type, no label → FAILS
                    },
                    LlmFallbackEligible = false,
                    Source = "harness_standardize",
                },
            };
            var json = JsonConvert.SerializeObject(entries);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            // Assert — failing entry skipped in place, passing entry applied
            source.Should().Be(IntentHintLoader.SourceDb,
                "step 2 fails (no dna_id + no target_type) but step 1 is good → per-step skip, not all-or-nothing");
            steps[0].IntentHint.Should().Contain("\"dna_id\":\"project_selector\"");
            steps[1].IntentHint.Should().Be("original-hint-2",
                "quality-failed step keeps its TestStepComplete hint");
        }

        [Test]
        public async Task Apply_DbMode_DnaIdWithFallbackEadAlias_FullDnaRegistryOutput_Passes()
        {
            var json = BuildIntentHintsJsonDna(
                stepNo: 1,
                dnaId: "save_button",
                withFallbackEadAlias: true);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"dna_id\":\"save_button\"");
            steps[0].IntentHint.Should().Contain("\"fallback_ead_alias\":\"TC-ProjectSelector-Dropdown\"");
        }

        [Test]
        public async Task Apply_DbMode_LegacyMissingTargetType_NoDnaId_FailsQualityCheck_ReturnsSourceEmpty()
        {
            var entry = new IntentHintEntry
            {
                StepNo = 1,
                Action = "click",
                Target = new JObject
                {
                    ["context"] = "page",
                    ["action"] = "click",
                    ["label"] = "Save",  // has label, but no target_type, no dna_id
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { entry });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceEmpty,
                "legacy entry without dna_id must still fail when target_type missing");
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        [Test]
        public async Task Apply_DbMode_LegacyMissingLabel_NoDnaId_FailsQualityCheck_ReturnsSourceEmpty()
        {
            var entry = new IntentHintEntry
            {
                StepNo = 1,
                Action = "click",
                Target = new JObject
                {
                    ["context"] = "page",
                    ["action"] = "click",
                    ["target_type"] = "button",  // has target_type, but no label/value, no dna_id
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { entry });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceEmpty,
                "legacy entry without dna_id must still fail when label/value missing");
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        // ── P-Fix-QualityGatePerStepSkip: per-step skip, not all-or-nothing ──

        [Test]
        public async Task Apply_DbMode_OneBadEntrySkipped_GoodStepsStillGetDbHints_ReturnsDb()
        {
            // P-Fix-QualityGatePerStepSkip (2026-09-24): one quality-failed entry
            // must NOT drop the whole case's hints (all-or-nothing regression:
            // case 1022268399734099968 — step 6 input-click without label/value
            // poisoned 10 good entries; step 1's navigate hint was discarded).
            var good1 = new IntentHintEntry
            {
                StepNo = 1,
                Action = "click",
                Target = new JObject
                {
                    ["context"] = "page",
                    ["action"] = "click",
                    ["target_type"] = "button",
                    ["label"] = "Button1",
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var bad2 = new IntentHintEntry
            {
                StepNo = 2,
                Action = "click",
                Target = new JObject
                {
                    ["action"] = "click",
                    ["target_type"] = "input",  // no label/value/dna_id → quality fail
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var good3 = new IntentHintEntry
            {
                StepNo = 3,
                Action = "click",
                Target = new JObject
                {
                    ["context"] = "page",
                    ["action"] = "click",
                    ["target_type"] = "button",
                    ["label"] = "Button3",
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { good1, bad2, good3 });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2, 3);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb,
                "good entries must still be applied when one sibling entry fails quality check");
            steps[0].IntentHint.Should().Contain("\"label\":\"Button1\"");
            steps[1].IntentHint.Should().Be("original-hint-2",
                "quality-failed step keeps its TestStepComplete hint (per-step skip)");
            steps[2].IntentHint.Should().Contain("\"label\":\"Button3\"");
        }

        [Test]
        public async Task Apply_DbMode_AllEntriesQualityFailed_ReturnsSourceEmpty()
        {
            // All-failed → SourceEmpty contract preserved (harness_not_run).
            var bad1 = new IntentHintEntry
            {
                StepNo = 1,
                Action = "click",
                Target = new JObject { ["action"] = "click", ["target_type"] = "input" },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var bad2 = new IntentHintEntry
            {
                StepNo = 2,
                Action = "click",
                Target = new JObject { ["action"] = "click", ["target_type"] = "input" },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { bad1, bad2 });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 2);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceEmpty,
                "when ALL entries fail quality check, SourceEmpty (harness_not_run) is preserved");
            steps[0].IntentHint.Should().Be("original-hint-1");
            steps[1].IntentHint.Should().Be("original-hint-2");
        }

        [Test]
        public async Task Apply_DbMode_NavigateGoodEntryApplied_WhileSiblingBadEntrySkipped()
        {
            // Production regression (case 1022268399734099968 "File List-1"):
            // step 1 navigate '导航栏'->'AI Agent Localization' is good and MUST
            // be applied even though step 6's input-click entry lacks a locator.
            var navigateGood = new IntentHintEntry
            {
                StepNo = 1,
                Action = "navigate",
                Target = new JObject
                {
                    ["context"] = "menu",
                    ["action"] = "navigate",
                    ["target_type"] = "menu_item",
                    ["label"] = "导航栏",
                    ["value"] = "AI Agent Localization",
                    ["wait_navigation"] = true,
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var badInputClick = new IntentHintEntry
            {
                StepNo = 6,
                Action = "click",
                Target = new JObject
                {
                    ["action"] = "click",
                    ["project"] = "flow_tms",
                    ["target_type"] = "input",  // exact shape observed in DB: no label/value/dna_id
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { navigateGood, badInputClick });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1, 6);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb);
            steps[0].IntentHint.Should().Contain("\"value\":\"AI Agent Localization\"",
                "step 1's good navigate hint must survive a sibling entry's quality failure");
            steps[0].IntentHint.Should().Contain("\"wait_navigation\":true");
            steps[1].IntentHint.Should().Be("original-hint-6",
                "step 6's quality-failed hint is skipped in place");
        }

        // ── P-Fix-ToastVerifyQualityGate: label-less toast verify hints ──────

        [Test]
        public async Task Apply_ToastVerify_LabelLess_AssertionCarriesSemantics_PassesQualityCheck_ReturnsDb()
        {
            // task9d P10 regression (2026-09-11): a toast verify hint is
            // label-less BY DESIGN (semantics live in the assertion block).
            // The old label_or_value gate rejected the WHOLE case's hints →
            // SourceEmpty → runtime executed the degraded TSC skeleton text
            // instead ("Text verify requires non-empty expected text").
            var entry = new IntentHintEntry
            {
                StepNo = 5,
                Action = "verify",
                Target = new JObject
                {
                    ["context"] = "page",
                    ["action"] = "verify",
                    ["target_type"] = "toast",
                    ["label"] = "",
                    ["value"] = "",
                    ["expected"] = true,
                    ["assertion"] = new JObject { ["operator"] = "disappears" },
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { entry });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(5);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb,
                "a verify hint whose assertion block carries the operator must pass quality check");
            steps[0].IntentHint.Should().Contain("\"toast\"");
            steps[0].IntentHint.Should().Contain("disappears");
        }

        [Test]
        public async Task Apply_MobileHint_LocatorObjectValue_PassesQualityCheck_ReturnsDb()
        {
            var locator = new JObject { ["strategy"] = "accessibility_id", ["value"] = "Open drawer" };
            var entry = new IntentHintEntry
            {
                StepNo = 2,
                Action = "click",
                Target = new JObject
                {
                    ["context"] = "app",
                    ["action"] = "click",
                    ["target_type"] = "element",
                    ["target"] = new JObject
                    {
                        ["type"] = "element",
                        ["value"] = locator.DeepClone(),
                        ["semantic_locator"] = new JObject { ["label"] = "Open drawer" },
                    },
                    ["label"] = "Open drawer",
                    ["expected"] = "the drawer opens",
                    ["value"] = locator.DeepClone(),
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { entry });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(2);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceDb,
                "an Appium hint whose value is a {strategy, value} locator object must not fail target parsing");
            steps[0].IntentHint.Should().Contain("accessibility_id");
        }

        [Test]
        public async Task Apply_TextVerify_LabelLess_NoAssertion_Still_FailsQualityCheck_ReturnsSourceEmpty()
        {
            // Over-exemption guard: a verify hint with no label, no value and
            // NO assertion block carries no semantics at all — still rejected.
            var entry = new IntentHintEntry
            {
                StepNo = 1,
                Action = "verify",
                Target = new JObject
                {
                    ["context"] = "page",
                    ["action"] = "verify",
                    ["target_type"] = "text",
                    ["label"] = "",
                    ["value"] = "",
                },
                LlmFallbackEligible = false,
                Source = "harness_standardize",
            };
            var json = JsonConvert.SerializeObject(new List<IntentHintEntry> { entry });
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            var source = await loader.ApplyDbIntentHintsAsync(steps, 100);

            source.Should().Be(IntentHintLoader.SourceEmpty,
                "a verify hint without label/value AND without an assertion block is unexecutable");
            steps[0].IntentHint.Should().Be("original-hint-1");
        }

        // ── P-Fix-StandardizerVersionGate: version-based staleness ───────────

        [Test]
        public void IsHintVersionStale_OlderStamp_ReturnsTrue()
        {
            var json = JsonConvert.SerializeObject(new[]
            {
                new JObject { ["Target"] = new JObject { ["standardizer_version"] = 1 } },
            });
            IntentHintLoader.IsHintVersionStale(json).Should().BeTrue(
                "a hint stamped by an older standardizer guard set is stale");
        }

        [Test]
        public void IsHintVersionStale_MixedOlderAndCurrent_ReturnsTrue()
        {
            var json = JsonConvert.SerializeObject(new[]
            {
                new JObject { ["Target"] = new JObject { ["standardizer_version"] = IntentHintLoader.CurrentStandardizerVersion } },
                new JObject { ["Target"] = new JObject { ["standardizer_version"] = 1 } },
            });
            IntentHintLoader.IsHintVersionStale(json).Should().BeTrue(
                "any single older-stamped entry makes the case stale");
        }

        [Test]
        public void IsHintVersionStale_CurrentStamp_ReturnsFalse()
        {
            var json = JsonConvert.SerializeObject(new[]
            {
                new JObject { ["Target"] = new JObject { ["standardizer_version"] = IntentHintLoader.CurrentStandardizerVersion } },
            });
            IntentHintLoader.IsHintVersionStale(json).Should().BeFalse();
        }

        [Test]
        public void IsHintVersionStale_NewerStamp_ReturnsFalse()
        {
            // Downgrade tolerance: a newer stamp must not trigger a refresh loop.
            var json = JsonConvert.SerializeObject(new[]
            {
                new JObject { ["Target"] = new JObject { ["standardizer_version"] = IntentHintLoader.CurrentStandardizerVersion + 1 } },
            });
            IntentHintLoader.IsHintVersionStale(json).Should().BeFalse();
        }

        [Test]
        public void IsHintVersionStale_MissingStamp_IsLenient()
        {
            // Pre-mechanism backlog is handled by hint_refresh_sweep, not by
            // a mass-runtime re-standardize storm.
            var json = JsonConvert.SerializeObject(new[]
            {
                new JObject { ["Target"] = new JObject { ["action"] = "click" } },
                new JObject(), // no Target at all (harness_dna style)
            });
            IntentHintLoader.IsHintVersionStale(json).Should().BeFalse();
        }

        [Test]
        public void IsHintVersionStale_InvalidOrEmptyJson_ReturnsFalse()
        {
            IntentHintLoader.IsHintVersionStale(null).Should().BeFalse();
            IntentHintLoader.IsHintVersionStale("").Should().BeFalse();
            IntentHintLoader.IsHintVersionStale("not-json{").Should().BeFalse(
                "malformed column is the quality gate's job, not staleness");
        }

        [Test]
        public async Task Apply_DbMode_DnaId_PreservesRecordIntentHint_ImmutabilityContract()
        {
            var json = BuildIntentHintsJsonDna(1, dnaId: "project_selector");
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            var loader = new IntentHintLoader("db", _bll);
            var steps = BuildSteps(1);

            await loader.ApplyDbIntentHintsAsync(steps, 100);

            steps[0].RecordIntentHint.Should().Be("recorded-hint-1");
            steps[0].IntentHint.Should().Contain("\"dna_id\":\"project_selector\"");
            steps[0].IntentHint.Should().NotBe("original-hint-1");
        }

        // ── ValidateLabelConsistency (P-Fix-FillLabelExtraction, 2026-09-03) ──
        //
        // Fill action text puts the VALUE in the first quoted position:
        //   "Fill 'AutoTest-123' into the input field with label or placeholder 'Volume'"
        // The old first-quote extraction rewrote intent_hint.label to the fill
        // VALUE → runtime failure "Input 'AutoTest-123' not found" (06:09 batch).
        // The fix extracts the quoted text AFTER "label or placeholder" for fill
        // actions; click/verify actions keep the first-quote convention.

        private static string BuildFlatHintJson(string label)
        {
            return new JObject
            {
                ["context"] = "page",
                ["action"] = "fill",
                ["target_type"] = "input",
                ["label"] = label,
            }.ToString(Formatting.None);
        }

        [Test]
        public void ValidateLabel_FillAction_ValueFirstFormat_ExtractsLabelAfterClause()
        {
            var action = "Fill 'AutoTest-1788386957' into the input field with label or placeholder 'Strategic Context'";
            var hint = BuildFlatHintJson("Strategic Context");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("Strategic Context",
                "fill label is the quote AFTER 'label or placeholder', not the first quote (the value)");
        }

        [Test]
        public void ValidateLabel_FillAction_ValueFirstFormat_RewritesCorruptedLabel()
        {
            // Simulates the drift scenario: label already corrupted to the fill value
            var action = "Fill 'AutoTest-1788386957' into the input field with label or placeholder 'Strategic Context'";
            var hint = BuildFlatHintJson("AutoTest-1788386957");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("Strategic Context",
                "corrupted label (fill value) must be rewritten to the real label");
        }

        [Test]
        public void ValidateLabel_FillBoundaryFormat_SingleQuoteIsLabel()
        {
            // Boundary format: "Fill 'project name *' with boundary value: backslash"
            // has a single quote that IS the label
            var action = "Fill 'project name *' with boundary value: backslash";
            var hint = BuildFlatHintJson("project name *");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("project name *",
                "boundary fill format's single quoted text is the label");
        }

        // ── ValidateLabelConsistency (P-Fix-ColumnReferenceNotLabel, 2026-09-18) ──
        //
        // Search-filter fill format (value FIRST, column reference LAST):
        //   "Fill '{AutoTest-...}' into the search input above the TaskBoardPage
        //    table to filter by the 'Due Date' column"
        // The last-quote fallback picked the column name and rewrote the correct
        // DB label → "Input 'Due Date' not found" (10 suite-1016737600871866368
        // cases, 2026-09-18 batch).

        [Test]
        public void ValidateLabel_FillSearchFilterFormat_ColumnReferenceNotLabel_KeepsDbLabel()
        {
            // Last quoted token 'Due Date' is a column reference ("the 'Due Date'
            // column"), not the input label — DB label must be kept.
            var action = "Fill 'AutoTest-1789693057' into the search input above the " +
                         "TaskBoardPage table to filter by the 'Due Date' column";
            var hint = BuildFlatHintJson("search input above the TaskBoardPage table");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("search input above the TaskBoardPage table",
                "last quoted token followed by 'column' is a column reference — DB label must not be rewritten");
        }

        [Test]
        public void ValidateLabel_FillSearchFilterFormat_NestedShape_KeepsDbLabel()
        {
            var action = "Fill 'AutoTest-1789692211' into the search input above the " +
                         "RfpAnalyzerPage table to filter by the 'Updated' column";
            var hint = new JObject
            {
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject
                    {
                        ["label"] = "search input above the RfpAnalyzerPage table",
                    },
                },
            }.ToString(Formatting.None);

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["target"]["semantic_locator"]["label"].ToString().Should()
                .Be("search input above the RfpAnalyzerPage table",
                    "nested label must be kept when the last quote is a column reference");
        }

        [Test]
        public void ValidateLabel_FillSearchFilterFormat_CorruptedLabel_ConservativeSkip()
        {
            // Even when the DB label is corrupted (here: the fill value), the
            // column-reference guard must NOT rewrite to the column name — the
            // real label ("search input above ...") is unquoted in the text, so
            // the conservative skip is strictly better than a wrong rewrite.
            var action = "Fill 'AutoTest-1789693057' into the search input above the " +
                         "TaskBoardPage table to filter by the 'Due Date' column";
            var hint = BuildFlatHintJson("AutoTest-1789693057");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("AutoTest-1789693057",
                "guard must skip the rewrite (never rewrite to the column reference)");
        }

        [Test]
        public void ValidateLabel_FillSearchFilterFormat_GenuineLabelLast_StillRewrites()
        {
            // Control: a fill whose LAST quoted token is genuinely the label
            // ("... into the 'Notes' input") is NOT followed by "column" — the
            // last-quote rewrite still applies. DB label "Notes box" is absent
            // from the text, so the LabelAlreadyInText guard (2026-09-03) does
            // not fire and the rewrite proceeds to the quoted label.
            var action = "Fill 'hello world' into the 'Notes' input on the contact form";
            var hint = BuildFlatHintJson("Notes box");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("Notes",
                "last-quote fallback still rewrites when the token is not a column reference");
        }

        [Test]
        public void ValidateLabel_ClickAction_KeepsFirstQuoteConvention()
        {
            var action = "Click 'Save Reference' button";
            var hint = BuildFlatHintJson("Save Reference");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("Save Reference",
                "click actions keep the first-quote convention");
        }

        [Test]
        public void ValidateLabel_ClickAction_RewritesMismatchedLabel()
        {
            var action = "Click 'Save Reference' button";
            var hint = BuildFlatHintJson("Save");  // phantom hardcoded label

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("Save Reference",
                "mismatched label is rewritten to the action's quoted text");
        }

        [Test]
        public void ValidateLabel_NestedLabelShape_RewritesSemanticLocatorLabel()
        {
            var action = "Fill 'AutoTest-123' into the input field with label or placeholder 'Volume'";
            var hint = new JObject
            {
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject
                    {
                        ["label"] = "AutoTest-123",
                    },
                },
            }.ToString(Formatting.None);

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["target"]["semantic_locator"]["label"].ToString().Should().Be("Volume",
                "nested target.semantic_locator.label must be rewritten too");
        }

        [Test]
        public void ValidateLabel_NoQuotedText_ReturnsOriginal()
        {
            var action = "Navigate to the reference page";
            var hint = BuildFlatHintJson("Reference");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            result.Should().Be(hint, "no quoted text in action → skip validation");
        }

        [Test]
        public void ValidateLabel_InvalidJson_ReturnsOriginal()
        {
            var action = "Click 'Submit' button";
            const string hint = "not-valid-json";

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            result.Should().Be(hint, "JSON parse failure → return original (regression-safe)");
        }

        // ── ValidateLabelConsistency (P-Fix-LabelAlreadyInText, 2026-09-03) ──
        //
        // Fill format with label FIRST and value LAST:
        //   "fill 'Deliverable Type' input with value 'AutoTest-{timestamp}'"
        // The last-quote fallback (no "label or placeholder" clause) grabs the
        // fill VALUE. The guard keeps the DB label when it already appears
        // verbatim in the action text. Evidence: batch 1015590441296338944,
        // case 1015552671899324416 — label 'Deliverable Type' was rewritten to
        // 'AutoTest-1788407642' → "Input 'AutoTest-1788407642' not found".

        [Test]
        public void ValidateLabel_FillLabelFirstFormat_KeepsDbLabelPresentInText()
        {
            // Label comes FIRST, value LAST — last-quote fallback would pick
            // the resolved value 'AutoTest-1788407642' and corrupt the label.
            var action = "fill 'Deliverable Type' input with value 'AutoTest-1788407642'";
            var hint = BuildFlatHintJson("Deliverable Type");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("Deliverable Type",
                "DB label already present verbatim in action text — positional heuristic must not rewrite it");
        }

        [Test]
        public void ValidateLabel_FillLabelFirstFormat_NestedShape_KeepsDbLabel()
        {
            var action = "fill 'Deliverable Type' input with value 'AutoTest-1788407642'";
            var hint = new JObject
            {
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject
                    {
                        ["label"] = "Deliverable Type",
                    },
                },
            }.ToString(Formatting.None);

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["target"]["semantic_locator"]["label"].ToString().Should().Be("Deliverable Type",
                "nested label already present verbatim in action text — keep it");
        }

        [Test]
        public void ValidateLabel_ClauseMatch_StillRewritesCorruptedLabel_GuardScopedToFallback()
        {
            // quotedFromClause=true must bypass the guard: the clause is the
            // deterministic generation contract, so a label corrupted to the
            // fill value (which IS in the text) must still be rewritten.
            var action = "Fill 'AutoTest-1788386957' into the input field with label or placeholder 'Strategic Context'";
            var hint = BuildFlatHintJson("AutoTest-1788386957");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("Strategic Context",
                "clause-extracted label is trustworthy — guard must not block the rewrite");
        }

        [Test]
        public void ValidateLabel_FillLabelFirstFormat_GenuinelyWrongLabel_StillRewrites()
        {
            // DB label NOT present in action text → guard does not apply →
            // rewrite proceeds (positional heuristic best effort).
            var action = "fill 'Deliverable Type' input with value 'AutoTest-1788407642'";
            var hint = BuildFlatHintJson("Some Phantom Label");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().NotBe("Some Phantom Label",
                "label absent from action text must still be corrected");
        }

        // ── ValidateValueConsistency (P-Fix-DynamicValueStaleHint, 2026-09-15) ──
        //
        // DB hint carries a RESOLVED literal value frozen at a previous run
        // (placeholder lost in sediment) while the runtime-resolved action text
        // carries the fresh per-run value. Shape-equal tokens (digit runs /
        // {timestamp} collapsed to '#') are refreshed from the text; everything
        // else is left untouched. Evidence: runGuid=83f3e830 case
        // 1018770137785962496 — steps 6/7/8 verified stale tokens
        // 'AutoTest-1789357264' (2026-09-14 11:41) instead of the run's
        // 'AutoTest-1789419527' (2026-09-15 04:59).

        private static string BuildValueHintJson(string action, string value, bool includeNestedTargetValue = true)
        {
            var jo = new JObject
            {
                ["context"] = "form",
                ["action"] = action,
                ["target_type"] = "input",
                ["label"] = "Title *",
                ["value"] = value,
            };
            if (includeNestedTargetValue)
            {
                jo["target"] = new JObject
                {
                    ["type"] = "input",
                    ["label"] = "Title *",
                    ["value"] = value,
                };
            }
            return jo.ToString(Formatting.None);
        }

        [Test]
        public void ValidateValue_FillStaleTimestamp_RewritesFlatAndNestedValue()
        {
            // Primary regression: hint frozen at yesterday's run, text resolved fresh.
            var action = "Fill 'AutoTest-1789419527' into the input field with label or placeholder 'Title *'";
            var hint = BuildValueHintJson("fill", "AutoTest-1789357264");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["value"].ToString().Should().Be("AutoTest-1789419527",
                "stale dynamic value must be refreshed from the resolved action text");
            parsed["target"]["value"].ToString().Should().Be("AutoTest-1789419527",
                "nested target.value must be refreshed too");
            parsed["label"].ToString().Should().Be("Title *",
                "label (locator) must NOT be touched by the value validator");
        }

        [Test]
        public void ValidateValue_VerifyStaleToken_Rewrites()
        {
            var action = "Verify no row containing 'AutoTest-1789419527' appears in the table";
            var hint = BuildValueHintJson("verify", "AutoTest-1789357264");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["value"].ToString().Should().Be("AutoTest-1789419527",
                "verify steps share the same stale-hint failure mode");
        }

        [Test]
        public void ValidateValue_ValueAlreadyVerbatimInText_ReturnsUnchanged()
        {
            // Multi-token verify: first quoted token is a COLUMN name, the value
            // appears later. Value already consistent → must not be hijacked.
            var action = "Verify the 'Status' column of the new row displays 'Completed'";
            var hint = BuildValueHintJson("verify", "Completed");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            result.Should().Be(hint,
                "value already present verbatim in the action text is consistent");
        }

        [Test]
        public void ValidateValue_ShapeUnequalMismatch_NotRewritten()
        {
            // Genuinely different static values are NOT auto-rewritten —
            // conservative policy, logged for upstream diagnostics.
            var action = "Fill 'brand new data' into the input field with label or placeholder 'Title *'";
            var hint = BuildValueHintJson("fill", "old static value");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            result.Should().Be(hint,
                "shape-unequal mismatch must not be auto-rewritten");
        }

        [Test]
        public void ValidateValue_LabelFirstFormat_RewritesValueFromValueToken()
        {
            // Label FIRST, value LAST format: the shape-equal scan must find the
            // VALUE token (not hijack by position) and rewrite only the value.
            var action = "fill 'Deliverable Type' input with value 'AutoTest-1789419527'";
            var hint = BuildValueHintJson("fill", "AutoTest-1788407642", includeNestedTargetValue: false);

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["value"].ToString().Should().Be("AutoTest-1789419527",
                "shape-equal scan finds the value token regardless of quote position");
        }

        [Test]
        public void ValidateValue_PlaceholderHint_MatchesResolvedText()
        {
            // Hint still carries the '{timestamp}' placeholder (well-behaved
            // sediment): placeholder shape ≡ resolved digits shape → refreshed.
            // This makes the validator idempotent with the variableReplacer path.
            var action = "Fill 'AutoTest-1789419527' into the input field with label or placeholder 'Title *'";
            var hint = BuildValueHintJson("fill", "AutoTest-{timestamp}");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["value"].ToString().Should().Be("AutoTest-1789419527",
                "placeholder-form values resolve to the same fresh token");
        }

        [Test]
        public void ValidateValue_ClickAction_Skipped()
        {
            var action = "Click 'Submit' button";
            var hint = BuildValueHintJson("click", "some-value");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            result.Should().Be(hint, "non-value actions must be skipped");
        }

        [Test]
        public void ValidateValue_InvalidJson_ReturnsOriginal()
        {
            var action = "Fill 'AutoTest-1789419527' into the input field with label or placeholder 'Title *'";
            const string hint = "not-valid-json";

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            result.Should().Be(hint, "JSON parse failure → return original (regression-safe)");
        }

        // ── P-Fix-ApostropheQuotePairing (2026-09-18) ─────────────────────────
        //
        // Naive quote pairing '([^']+)' shifts at possessive apostrophes:
        // "Verify the row's 'Task' field equals 'updated_1789685323'" pairs
        // ('s ') and (' field equals '), so the real value token was never in
        // the token list. ValidateValueConsistency then refused the refresh
        // ("not shape-equal") and the verify step compared a STALE timestamp
        // token (evidence: runGuid=6de28039 case 1015990042570657792 and the
        // whole P2 Edit #1-#9 cluster, 2026-09-18 06:48-06:50 — "Cell text
        // mismatch" on updated_1789685311 vs actual updated_1789685323).

        [Test]
        public void ValidateValue_VerifyWithPossessiveApostrophe_RewritesStaleValue()
        {
            // Exact P2 regression: hint frozen mid-run by the harness
            // standardizer, text resolved fresh at execution.
            var action = "Verify the row's 'Task' field equals 'updated_1789685323'";
            var hint = BuildValueHintJson("verify", "updated_1789685311");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["value"].ToString().Should().Be("updated_1789685323",
                "possessive apostrophe must not shift quote pairing — the fresh value token is discoverable");
            parsed["target"]["value"].ToString().Should().Be("updated_1789685323",
                "nested target.value must be refreshed too");
        }

        [Test]
        public void ValidateValue_VerifyWithPossessiveApostrophe_ColumnTokenNotHijacked()
        {
            // The column token 'Task' is quoted BEFORE the value token; the
            // shape-equal scan must pick the value token (shape 'updated_#'),
            // never the short column name.
            var action = "Verify the row's 'Task' still equals 'updated_1789685323'";
            var hint = BuildValueHintJson("verify", "updated_1789685311");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["value"].ToString().Should().Be("updated_1789685323",
                "shape-equal scan targets the value token, not the column token");
        }

        [Test]
        public void ValidateValue_PossessiveApostrophe_NoShapeEqualToken_Unchanged()
        {
            // Conservative policy intact: possessive handling must not invent
            // rewrites when the remaining tokens are genuinely different.
            var action = "Verify the row's 'Task' field equals 'brand new data'";
            var hint = BuildValueHintJson("verify", "old static value");

            var result = IntentHintLoader.ValidateValueConsistency(action, hint);

            result.Should().Be(hint,
                "shape-unequal mismatch still must not be auto-rewritten");
        }

        [Test]
        public void ValidateLabel_VerifyWithPossessiveApostrophe_KeepsCorrectLabel()
        {
            // Label-drift regression: the naive pairing rewrote the DB label
            // 'Task' to the mangled first token "s " (trailing space) on every
            // verify step whose text contains a possessive ("row's").
            var action = "Verify the row's 'Task' field equals 'updated_1789685323'";
            var hint = BuildFlatHintJson("Task");

            var result = IntentHintLoader.ValidateLabelConsistency(action, hint);

            var parsed = JObject.Parse(result);
            parsed["label"].ToString().Should().Be("Task",
                "first apostrophe-aware token is 'Task', not the mangled 's ' — label stays intact");
        }
    }
}
