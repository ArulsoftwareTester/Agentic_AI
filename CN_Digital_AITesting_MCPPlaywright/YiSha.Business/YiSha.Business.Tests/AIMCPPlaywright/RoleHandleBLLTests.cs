using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Service.AIMCPPlaywright;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright
{
    /// <summary>
    /// 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization,
    /// Task 2.2) — DB-free unit tests for the role-handling API logic:
    ///   1. Summary counting (GET /TestCase/GetRoleHandleSummary): wall /
    ///      privileged / needs_human buckets + wall_broken (RoleHandleDetail
    ///      contains 'wall_broken', case-insensitive) + lastHandledAt (max).
    ///   2. Role-domain validation (POST /TestCase/UpdateRoleHandleStatus):
    ///      an illegal role is rejected BEFORE any write (非法角色名拒绝写入);
    ///      a legal role backfills EMPTY RoleIds only (非空不覆盖).
    ///   3. Confirm (POST /TestCase/ConfirmRoleHandle): one narrow confirm
    ///      write per call; invalid case ids rejected.
    ///   4. Library list filter (TestCaseListParam.RoleHandleStatus).
    ///
    /// No test in this file opens a repository — the BLL subclasses override
    /// the protected virtual hooks (mirroring UiDriftBLLTests' stub-BLL
    /// pattern); the assembly-wide GlobalContext init comes from
    /// UiDriftTestAssemblySetup.
    /// </summary>
    public class RoleHandleBLLTests
    {
        private static readonly DateTime HandledEarly = new DateTime(2026, 9, 8, 9, 0, 0);
        private static readonly DateTime HandledLate = new DateTime(2026, 9, 8, 15, 30, 0);

        #region Summary counting (GET /TestCase/GetRoleHandleSummary)

        [Fact]
        public void BuildRoleHandleSummary_CountsAllBuckets_AndWallBroken_AndLastHandledAt()
        {
            var facts = new List<RoleHandleCaseFact>
            {
                new RoleHandleCaseFact { Status = "role_wall", Detail = "role=Admin evidence=guard.ts:42", HandledAt = HandledEarly },
                new RoleHandleCaseFact { Status = "role_wall", Detail = null, HandledAt = null },
                new RoleHandleCaseFact { Status = "role_privileged", Detail = "role=SuperAdmin confidence=high", HandledAt = HandledLate },
                new RoleHandleCaseFact { Status = "needs_human", Detail = "no evidence", HandledAt = HandledEarly },
                // wall_broken rides along with a wall case's evidence text (any status).
                new RoleHandleCaseFact { Status = "role_wall", Detail = "wall_broken: success toast observed", HandledAt = HandledEarly },
            };

            var summary = RoleHandleBLL.BuildRoleHandleSummary(facts);

            Assert.Equal(3, summary.Wall);
            Assert.Equal(1, summary.Privileged);
            Assert.Equal(1, summary.NeedsHuman);
            Assert.Equal(1, summary.WallBroken);
            Assert.Equal(HandledLate, summary.LastHandledAt);
        }

        [Fact]
        public void BuildRoleHandleSummary_WallBroken_IsCaseInsensitive()
        {
            var facts = new List<RoleHandleCaseFact>
            {
                new RoleHandleCaseFact { Status = "role_wall", Detail = "WALL_BROKEN via success toast" },
                new RoleHandleCaseFact { Status = "role_privileged", Detail = "detail contains Wall_Broken marker" },
            };

            var summary = RoleHandleBLL.BuildRoleHandleSummary(facts);

            Assert.Equal(2, summary.WallBroken);
        }

        [Fact]
        public void BuildRoleHandleSummary_LegacyRows_FallIntoNoBucket()
        {
            var facts = new List<RoleHandleCaseFact>
            {
                new RoleHandleCaseFact { Status = null, Detail = null },
                new RoleHandleCaseFact { Status = "", Detail = "" },
                new RoleHandleCaseFact { Status = "not_a_status" },
            };

            var summary = RoleHandleBLL.BuildRoleHandleSummary(facts);

            Assert.Equal(0, summary.Wall);
            Assert.Equal(0, summary.Privileged);
            Assert.Equal(0, summary.NeedsHuman);
            Assert.Equal(0, summary.WallBroken);
            Assert.Null(summary.LastHandledAt);
        }

        [Fact]
        public void BuildRoleHandleSummary_NullOrEmptyFacts_ReturnsZeros()
        {
            var fromNull = RoleHandleBLL.BuildRoleHandleSummary(null);
            var fromEmpty = RoleHandleBLL.BuildRoleHandleSummary(new List<RoleHandleCaseFact>());

            foreach (var summary in new[] { fromNull, fromEmpty })
            {
                Assert.Equal(0, summary.Wall);
                Assert.Equal(0, summary.Privileged);
                Assert.Equal(0, summary.NeedsHuman);
                Assert.Equal(0, summary.WallBroken);
                Assert.Null(summary.LastHandledAt);
            }
        }

        [Fact]
        public void BuildRoleHandleSummary_LastHandledAt_IsMaxOverHandledRows()
        {
            var facts = new List<RoleHandleCaseFact>
            {
                new RoleHandleCaseFact { Status = "role_wall", HandledAt = HandledLate },
                new RoleHandleCaseFact { Status = "role_privileged", HandledAt = HandledEarly },
            };

            var summary = RoleHandleBLL.BuildRoleHandleSummary(facts);

            Assert.Equal(HandledLate, summary.LastHandledAt);
        }

        [Fact]
        public async Task GetRoleHandleSummaryAsync_NonPositiveProjectId_Throws()
        {
            var bll = new TestableRoleHandleBLL(new List<TestCaseEntity>(), new List<string>());

            await Assert.ThrowsAsync<ArgumentException>(
                () => bll.GetRoleHandleSummaryAsync(0));
        }

        #endregion

        #region Role-domain validation (POST /TestCase/UpdateRoleHandleStatus)

        [Fact]
        public async Task UpdateRoleHandleStatusAsync_IllegalRole_IsRejectedBeforeAnyWrite()
        {
            // 非法角色名拒绝写入: 'GhostAdmin' is not among the environment
            // account table's roles → exception AND zero update-hook calls.
            var bll = new TestableRoleHandleBLL(
                MakeCasesWithRole("", 1, 2),
                allowedRoles: new List<string> { "Admin", "SuperAdmin" });

            var request = new UpdateRoleHandleStatusRequest
            {
                ProjectId = 42,
                CaseIds = new List<long> { 1, 2 },
                Status = "role_wall",
                Detail = "403 on Dictionary write",
                RoleId = "GhostAdmin",
            };

            var ex = await Assert.ThrowsAsync<InvalidOperationException>(
                () => bll.UpdateRoleHandleStatusAsync(request));

            Assert.Contains("GhostAdmin", ex.Message);
            Assert.Empty(bll.StatusCalls);
        }

        [Fact]
        public async Task UpdateRoleHandleStatusAsync_LegalRole_WritesAndCountsBackfillAndSkip()
        {
            // Case 1 has an EMPTY RoleId (backfilled), case 2 keeps its manual
            // value (非空不覆盖 → skipped + warned, never overwritten).
            var cases = new List<TestCaseEntity>
            {
                new TestCaseEntity { Id = 1, ProjectId = 42, RoleId = "" },
                new TestCaseEntity { Id = 2, ProjectId = 42, RoleId = "ManualRole" },
            };
            var bll = new TestableRoleHandleBLL(
                cases, allowedRoles: new List<string> { "Admin", "SuperAdmin" });

            var request = new UpdateRoleHandleStatusRequest
            {
                ProjectId = 42,
                CaseIds = new List<long> { 1, 2 },
                Status = "role_privileged",
                Detail = "role=SuperAdmin confidence=high",
                RoleId = "superadmin", // case-insensitive membership
            };

            var response = await bll.UpdateRoleHandleStatusAsync(request);

            Assert.Equal(2, response.Updated);
            Assert.Equal(1, response.RoleIdBackfilled);
            Assert.Equal(1, response.RoleIdSkipped);
            Assert.All(bll.StatusCalls, call =>
            {
                Assert.Equal("role_privileged", call.Status);
                Assert.Equal("role=SuperAdmin confidence=high", call.Detail);
                Assert.Equal("superadmin", call.RoleId);
            });
            Assert.Equal(new List<long> { 1, 2 }, bll.StatusCalls.Select(c => c.CaseId).ToList());
        }

        [Fact]
        public async Task UpdateRoleHandleStatusAsync_EmptyRoleId_SkipsDomainLookup_AndWritesNullRole()
        {
            // No RoleId requested → nothing to validate → the account-table
            // role domain is never queried; the write passes roleId=null so
            // the SQL CASE keeps every row's existing RoleId.
            var bll = new TestableRoleHandleBLL(
                MakeCases(5), allowedRoles: new List<string>());

            var request = new UpdateRoleHandleStatusRequest
            {
                ProjectId = 42,
                CaseIds = new List<long> { 5 },
                Status = "needs_human",
                Detail = "low confidence",
                RoleId = "   ",
            };

            var response = await bll.UpdateRoleHandleStatusAsync(request);

            Assert.Equal(1, response.Updated);
            Assert.Equal(0, response.RoleIdBackfilled);
            Assert.Equal(0, response.RoleIdSkipped);
            Assert.False(bll.AllowedRolesQueried);
            Assert.Null(Assert.Single(bll.StatusCalls).RoleId);
        }

        [Fact]
        public async Task UpdateRoleHandleStatusAsync_CaseOutsideProject_IsRejected()
        {
            // Case 99 does not exist in projectId=42 → rejected before any write
            // (cross-project stamping is not allowed).
            var bll = new TestableRoleHandleBLL(
                MakeCasesWithRole("", 1), allowedRoles: new List<string> { "Admin" });

            var request = new UpdateRoleHandleStatusRequest
            {
                ProjectId = 42,
                CaseIds = new List<long> { 1, 99 },
                Status = "role_wall",
                RoleId = "Admin",
            };

            var ex = await Assert.ThrowsAsync<InvalidOperationException>(
                () => bll.UpdateRoleHandleStatusAsync(request));

            Assert.Contains("99", ex.Message);
            Assert.Empty(bll.StatusCalls);
        }

        [Theory]
        [InlineData("role_wall")]
        [InlineData("role_privileged")]
        [InlineData("needs_human")]
        public async Task UpdateRoleHandleStatusAsync_ClosedSetStatuses_Accepted(string status)
        {
            var bll = new TestableRoleHandleBLL(
                MakeCasesWithRole("", 7), allowedRoles: new List<string>());

            var response = await bll.UpdateRoleHandleStatusAsync(new UpdateRoleHandleStatusRequest
            {
                ProjectId = 42,
                CaseIds = new List<long> { 7 },
                Status = status,
            });

            Assert.Equal(1, response.Updated);
            Assert.Equal(status, Assert.Single(bll.StatusCalls).Status);
        }

        [Theory]
        [InlineData(null)]
        [InlineData("")]
        [InlineData("wall")]
        [InlineData("drifted")]
        [InlineData("ROLE_ADMIN")]
        public async Task UpdateRoleHandleStatusAsync_StatusOutsideClosedSet_Rejected(string status)
        {
            var bll = new TestableRoleHandleBLL(
                MakeCases(1), allowedRoles: new List<string> { "Admin" });

            await Assert.ThrowsAsync<InvalidOperationException>(
                () => bll.UpdateRoleHandleStatusAsync(new UpdateRoleHandleStatusRequest
                {
                    ProjectId = 42,
                    CaseIds = new List<long> { 1 },
                    Status = status,
                }));

            Assert.Empty(bll.StatusCalls);
        }

        [Fact]
        public async Task UpdateRoleHandleStatusAsync_EmptyCaseIds_ThrowsArgumentException()
        {
            var bll = new TestableRoleHandleBLL(new List<TestCaseEntity>(), new List<string>());

            await Assert.ThrowsAsync<ArgumentException>(
                () => bll.UpdateRoleHandleStatusAsync(new UpdateRoleHandleStatusRequest
                {
                    ProjectId = 42,
                    CaseIds = new List<long>(),
                    Status = "role_wall",
                }));
        }

        [Fact]
        public async Task UpdateRoleHandleStatusAsync_MissingProjectId_ThrowsArgumentException()
        {
            var bll = new TestableRoleHandleBLL(MakeCases(1), new List<string>());

            await Assert.ThrowsAsync<ArgumentException>(
                () => bll.UpdateRoleHandleStatusAsync(new UpdateRoleHandleStatusRequest
                {
                    ProjectId = 0,
                    CaseIds = new List<long> { 1 },
                    Status = "role_wall",
                }));
        }

        #endregion

        #region Confirm (POST /TestCase/ConfirmRoleHandle)

        [Fact]
        public async Task ConfirmRoleHandleAsync_ValidCase_IssuesOneConfirmWrite()
        {
            var bll = new TestableRoleHandleBLL(new List<TestCaseEntity>(), new List<string>());

            int updated = await bll.ConfirmRoleHandleAsync(33);

            Assert.Equal(1, updated);
            Assert.Equal(new List<long> { 33 }, bll.ConfirmCalls);
        }

        [Fact]
        public async Task ConfirmRoleHandleAsync_NonPositiveCaseId_Throws()
        {
            var bll = new TestableRoleHandleBLL(new List<TestCaseEntity>(), new List<string>());

            await Assert.ThrowsAsync<ArgumentException>(() => bll.ConfirmRoleHandleAsync(0));

            Assert.Empty(bll.ConfirmCalls);
        }

        #endregion

        #region Role domain helpers (pure)

        [Fact]
        public void ResolveRoleDomain_TrimsFiltersEmpty_AndDeduplicatesCaseInsensitively()
        {
            var accounts = new List<AgentAccountSecretEntity>
            {
                new AgentAccountSecretEntity { RoleId = " Admin " },
                new AgentAccountSecretEntity { RoleId = "admin" },
                new AgentAccountSecretEntity { RoleId = "" },
                new AgentAccountSecretEntity { RoleId = null },
                new AgentAccountSecretEntity { RoleId = "SuperAdmin" },
            };

            var domain = RoleHandleBLL.ResolveRoleDomain(accounts);

            Assert.Equal(new List<string> { "Admin", "SuperAdmin" }, domain);
        }

        [Fact]
        public void ResolveRoleDomain_NullAccounts_YieldsEmptyDomain()
        {
            Assert.Empty(RoleHandleBLL.ResolveRoleDomain(null));
        }

        [Fact]
        public void IsAllowedRole_CaseInsensitiveMembership()
        {
            var domain = new List<string> { "Admin", "SuperAdmin" };

            Assert.True(RoleHandleBLL.IsAllowedRole("admin", domain));
            Assert.True(RoleHandleBLL.IsAllowedRole("  SUPERADMIN  ", domain));
            Assert.False(RoleHandleBLL.IsAllowedRole("GhostAdmin", domain));
        }

        [Fact]
        public void IsAllowedRole_EmptyRequestedRole_TriggersNothingAndPasses()
        {
            // An empty RoleId request means "no backfill" — validation passes
            // trivially even against an empty/null domain.
            Assert.True(RoleHandleBLL.IsAllowedRole("", new List<string>()));
            Assert.True(RoleHandleBLL.IsAllowedRole(null, null));
            // But a real role against an empty domain is rejected.
            Assert.False(RoleHandleBLL.IsAllowedRole("Admin", new List<string>()));
            Assert.False(RoleHandleBLL.IsAllowedRole("Admin", null));
        }

        #endregion

        #region Library list filter (TestCaseListParam.RoleHandleStatus)

        private static List<TestCaseEntity> MakeCasesWithRoleHandleStatuses() => new()
        {
            new TestCaseEntity { Id = 1, RoleHandleStatus = "role_wall" },
            new TestCaseEntity { Id = 2, RoleHandleStatus = "role_privileged" },
            new TestCaseEntity { Id = 3, RoleHandleStatus = "needs_human" },
            new TestCaseEntity { Id = 4, RoleHandleStatus = null },
            new TestCaseEntity { Id = 5, RoleHandleStatus = string.Empty },
        };

        [Fact]
        public void BuildRoleHandleStatusExpression_Wall_MatchesOnlyWallCases()
        {
            var predicate = TestCaseService.BuildRoleHandleStatusExpression("role_wall");

            Assert.NotNull(predicate);
            Assert.Equal(
                new List<long?> { 1 },
                MakeCasesWithRoleHandleStatuses().Where(predicate.Compile()).Select(c => c.Id).ToList());
        }

        [Fact]
        public void BuildRoleHandleStatusExpression_WallAlias_MatchesSameSet()
        {
            var predicate = TestCaseService.BuildRoleHandleStatusExpression("WALL");

            Assert.NotNull(predicate);
            Assert.Equal(
                new List<long?> { 1 },
                MakeCasesWithRoleHandleStatuses().Where(predicate.Compile()).Select(c => c.Id).ToList());
        }

        [Fact]
        public void BuildRoleHandleStatusExpression_Privileged_MatchesOnlyPrivilegedCases()
        {
            var predicate = TestCaseService.BuildRoleHandleStatusExpression("privileged");

            Assert.NotNull(predicate);
            Assert.Equal(
                new List<long?> { 2 },
                MakeCasesWithRoleHandleStatuses().Where(predicate.Compile()).Select(c => c.Id).ToList());
        }

        [Fact]
        public void BuildRoleHandleStatusExpression_NeedsHuman_MatchesOnlyNeedsHumanCases()
        {
            var predicate = TestCaseService.BuildRoleHandleStatusExpression("needs_human");

            Assert.NotNull(predicate);
            Assert.Equal(
                new List<long?> { 3 },
                MakeCasesWithRoleHandleStatuses().Where(predicate.Compile()).Select(c => c.Id).ToList());
        }

        [Fact]
        public void BuildRoleHandleStatusExpression_Handled_MatchesEveryNonEmptyMarker()
        {
            var predicate = TestCaseService.BuildRoleHandleStatusExpression("handled");

            Assert.NotNull(predicate);
            Assert.Equal(
                new List<long?> { 1, 2, 3 },
                MakeCasesWithRoleHandleStatuses().Where(predicate.Compile()).Select(c => c.Id).ToList());
        }

        [Fact]
        public void BuildRoleHandleStatusExpression_None_MatchesLegacyUntouchedRows()
        {
            var predicate = TestCaseService.BuildRoleHandleStatusExpression("none");

            Assert.NotNull(predicate);
            Assert.Equal(
                new List<long?> { 4, 5 },
                MakeCasesWithRoleHandleStatuses().Where(predicate.Compile()).Select(c => c.Id).ToList());
        }

        [Fact]
        public void BuildRoleHandleStatusExpression_UnknownValue_ReturnsNullExpression_NoFilter()
        {
            Assert.Null(TestCaseService.BuildRoleHandleStatusExpression(null));
            Assert.Null(TestCaseService.BuildRoleHandleStatusExpression(string.Empty));
            Assert.Null(TestCaseService.BuildRoleHandleStatusExpression("role"));
            Assert.Null(TestCaseService.BuildRoleHandleStatusExpression("anything-else"));
        }

        #endregion

        #region SQL pins (narrow-update contracts)

        [Fact]
        public void BuildRoleHandleStatusUpdateSql_PinsRoleIdOnlyFillEmpty_AndNarrowColumns()
        {
            // The RoleId-只填空值不覆盖 contract lives in the SQL CASE: an
            // existing non-empty RoleId is NEVER overwritten row by row, and
            // an empty requested role keeps whatever the row already had.
            string sql = RoleHandleService.BuildRoleHandleStatusUpdateSql();

            Assert.Contains("RoleHandleStatus = @Status", sql);
            Assert.Contains("RoleHandleDetail = @Detail", sql);
            Assert.Contains("RoleHandledAt = GETDATE()", sql);
            Assert.Contains(@"RoleId = CASE
                             WHEN @RoleId IS NULL OR @RoleId = '' THEN RoleId
                             WHEN RoleId IS NULL OR RoleId = '' THEN @RoleId
                             ELSE RoleId END", sql);
            // Narrow update — never touches other case fields.
            Assert.DoesNotContain("TestName", sql);
            Assert.DoesNotContain("TestCaseDetail", sql);
            Assert.Contains("WHERE Id = @Id", sql);
        }

        [Fact]
        public void BuildRoleHandleStatusUpdateParameters_NullDetailAndRole_BindAsDbNull()
        {
            var parameters = RoleHandleService.BuildRoleHandleStatusUpdateParameters(11, "role_wall", null, null);

            Assert.Equal(4, parameters.Length);
            Assert.Equal(System.Data.DbType.String, parameters[1].DbType);
            Assert.Equal(System.DBNull.Value, parameters[1].Value);
            Assert.Equal(System.DBNull.Value, parameters[2].Value);
            Assert.Equal(11L, parameters[3].Value);
        }

        [Fact]
        public void BuildRoleHandleFactsSql_PinsNonDeletedScope()
        {
            string sql = RoleHandleService.BuildRoleHandleFactsSql();

            Assert.Contains("ISNULL(RoleHandleStatus, '') AS Status", sql);
            Assert.Contains("ProjectId = @ProjectId", sql);
            Assert.Contains("ISNULL(BaseIsDelete, 0) = 0", sql);
        }

        [Fact]
        public void BuildRoleHandleConfirmSql_PinsConfirmedMarker()
        {
            string sql = RoleHandleService.BuildRoleHandleConfirmSql();

            Assert.Contains("RoleHandleDetail = 'confirmed'", sql);
            Assert.Contains("RoleHandledAt = GETDATE()", sql);
            Assert.Contains("WHERE Id = @Id", sql);
        }

        #endregion

        #region Helpers

        private static List<TestCaseEntity> MakeCases(params long[] ids)
        {
            return MakeCasesWithRole("", ids);
        }

        private static List<TestCaseEntity> MakeCasesWithRole(string roleId, params long[] ids)
        {
            return ids.Select(id => new TestCaseEntity
            {
                Id = id,
                ProjectId = 42,
                RoleId = roleId,
            }).ToList();
        }

        /// <summary>
        /// Stub subclass of RoleHandleBLL overriding the protected virtual hooks
        /// (LoadProjectCasesAsync / GetAllowedRoleIdsAsync / the two update
        /// hooks) so the BLL logic is tested without a DB connection.
        /// </summary>
        private sealed class TestableRoleHandleBLL : RoleHandleBLL
        {
            private readonly List<TestCaseEntity> _cases;
            private readonly List<string> _allowedRoles;

            public TestableRoleHandleBLL(List<TestCaseEntity> cases, List<string> allowedRoles)
            {
                _cases = cases;
                _allowedRoles = allowedRoles;
            }

            public List<(long CaseId, string Status, string Detail, string RoleId)> StatusCalls { get; }
                = new List<(long, string, string, string)>();

            public List<long> ConfirmCalls { get; } = new List<long>();

            public bool AllowedRolesQueried { get; private set; }

            protected override Task<List<TestCaseEntity>> LoadProjectCasesAsync(List<long> caseIds, long projectId)
            {
                var wanted = new HashSet<long>(caseIds);
                var found = _cases.Where(c => c.Id.HasValue && wanted.Contains(c.Id.Value)).ToList();
                // Same missing-case guard as the real loader: a requested id
                // absent from the (stubbed) project scope rejects the write.
                return Task.FromResult(EnsureAllCasesFound(caseIds, found, projectId));
            }

            protected override Task<List<string>> GetAllowedRoleIdsAsync(long projectId)
            {
                AllowedRolesQueried = true;
                return Task.FromResult(_allowedRoles);
            }

            protected override Task<int> ExecuteRoleHandleStatusUpdateAsync(
                long testCaseId, string status, string detail, string roleId)
            {
                StatusCalls.Add((testCaseId, status, detail, roleId));
                return Task.FromResult(1);
            }

            protected override Task<int> ExecuteRoleHandleConfirmAsync(long caseId)
            {
                ConfirmCalls.Add(caseId);
                return Task.FromResult(1);
            }
        }

        #endregion
    }
}
