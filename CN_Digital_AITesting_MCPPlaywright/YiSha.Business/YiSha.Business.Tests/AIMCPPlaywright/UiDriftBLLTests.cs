using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright
{
    /// <summary>
    /// Assembly-level one-time setup (xUnit has no NUnit-style [SetUpFixture];
    /// [ModuleInitializer] is the equivalent that runs before any test).
    ///
    /// Required because entity.Create() (called by the UiDrift request→entity
    /// builders) touches static singletons before first use:
    ///   - IdGeneratorHelper's static ctor reads GlobalContext.SystemConfig.SnowFlakeWorkerId
    ///   - Operator's field initializer reads GlobalContext.Configuration
    ///   - Operator.Current() reads GlobalContext.ServiceProvider
    /// If these run uninitialized, IdGeneratorHelper caches a TypeInitializationException
    /// for the whole test run (mirrors the YiSha.BusinessTest SetupFixture rationale).
    /// No DB connection is ever made — these tests only exercise the request→entity
    /// builders, the protected virtual update hook, and the filter/count logic.
    /// </summary>
    internal static class UiDriftTestAssemblySetup
    {
        [ModuleInitializer]
        internal static void Initialize()
        {
            if (GlobalContext.SystemConfig == null)
            {
                GlobalContext.SystemConfig = new SystemConfig
                {
                    DBProvider = "SqlServer",
                    // Placeholder — never used: no test in this file opens a repository.
                    DBConnectionString = "Server=(local);Database=UiDriftUnitTests;Trusted_Connection=True;",
                    DBCommandTimeout = 30,
                    SnowFlakeWorkerId = 1,
                };
            }

            if (GlobalContext.Configuration == null)
            {
                GlobalContext.Configuration = new ConfigurationBuilder()
                    .AddInMemoryCollection(new Dictionary<string, string>
                    {
                        ["SystemConfig:LoginProvider"] = "WebApi",
                    })
                    .Build();
            }

            if (GlobalContext.ServiceProvider == null)
            {
                var services = new ServiceCollection();
                services.AddSingleton<IHttpContextAccessor, HttpContextAccessor>();
                GlobalContext.ServiceProvider = services.BuildServiceProvider();
            }
        }
    }

    /// <summary>
    /// Task 9.1 (spec: auto-ui-drift-detection-and-case-visibility) — Unit tests
    /// for the UI drift API endpoints' logic, DB-free:
    ///   1. Snapshot import (POST /TestCase/ImportDomCensusSnapshot): the
    ///      request→entity builder writes one row per item per batch; distinct
    ///      batch ids produce independent row sets (history is never overwritten).
    ///   2. Drift report (POST /TestCase/SaveUiDriftReport): report rows persist
    ///      with the correct Added/Removed/Changed ChangeType values.
    ///   3. Status write-back (POST /TestCase/UpdateUiDriftStatus): affected
    ///      cases get UiDriftStatus='drifted' + UiDriftDetail; others 'clean';
    ///      cases not in the comparison are never touched.
    ///   4. Library list filter (TestCaseListParam.UiDriftStatus): 'drifted'
    ///      matches only drifted cases; 'not_drifted' matches everything else
    ///      (clean / not_checked / null / empty); any other value = no filter.
    ///
    /// DB access itself (per-batch persistence, GROUP BY/ORDER BY batch listing,
    /// the UPDATE statement) lives in UiDriftService behind non-virtual methods
    /// and requires a live database — those paths are covered by reading the
    /// code (insert-only, no upsert/delete) and are not unit-testable here.
    /// </summary>
    public class UiDriftBLLTests
    {
        private static readonly DateTime BatchOneTime = new DateTime(2026, 9, 4, 10, 0, 0);
        private static readonly DateTime BatchTwoTime = new DateTime(2026, 9, 5, 10, 0, 0);

        #region Snapshot import (POST /TestCase/ImportDomCensusSnapshot)

        [Fact]
        public async Task BuildSnapshotEntitiesAsync_OneRowPerItem_AndBatchFieldsPropagated()
        {
            var request = MakeSnapshotRequest(
                projectId: 42, batchId: "batch-20260904-1000", probeTime: BatchOneTime);

            var entities = await UiDriftBLL.BuildSnapshotEntitiesAsync(request);

            // Rows written per batch: one entity per census item.
            Assert.Equal(2, entities.Count);
            Assert.All(entities, e =>
            {
                // Batch-level fields propagate to every row of the batch.
                Assert.Equal(42L, e.ProjectId);
                Assert.Equal("batch-20260904-1000", e.BatchId);
                Assert.Equal(BatchOneTime, e.ProbeTime);
                // Base fields stamped by entity.Create() (repo conventions).
                Assert.NotNull(e.Id);
                Assert.True(e.Id.Value > 0);
                Assert.NotNull(e.BaseCreateTime);
                Assert.NotNull(e.BaseModifyTime);
                Assert.Equal(0, e.BaseIsDelete);
            });
            // Per-item mapping preserved verbatim.
            Assert.Equal("HistoricalPage", entities[0].PageName);
            Assert.Equal("https://app.example.com/historical", entities[0].Url);
            Assert.Equal("+ New Deal", entities[0].ElementLabel);
            Assert.Equal("button", entities[0].ElementType);
            Assert.True(entities[0].Visible);
            Assert.True(entities[0].Enabled);
            Assert.Equal(1, entities[0].Count);
            Assert.False(entities[0].InModal);
            Assert.Equal("TaskBoardPage", entities[1].PageName);
            Assert.Equal("Search tasks or assignees…", entities[1].ElementLabel);
            Assert.Equal("input", entities[1].ElementType);
            Assert.True(entities[1].Visible);
            Assert.False(entities[1].Enabled);
            Assert.Equal(2, entities[1].Count);
            Assert.True(entities[1].InModal);
        }

        [Fact]
        public async Task BuildSnapshotEntitiesAsync_DistinctBatchIds_ProduceIndependentRowSets()
        {
            // Same two elements captured by two different census batches (a FE
            // deploy in between). The second import must produce NEW rows
            // carrying its own BatchId/ProbeTime — history batches are never
            // overwritten (the service only ever bulk-inserts, no upsert).
            var first = await UiDriftBLL.BuildSnapshotEntitiesAsync(
                MakeSnapshotRequest(42, "batch-1", BatchOneTime));
            var second = await UiDriftBLL.BuildSnapshotEntitiesAsync(
                MakeSnapshotRequest(42, "batch-2", BatchTwoTime));

            var all = first.Concat(second).ToList();
            // 2 rows per batch survive side by side — nothing was deduplicated
            // or replaced by the second import.
            Assert.Equal(4, all.Count);
            Assert.Equal(2, first.Count);
            Assert.Equal(2, second.Count);
            Assert.All(first, e => Assert.Equal("batch-1", e.BatchId));
            Assert.All(second, e => Assert.Equal("batch-2", e.BatchId));
            // Each batch keeps its own probe time on all of its rows.
            Assert.All(first, e => Assert.Equal(BatchOneTime, e.ProbeTime));
            Assert.All(second, e => Assert.Equal(BatchTwoTime, e.ProbeTime));
            // Every row gets a fresh id — the new batch's rows never reuse or
            // clobber the history batch's rows (same page + same label, new id).
            Assert.Equal(4, all.Select(e => e.Id).Distinct().Count());
            Assert.NotEqual(first[0].Id, second[0].Id);
        }

        [Fact]
        public async Task BuildSnapshotEntitiesAsync_NullRequestOrEmptyItems_ReturnsEmptyList()
        {
            // The BLL turns an empty mapping into "imported = 0" without touching the DB.
            Assert.Empty(await UiDriftBLL.BuildSnapshotEntitiesAsync(null));
            Assert.Empty(await UiDriftBLL.BuildSnapshotEntitiesAsync(
                new ImportDomCensusSnapshotRequest()));
        }

        #endregion

        #region Drift report (POST /TestCase/SaveUiDriftReport)

        [Fact]
        public async Task BuildDriftReportEntitiesAsync_MapsAllChangeTypes_AndStampsDetectedAt()
        {
            var before = DateTime.Now;
            var request = new SaveUiDriftReportRequest
            {
                ProjectId = 7,
                BatchIdPrev = "batch-1",
                BatchIdLatest = "batch-2",
                Items = new List<SaveUiDriftReportItem>
                {
                    new SaveUiDriftReportItem
                    {
                        PageName = "HistoricalPage",
                        ElementLabel = "+ New Deal",
                        ChangeType = "Removed",
                        Detail = "Button '+ New Deal' no longer present on HistoricalPage",
                    },
                    new SaveUiDriftReportItem
                    {
                        PageName = "TaskBoardPage",
                        ElementLabel = "Search tasks or assignees…",
                        ChangeType = "Added",
                        Detail = "Input 'Search tasks or assignees…' newly present on TaskBoardPage",
                    },
                    new SaveUiDriftReportItem
                    {
                        PageName = "HomePage",
                        ElementLabel = "＋ New Case",
                        ChangeType = "Changed",
                        Detail = "Count changed 1 → 2 on HomePage",
                    },
                },
            };

            var entities = await UiDriftBLL.BuildDriftReportEntitiesAsync(request);

            // One report row per detected change, ChangeType preserved verbatim.
            Assert.Equal(
                new[] { "Removed", "Added", "Changed" },
                entities.Select(e => e.ChangeType).ToArray());
            Assert.All(entities, e =>
            {
                Assert.Equal(7L, e.ProjectId);
                Assert.Equal("batch-1", e.BatchIdPrev);
                Assert.Equal("batch-2", e.BatchIdLatest);
                // DetectedAt is stamped server-side at save time (not probe time).
                Assert.InRange(e.DetectedAt, before, DateTime.Now.AddSeconds(5));
                // Base fields stamped by entity.Create().
                Assert.NotNull(e.Id);
                Assert.True(e.Id.Value > 0);
                Assert.Equal(0, e.BaseIsDelete);
            });
            Assert.Equal("HistoricalPage", entities[0].PageName);
            Assert.Equal("+ New Deal", entities[0].ElementLabel);
            Assert.Contains("+ New Deal", entities[0].Detail);
            Assert.Equal("TaskBoardPage", entities[1].PageName);
            Assert.Equal("Search tasks or assignees…", entities[1].ElementLabel);
            Assert.Equal("HomePage", entities[2].PageName);
            Assert.Equal("Count changed 1 → 2 on HomePage", entities[2].Detail);
        }

        [Fact]
        public async Task BuildDriftReportEntitiesAsync_NullRequestOrEmptyItems_ReturnsEmptyList()
        {
            // The BLL turns an empty mapping into "saved = 0" without touching the DB.
            Assert.Empty(await UiDriftBLL.BuildDriftReportEntitiesAsync(null));
            Assert.Empty(await UiDriftBLL.BuildDriftReportEntitiesAsync(
                new SaveUiDriftReportRequest()));
        }

        #endregion

        #region Status write-back (POST /TestCase/UpdateUiDriftStatus)

        [Fact]
        public async Task UpdateUiDriftStatusAsync_DriftedCase_GetsStatusAndDetail()
        {
            var bll = new TestableUiDriftBLL(knownIds: new HashSet<long> { 101 });
            const string detail =
                "Button '+ New Deal' no longer present on HistoricalPage (batch batch-2)";
            var request = new UpdateUiDriftStatusRequest
            {
                Updates = new List<UpdateUiDriftStatusItem>
                {
                    new UpdateUiDriftStatusItem
                    {
                        TestCaseId = 101,
                        UiDriftStatus = "drifted",
                        UiDriftDetail = detail,
                    },
                },
            };

            int updated = await bll.UpdateUiDriftStatusAsync(request);

            Assert.Equal(1, updated);
            var call = Assert.Single(bll.Calls);
            Assert.Equal(101L, call.TestCaseId);
            Assert.Equal("drifted", call.UiDriftStatus);
            Assert.Equal(detail, call.UiDriftDetail);
        }

        [Fact]
        public async Task UpdateUiDriftStatusAsync_CleanCase_GetsCleanStatusWithoutDetail()
        {
            // Cases not affected by the diff are written back as 'clean' (no detail).
            var bll = new TestableUiDriftBLL(new HashSet<long> { 102 });
            var request = new UpdateUiDriftStatusRequest
            {
                Updates = new List<UpdateUiDriftStatusItem>
                {
                    new UpdateUiDriftStatusItem
                    {
                        TestCaseId = 102,
                        UiDriftStatus = "clean",
                        UiDriftDetail = null,
                    },
                },
            };

            int updated = await bll.UpdateUiDriftStatusAsync(request);

            Assert.Equal(1, updated);
            var call = Assert.Single(bll.Calls);
            Assert.Equal(102L, call.TestCaseId);
            Assert.Equal("clean", call.UiDriftStatus);
            Assert.Null(call.UiDriftDetail);
        }

        [Fact]
        public async Task UpdateUiDriftStatusAsync_MixedVerdicts_CasesOutsideComparisonNeverTouched()
        {
            // A census-diff run only sends verdicts for the cases it compared.
            // Case 103 is NOT part of the comparison → the endpoint must never
            // issue a write for it (its UiDriftStatus stays whatever it was,
            // e.g. the entity default 'not_checked').
            var bll = new TestableUiDriftBLL(new HashSet<long> { 101, 102, 103 });
            var request = new UpdateUiDriftStatusRequest
            {
                Updates = new List<UpdateUiDriftStatusItem>
                {
                    new UpdateUiDriftStatusItem
                    {
                        TestCaseId = 101,
                        UiDriftStatus = "drifted",
                        UiDriftDetail = "Button '+ New Deal' no longer present on HistoricalPage",
                    },
                    new UpdateUiDriftStatusItem
                    {
                        TestCaseId = 102,
                        UiDriftStatus = "clean",
                    },
                },
            };

            int updated = await bll.UpdateUiDriftStatusAsync(request);

            Assert.Equal(2, updated);
            // Exactly the two listed cases are written; 103 is never touched.
            Assert.Equal(new List<long> { 101, 102 }, bll.Calls.Select(c => c.TestCaseId).ToList());
            Assert.DoesNotContain(bll.Calls, c => c.TestCaseId == 103);
        }

        [Fact]
        public async Task UpdateUiDriftStatusAsync_NotCheckedPassesThrough()
        {
            // 'not_checked' is a legal verdict (reset scenario) and is written verbatim.
            var bll = new TestableUiDriftBLL(new HashSet<long> { 104 });
            var request = new UpdateUiDriftStatusRequest
            {
                Updates = new List<UpdateUiDriftStatusItem>
                {
                    new UpdateUiDriftStatusItem
                    {
                        TestCaseId = 104,
                        UiDriftStatus = "not_checked",
                        UiDriftDetail = null,
                    },
                },
            };

            int updated = await bll.UpdateUiDriftStatusAsync(request);

            Assert.Equal(1, updated);
            var call = Assert.Single(bll.Calls);
            Assert.Equal(104L, call.TestCaseId);
            Assert.Equal("not_checked", call.UiDriftStatus);
            Assert.Null(call.UiDriftDetail);
        }

        [Fact]
        public async Task UpdateUiDriftStatusAsync_SumsRowsAffected_UnknownCaseDoesNotAbortBatch()
        {
            // Unknown TestCaseId → 0 rows affected for that case, but the batch
            // continues and the total reflects only the successful writes.
            var bll = new TestableUiDriftBLL(new HashSet<long> { 101, 102 });
            var request = new UpdateUiDriftStatusRequest
            {
                Updates = new List<UpdateUiDriftStatusItem>
                {
                    new UpdateUiDriftStatusItem { TestCaseId = 101, UiDriftStatus = "drifted", UiDriftDetail = "d1" },
                    new UpdateUiDriftStatusItem { TestCaseId = 999, UiDriftStatus = "clean" },
                    new UpdateUiDriftStatusItem { TestCaseId = 102, UiDriftStatus = "clean" },
                },
            };

            int updated = await bll.UpdateUiDriftStatusAsync(request);

            Assert.Equal(2, updated);
            Assert.Equal(3, bll.Calls.Count);
        }

        [Fact]
        public async Task UpdateUiDriftStatusAsync_EmptyUpdates_ReturnsZeroWithoutWrites()
        {
            var bll = new TestableUiDriftBLL(new HashSet<long>());

            int updated = await bll.UpdateUiDriftStatusAsync(
                new UpdateUiDriftStatusRequest());

            Assert.Equal(0, updated);
            Assert.Empty(bll.Calls);
        }

        #endregion

        #region Library list filter (TestCaseListParam.UiDriftStatus)

        private static List<TestCaseEntity> MakeCasesWithDriftStatuses() => new()
        {
            new TestCaseEntity { Id = 1, UiDriftStatus = "drifted" },
            new TestCaseEntity { Id = 2, UiDriftStatus = "clean" },
            new TestCaseEntity { Id = 3, UiDriftStatus = "not_checked" },
            new TestCaseEntity { Id = 4, UiDriftStatus = null },
            new TestCaseEntity { Id = 5, UiDriftStatus = string.Empty },
        };

        [Fact]
        public void BuildUiDriftStatusExpression_Drifted_MatchesOnlyDriftedCases()
        {
            var predicate = TestCaseService.BuildUiDriftStatusExpression("drifted");

            Assert.NotNull(predicate);
            var matched = MakeCasesWithDriftStatuses()
                .Where(predicate.Compile())
                .Select(c => c.Id)
                .ToList();
            Assert.Equal(new List<long?> { 1 }, matched);
        }

        [Fact]
        public void BuildUiDriftStatusExpression_NotDrifted_MatchesCleanNotCheckedNullAndEmpty()
        {
            var predicate = TestCaseService.BuildUiDriftStatusExpression("not_drifted");

            Assert.NotNull(predicate);
            var matched = MakeCasesWithDriftStatuses()
                .Where(predicate.Compile())
                .Select(c => c.Id)
                .ToList();
            // 'not_drifted' = the complement of 'drifted': clean + not_checked +
            // null + empty (the expression must keep SQL NULL semantics in EF).
            Assert.Equal(new List<long?> { 2, 3, 4, 5 }, matched);
        }

        [Fact]
        public void BuildUiDriftStatusExpression_UnknownValue_ReturnsNullExpression_NoFilter()
        {
            // Absent / unrecognized values must leave the default list behavior
            // unchanged (the caller only ANDs the filter when it is non-null).
            Assert.Null(TestCaseService.BuildUiDriftStatusExpression(null));
            Assert.Null(TestCaseService.BuildUiDriftStatusExpression(string.Empty));
            Assert.Null(TestCaseService.BuildUiDriftStatusExpression("drift"));
            Assert.Null(TestCaseService.BuildUiDriftStatusExpression("Drifted")); // case-sensitive
            Assert.Null(TestCaseService.BuildUiDriftStatusExpression("anything-else"));
        }

        [Fact]
        public void BuildUiDriftStatusCountSql_PinsComplementClassificationAndNonDeletedScope()
        {
            // Backs GET /TestCase/GetUiDriftStatusCount (the Library stat blocks):
            // Drifted = exact 'drifted' match; NotDrifted = the complement, so
            // SQL NULL rows fall into the ELSE branch and are counted as
            // not-drifted; scope = the project's non-deleted cases only.
            string sql = UiDriftService.BuildUiDriftStatusCountSql();

            Assert.Contains("SUM(CASE WHEN UiDriftStatus = @Drifted THEN 1 ELSE 0 END) AS Drifted", sql);
            Assert.Contains("SUM(CASE WHEN UiDriftStatus = @Drifted THEN 0 ELSE 1 END) AS NotDrifted", sql);
            Assert.Contains("ProjectId = @ProjectId", sql);
            Assert.Contains("ISNULL(BaseIsDelete, 0) = 0", sql);
        }

        [Fact]
        public void BuildDriftReportsSql_PinsScopeAndNewestDiffFirstOrdering()
        {
            // Backs GET /TestCase/GetUiDriftReports (the page-level change
            // reasons panel): project + non-deleted scope, newest diff first
            // with Id DESC as the deterministic same-timestamp tie-break.
            string sql = UiDriftService.BuildDriftReportsSql();

            Assert.Contains("FROM [dbo].[UiDriftReportEntity]", sql);
            Assert.Contains("ProjectId = @ProjectId", sql);
            Assert.Contains("ISNULL(BaseIsDelete, 0) = 0", sql);
            Assert.Contains("ORDER BY DetectedAt DESC, Id DESC", sql);
            Assert.Contains("TOP (@Top)", sql);
        }

        #endregion

        #region Helpers

        /// <summary>
        /// Builds a two-item census request (one element per page) like the ones
        /// the Python census probe posts.
        /// </summary>
        private static ImportDomCensusSnapshotRequest MakeSnapshotRequest(
            long projectId, string batchId, DateTime probeTime)
        {
            return new ImportDomCensusSnapshotRequest
            {
                ProjectId = projectId,
                BatchId = batchId,
                ProbeTime = probeTime,
                Items = new List<ImportDomCensusSnapshotItem>
                {
                    new ImportDomCensusSnapshotItem
                    {
                        PageName = "HistoricalPage",
                        Url = "https://app.example.com/historical",
                        ElementLabel = "+ New Deal",
                        ElementType = "button",
                        Visible = true,
                        Enabled = true,
                        Count = 1,
                        InModal = false,
                    },
                    new ImportDomCensusSnapshotItem
                    {
                        PageName = "TaskBoardPage",
                        Url = "https://app.example.com/tasks",
                        ElementLabel = "Search tasks or assignees…",
                        ElementType = "input",
                        Visible = true,
                        Enabled = false,
                        Count = 2,
                        InModal = true,
                    },
                },
            };
        }

        /// <summary>
        /// Stub subclass of UiDriftBLL that overrides the per-case DB update hook
        /// (protected virtual, mirroring CaseHealthTrackerTests' stub-BLL pattern),
        /// so UpdateUiDriftStatusAsync is tested without a DB connection. Unknown
        /// TestCaseIds simulate "0 rows affected".
        /// </summary>
        private sealed class TestableUiDriftBLL : UiDriftBLL
        {
            private readonly HashSet<long> _knownIds;

            public TestableUiDriftBLL(HashSet<long> knownIds)
            {
                _knownIds = knownIds;
            }

            public List<(long TestCaseId, string UiDriftStatus, string UiDriftDetail, string DriftBaselineVersion)> Calls { get; }
                = new List<(long, string, string, string)>();

            protected override Task<int> ExecuteUiDriftStatusUpdateAsync(
                long testCaseId, string uiDriftStatus, string uiDriftDetail, string driftBaselineVersion)
            {
                Calls.Add((testCaseId, uiDriftStatus, uiDriftDetail, driftBaselineVersion));
                return Task.FromResult(_knownIds.Contains(testCaseId) ? 1 : 0);
            }
        }

        #endregion
    }

    /// <summary>
    /// Version master (spec: versioned-baseline-drift-triage, master-data
    /// revision) — DB-free unit tests for the UiDriftBLL pure helpers:
    ///   - ResolveVersionParam: the GetDriftVersionSummary ``version`` param
    ///     matches a master VersionCode OR DisplayName (either direction);
    ///     an unmatched raw string falls back to a plain compare (legacy
    ///     stamps); an empty param resolves to the "not initialized" bucket.
    ///   - ResolveMasterEntity: raw text matches DisplayName first, then
    ///     VersionCode; empty raw reuses the unconfirmed manual draft.
    ///   - NextVersionCode: highest V&lt;n&gt; suffix + 1, V1 when empty.
    /// </summary>
    public class DriftVersionMasterBLLTests
    {
        private static DriftVersionMasterEntity Master(
            long id, string code, string display, string source = "pkg", bool confirmed = false)
        {
            return new DriftVersionMasterEntity
            {
                Id = id,
                ProjectId = 42,
                VersionCode = code,
                DisplayName = display,
                Confirmed = confirmed,
                Source = source,
            };
        }

        #region ResolveVersionParam (summary query: code OR name)

        [Fact]
        public void ResolveVersionParam_ByCode_ReturnsCodeAndName()
        {
            var masters = new List<DriftVersionMasterEntity> { Master(1, "V1", "v1.1-legacy") };
            var (code, name) = UiDriftBLL.ResolveVersionParam(masters, "V1");
            Assert.Equal("V1", code);
            Assert.Equal("v1.1-legacy", name);
        }

        [Fact]
        public void ResolveVersionParam_ByName_ResolvesToCode()
        {
            var masters = new List<DriftVersionMasterEntity> { Master(1, "V2", "v1.2") };
            var (code, name) = UiDriftBLL.ResolveVersionParam(masters, "v1.2");
            Assert.Equal("V2", code);
            Assert.Equal("v1.2", name);
        }

        [Fact]
        public void ResolveVersionParam_UnknownRaw_FallsBackToRawCompare()
        {
            var masters = new List<DriftVersionMasterEntity> { Master(1, "V1", "v1.1") };
            var (code, name) = UiDriftBLL.ResolveVersionParam(masters, "v0.9-raw");
            Assert.Equal("v0.9-raw", code);
            Assert.Equal("", name);
        }

        [Fact]
        public void ResolveVersionParam_Empty_ResolvesToUninitializedBucket()
        {
            var masters = new List<DriftVersionMasterEntity> { Master(1, "V1", "v1.1") };
            var (code, name) = UiDriftBLL.ResolveVersionParam(masters, "");
            Assert.Equal("", code);
            Assert.Equal("", name);
        }

        #endregion

        #region ResolveMasterEntity (return-or-create lookup)

        [Fact]
        public void ResolveMasterEntity_ByDisplayName_Wins()
        {
            var masters = new List<DriftVersionMasterEntity>
            {
                Master(1, "V1", "v1.1"),
                Master(2, "V2", "v1.2"),
            };
            Assert.Equal(2, UiDriftBLL.ResolveMasterEntity(masters, "v1.2").Id);
        }

        [Fact]
        public void ResolveMasterEntity_UnknownDisplay_MatchesByCode()
        {
            var masters = new List<DriftVersionMasterEntity> { Master(1, "V1", "v1.1") };
            Assert.Equal(1, UiDriftBLL.ResolveMasterEntity(masters, "V1").Id);
        }

        [Fact]
        public void ResolveMasterEntity_NoMatch_ReturnsNull()
        {
            Assert.Null(UiDriftBLL.ResolveMasterEntity(
                new List<DriftVersionMasterEntity> { Master(1, "V1", "v1.1") }, "v9.9"));
        }

        [Fact]
        public void ResolveMasterEntity_EmptyRaw_ReusesUnconfirmedManualDraft()
        {
            var masters = new List<DriftVersionMasterEntity>
            {
                Master(1, "V1", "v1.1", source: "pkg"),
                Master(2, "V2", "", source: "manual"),
            };
            Assert.Equal(2, UiDriftBLL.ResolveMasterEntity(masters, "").Id);
        }

        [Fact]
        public void ResolveMasterEntity_EmptyRaw_ConfirmedOrNamedRowIsNotADraft()
        {
            var masters = new List<DriftVersionMasterEntity>
            {
                Master(1, "V1", "", source: "manual", confirmed: true),
            };
            // A confirmed row is no longer a draft placeholder → null (create new).
            Assert.Null(UiDriftBLL.ResolveMasterEntity(masters, ""));
        }

        #endregion

        #region NextVersionCode (auto allocation)

        [Fact]
        public void NextVersionCode_EmptyProject_ReturnsV1()
        {
            Assert.Equal("V1", UiDriftBLL.NextVersionCode(new List<DriftVersionMasterEntity>()));
        }

        [Fact]
        public void NextVersionCode_ExistingCodes_ReturnsHighestPlusOne()
        {
            var masters = new List<DriftVersionMasterEntity>
            {
                Master(1, "V1", "a"),
                Master(2, "V3", "c"),
                Master(3, "V2", "b"),
            };
            Assert.Equal("V4", UiDriftBLL.NextVersionCode(masters));
        }

        [Fact]
        public void NextVersionCode_GarbageCodesIgnored()
        {
            var masters = new List<DriftVersionMasterEntity>
            {
                Master(1, "", "no code"),
                Master(2, "VV", "bad"),
            };
            Assert.Equal("V1", UiDriftBLL.NextVersionCode(masters));
        }

        #endregion

        #region ResolveSource (created-row origin)

        [Fact]
        public void ResolveSource_Default_NamedRaw_IsPkg()
        {
            Assert.Equal("pkg", UiDriftBLL.ResolveSource("v1.2", ""));
        }

        [Fact]
        public void ResolveSource_Default_EmptyRaw_IsManualDraft()
        {
            Assert.Equal("manual", UiDriftBLL.ResolveSource("", null));
            Assert.Equal("manual", UiDriftBLL.ResolveSource("   ", ""));
        }

        [Fact]
        public void ResolveSource_ValidOverride_Wins_CaseInsensitive()
        {
            Assert.Equal("seed", UiDriftBLL.ResolveSource("v1.1-legacy", "seed"));
            Assert.Equal("seed", UiDriftBLL.ResolveSource("v1.1-legacy", " SEED "));
            Assert.Equal("manual", UiDriftBLL.ResolveSource("v1.1-legacy", "Manual"));
        }

        [Fact]
        public void ResolveSource_UnknownOverride_FallsBackToDefault()
        {
            Assert.Equal("pkg", UiDriftBLL.ResolveSource("v1.2", "bogus"));
        }

        #endregion
    }
}
