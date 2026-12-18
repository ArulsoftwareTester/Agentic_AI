using Quartz;
using Quartz.Impl.Triggers;
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AutoJob.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Entity.SystemManage;
using YiSha.Enum;
using YiSha.Service.SystemManage;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob
{
    public class JobExecute : IJob
    {
        private AutoJobService autoJobService = new AutoJobService();
        private AutoJobLogService autoJobLogService = new AutoJobLogService();

        public Task Execute(IJobExecutionContext context)
        {
            return Task.Run(async () =>
            {
                TData obj = new TData();
                long jobId = 0;
                JobDataMap jobData = null;
                AutoJobEntity dbJobEntity = null;
                try
                {
                    jobData = context.JobDetail.JobDataMap;
                    jobId = jobData["Id"].ParseToLong();
                    // 获取数据库中的任务
                    dbJobEntity = await autoJobService.GetEntity(jobId);
                    if (dbJobEntity != null)
                    {
                        if (dbJobEntity.JobStatus == StatusEnum.Yes.ParseToInt())
                        {
                            CronTriggerImpl trigger = context.Trigger as CronTriggerImpl;
                            if (trigger != null)
                            {
                                if (trigger.CronExpressionString != dbJobEntity.CronExpression)
                                {
                                    // 更新任务周期
                                    trigger.CronExpressionString = dbJobEntity.CronExpression;
                                    await JobScheduler.GetScheduler().RescheduleJob(trigger.Key, trigger);
                                }

                                #region IsRunning Deadlock Auto-Recovery (P1: 改用内存锁时间判断)
                                // P1 修复：原逻辑用 DB BaseModifyTime 判断超时，但每次 finally 都更新 BaseModifyTime，
                                // 导致死循环。改用 JobRunRegistry.GetAcquireTime 判断真实持锁时间。
                                if (JobRunRegistry.IsRunning(jobId))
                                {
                                    var acquireTime = JobRunRegistry.GetAcquireTime(jobId);
                                    if (acquireTime.HasValue && acquireTime.Value.AddMinutes(10) < DateTime.Now)
                                    {
                                        LogHelper.Warn($"JobDeadlockRecovery: Job '{context.JobDetail.Key.Name}' (Id={jobId}) has been running for over 10 minutes (acquiredAt={acquireTime}), force release memory lock");
                                        JobRunRegistry.ForceRelease(jobId);
                                        // 同步重置 DB 字段（兼容性，防止旧逻辑读到 IsRunning=1）
                                        if (dbJobEntity.IsRunning == 1)
                                        {
                                            dbJobEntity.IsRunning = 0;
                                            await autoJobService.SaveForm(dbJobEntity);
                                        }
                                        try
                                        {
                                            var debugBll = new DebugInfoBLL();
                                            await debugBll.SaveDebugInfoAsync(0, new List<DebugInfoEntry>
                                            {
                                                DebugInfoCollector.System(
                                                    null,
                                                    $"JobDeadlockRecovery: Job '{context.JobDetail.Key.Name}' was stuck in memory lock for over 10 minutes. AcquiredAt={acquireTime}. Lock force released.",
                                                    testCaseId: null)
                                            });
                                        }
                                        catch (Exception exDebug)
                                        {
                                            LogHelper.Error($"DebugInfo save failed for JobDeadlockRecovery: {exDebug.Message}");
                                        }
                                    }
                                }
                                #endregion

                                #region 执行任务 (P1: 内存锁 + HasPendingWork 检查，避免空转写 DB)
                                if (!JobRunRegistry.IsRunning(jobId) && JobRunRegistry.TryAcquire(jobId))
                                {
                                    try
                                    {
                                        // P1: 构造 Job 实例，支持 IJobWithPendingWorkCheck 接口
                                        object jobInstance = null;
                                        switch (context.JobDetail.Key.Name)
                                        {
                                            case "运行TestCase":
                                                jobInstance = new PostTestCaseToAIAgentJob();
                                                break;
                                            case "更新TestCase运行结果":
                                                jobInstance = new UpdateTestCaseRunResultToBatchDetailJob();
                                                break;
                                            case "BreakingChange":
                                                jobInstance = new BreakingChangeToAIAgentJob();
                                                break;
                                            case "CaseArchive":
                                                jobInstance = new OptimizePostTestCaseToAIAgentJob();
                                                break;
                                            case "UpdateBatchRunStatus":
                                                jobInstance = new UpdateBatchRunStatusToBatchDetailJob();
                                                break;
                                            case "MCPToolsUpdateJob":
                                                jobInstance = new MCPToolsUpdateJob();
                                                break;
                                            case "ForceReleaseStaleLoginMutexJob":
                                                jobInstance = new ForceReleaseStaleLoginMutexJob();
                                                break;
                                            case "DebugInfoCleanupJob":
                                                jobInstance = new DebugInfoCleanupJob();
                                                break;
                                            case "RecordingScreenshotCleanupJob":
                                                jobInstance = new RecordingScreenshotCleanupJob();
                                                break;
                                            /* Spec: single-owner-session-lifecycle/spec.md Change 1
                                             * SessionLeakPatrolJob removed — Orchestrator is the single owner
                                             * of Python session_pool lifecycle. Background patrol was a workaround
                                             * that introduced new race conditions (patrol vs Phase4 concurrent
                                             * release). Deleted in favor of atomic EndRunAsync/AbortRunAsync. */
                                        }

                                        // P1: 若 Job 实现 IJobWithPendingWorkCheck，先检查是否有待处理工作
                                        // 无工作时直接跳过 Start()，不写 DB — 消除空转
                                        bool shouldExecute = true;
                                        if (jobInstance is IJobWithPendingWorkCheck pendingCheck)
                                        {
                                            shouldExecute = await pendingCheck.HasPendingWork();
                                            if (!shouldExecute)
                                            {
                                                LogHelper.Debug($"[AutoJob] {context.JobDetail.Key.Name} (Id={jobId}) no pending work, skip execution");
                                            }
                                        }

                                        // P1: 有工作时才同步 DB IsRunning=1 并执行
                                        if (shouldExecute)
                                        {
                                            dbJobEntity.IsRunning = 1;
                                            await autoJobService.SaveForm(dbJobEntity);

                                            if (jobInstance is PostTestCaseToAIAgentJob postJob)
                                                obj = await postJob.Start();
                                            else if (jobInstance is UpdateTestCaseRunResultToBatchDetailJob updateJob)
                                                obj = await updateJob.Start();
                                            else if (jobInstance is BreakingChangeToAIAgentJob breakJob)
                                                obj = await breakJob.Start();
                                            else if (jobInstance is OptimizePostTestCaseToAIAgentJob optJob)
                                                obj = await optJob.Start();
                                            else if (jobInstance is UpdateBatchRunStatusToBatchDetailJob updateBatchJob)
                                                obj = await updateBatchJob.Start();
                                            else if (jobInstance is MCPToolsUpdateJob mcpToolsJob)
                                                obj = await mcpToolsJob.Start();
                                            else if (jobInstance is ForceReleaseStaleLoginMutexJob forceReleaseJob)
                                                obj = await forceReleaseJob.Start();
                                            else if (jobInstance is DebugInfoCleanupJob debugInfoCleanupJob)
                                                obj = await debugInfoCleanupJob.Start();
                                            else if (jobInstance is RecordingScreenshotCleanupJob recordingScreenshotCleanupJob)
                                                obj = await recordingScreenshotCleanupJob.Start();
                                            /* Spec: single-owner-session-lifecycle/spec.md Change 1
                                             * SessionLeakPatrolJob branch removed (file deleted). */
                                        }
                                    }
                                    catch (Exception ex)
                                    {
                                        dbJobEntity.Remark = ex.Message;
                                    }
                                    finally
                                    {
                                        // P1: 优先释放内存锁（无 DB 写入，无空转）
                                        JobRunRegistry.Release(jobId);
                                        // P1: 仅在 IsRunning 曾被设为 1 时才写 DB IsRunning=0（无工作时 IsRunning 未变，跳过）
                                        if (dbJobEntity.IsRunning == 1)
                                        {
                                            try
                                            {
                                                dbJobEntity.IsRunning = 0;
                                                await autoJobService.SaveForm(dbJobEntity);
                                            }
                                            catch (Exception exSave)
                                            {
                                                LogHelper.Error($"Failed to reset IsRunning=0 for job {jobId}: {exSave.Message}");
                                            }
                                        }
                                    }
                                }
                                else if (JobRunRegistry.IsRunning(jobId))
                                {
                                    // P1: 已在运行中，跳过（不写 DB 日志，避免日志膨胀）
                                    // 旧逻辑每 5s 打印一次"准备重置IsRunning为0"，持续累积导致日志膨胀
                                }
                                #endregion
                            }
                        }
                    }
                }
                catch (Exception ex)
                {
                    obj.Message = ex.GetOriginalException().Message;
                    LogHelper.Error(ex);
                }

                try
                {
                    if (dbJobEntity != null)
                    {
                        if (dbJobEntity.JobStatus == StatusEnum.Yes.ParseToInt())
                        {
                            #region 更新下次运行时间
                            dbJobEntity.NextStartTime = context.NextFireTimeUtc.Value.DateTime.AddHours(8);
                            await autoJobService.SaveForm(dbJobEntity);
                            #endregion

                            #region 记录执行状态
                            await autoJobLogService.SaveForm(new AutoJobLogEntity
                            {
                                JobGroupName = context.JobDetail.Key.Group,
                                JobName = context.JobDetail.Key.Name,
                                LogStatus = obj.Tag,
                                Remark = obj.Message
                            });
                            #endregion
                        }
                    }
                }
                catch (Exception ex)
                {
                    obj.Message = ex.GetOriginalException().Message;
                    LogHelper.Error(ex);
                }
            });
        }
    }
}
