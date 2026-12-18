using System;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-12 10:04
    /// 描 述：业务类
    /// </summary>
    public class TestCaseRunResultBLL
    {
        private TestCaseRunResultService testCaseRunResultService = new TestCaseRunResultService();

        #region 获取数据
        public virtual async Task<TData<List<TestCaseRunResultEntity>>> GetList(TestCaseRunResultListParam param)
        {
            TData<List<TestCaseRunResultEntity>> obj = new TData<List<TestCaseRunResultEntity>>();
            obj.Data = await testCaseRunResultService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// P-Perf-SlowApi: 专为 GetTestCaseRunResult API 视图设计的轻量查询。
        /// 排除 TestScript/GenPhase_TestScript 大字段，避免 5.5MB 数据传输导致 7-10秒慢查询。
        /// </summary>
        public async Task<TData<List<TestCaseRunResultEntity>>> GetListForApiView(TestCaseRunResultListParam param)
        {
            TData<List<TestCaseRunResultEntity>> obj = new TData<List<TestCaseRunResultEntity>>();
            obj.Data = await testCaseRunResultService.GetListForApiView(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestCaseRunResultEntity>>> GetPageList(TestCaseRunResultListParam param, Pagination pagination)
        {
            TData<List<TestCaseRunResultEntity>> obj = new TData<List<TestCaseRunResultEntity>>();
            obj.Data = await testCaseRunResultService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }
        public async Task<TData<TestCaseRunResultEntity>> GetLastEntity(string BatchDetailId)
        {
            TData<TestCaseRunResultEntity> obj = new TData<TestCaseRunResultEntity>();
            obj.Data = await testCaseRunResultService.GetLastEntity(BatchDetailId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        public async Task<TData<TestCaseRunResultEntity>> GetEntity(long id)
        {
            TData<TestCaseRunResultEntity> obj = new TData<TestCaseRunResultEntity>();
            obj.Data = await testCaseRunResultService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData<TestCaseRunResultEntity>> GetLatestByTestCaseId(long testCaseId)
        {
            TData<TestCaseRunResultEntity> obj = new TData<TestCaseRunResultEntity>();
            obj.Data = await testCaseRunResultService.GetLatestByTestCaseId(testCaseId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        /// <summary>
        /// （Suit页面）锁定testcase 的脚本
        /// </summary>
        /// <param name="RunGuid"></param>
        /// <param name="TestCaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        /// <summary>
        /// 锁定测试用例脚本
        /// 
        /// 【重要】Lock 操作会创建 LockTestCaseQueryEntity 对象
        /// 包括 GenPhase_TestScript 字段，确保 Lock 后的执行能获取到模板
        /// 
        /// 【数据来源】
        /// 复制所有属于该 RunGuid 的 TestCaseRunResultEntity 记录
        /// 每条记录对应一个测试步骤，确保所有步骤都被正确锁定
        /// 
        /// 【修复】
        /// 1. 先删除该 TestCaseId 对应的旧 Lock 记录，避免重复
        /// 2. 复制所有属于该 RunGuid 的记录，而不是只复制最新的一条
        /// </summary>
        /// <param name="RunGuid">运行GUID，对应一次测试运行</param>
        /// <returns></returns>
        public async Task<TData> LockTestCaseQuery(string RunGuid, long suiteId = 0)
        {
            var processor = new BatchLockProcessor();
            return await processor.LockFromRunResultsAsync(RunGuid, suiteId);
        }
        #endregion

        #region 提交数据
        public virtual async Task<TData<string>> SaveForm(TestCaseRunResultEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCaseRunResultService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCaseRunResultService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// 根据 RunGuid 更新 DomeFileUrl（MCP 异步上传视频后回调使用）。
        /// 方案B：close_browser 延迟2分钟关闭时上传视频，上传成功后回调此方法更新 end 步骤的 DomeFileUrl。
        /// </summary>
        public virtual async Task<TData<int>> UpdateDomeFileUrlByRunGuidAsync(string runGuid, string domeFileUrl)
        {
            TData<int> obj = new TData<int>();
            obj.Data = await testCaseRunResultService.UpdateDomeFileUrlByRunGuidAsync(runGuid, domeFileUrl);
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// 清理同一 Suite + TestCaseId + EnvironmentId 的旧 RunResult 记录，只保留最新一次 run 的结果。
        /// </summary>
        public async Task<int> PurgeOldRunResults(long suiteId, long testCaseId, string keepRunGuid, long environmentId = 0)
        {
            return await testCaseRunResultService.PurgeOldRunResultsAsync(suiteId, testCaseId, keepRunGuid, environmentId);
        }

        /// <summary>
        /// P-Fix-RunGuidResidue: delete stale RunResult rows under the SAME RunGuid
        /// left by previous attempts (RunGuid is stable across retries). Without this,
        /// FinalizeRunStatus aggregates old failed step rows into the current verdict.
        /// </summary>
        public async Task<int> DeleteStaleRowsByRunGuid(string runGuid, long testCaseId)
        {
            return await testCaseRunResultService.DeleteStaleRowsByRunGuidAsync(runGuid, testCaseId);
        }

        /// <summary>
        /// Invalidate GenPhase_TestScript on RunResult records for the given TestCaseId.
        /// Called when TestStepComplete is modified (WriteBack or direct edit) so next run
        /// regenerates GenPhase_TestScript via full generation path instead of diffing.
        /// Spec: genphase-testscript-lifecycle-closure/spec.md
        /// </summary>
        /// <param name="testCaseId">TestCaseId (required)</param>
        /// <param name="suiteId">Optional scope filter (>0 restricts to this SuiteId)</param>
        /// <param name="environmentId">Optional scope filter (>0 restricts to this EnvironmentId)</param>
        public async Task<int> ClearGenPhaseTestScriptByTestCaseIdAsync(
            long testCaseId, long suiteId = 0, long environmentId = 0)
        {
            return await testCaseRunResultService.ClearGenPhaseTestScriptByTestCaseIdAsync(
                testCaseId, suiteId, environmentId);
        }
        #endregion
    }
}
