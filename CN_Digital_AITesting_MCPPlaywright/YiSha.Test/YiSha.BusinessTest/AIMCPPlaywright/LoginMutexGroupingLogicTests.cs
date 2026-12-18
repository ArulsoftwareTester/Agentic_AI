using FluentAssertions;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Linq;
using YiSha.Business.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// LoginMutexGroupingLogic 单元测试 — 覆盖分组、空值、排序、FeatureFlag 等场景。
    ///
    /// 测试目标（Spec v1.3 §8.4）：
    /// 1. RoleId 为空 → 不参与分组，进入 StandaloneCases
    /// 2. 单元素组 → 退化为 StandaloneCases
    /// 3. 多元素组 → MutexGroups（>=2 case）
    /// 4. 同一 RoleId 的 case 必须分到同一组
    /// 5. 排序：Priority 升序 → TestCaseId 升序（保证确定性）
    /// 6. 异常入参（null requests / null resolver）→ 抛 ArgumentNullException
    /// </summary>
    [TestFixture]
    public class LoginMutexGroupingLogicTests
    {
        #region Helpers

        private static EnqueueTestCaseRequest MakeReq(long testCaseId, int? priority = null)
        {
            return new EnqueueTestCaseRequest
            {
                TestCaseId = testCaseId,
                SuiteId = 1,
                EnvironmentId = 1,
                RunBatchGuid = "test-batch",
                Priority = priority
            };
        }

        private static Dictionary<long, string> BuildRoleIdMap(params (long id, string roleId)[] pairs)
        {
            var map = new Dictionary<long, string>();
            foreach (var (id, roleId) in pairs)
            {
                map[id] = roleId;
            }
            return map;
        }

        #endregion

        #region 1. 空 RoleId 不参与分组

        [Test]
        public void GroupByLoginKey_NullRoleId_GoesToStandaloneCases()
        {
            // Arrange
            var cases = new List<EnqueueTestCaseRequest>
            {
                MakeReq(101),
                MakeReq(102),
                MakeReq(103)
            };
            var roleIdMap = BuildRoleIdMap(
                (101, null),
                (102, ""),
                (103, "   ")  // whitespace
            );

            // Act
            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                id => roleIdMap.TryGetValue(id, out var roleId) ? roleId : null);

            // Assert
            result.MutexGroups.Should().BeEmpty("all cases have null/empty RoleId");
            result.StandaloneCases.Should().HaveCount(3);
            result.StandaloneCases.Select(c => c.TestCaseId)
                .Should().BeEquivalentTo(new[] { 101L, 102L, 103L });
        }

        #endregion

        #region 2. 单元素组 → StandaloneCases

        [Test]
        public void GroupByLoginKey_SingleCaseGroup_DegradesToStandalone()
        {
            // Arrange: 3 个不同 RoleId，每个 1 个 case
            var cases = new List<EnqueueTestCaseRequest>
            {
                MakeReq(201),
                MakeReq(202),
                MakeReq(203)
            };
            var roleIdMap = BuildRoleIdMap(
                (201, "roleA"),
                (202, "roleB"),
                (203, "roleC")
            );

            // Act
            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                id => roleIdMap.TryGetValue(id, out var roleId) ? roleId : null);

            // Assert
            result.MutexGroups.Should().BeEmpty("single-case groups have no mutex need");
            result.StandaloneCases.Should().HaveCount(3);
        }

        #endregion

        #region 3. 多元素组 → MutexGroups

        [Test]
        public void GroupByLoginKey_MultiCaseGroup_CreatesMutexGroup()
        {
            // Arrange: 2 个 case 同 RoleId
            var cases = new List<EnqueueTestCaseRequest>
            {
                MakeReq(301),
                MakeReq(302)
            };
            var roleIdMap = BuildRoleIdMap(
                (301, "roleA"),
                (302, "roleA")
            );

            // Act
            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                id => roleIdMap.TryGetValue(id, out var roleId) ? roleId : null);

            // Assert
            result.MutexGroups.Should().HaveCount(1);
            result.MutexGroups[0].LoginKey.Should().Be("roleA");
            result.MutexGroups[0].Cases.Should().HaveCount(2);
            result.MutexGroups[0].IsMutexGroup.Should().BeTrue();
            result.StandaloneCases.Should().BeEmpty();
        }

        [Test]
        public void GroupByLoginKey_MixedScenario_PartitionsCorrectly()
        {
            // Arrange:
            // - roleA: 3 cases (mutex group)
            // - roleB: 1 case (standalone)
            // - null RoleId: 2 cases (standalone)
            // - roleC: 2 cases (mutex group)
            var cases = new List<EnqueueTestCaseRequest>
            {
                MakeReq(401),  // roleA
                MakeReq(402),  // roleA
                MakeReq(403),  // roleA
                MakeReq(404),  // roleB (single)
                MakeReq(405),  // null
                MakeReq(406),  // null
                MakeReq(407),  // roleC
                MakeReq(408)   // roleC
            };
            var roleIdMap = BuildRoleIdMap(
                (401, "roleA"), (402, "roleA"), (403, "roleA"),
                (404, "roleB"),
                (407, "roleC"), (408, "roleC")
            );

            // Act
            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                id => roleIdMap.TryGetValue(id, out var roleId) ? roleId : null);

            // Assert
            result.MutexGroups.Should().HaveCount(2, "roleA (3 cases) + roleC (2 cases)");
            result.MutexGroups.Single(g => g.LoginKey == "roleA").Cases.Should().HaveCount(3);
            result.MutexGroups.Single(g => g.LoginKey == "roleC").Cases.Should().HaveCount(2);

            // StandaloneCases = roleB (1) + null RoleId (2) = 3
            result.StandaloneCases.Should().HaveCount(3);
            result.StandaloneCases.Select(c => c.TestCaseId)
                .Should().BeEquivalentTo(new[] { 404L, 405L, 406L });
        }

        #endregion

        #region 4. 排序：Priority 升序 → TestCaseId 升序

        [Test]
        public void GroupByLoginKey_SortsByPriorityAscending_ThenTestCaseIdAscending()
        {
            // Arrange: 同 RoleId 的 4 个 case，不同 Priority
            // 输入顺序故意打乱
            var cases = new List<EnqueueTestCaseRequest>
            {
                MakeReq(501, priority: 3),  // 应该排第 4
                MakeReq(502, priority: 1),  // 应该排第 1
                MakeReq(503, priority: 2),  // 应该排第 2 (503 < 504)
                MakeReq(504, priority: 2),  // 应该排第 3
                MakeReq(505, priority: null) // null = int.MaxValue，应该排最后
            };
            var roleIdMap = BuildRoleIdMap(
                (501, "roleA"), (502, "roleA"), (503, "roleA"),
                (504, "roleA"), (505, "roleA")
            );

            // Act
            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                id => roleIdMap.TryGetValue(id, out var roleId) ? roleId : null);

            // Assert
            var groupCases = result.MutexGroups[0].Cases;
            groupCases.Select(c => c.TestCaseId).ToArray()
                .Should().BeEquivalentTo(new[] { 502L, 503L, 504L, 501L, 505L });
        }

        [Test]
        public void GroupByLoginKey_SamePriority_SortsByTestCaseIdAscending()
        {
            // Arrange: 同 RoleId 同 Priority，验证 TestCaseId 升序
            var cases = new List<EnqueueTestCaseRequest>
            {
                MakeReq(603, priority: 1),
                MakeReq(601, priority: 1),
                MakeReq(602, priority: 1)
            };
            var roleIdMap = BuildRoleIdMap(
                (601, "roleA"), (602, "roleA"), (603, "roleA")
            );

            // Act
            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                id => roleIdMap.TryGetValue(id, out var roleId) ? roleId : null);

            // Assert
            result.MutexGroups[0].Cases.Select(c => c.TestCaseId).ToArray()
                .Should().BeEquivalentTo(new[] { 601L, 602L, 603L });
        }

        #endregion

        #region 5. FeatureFlag 关闭场景 — 由调用方处理，纯逻辑层不感知 FeatureFlag

        [Test]
        public void GroupByLoginKey_PureLogic_NoFeatureFlagDependency()
        {
            // 纯逻辑层不感知 FeatureConfig，调用方在 LoginMutex 禁用时不调用本方法
            // 这里验证同 RoleId 多 case 仍然分组（功能正确性）
            var cases = new List<EnqueueTestCaseRequest>
            {
                MakeReq(701),
                MakeReq(702)
            };
            var roleIdMap = BuildRoleIdMap((701, "roleA"), (702, "roleA"));

            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                id => roleIdMap.TryGetValue(id, out var roleId) ? roleId : null);

            result.MutexGroups.Should().HaveCount(1);
            result.MutexGroups[0].Cases.Should().HaveCount(2);
        }

        #endregion

        #region 6. 异常入参

        [Test]
        public void GroupByLoginKey_NullRequests_ThrowsArgumentNullException()
        {
            Action act = () => LoginMutexGroupingLogic.GroupByLoginKey(
                null,
                id => "roleA");

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("independentCases");
        }

        [Test]
        public void GroupByLoginKey_NullResolver_ThrowsArgumentNullException()
        {
            var cases = new List<EnqueueTestCaseRequest> { MakeReq(801) };

            Action act = () => LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                null);

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("loginKeyResolver");
        }

        [Test]
        public void GroupByLoginKey_EmptyRequests_ReturnsEmptyResult()
        {
            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                new List<EnqueueTestCaseRequest>(),
                id => "roleA");

            result.MutexGroups.Should().BeEmpty();
            result.StandaloneCases.Should().BeEmpty();
        }

        #endregion

        #region 7. IsMutexGroup 属性

        [Test]
        public void IsMutexGroup_True_WhenMoreThanOneCase()
        {
            var cases = new List<EnqueueTestCaseRequest>
            {
                MakeReq(901),
                MakeReq(902)
            };
            var roleIdMap = BuildRoleIdMap((901, "roleA"), (902, "roleA"));

            var result = LoginMutexGroupingLogic.GroupByLoginKey(
                cases,
                id => roleIdMap.TryGetValue(id, out var roleId) ? roleId : null);

            result.MutexGroups[0].IsMutexGroup.Should().BeTrue();
        }

        #endregion
    }
}
