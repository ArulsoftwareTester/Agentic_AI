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

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// IntentHintBLL unit tests — Task 7.7 (SubTask 7.7).
    ///
    /// Coverage:
    ///   - GetIntentHintsAsync: case exists with valid JSON / NULL IntentHints
    ///     (returns empty list — case needs harness standardize, Task 5) /
    ///     empty string / case not found / caseId <= 0 / invalid JSON
    ///   - UpdateIntentHintsAsync: valid JSON / invalid JSON / null json (clear) /
    ///     empty array / per-step eligible → case-level aggregate / case not found /
    ///     caseId <= 0 / obtainedAt default / invalid source
    ///   - SetLlmFallbackEligibleAsync: case not found / NULL IntentHints (just toggles flag) /
    ///     valid IntentHints JSON syncs per-step flags / invalid JSON logs warn + continues /
    ///     caseId <= 0
    ///   - GetCasesByHarnessTimeAsync: happy path desc/asc / service throws
    ///   - GetCasesByLlmEligibleAsync: happy path true/false / service throws
    ///
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness/spec.md Task 7
    /// </summary>
    [TestFixture]
    public class IntentHintBLLTests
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
        /// Build a serialized IntentHintEntry[] JSON string with the given per-step
        /// eligible flags. Target is a minimal flat-format intent_hint dict.
        /// </summary>
        private static string BuildIntentHintsJson(params bool[] perStepEligible)
        {
            var entries = new List<IntentHintEntry>();
            for (int i = 0; i < perStepEligible.Length; i++)
            {
                entries.Add(new IntentHintEntry
                {
                    StepNo = i + 1,
                    Action = "click",
                    Target = new JObject
                    {
                        ["context"] = "page",
                        ["action"] = "click",
                        ["target_type"] = "button",
                        ["label"] = $"Button{i + 1}",
                    },
                    LlmFallbackEligible = perStepEligible[i],
                    Source = "harness_standardize",
                });
            }
            return JsonConvert.SerializeObject(entries);
        }

        private static TestCaseEntity BuildEntityWithIntentHints(string intentHintsJson, DateTime? obtainedAt = null)
        {
            return new TestCaseEntity
            {
                Id = 100,
                IntentHints = intentHintsJson,
                IntentHintObtainedAt = obtainedAt ?? new DateTime(2026, 8, 13, 14, 30, 0, DateTimeKind.Utc),
                LlmFallbackEligible = false,
            };
        }

        // ── GetIntentHintsAsync ───────────────────────────────────────────────

        [Test]
        public async Task GetIntentHintsAsync_ValidJson_ReturnsEntries()
        {
            // Arrange
            var json = BuildIntentHintsJson(false, true);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));

            // Act
            var result = await _bll.GetIntentHintsAsync(100);

            // Assert
            result.Tag.Should().Be(1);
            result.Data.Should().NotBeNull();
            result.Data.Count.Should().Be(2);
            result.Data[0].StepNo.Should().Be(1);
            result.Data[0].LlmFallbackEligible.Should().BeFalse();
            result.Data[1].StepNo.Should().Be(2);
            result.Data[1].LlmFallbackEligible.Should().BeTrue();
        }

        [Test]
        public async Task GetIntentHintsAsync_NullIntentHints_ReturnsEmptyList_NeedsHarnessStandardize()
        {
            // Arrange — IntentHints column is NULL (case not yet harnessed).
            // Spec: unify-harness-update-flow-and-promote-intenthint Task 5 — TSC
            // synthesis fallback removed; NULL IntentHints returns an empty list
            // (NOT synthesized entries), signaling the case needs harness standardize.
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(null));

            // Act
            var result = await _bll.GetIntentHintsAsync(100);

            // Assert: Tag=1 + empty list (not null, not synthesized entries)
            result.Tag.Should().Be(1);
            result.Data.Should().NotBeNull();
            result.Data.Should().BeEmpty("NULL IntentHints returns empty list, not synthesized entries");
            result.Message.Should().Contain("IntentHints is NULL");
        }

        [Test]
        public async Task GetIntentHintsAsync_EmptyStringIntentHints_ReturnsEmptyList()
        {
            // Arrange — IntentHints column is empty string (treated same as NULL)
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(""));

            // Act
            var result = await _bll.GetIntentHintsAsync(100);

            // Assert — empty string treated same as NULL → empty list
            result.Tag.Should().Be(1);
            result.Data.Should().NotBeNull();
            result.Data.Should().BeEmpty();
        }

        [Test]
        public async Task GetIntentHintsAsync_EmptyJsonArray_ReturnsEmptyList()
        {
            // Arrange — IntentHints column is "[]" (valid empty array)
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints("[]"));

            // Act
            var result = await _bll.GetIntentHintsAsync(100);

            // Assert
            result.Tag.Should().Be(1);
            result.Data.Should().NotBeNull();
            result.Data.Count.Should().Be(0);
        }

        [Test]
        public async Task GetIntentHintsAsync_CaseNotFound_ReturnsTag0()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.GetEntity(999))
                .ReturnsAsync((TestCaseEntity)null);

            // Act
            var result = await _bll.GetIntentHintsAsync(999);

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("not found");
        }

        [Test]
        public async Task GetIntentHintsAsync_ZeroCaseId_ReturnsTag0()
        {
            // Act
            var result = await _bll.GetIntentHintsAsync(0);

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("caseId must be positive");
        }

        [Test]
        public async Task GetIntentHintsAsync_NegativeCaseId_ReturnsTag0()
        {
            // Act
            var result = await _bll.GetIntentHintsAsync(-5);

            // Assert
            result.Tag.Should().Be(0);
        }

        [Test]
        public async Task GetIntentHintsAsync_InvalidJson_ReturnsTag0()
        {
            // Arrange — IntentHints column contains malformed JSON
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints("not valid json {{{"));

            // Act
            var result = await _bll.GetIntentHintsAsync(100);

            // Assert: parse failure → catch block → Tag=0
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("Failed to read IntentHints");
        }

        // ── UpdateIntentHintsAsync ────────────────────────────────────────────

        [Test]
        public async Task UpdateIntentHintsAsync_ValidJson_AllEligibleFalse_UpdatesWithCaseLevelFalse()
        {
            // Arrange — all 3 steps have LlmFallbackEligible=false → case-level aggregate = false
            var json = BuildIntentHintsJson(false, false, false);
            _serviceMock
                .Setup(s => s.UpdateIntentHintsFieldsAsync(100, json, It.IsAny<DateTime>()))
                .ReturnsAsync(1);
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, false))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, json, DateTime.UtcNow, "harness_standardize");

            // Assert
            result.Tag.Should().Be(1);
            result.Data.Should().Be(1);
            _serviceMock.Verify(s => s.UpdateIntentHintsFieldsAsync(100, json, It.IsAny<DateTime>()), Times.Once);
            // Case-level eligible must be synced to false (aggregate of per-step flags)
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(100, false), Times.Once);
        }

        [Test]
        public async Task UpdateIntentHintsAsync_AnyStepEligibleTrue_CaseLevelTrue()
        {
            // Arrange — one step eligible=true → case-level aggregate = true
            var json = BuildIntentHintsJson(false, true, false);
            _serviceMock
                .Setup(s => s.UpdateIntentHintsFieldsAsync(100, json, It.IsAny<DateTime>()))
                .ReturnsAsync(1);
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, true))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, json, DateTime.UtcNow, "harness_standardize");

            // Assert
            result.Tag.Should().Be(1);
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(100, true), Times.Once);
        }

        [Test]
        public async Task UpdateIntentHintsAsync_EmptyArray_UpdatesWithCaseLevelFalse()
        {
            // Arrange — "[]" is a valid empty array (case with 0 harnessed steps)
            _serviceMock
                .Setup(s => s.UpdateIntentHintsFieldsAsync(100, "[]", It.IsAny<DateTime>()))
                .ReturnsAsync(1);
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, false))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, "[]", DateTime.UtcNow, "harness_standardize");

            // Assert
            result.Tag.Should().Be(1);
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(100, false), Times.Once);
        }

        [Test]
        public async Task UpdateIntentHintsAsync_NullJson_ClearsIntentHints_CaseLevelFalse()
        {
            // Arrange — null json clears IntentHints column
            _serviceMock
                .Setup(s => s.UpdateIntentHintsFieldsAsync(100, null, It.IsAny<DateTime>()))
                .ReturnsAsync(1);
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, false))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, null, DateTime.UtcNow, "harness_standardize");

            // Assert
            result.Tag.Should().Be(1);
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(100, false), Times.Once);
        }

        [Test]
        public async Task UpdateIntentHintsAsync_InvalidJson_ReturnsTag0_NoServiceCall()
        {
            // Arrange — malformed JSON should fail validation before any DB call
            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, "not valid json {{{", DateTime.UtcNow, "harness_standardize");

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("not valid IntentHintEntry[] JSON");
            _serviceMock.Verify(s => s.UpdateIntentHintsFieldsAsync(It.IsAny<long>(), It.IsAny<string>(), It.IsAny<DateTime>()), Times.Never);
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(It.IsAny<long>(), It.IsAny<bool>()), Times.Never);
        }

        [Test]
        public async Task UpdateIntentHintsAsync_CaseNotFound_ReturnsTag0()
        {
            // Arrange — service returns 0 rows (case not found / deleted)
            var json = BuildIntentHintsJson(false);
            _serviceMock
                .Setup(s => s.UpdateIntentHintsFieldsAsync(100, json, It.IsAny<DateTime>()))
                .ReturnsAsync(0);

            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, json, DateTime.UtcNow, "harness_standardize");

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("not found or deleted");
            // SetLlmFallbackEligibleAsync must NOT be called when case doesn't exist
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(It.IsAny<long>(), It.IsAny<bool>()), Times.Never);
        }

        [Test]
        public async Task UpdateIntentHintsAsync_ZeroCaseId_ReturnsTag0()
        {
            // Act
            var result = await _bll.UpdateIntentHintsAsync(0, "[]", DateTime.UtcNow, "harness_standardize");

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("caseId must be positive");
        }

        [Test]
        public async Task UpdateIntentHintsAsync_DefaultObtainedAt_ReturnsTag0()
        {
            // Act — default(DateTime) is rejected
            var result = await _bll.UpdateIntentHintsAsync(100, "[]", default(DateTime), "harness_standardize");

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("obtainedAt must be set");
        }

        [Test]
        public async Task UpdateIntentHintsAsync_NullSource_ReturnsTag0()
        {
            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, "[]", DateTime.UtcNow, null);

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("source must be one of");
        }

        [Test]
        public async Task UpdateIntentHintsAsync_EmptySource_ReturnsTag0()
        {
            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, "[]", DateTime.UtcNow, "");

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("source must be one of");
        }

        [Test]
        public async Task UpdateIntentHintsAsync_InvalidSource_ReturnsTag0()
        {
            // Act — "unknown_source" is not in ValidSources set
            var result = await _bll.UpdateIntentHintsAsync(100, "[]", DateTime.UtcNow, "unknown_source");

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("source must be one of");
        }

        [Test]
        public async Task UpdateIntentHintsAsync_AllSourcesAccepted(
            [Values("harness_standardize", "harness_resolver", "manual_edit", "recording")] string source)
        {
            // Arrange — all 4 source values are valid
            _serviceMock
                .Setup(s => s.UpdateIntentHintsFieldsAsync(100, "[]", It.IsAny<DateTime>()))
                .ReturnsAsync(1);
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, false))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.UpdateIntentHintsAsync(100, "[]", DateTime.UtcNow, source);

            // Assert
            result.Tag.Should().Be(1);
        }

        // ── SetLlmFallbackEligibleAsync ───────────────────────────────────────

        [Test]
        public async Task SetLlmFallbackEligibleAsync_ZeroCaseId_ReturnsTag0()
        {
            // Act
            var result = await _bll.SetLlmFallbackEligibleAsync(0, true);

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("caseId must be positive");
        }

        [Test]
        public async Task SetLlmFallbackEligibleAsync_CaseNotFound_ReturnsTag0()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.GetEntity(999))
                .ReturnsAsync((TestCaseEntity)null);

            // Act
            var result = await _bll.SetLlmFallbackEligibleAsync(999, true);

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("not found");
        }

        [Test]
        public async Task SetLlmFallbackEligibleAsync_NullIntentHints_JustTogglesFlag()
        {
            // Arrange — legacy case with NULL IntentHints (no per-step sync needed)
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(null));
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, true))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.SetLlmFallbackEligibleAsync(100, true);

            // Assert
            result.Tag.Should().Be(1);
            // UpdateIntentHintsFieldsAsync should NOT be called (no JSON to sync)
            _serviceMock.Verify(s => s.UpdateIntentHintsFieldsAsync(It.IsAny<long>(), It.IsAny<string>(), It.IsAny<DateTime>()), Times.Never);
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(100, true), Times.Once);
        }

        [Test]
        public async Task SetLlmFallbackEligibleAsync_ValidJson_SyncsPerStepFlags()
        {
            // Arrange — IntentHints has 2 steps with eligible=false; we toggle to true
            var json = BuildIntentHintsJson(false, false);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            _serviceMock
                .Setup(s => s.UpdateIntentHintsFieldsAsync(100, It.IsAny<string>(), It.IsAny<DateTime>()))
                .ReturnsAsync(1);
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, true))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.SetLlmFallbackEligibleAsync(100, true);

            // Assert
            result.Tag.Should().Be(1);
            // UpdateIntentHintsFieldsAsync called once with the synced JSON (per-step flags = true)
            _serviceMock.Verify(s => s.UpdateIntentHintsFieldsAsync(100, It.Is<string>(j => j.Contains("\"LlmFallbackEligible\":true")), It.IsAny<DateTime>()), Times.Once);
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(100, true), Times.Once);
        }

        [Test]
        public async Task SetLlmFallbackEligibleAsync_AllStepsAlreadyEligible_NoJsonUpdate()
        {
            // Arrange — all per-step flags already match the new value → no JSON update needed
            var json = BuildIntentHintsJson(true, true);
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints(json));
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, true))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.SetLlmFallbackEligibleAsync(100, true);

            // Assert
            result.Tag.Should().Be(1);
            // UpdateIntentHintsFieldsAsync NOT called (no per-step flag changed)
            _serviceMock.Verify(s => s.UpdateIntentHintsFieldsAsync(It.IsAny<long>(), It.IsAny<string>(), It.IsAny<DateTime>()), Times.Never);
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(100, true), Times.Once);
        }

        [Test]
        public async Task SetLlmFallbackEligibleAsync_InvalidJson_LogsWarn_StillTogglesFlag()
        {
            // Arrange — IntentHints contains malformed JSON; per-step sync fails but
            // case-level toggle must still proceed (flag is the authoritative filter)
            _serviceMock
                .Setup(s => s.GetEntity(100))
                .ReturnsAsync(BuildEntityWithIntentHints("not valid json {{{"));
            _serviceMock
                .Setup(s => s.SetLlmFallbackEligibleAsync(100, true))
                .ReturnsAsync(1);

            // Act
            var result = await _bll.SetLlmFallbackEligibleAsync(100, true);

            // Assert: case-level toggle succeeds even though JSON sync failed
            result.Tag.Should().Be(1);
            _serviceMock.Verify(s => s.SetLlmFallbackEligibleAsync(100, true), Times.Once);
        }

        // ── GetCasesByHarnessTimeAsync ────────────────────────────────────────

        [Test]
        public async Task GetCasesByHarnessTimeAsync_HappyPath_ReturnsList()
        {
            // Arrange
            var expectedCases = new List<TestCaseEntity>
            {
                new TestCaseEntity { Id = 1, IntentHintObtainedAt = new DateTime(2026, 8, 13) },
                new TestCaseEntity { Id = 2, IntentHintObtainedAt = new DateTime(2026, 8, 12) },
            };
            _serviceMock
                .Setup(s => s.GetCasesByHarnessTimeAsync(50, "desc"))
                .ReturnsAsync(expectedCases);

            // Act
            var result = await _bll.GetCasesByHarnessTimeAsync(50, "desc");

            // Assert
            result.Tag.Should().Be(1);
            result.Data.Should().NotBeNull();
            result.Data.Count.Should().Be(2);
            result.Total.Should().Be(2);
        }

        [Test]
        public async Task GetCasesByHarnessTimeAsync_AscSortOrder_PassesThrough()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.GetCasesByHarnessTimeAsync(50, "asc"))
                .ReturnsAsync(new List<TestCaseEntity>());

            // Act
            var result = await _bll.GetCasesByHarnessTimeAsync(50, "asc");

            // Assert
            result.Tag.Should().Be(1);
            _serviceMock.Verify(s => s.GetCasesByHarnessTimeAsync(50, "asc"), Times.Once);
        }

        [Test]
        public async Task GetCasesByHarnessTimeAsync_NullProjectId_PassesThrough()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.GetCasesByHarnessTimeAsync(null, "desc"))
                .ReturnsAsync(new List<TestCaseEntity>());

            // Act
            var result = await _bll.GetCasesByHarnessTimeAsync(null, "desc");

            // Assert
            result.Tag.Should().Be(1);
            _serviceMock.Verify(s => s.GetCasesByHarnessTimeAsync(null, "desc"), Times.Once);
        }

        [Test]
        public async Task GetCasesByHarnessTimeAsync_ServiceThrows_ReturnsTag0()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.GetCasesByHarnessTimeAsync(It.IsAny<long?>(), It.IsAny<string>()))
                .ThrowsAsync(new InvalidOperationException("DB down"));

            // Act
            var result = await _bll.GetCasesByHarnessTimeAsync(50, "desc");

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("DB down");
        }

        // ── GetCasesByLlmEligibleAsync ────────────────────────────────────────

        [Test]
        public async Task GetCasesByLlmEligibleAsync_EligibleTrue_ReturnsList()
        {
            // Arrange
            var expectedCases = new List<TestCaseEntity>
            {
                new TestCaseEntity { Id = 1, LlmFallbackEligible = true },
            };
            _serviceMock
                .Setup(s => s.GetCasesByLlmEligibleAsync(50, true))
                .ReturnsAsync(expectedCases);

            // Act
            var result = await _bll.GetCasesByLlmEligibleAsync(50, true);

            // Assert
            result.Tag.Should().Be(1);
            result.Data.Should().NotBeNull();
            result.Data.Count.Should().Be(1);
            result.Total.Should().Be(1);
        }

        [Test]
        public async Task GetCasesByLlmEligibleAsync_EligibleFalse_ReturnsList()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.GetCasesByLlmEligibleAsync(50, false))
                .ReturnsAsync(new List<TestCaseEntity>());

            // Act
            var result = await _bll.GetCasesByLlmEligibleAsync(50, false);

            // Assert
            result.Tag.Should().Be(1);
            _serviceMock.Verify(s => s.GetCasesByLlmEligibleAsync(50, false), Times.Once);
        }

        [Test]
        public async Task GetCasesByLlmEligibleAsync_NullProjectId_PassesThrough()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.GetCasesByLlmEligibleAsync(null, true))
                .ReturnsAsync(new List<TestCaseEntity>());

            // Act
            var result = await _bll.GetCasesByLlmEligibleAsync(null, true);

            // Assert
            result.Tag.Should().Be(1);
            _serviceMock.Verify(s => s.GetCasesByLlmEligibleAsync(null, true), Times.Once);
        }

        [Test]
        public async Task GetCasesByLlmEligibleAsync_ServiceThrows_ReturnsTag0()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.GetCasesByLlmEligibleAsync(It.IsAny<long?>(), It.IsAny<bool>()))
                .ThrowsAsync(new InvalidOperationException("Connection refused"));

            // Act
            var result = await _bll.GetCasesByLlmEligibleAsync(50, true);

            // Assert
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("Connection refused");
        }
    }
}
