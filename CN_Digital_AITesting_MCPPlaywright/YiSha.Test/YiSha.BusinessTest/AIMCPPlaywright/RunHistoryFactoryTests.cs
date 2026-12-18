using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
    ///
    /// RunHistoryFactory.CreateFromTestCaseEntity 是 LogicalRunGuid 的唯一生成点之一。
    /// 核心契约：
    ///   1. 首次创建 RunHistory 时，LogicalRunGuid 必须直接生成 NewGuid（不为 null/空）
    ///   2. 格式必须是可解析的 GUID 字符串
    ///   3. 每次调用生成不同的 LogicalRunGuid（避免跨用例身份冲突）
    ///   4. LogicalRunGuid 与 RunGuid 是两个独立字段（RunGuid 在 EnqueueService 中生成）
    /// </summary>
    [TestFixture]
    public class RunHistoryFactoryTests
    {
        private static TestCaseEntity CreateValidTestCaseEntity()
        {
            return new TestCaseEntity
            {
                Id = 1001,
                ProjectId = 200,
                LibraryId = 300,
                TestId = "TC-FACTORY-001",
                TestName = "Factory unit test case",
                TestCaseDetail = "Detail",
                Module = "M",
                Priority = 10,
                ExpectedResult = "Expected",
                ActualResult = "Actual",
                IsLockQuery = false,
                MD5 = "md5",
                Status = "0",
                Tag = "tag",
                TestStepComplete = "[]",
                TestStepCompleteParameter = "{}",
                TestPhase = "Phase",
                Preconditions = "Pre"
            };
        }

        [Test]
        public void CreateFromTestCaseEntity_LogicalRunGuid_ShouldBe_NonEmpty()
        {
            var entity = CreateValidTestCaseEntity();

            var history = RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 9, suiteId: 5, screenName: ScreenNameEnum.Single);

            history.LogicalRunGuid.Should().NotBeNullOrEmpty(
                "LogicalRunGuid must be generated at creation time so the column is never NULL (Spec Option C)");
        }

        [Test]
        public void CreateFromTestCaseEntity_LogicalRunGuid_ShouldBe_Valid_Guid_Format()
        {
            var entity = CreateValidTestCaseEntity();

            var history = RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 9, suiteId: 5);

            var parseResult = Guid.TryParse(history.LogicalRunGuid, out var parsed);
            parseResult.Should().BeTrue(
                "LogicalRunGuid must be a valid GUID string (stored as nvarchar(50) in DB)");
            parsed.Should().NotBe(Guid.Empty);
        }

        [Test]
        public void CreateFromTestCaseEntity_Should_Generate_Different_LogicalRunGuid_PerCall()
        {
            var entity = CreateValidTestCaseEntity();

            var history1 = RunHistoryFactory.CreateFromTestCaseEntity(entity, environmentId: 1);
            var history2 = RunHistoryFactory.CreateFromTestCaseEntity(entity, environmentId: 1);

            history1.LogicalRunGuid.Should().NotBe(history2.LogicalRunGuid,
                "each RunHistory record must have its own LogicalRunGuid identity");
        }

        [Test]
        public void CreateFromTestCaseEntity_BulkCreate_All_LogicalRunGuid_ShouldBe_Unique()
        {
            var entity = CreateValidTestCaseEntity();

            var histories = Enumerable.Range(0, 50)
                .Select(_ => RunHistoryFactory.CreateFromTestCaseEntity(entity, environmentId: 1))
                .ToList();

            var distinctCount = histories.Select(h => h.LogicalRunGuid).Distinct().Count();
            distinctCount.Should().Be(50, "no two RunHistory records should share the same LogicalRunGuid");
        }

        [Test]
        public void CreateFromTestCaseEntity_RunGuid_ShouldBe_Null_Until_Enqueue_Assigns()
        {
            /* Factory 只负责 LogicalRunGuid，RunGuid 由 TestCaseEnqueueService.CreateNewRunHistoryAsync
             * 在 factory 调用之后赋值。这是双 GUID 分工的关键。 */
            var entity = CreateValidTestCaseEntity();

            var history = RunHistoryFactory.CreateFromTestCaseEntity(entity, environmentId: 1);

            history.RunGuid.Should().BeNull(
                "RunGuid is assigned by EnqueueService, not by Factory (separation of concerns)");
            history.LogicalRunGuid.Should().NotBeNull(
                "LogicalRunGuid is assigned by Factory at creation time");
        }

        [Test]
        public void CreateFromTestCaseEntity_NullEntity_ShouldThrow_ArgumentNullException()
        {
            Action act = () => RunHistoryFactory.CreateFromTestCaseEntity(
                null, environmentId: 1);

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("entity");
        }

        [Test]
        public void CreateFromTestCaseEntity_ZeroId_ShouldThrow_ArgumentException()
        {
            var entity = CreateValidTestCaseEntity();
            entity.Id = 0;

            Action act = () => RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 1);

            act.Should().Throw<ArgumentException>()
                .WithParameterName("entity");
        }

        [Test]
        public void CreateFromTestCaseEntity_NullId_ShouldThrow_ArgumentException()
        {
            var entity = CreateValidTestCaseEntity();
            entity.Id = null;

            Action act = () => RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 1);

            act.Should().Throw<ArgumentException>()
                .WithParameterName("entity");
        }

        [Test]
        public void CreateFromTestCaseEntity_Should_Preserve_TestCaseId_SuiteId_EnvironmentId()
        {
            /* LogicalRunGuid 按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定的契约前提：
             * factory 必须正确写入这三个字段，后续 EnqueueService.UpdateExistingRunHistoryAsync
             * 通过这三元组找到 existing RunHistory 并保留 LogicalRunGuid。 */
            var entity = CreateValidTestCaseEntity();

            var history = RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 777, suiteId: 555, screenName: ScreenNameEnum.Batch);

            history.TestCaseId.Should().Be(1001);
            history.EnvironmentId.Should().Be(777);
            history.SuiteId.Should().Be(555);
            history.ScreenName.Should().Be(ScreenNameEnum.Batch);
        }

        [Test]
        public void CreateFromTestCaseEntity_Default_RunStatus_RunResult()
        {
            var entity = CreateValidTestCaseEntity();

            var history = RunHistoryFactory.CreateFromTestCaseEntity(entity, environmentId: 1);

            history.RunStatus.Should().Be(TestCaseRunStatus.NoStart);
            history.RunResult.Should().Be(TestCaseRunResult.NotRun);
        }

        /// <summary>
        /// P-Fix-TSCFallback: When testStepComplete parameter is null (e.g. RunFromStart
        /// batch run where ResolveTestStepCompleteEncoded returns null), the factory
        /// must fall back to entity.TestStepComplete instead of leaving it null.
        /// Root cause: 85% of RunHistory records had empty TSC because caller passed null.
        /// Evidence: 53/62 runs in 3h had empty TSC, 98% case failure rate.
        /// </summary>
        [Test]
        public void CreateFromTestCaseEntity_NullTestStepComplete_FallsBackTo_EntityTSC()
        {
            var entity = CreateValidTestCaseEntity();
            entity.TestStepComplete = "base64encodedSteps";

            var history = RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 1, testStepComplete: null);

            #pragma warning disable CS0618
            history.TestStepComplete.Should().Be("base64encodedSteps",
                "when caller passes null TSC, factory must fall back to entity.TestStepComplete (P-Fix-TSCFallback)");
            #pragma warning restore CS0618
        }

        [Test]
        public void CreateFromTestCaseEntity_ExplicitTestStepComplete_Overrides_EntityTSC()
        {
            var entity = CreateValidTestCaseEntity();
            entity.TestStepComplete = "oldEntitySteps";

            var history = RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 1, testStepComplete: "newStandardizedSteps");

            #pragma warning disable CS0618
            history.TestStepComplete.Should().Be("newStandardizedSteps",
                "explicit testStepComplete parameter must take priority over entity.TestStepComplete");
            #pragma warning restore CS0618
        }

        [Test]
        public void CreateFromTestCaseEntity_BothNull_TestStepComplete_IsNull()
        {
            var entity = CreateValidTestCaseEntity();
            entity.TestStepComplete = null;

            var history = RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 1, testStepComplete: null);

            #pragma warning disable CS0618
            history.TestStepComplete.Should().BeNull(
                "when both parameter and entity TSC are null, result is null (no data to copy)");
            #pragma warning restore CS0618
        }

        /// <summary>
        /// Phase A TSC migration — snapshot behavior:
        /// After CreateFromTestCaseEntity snapshots the TSC into the new RunHistory
        /// entity, subsequent mutations of the source TestCaseEntity.TestStepComplete
        /// must NOT affect the snapshot stored on the RunHistory entity. This is the
        /// core invariant of the "read-only audit snapshot" contract — RunHistory.TSC
        /// is decoupled from TestCaseEntity.TSC at creation time.
        /// </summary>
        [Test]
        public void CreateFromTestCaseEntity_TestStepComplete_IsSnapshot_DecoupledFromSource()
        {
            var entity = CreateValidTestCaseEntity();
            entity.TestStepComplete = "snapshot-v1";

            var history = RunHistoryFactory.CreateFromTestCaseEntity(
                entity, environmentId: 1, testStepComplete: "snapshot-v1");

            #pragma warning disable CS0618
            history.TestStepComplete.Should().Be("snapshot-v1",
                "factory must snapshot the TSC value into the new RunHistory entity at creation");

            // Mutate the source entity AFTER creation — must NOT affect the snapshot.
            entity.TestStepComplete = "post-creation-mutation";

            history.TestStepComplete.Should().Be("snapshot-v1",
                "RunHistory.TSC is a read-only audit snapshot decoupled from TestCaseEntity.TSC at creation time (Phase A migration)");
            #pragma warning restore CS0618
        }

        /// <summary>
        /// Phase A TSC migration — snapshot behavior:
        /// RunHistoryFactory must NOT expose any Update/Set/Save method that writes
        /// RunHistory.TSC after creation. The snapshot is immutable post-creation;
        /// all post-creation TSC writes go through TestCaseBLL.UpdateTestStepCompleteFieldAsync.
        /// </summary>
        [Test]
        public void RunHistoryFactory_HasNoUpdateOrSaveMethod_ForTestStepComplete()
        {
            var factoryType = typeof(RunHistoryFactory);
            var publicMethods = factoryType.GetMethods(
                BindingFlags.Public | BindingFlags.Static | BindingFlags.Instance | BindingFlags.DeclaredOnly);

            publicMethods.Should().Contain(m => m.Name == "CreateFromTestCaseEntity",
                "factory must expose CreateFromTestCaseEntity (creation-only entry point)");

            var tscWriters = publicMethods
                .Where(m => m.Name.IndexOf("Update", StringComparison.OrdinalIgnoreCase) >= 0
                         || m.Name.IndexOf("Set", StringComparison.OrdinalIgnoreCase) >= 0
                         || m.Name.IndexOf("Save", StringComparison.OrdinalIgnoreCase) >= 0)
                .Where(m => m.Name.IndexOf("TestStepComplete", StringComparison.OrdinalIgnoreCase) >= 0
                         || m.Name.IndexOf("Tsc", StringComparison.OrdinalIgnoreCase) >= 0)
                .ToList();

            tscWriters.Should().BeEmpty(
                "RunHistoryFactory must not expose any Update/Set/Save TestStepComplete method — snapshot is immutable post-creation (Phase A migration)");
        }
    }
}
