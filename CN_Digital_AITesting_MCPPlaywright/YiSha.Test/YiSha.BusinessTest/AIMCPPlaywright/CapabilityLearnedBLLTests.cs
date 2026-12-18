using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// CapabilityLearnedBLL unit tests — C1-Fix: verified_run intent_hint sedimentation.
    ///
    /// Coverage:
    ///   - UpsertVerifiedRunAsync: new record → inserts with Source="verified_run", Confidence=0.7
    ///   - UpsertVerifiedRunAsync: existing recording-source record → upgrades to verified_run
    ///   - UpsertVerifiedRunAsync: existing high-confidence record → keeps confidence (no downgrade)
    ///   - UpsertVerifiedRunAsync: empty context/action → validation rejects (Tag=0)
    ///
    /// Spec: recording-human-in-the-loop/spec.md §10.1 断点 C1
    /// </summary>
    [TestFixture]
    public class CapabilityLearnedBLLTests
    {
        private Mock<CapabilityLearnedService> _serviceMock;
        private CapabilityLearnedBLL _bll;
        private List<CapabilityLearnedEntity> _storage;
        private long _nextId;

        [SetUp]
        public void Setup()
        {
            _storage = new List<CapabilityLearnedEntity>();
            _nextId = 1;
            _serviceMock = new Mock<CapabilityLearnedService>();

            /* Mock UpsertVerifiedRunAsync: simulate the real service's dedup+update/insert logic.
             * Dedup key: Project + Context + Action + TargetType (regardless of SelectorHash).
             * If existing → upgrade to verified_run. If none → insert new.
             *
             * P5 (v6 Spec): mock now accepts the new optional templateHash parameter.
             * We don't assert it here (kept simple for C1-Fix tests) — see
             * OrchestratorTemplateHashP5Tests.cs for templateHash-specific coverage. */
            _serviceMock
                .Setup(s => s.UpsertVerifiedRunAsync(
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>()))
                .Returns<string, string, string, string, string, string>(
                    (project, context, action, targetType, intentHintJson, templateHash) =>
                    {
                        string normalizedTargetType = targetType ?? "";

                        var existing = _storage
                            .Where(e => e.Project == project
                                && e.Context == context
                                && e.Action == action
                                && e.TargetType == normalizedTargetType
                                && e.BaseIsDelete == 0)
                            .OrderBy(e => e.Source == "verified_run" ? 0 : 1)
                            .ThenByDescending(e => e.Confidence)
                            .FirstOrDefault();

                        if (existing != null)
                        {
                            existing.IntentHintJson = intentHintJson;
                            existing.Source = "verified_run";
                            if (existing.Confidence < 0.7m)
                            {
                                existing.Confidence = 0.7m;
                            }
                            /* P5: refresh templateHash on update (matches real service behavior) */
                            if (!string.IsNullOrEmpty(templateHash))
                            {
                                existing.TemplateHash = templateHash;
                            }
                            existing.Status = "active";
                            existing.LastUsedAt = DateTime.Now;
                            return Task.FromResult(false);
                        }

                        var entity = new CapabilityLearnedEntity
                        {
                            Id = _nextId++,
                            Project = project,
                            Context = context,
                            Action = action,
                            TargetType = normalizedTargetType,
                            Selector = "",
                            SelectorHash = "",
                            IntentHintJson = intentHintJson,
                            Confidence = 0.7m,
                            Source = "verified_run",
                            HitCount = 0,
                            OccurrenceCount = 1,
                            Status = "active",
                            /* P5: stamp templateHash on insert (empty string = wildcard) */
                            TemplateHash = templateHash ?? "",
                            LastUsedAt = DateTime.Now,
                            BaseIsDelete = 0
                        };
                        _storage.Add(entity);
                        return Task.FromResult(true);
                    });

            /* Inject mock service via internal constructor */
            _bll = new CapabilityLearnedBLL(_serviceMock.Object);
        }

        /// <summary>
        /// Scenario: no existing record → inserts new with Source="verified_run", Confidence=0.7.
        /// </summary>
        [Test]
        public async Task UpsertVerifiedRunAsync_NewRecord_InsertsWithSourceVerifiedRun()
        {
            var result = await _bll.UpsertVerifiedRunAsync(
                project: "oneforma",
                context: "form",
                action: "click",
                targetType: "button",
                intentHintJson: "{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Submit\"}");

            result.Tag.Should().Be(1, "Tag=1 means success");
            result.Data.Should().BeTrue("new record should be inserted");
            _storage.Should().HaveCount(1, "one record inserted");

            var record = _storage[0];
            record.Source.Should().Be("verified_run", "C1-Fix source tag");
            record.Confidence.Should().Be(0.7m, "initial verified_run confidence");
            record.IntentHintJson.Should().Contain("\"action\":\"click\"");
            record.IntentHintJson.Should().Contain("\"label\":\"Submit\"");
            record.Status.Should().Be("active");
            record.Project.Should().Be("oneforma", "project key passed through");
            record.Selector.Should().BeEmpty("LLM path has no fixed selector");
            record.SelectorHash.Should().BeEmpty("LLM path has no selector hash");
        }

        /// <summary>
        /// Scenario: existing recording-source record → upgrades to verified_run with new IntentHintJson.
        /// </summary>
        [Test]
        public async Task UpsertVerifiedRunAsync_ExistingRecordingRecord_UpdatesToVerifiedRun()
        {
            /* Pre-populate with a recording-source record (has selector) */
            _storage.Add(new CapabilityLearnedEntity
            {
                Id = _nextId++,
                Project = "oneforma",
                Context = "form",
                Action = "click",
                TargetType = "button",
                Selector = ".btn-submit",
                SelectorHash = "abc12345",
                IntentHintJson = "{\"action\":\"click\",\"target_type\":\"button\"}",
                Confidence = 0.7m,
                Source = "recording",
                HitCount = 2,
                OccurrenceCount = 1,
                Status = "active",
                LastUsedAt = DateTime.Now.AddDays(-1),
                BaseIsDelete = 0
            });

            var result = await _bll.UpsertVerifiedRunAsync(
                project: "oneforma",
                context: "form",
                action: "click",
                targetType: "button",
                intentHintJson: "{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Submit\"}");

            result.Tag.Should().Be(1, "Tag=1 means success");
            result.Data.Should().BeFalse("existing record should be updated, not inserted");
            _storage.Should().HaveCount(1, "no new record added — existing upgraded");

            var record = _storage[0];
            record.Source.Should().Be("verified_run", "recording record upgraded to verified_run");
            record.IntentHintJson.Should().Contain("\"label\":\"Submit\"",
                "IntentHintJson updated with verified hint containing business semantics");
            record.Confidence.Should().Be(0.7m, "confidence unchanged (already at 0.7)");
            record.Status.Should().Be("active");
        }

        /// <summary>
        /// Scenario: existing record with Confidence=0.85 (> 0.7) → keeps 0.85, does not lower to 0.7.
        /// </summary>
        [Test]
        public async Task UpsertVerifiedRunAsync_ExistingHighConfidence_KeepsConfidence()
        {
            /* Pre-populate with a record that has Confidence=0.85 (above initial 0.7) */
            _storage.Add(new CapabilityLearnedEntity
            {
                Id = _nextId++,
                Project = "flow",
                Context = "table",
                Action = "verify",
                TargetType = "cell",
                Selector = ".cell-status",
                SelectorHash = "def67890",
                IntentHintJson = "{\"action\":\"verify\"}",
                Confidence = 0.85m,
                Source = "recording",
                HitCount = 3,
                OccurrenceCount = 1,
                Status = "active",
                LastUsedAt = DateTime.Now.AddDays(-1),
                BaseIsDelete = 0
            });

            var result = await _bll.UpsertVerifiedRunAsync(
                project: "flow",
                context: "table",
                action: "verify",
                targetType: "cell",
                intentHintJson: "{\"action\":\"verify\",\"target_type\":\"cell\",\"column\":\"Status\"}");

            result.Data.Should().BeFalse("existing record updated");
            _storage.Should().HaveCount(1, "no new record added");

            var record = _storage[0];
            record.Confidence.Should().Be(0.85m, "high confidence should not be lowered to 0.7");
            record.Source.Should().Be("verified_run", "upgraded to verified_run");
            record.IntentHintJson.Should().Contain("\"column\":\"Status\"");
        }

        /// <summary>
        /// Scenario: empty context → validation rejects (Tag=0), no service call.
        /// </summary>
        [Test]
        public async Task UpsertVerifiedRunAsync_EmptyContext_ReturnsTag0()
        {
            var result = await _bll.UpsertVerifiedRunAsync(
                project: "oneforma",
                context: "",
                action: "click",
                targetType: "button",
                intentHintJson: "{}");

            result.Tag.Should().Be(0, "empty context should be rejected");
            result.Message.Should().Contain("cannot be empty",
                "validation message should explain the rejection");
            _storage.Should().BeEmpty("no record should be inserted on validation failure");

            /* Verify the service was NOT called (validation happens before delegation) */
            _serviceMock.Verify(
                s => s.UpsertVerifiedRunAsync(
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>()),
                Times.Never,
                "service should not be called when validation fails");
        }
    }
}
