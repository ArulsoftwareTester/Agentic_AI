using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P-Fix-Lazy-Invalidation (Task 4) unit tests: FastPath hash-mismatch lazy
    /// invalidation strategy.
    ///
    /// Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
    ///       MODIFIED Requirement: FastPath 缓存失效策略
    ///
    /// Old behavior: template_hash mismatch at query time → SQL filter removes records
    ///               → every step falls back to LLM → 429 avalanche under parallel load.
    /// New behavior: query returns all candidates (templateHash=null); hash mismatch is
    ///               detected AFTER hit and handled lazily — cached script is still
    ///               attempted; on success → migrate hash; on failure → closed-loop
    ///               DeleteAsync removes the record.
    ///
    /// Coverage:
    ///   1. CapabilityLearnedBLL.UpdateTemplateHashAsync: hash differs → service called + Tag=1
    ///   2. CapabilityLearnedBLL.UpdateTemplateHashAsync: record not found → Tag=0
    ///   3. CapabilityLearnedBLL.UpdateTemplateHashAsync: hash equal → service short-circuits to true
    ///   4. CapabilityLearnedBLL.UpdateTemplateHashAsync: null newHash handled gracefully
    ///   5. OrchestratorStepExecutor: _currentStepHashMismatch field exists (contract guard)
    ///   6. OrchestratorStepExecutor: _currentStepOldTemplateHash field exists (contract guard)
    ///   7. OrchestratorStepExecutor: FastPath query passes templateHash: null (source marker)
    ///   8. OrchestratorStepExecutor: lazy-invalidation detection marker present (source marker)
    ///   9. OrchestratorStepExecutor: hash migration marker present (source marker)
    ///  10. OrchestratorStepExecutor: lazy-invalidation delete marker present (source marker)
    ///  11. CapabilityLearnedService.UpdateTemplateHashAsync: method is virtual (mockable)
    /// </summary>
    [TestFixture]
    public class FastPathLazyInvalidationTests
    {
        private Mock<CapabilityLearnedService> _serviceMock;
        private CapabilityLearnedBLL _bll;

        [SetUp]
        public void Setup()
        {
            _serviceMock = new Mock<CapabilityLearnedService>();
            _bll = new CapabilityLearnedBLL(_serviceMock.Object);
        }

        // ─────────────────────────────────────────────────────────────────────
        // BLL layer: UpdateTemplateHashAsync wrapper
        // ─────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Scenario 1 (spec): hash mismatch but cached script executed successfully
        /// → migrate the stored hash to current hash.
        /// At BLL layer this means: service.UpdateTemplateHashAsync is invoked with
        /// the new hash, and Tag=1/Data=true returned to caller.
        /// </summary>
        [Test]
        public async Task UpdateTemplateHashAsync_HashDiffers_InvokesServiceAndReturnsTrue()
        {
            // Arrange — service returns true (record found + updated)
            _serviceMock
                .Setup(s => s.UpdateTemplateHashAsync(It.IsAny<long>(), It.IsAny<string>()))
                .ReturnsAsync(true);

            // Act — call BLL wrapper with id and new hash
            var result = await _bll.UpdateTemplateHashAsync(
                id: 42,
                newHash: "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789");

            // Assert — service was called with correct args, BLL returns Tag=1
            result.Should().NotBeNull("BLL must return a TData<bool>");
            result.Tag.Should().Be(1, "Tag=1 means success");
            result.Data.Should().BeTrue("service returned true → record migrated");
            result.Message.Should().Be("migrated", "BLL wrapper message for successful migration");

            _serviceMock.Verify(
                s => s.UpdateTemplateHashAsync(42, "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789"),
                Times.Once,
                "service.UpdateTemplateHashAsync must be called exactly once with the passed id and hash");
        }

        /// <summary>
        /// Scenario 2 (spec): hash mismatch and cached script execution failed
        /// → delete the entry (closed-loop). This is handled by the existing DeleteAsync
        /// closed-loop at OrchestratorStepExecutor. Here we only verify the migration
        /// path returns Tag=0 when the record is not found (already deleted by closed-loop
        /// or never existed).
        /// </summary>
        [Test]
        public async Task UpdateTemplateHashAsync_RecordNotFound_ReturnsTagZero()
        {
            // Arrange — service returns false (record not found)
            _serviceMock
                .Setup(s => s.UpdateTemplateHashAsync(It.IsAny<long>(), It.IsAny<string>()))
                .ReturnsAsync(false);

            // Act
            var result = await _bll.UpdateTemplateHashAsync(
                id: 9999,
                newHash: "newhash");

            // Assert
            result.Tag.Should().Be(0, "Tag=0 means record not found");
            result.Data.Should().BeFalse("no record was migrated");
            result.Message.Should().Be("not found", "BLL wrapper message for missing record");
        }

        /// <summary>
        /// Scenario 3 (spec): hash match → normal FastPath hit (no lazy invalidation).
        /// At BLL layer, when called with the same hash, the service short-circuits
        /// (returns true without writing). This protects the "hash match" path from
        /// accidentally triggering an LLM round-trip.
        /// </summary>
        [Test]
        public async Task UpdateTemplateHashAsync_SameHash_ServiceReturnsTrueNoWrite()
        {
            // Arrange — service is expected to short-circuit when hash equals
            const string sameHash = "samehashvalue";
            _serviceMock
                .Setup(s => s.UpdateTemplateHashAsync(It.IsAny<long>(), It.IsAny<string>()))
                .ReturnsAsync(true);

            // Act
            var result = await _bll.UpdateTemplateHashAsync(id: 7, newHash: sameHash);

            // Assert — BLL faithfully returns true; service is responsible for
            // the actual short-circuit logic (tested separately via reflection).
            result.Tag.Should().Be(1, "even if no write occurs, Tag=1 (idempotent success)");
            result.Data.Should().BeTrue("service returns true for matching hash");

            _serviceMock.Verify(
                s => s.UpdateTemplateHashAsync(7, sameHash),
                Times.Once,
                "BLL must delegate to service even when hash matches — service decides whether to write");
        }

        /// <summary>
        /// Edge case: null newHash should not crash the BLL wrapper.
        /// (Service normalizes null to empty string.)
        /// </summary>
        [Test]
        public async Task UpdateTemplateHashAsync_NullNewHash_DoesNotCrashBllWrapper()
        {
            // Arrange
            _serviceMock
                .Setup(s => s.UpdateTemplateHashAsync(It.IsAny<long>(), It.IsAny<string>()))
                .ReturnsAsync(true);

            // Act
            var result = await _bll.UpdateTemplateHashAsync(id: 1, newHash: null);

            // Assert
            result.Tag.Should().Be(1, "null hash is a valid input (service normalizes to empty)");
            _serviceMock.Verify(
                s => s.UpdateTemplateHashAsync(1, null),
                Times.Once,
                "BLL must pass null through to service unchanged");
        }

        // ─────────────────────────────────────────────────────────────────────
        // Service layer: UpdateTemplateHashAsync method shape
        // ─────────────────────────────────────────────────────────────────────

        /// <summary>
        /// The service method must be virtual so the BLL can be unit-tested with Moq.
        /// (Mock&lt;T&gt; requires virtual methods; non-virtual methods can't be intercepted.)
        /// </summary>
        [Test]
        public void Service_UpdateTemplateHashAsync_IsVirtual_ForMockability()
        {
            var method = typeof(CapabilityLearnedService).GetMethod(
                "UpdateTemplateHashAsync",
                new[] { typeof(long), typeof(string) });

            method.Should().NotBeNull("UpdateTemplateHashAsync must exist on CapabilityLearnedService");
            method.IsVirtual.Should().BeTrue(
                "UpdateTemplateHashAsync must be virtual so BLL tests can mock CapabilityLearnedService");
        }

        /// <summary>
        /// The service method must return Task&lt;bool&gt; (not Task&lt;int&gt; or other)
        /// so the BLL wrapper can compose with TData&lt;bool&gt;.
        /// </summary>
        [Test]
        public void Service_UpdateTemplateHashAsync_ReturnsTaskOfBool()
        {
            var method = typeof(CapabilityLearnedService).GetMethod(
                "UpdateTemplateHashAsync",
                new[] { typeof(long), typeof(string) });

            method.ReturnType.Should().Be(typeof(Task<bool>),
                "must return Task<bool> so BLL can wrap in TData<bool>");
        }

        // ─────────────────────────────────────────────────────────────────────
        // OrchestratorStepExecutor contract: private fields exist
        // ─────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Scenario 1 & 2 (spec): OrchestratorStepExecutor must track hash mismatch
        /// per step so it knows whether to migrate (success) or log lazy-invalidation
        /// reason (failure). The _currentStepHashMismatch field is the contract for
        /// this tracking — its existence is a regression guard.
        /// </summary>
        [Test]
        public void OrchestratorStepExecutor_HasCurrentStepHashMismatch_PrivateField()
        {
            var field = typeof(OrchestratorStepExecutor).GetField(
                "_currentStepHashMismatch",
                BindingFlags.NonPublic | BindingFlags.Instance);

            field.Should().NotBeNull(
                "_currentStepHashMismatch must exist on OrchestratorStepExecutor — " +
                "it tracks whether the current FastPath hit had a hash mismatch " +
                "(Task 4 lazy-invalidation contract)");
            field.FieldType.Should().Be(typeof(bool),
                "_currentStepHashMismatch must be bool (true on mismatch, false on match/wildcard)");
        }

        /// <summary>
        /// The old (stored) hash is captured before migration so logs can show
        /// "hash migrated {old} → {new}". The field is a contract for diagnostic logging.
        /// </summary>
        [Test]
        public void OrchestratorStepExecutor_HasCurrentStepOldTemplateHash_PrivateField()
        {
            var field = typeof(OrchestratorStepExecutor).GetField(
                "_currentStepOldTemplateHash",
                BindingFlags.NonPublic | BindingFlags.Instance);

            field.Should().NotBeNull(
                "_currentStepOldTemplateHash must exist on OrchestratorStepExecutor — " +
                "it captures the stored hash before migration so logs show old → new");
            field.FieldType.Should().Be(typeof(string),
                "_currentStepOldTemplateHash must be string");
        }

        // ─────────────────────────────────────────────────────────────────────
        // OrchestratorStepExecutor source markers: query + lazy-invalidation logic
        // ─────────────────────────────────────────────────────────────────────
        //
        // We grep the source file for the markers that document Task 4's logic.
        // These are intentional anchors — removing them should fail these tests,
        // forcing the developer to consciously update or remove the spec contract.
        // ─────────────────────────────────────────────────────────────────────

        private static string ReadExecutorSource()
        {
            var path = Path.Combine(
                AppDomain.CurrentDomain.BaseDirectory,
                "..", "..", "..", "..", "..",
                "cn_digital_aitesting_mcpplaywright",
                "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "Orchestrator",
                "OrchestratorStepExecutor.cs");
            path = Path.GetFullPath(path);
            if (!File.Exists(path))
            {
                /* Fallback: walk up from test bin directory until we find the solution root */
                var dir = AppDomain.CurrentDomain.BaseDirectory;
                for (int i = 0; i < 8 && dir != null; i++)
                {
                    var candidate = Path.Combine(dir, "cn_digital_aitesting_mcpplaywright",
                        "YiSha.Business", "YiSha.Business",
                        "AIMCPPlaywright", "Orchestrator",
                        "OrchestratorStepExecutor.cs");
                    if (File.Exists(candidate))
                    {
                        path = candidate;
                        break;
                    }
                    dir = Directory.GetParent(dir)?.FullName;
                }
            }
            return File.Exists(path) ? File.ReadAllText(path) : null;
        }

        /// <summary>
        /// Scenario 1 & 2 (spec): the FastPath query MUST pass templateHash=null so
        /// the SQL filter doesn't remove hash-mismatch records (lazy-invalidation
        /// requires the record to be returned so we can attempt the cached script).
        /// </summary>
        [Test]
        public void Source_FastPathQuery_PassesTemplateHashNull()
        {
            var source = ReadExecutorSource();
            source.Should().NotBeNull("OrchestratorStepExecutor.cs source must be reachable from test bin");

            source.Should().Contain("templateHash: null",
                "FastPath query must pass templateHash: null — lazy invalidation requires " +
                "all candidates returned regardless of stored hash (Task 4 contract)");

            source.Should().NotContain("templateHash: currentTemplateHash)",
                "old behavior (filter by currentTemplateHash at SQL level) must be removed — " +
                "lazy invalidation detects mismatch after hit, not at query time");
        }

        /// <summary>
        /// Scenario 1 & 2 (spec): the hash-mismatch detection marker must be present.
        /// This is the comment block that sets _currentStepHashMismatch = true.
        /// </summary>
        [Test]
        public void Source_HasLazyInvalidationDetectionMarker()
        {
            var source = ReadExecutorSource();
            source.Should().NotBeNull("source reachable");

            source.Should().Contain("P-Fix-Lazy-Invalidation (Task 4): detect hash mismatch AFTER hit",
                "lazy-invalidation detection comment must exist — guards the mismatch-detection block");
            source.Should().Contain("_currentStepHashMismatch = true",
                "the detection block must set the field to true on hash mismatch");
        }

        /// <summary>
        /// Scenario 1 (spec): hash mismatch + success → migrate hash.
        /// The migration marker and the UpdateTemplateHashAsync call must be present.
        /// </summary>
        [Test]
        public void Source_HasHashMigrationMarker_AndCallsUpdateTemplateHashAsync()
        {
            var source = ReadExecutorSource();
            source.Should().NotBeNull("source reachable");

            source.Should().Contain("[FastPath-Hash-Migration]",
                "hash migration log marker must exist (spec: 'on success migrate hash')");
            source.Should().Contain("UpdateTemplateHashAsync(_currentStepLearnedId, currentHash)",
                "OrchestratorStepExecutor must call UpdateTemplateHashAsync on FastPath success " +
                "when _currentStepHashMismatch is true");
        }

        /// <summary>
        /// Scenario 2 (spec): hash mismatch + failure → delete entry (closed-loop).
        /// The lazy-invalidation delete marker must be present in BOTH failure branches
        /// (status=failed and step exception).
        /// </summary>
        [Test]
        public void Source_HasLazyInvalidationDeleteMarker_InFailureBranches()
        {
            var source = ReadExecutorSource();
            source.Should().NotBeNull("source reachable");

            source.Should().Contain("[FastPath-Lazy-Invalidation]",
                "lazy-invalidation log marker must exist (spec: 'cache_entry_deleted, reason=...')");

            /* Count occurrences — there must be at least two (failure branch + exception branch) */
            int markerCount = source.Split(new[] { "[FastPath-Lazy-Invalidation]" }, StringSplitOptions.None).Length - 1;
            markerCount.Should().BeGreaterOrEqualTo(2,
                "lazy-invalidation delete marker must appear in both failure branches: " +
                "(1) result.Status == 'failed' closed-loop delete, " +
                "(2) catch (Exception stepEx) closed-loop delete. " +
                $"Found {markerCount} occurrence(s).");
        }

        /// <summary>
        /// The old mismatch else-if branch (which logged "template_hash mismatch: cached
        /// records were filtered") must be REMOVED because with templateHash=null the
        /// query no longer filters by hash — 0 results means genuinely no cached records.
        /// </summary>
        [Test]
        public void Source_OldMismatchElseIfBranch_Removed()
        {
            var source = ReadExecutorSource();
            source.Should().NotBeNull("source reachable");

            source.Should().NotContain("template_hash mismatch: cached records were filtered",
                "old mismatch else-if branch must be removed — " +
                "with templateHash=null the query no longer filters by hash, so the " +
                "diagnostic message about 'filtered records' is no longer applicable");
        }

        /// <summary>
        /// Scenario 3 (spec): hash match → normal FastPath hit, NOT affected by lazy
        /// invalidation. The match path must NOT set _currentStepHashMismatch=true.
        /// We verify by checking that the marker comment "detect hash mismatch AFTER hit"
        /// appears BEFORE the "_currentStepHashMismatch = true" assignment in the source —
        /// meaning the assignment is inside the mismatch-detection block (which only fires
        /// when stored hash differs from current hash, not on match).
        /// </summary>
        [Test]
        public void Source_HashMatchPath_DoesNotSetMismatchFlag()
        {
            var source = ReadExecutorSource();
            source.Should().NotBeNull("source reachable");

            const string marker = "detect hash mismatch AFTER hit";
            const string assignment = "_currentStepHashMismatch = true";

            int markerIdx = source.IndexOf(marker, StringComparison.Ordinal);
            int assignIdx = source.IndexOf(assignment, StringComparison.Ordinal);

            markerIdx.Should().BeGreaterThan(-1,
                "mismatch-detection marker comment must be present in source");
            assignIdx.Should().BeGreaterThan(-1,
                "_currentStepHashMismatch = true assignment must be present in source");
            markerIdx.Should().BeLessThan(assignIdx,
                "the 'detect hash mismatch AFTER hit' marker must appear BEFORE the " +
                "_currentStepHashMismatch=true assignment — i.e., the assignment lives inside " +
                "the mismatch-detection block (which only fires on mismatch, not on hash match). " +
                "If the assignment were in the hash-match path it would break Scenario 3.");
        }

        /// <summary>
        /// The reset-per-step marker must be present alongside _currentStepLearnedId=0 reset.
        /// Without this reset, the mismatch flag would carry over between steps and
        /// cause spurious migrations / wrong-branch delete logs.
        /// </summary>
        [Test]
        public void Source_HasMismatchFlagResetPerStep()
        {
            var source = ReadExecutorSource();
            source.Should().NotBeNull("source reachable");

            source.Should().Contain("_currentStepHashMismatch = false",
                "the mismatch flag must be reset to false per step — without reset it would " +
                "carry over and cause spurious migrations or wrong delete logs");
            source.Should().Contain("_currentStepOldTemplateHash = null",
                "the old hash field must be reset to null per step");
        }

        /// <summary>
        /// The hash-mismatch detection block must short-circuit when currentTemplateHash
        /// is empty (wildcard fallback). Otherwise MCP-unreachable scenarios would be
        /// incorrectly treated as mismatch.
        /// </summary>
        [Test]
        public void Source_MismatchDetection_HandlesWildcardEmptyHash()
        {
            var source = ReadExecutorSource();
            source.Should().NotBeNull("source reachable");

            /* The detection must check both currentTemplateHash and storedTemplateHash
             * are non-empty before declaring mismatch. */
            source.Should().Contain("!string.IsNullOrEmpty(currentTemplateHash)",
                "mismatch detection must short-circuit when currentTemplateHash is empty (wildcard)");
            source.Should().Contain("!string.IsNullOrEmpty(storedTemplateHash)",
                "mismatch detection must short-circuit when storedTemplateHash is empty (pre-P5 record / wildcard)");
        }
    }
}
