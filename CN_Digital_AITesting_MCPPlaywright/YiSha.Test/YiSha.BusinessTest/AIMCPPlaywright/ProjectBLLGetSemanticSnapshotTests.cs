using System;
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
    /// spec: harness-business-content-persist-to-db Task 12
    ///
    /// Unit tests for ProjectBLL.GetSemanticSnapshotBySlug — Task 9's C# BLL
    /// layer that reads ProjectEntity.SemanticSnapshotJson from DB by slug.
    ///
    /// The MCP executor's config_loader calls GET /Project/GetSemanticSnapshot?slug=...
    /// which delegates to this BLL method. DB hit returns Tag=1 + the entity;
    /// DB miss returns Tag=0 (caller falls back to local yaml).
    ///
    /// Coverage:
    ///   - NormalizeProjectName: pure logic (no DB)
    ///   - GetSemanticSnapshotBySlug: DB hit → Tag=1 + Data
    ///   - GetSemanticSnapshotBySlug: DB miss (entity=null) → Tag=0
    ///   - GetSemanticSnapshotBySlug: empty SemanticSnapshotJson → Tag=0
    ///   - GetSemanticSnapshotBySlug: empty/null slug → Tag=0
    ///   - GetSemanticSnapshotBySlug: service throws → Tag=0, no exception
    /// </summary>
    [TestFixture]
    public class ProjectBLLGetSemanticSnapshotTests
    {
        private Mock<ProjectService> _serviceMock;
        private ProjectBLL _bll;

        [SetUp]
        public void Setup()
        {
            // Mock ProjectService — GetBySlugAsync is virtual (Task 12) so Moq
            // can override it without hitting a real DB.
            _serviceMock = new Mock<ProjectService>();
            _bll = new ProjectBLL(_serviceMock.Object);
        }

        // ── NormalizeProjectName — pure logic, no DB ────────────────────────

        [Test]
        [Description("NormalizeProjectName: 'Testing Coworker' → 'testing_coworker'")]
        public void NormalizeProjectName_Lowercases_And_Replaces_Spaces()
        {
            var result = ProjectService.NormalizeProjectName("Testing Coworker");
            result.Should().Be("testing_coworker");
        }

        [Test]
        [Description("NormalizeProjectName: 'OneForma' → 'oneforma' (no spaces, just lowercase)")]
        public void NormalizeProjectName_Lowercases_No_Spaces()
        {
            var result = ProjectService.NormalizeProjectName("OneForma");
            result.Should().Be("oneforma");
        }

        [Test]
        [Description("NormalizeProjectName: 'UPS Flow Project' → 'ups_flow_project'")]
        public void NormalizeProjectName_Multiple_Words()
        {
            var result = ProjectService.NormalizeProjectName("UPS Flow Project");
            result.Should().Be("ups_flow_project");
        }

        [Test]
        [Description("NormalizeProjectName: '  Spaced  ' → 'spaced' (trims whitespace first)")]
        public void NormalizeProjectName_Trims_Whitespace()
        {
            var result = ProjectService.NormalizeProjectName("  Spaced  ");
            result.Should().Be("spaced");
        }

        [Test]
        [Description("NormalizeProjectName: null → string.Empty (defensive null-coalesce)")]
        public void NormalizeProjectName_Handles_Null()
        {
            var result = ProjectService.NormalizeProjectName(null);
            result.Should().Be(string.Empty);
        }

        [Test]
        [Description("NormalizeProjectName: '' → '' (empty string passthrough)")]
        public void NormalizeProjectName_Handles_Empty()
        {
            var result = ProjectService.NormalizeProjectName("");
            result.Should().Be("");
        }

        // ── GetSemanticSnapshotBySlug — DB hit ─────────────────────────────

        [Test]
        [Description("GetSemanticSnapshotBySlug: DB hit (entity has SemanticSnapshotJson) → Tag=1, Data=entity")]
        public async Task GetSemanticSnapshotBySlug_DB_Hit_Returns_Tag1()
        {
            // Arrange
            var entity = new ProjectEntity
            {
                Id = 1001,
                Name = "Testing Coworker",
                SemanticSnapshotJson = "{\"semantic_snapshot\":{\"css_prefix\":\"ai-testing\"}}",
                SemanticSnapshotVersion = 3,
                SemanticSnapshotUpdatedTime = DateTime.Parse("2026-08-11 10:00:00"),
            };
            _serviceMock
                .Setup(s => s.GetBySlugAsync("testing_coworker"))
                .ReturnsAsync(entity);

            // Act
            var result = await _bll.GetSemanticSnapshotBySlug("testing_coworker");

            // Assert
            result.Tag.Should().Be(1);
            result.Data.Should().NotBeNull();
            result.Data.Id.Should().Be(1001);
            result.Data.SemanticSnapshotJson.Should().Contain("ai-testing");
            result.Data.SemanticSnapshotVersion.Should().Be(3);
        }

        // ── GetSemanticSnapshotBySlug — DB miss ─────────────────────────────

        [Test]
        [Description("GetSemanticSnapshotBySlug: DB miss (entity=null) → Tag=0, Data=null")]
        public async Task GetSemanticSnapshotBySlug_DB_Miss_Returns_Tag0()
        {
            // Arrange — service returns null (no ProjectEntity matches slug)
            _serviceMock
                .Setup(s => s.GetBySlugAsync("missing_project"))
                .ReturnsAsync((ProjectEntity)null);

            // Act
            var result = await _bll.GetSemanticSnapshotBySlug("missing_project");

            // Assert
            result.Tag.Should().Be(0);
            result.Data.Should().BeNull();
            result.Message.Should().Contain("No SemanticSnapshotJson");
            result.Message.Should().Contain("missing_project");
        }

        [Test]
        [Description("GetSemanticSnapshotBySlug: entity found but SemanticSnapshotJson=null → Tag=0 (project exists but harness hasn't run yet)")]
        public async Task GetSemanticSnapshotBySlug_Entity_But_Null_Snapshot_Returns_Tag0()
        {
            // Arrange — ProjectEntity exists but SemanticSnapshotJson is null
            // (project created before this feature shipped, or harness pipeline
            // has not yet been run on this project)
            var entity = new ProjectEntity
            {
                Id = 2002,
                Name = "Old Project",
                SemanticSnapshotJson = null,
            };
            _serviceMock
                .Setup(s => s.GetBySlugAsync("old_project"))
                .ReturnsAsync(entity);

            // Act
            var result = await _bll.GetSemanticSnapshotBySlug("old_project");

            // Assert
            result.Tag.Should().Be(0);
            result.Data.Should().BeNull();
        }

        [Test]
        [Description("GetSemanticSnapshotBySlug: entity found but SemanticSnapshotJson='' → Tag=0")]
        public async Task GetSemanticSnapshotBySlug_Entity_But_Empty_Snapshot_Returns_Tag0()
        {
            var entity = new ProjectEntity
            {
                Id = 2003,
                Name = "Empty Project",
                SemanticSnapshotJson = "",
            };
            _serviceMock
                .Setup(s => s.GetBySlugAsync("empty_project"))
                .ReturnsAsync(entity);

            var result = await _bll.GetSemanticSnapshotBySlug("empty_project");

            result.Tag.Should().Be(0);
            result.Data.Should().BeNull();
        }

        // ── GetSemanticSnapshotBySlug — edge cases ──────────────────────────

        [Test]
        [Description("GetSemanticSnapshotBySlug: null slug → Tag=0 (service returns null early)")]
        public async Task GetSemanticSnapshotBySlug_Null_Slug_Returns_Tag0()
        {
            // Arrange — service returns null for null/empty slug (GetBySlugAsync early-returns)
            _serviceMock
                .Setup(s => s.GetBySlugAsync(null))
                .ReturnsAsync((ProjectEntity)null);

            // Act
            var result = await _bll.GetSemanticSnapshotBySlug(null);

            // Assert
            result.Tag.Should().Be(0);
            result.Data.Should().BeNull();
        }

        [Test]
        [Description("GetSemanticSnapshotBySlug: empty slug → Tag=0")]
        public async Task GetSemanticSnapshotBySlug_Empty_Slug_Returns_Tag0()
        {
            _serviceMock
                .Setup(s => s.GetBySlugAsync(""))
                .ReturnsAsync((ProjectEntity)null);

            var result = await _bll.GetSemanticSnapshotBySlug("");

            result.Tag.Should().Be(0);
            result.Data.Should().BeNull();
        }

        // ── GetSemanticSnapshotBySlug — exception handling ──────────────────

        [Test]
        [Description("GetSemanticSnapshotBySlug: service throws → Tag=0, no exception propagated (non-blocking)")]
        public async Task GetSemanticSnapshotBySlug_Service_Throws_Returns_Tag0_No_Exception()
        {
            // Arrange — service throws (simulates DB connection failure)
            _serviceMock
                .Setup(s => s.GetBySlugAsync("error_project"))
                .ThrowsAsync(new InvalidOperationException("DB connection refused"));

            // Act — must NOT throw
            var result = await _bll.GetSemanticSnapshotBySlug("error_project");

            // Assert
            result.Tag.Should().Be(0);
            result.Data.Should().BeNull();
            result.Message.Should().Contain("GetSemanticSnapshotBySlug failed");
            result.Message.Should().Contain("DB connection refused");
        }

        [Test]
        [Description("GetSemanticSnapshotBySlug: service throws timeout → Tag=0, no exception propagated")]
        public async Task GetSemanticSnapshotBySlug_Timeout_Returns_Tag0()
        {
            _serviceMock
                .Setup(s => s.GetBySlugAsync("timeout_project"))
                .ThrowsAsync(new TimeoutException("DB query timeout"));

            var result = await _bll.GetSemanticSnapshotBySlug("timeout_project");

            result.Tag.Should().Be(0);
            result.Message.Should().Contain("DB query timeout");
        }

        // ── Default constructor (no mock) smoke test ─────────────────────────

        [Test]
        [Description("Default constructor creates a real ProjectService (smoke test)")]
        public void Default_Constructor_Creates_Real_Service()
        {
            // Arrange + Act
            var bll = new ProjectBLL();

            // Assert — should not throw, should not be null
            bll.Should().NotBeNull();
        }
    }
}
