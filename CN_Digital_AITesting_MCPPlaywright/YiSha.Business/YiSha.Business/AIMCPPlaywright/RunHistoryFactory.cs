using System;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    public class RunHistoryFactory
    {
        public static TestCaseRunHistoryEntity CreateFromTestCaseEntity(
            TestCaseEntity entity,
            long environmentId,
            long suiteId = 0,
            ScreenNameEnum screenName = ScreenNameEnum.Single,
            string testStepComplete = null,
            long? projectId = null,
            bool? isLockQuery = null)
        {
            if (entity == null)
                throw new ArgumentNullException(nameof(entity));
            if (entity.Id == null || entity.Id == 0)
                throw new ArgumentException("TestCaseEntity.Id must have a valid value", nameof(entity));

            return new TestCaseRunHistoryEntity
            {
                TestCaseId = entity.Id.Value,
                ProjectId = projectId ?? entity.ProjectId,
                LibraryId = entity.LibraryId,
                EnvironmentId = environmentId,
                RoleId = entity.RoleId,
                FileUploadId = entity.FileUploadId,
                TestId = entity.TestId,
                TestName = entity.TestName,
                TestCaseDetail = entity.TestCaseDetail,
                Module = entity.Module,
                Priority = entity.Priority,
                RunResult = TestCaseRunResult.NotRun,
                RunStatus = TestCaseRunStatus.NoStart,
                ExpectedResult = entity.ExpectedResult,
                ActualResult = entity.ActualResult,
                IsLockQuery = isLockQuery ?? entity.IsLockQuery,
                IsMonitor = entity.IsMonitor,
                MD5 = entity.MD5,
                Status = "0",
                Tag = entity.Tag,
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot
                TestStepComplete = testStepComplete ?? entity.TestStepComplete, // Snapshot only
#pragma warning restore CS0618
                TestStepCompleteParameter = entity.TestStepCompleteParameter,
                TestPhase = entity.TestPhase,
                Preconditions = entity.Preconditions,
                ScreenName = screenName,
                SuiteId = suiteId,
                BaseVersion = entity.BaseVersion,
                /* Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
                 * LogicalRunGuid 在记录创建时直接生成 NewGuid，保证字段不为空。
                 * 之后每次 run 复用此 RunHistory 时保持不变（见 TestCaseEnqueueService.UpdateExistingRunHistoryAsync）。 */
                LogicalRunGuid = Guid.NewGuid().ToString()
            };
        }
    }
}
