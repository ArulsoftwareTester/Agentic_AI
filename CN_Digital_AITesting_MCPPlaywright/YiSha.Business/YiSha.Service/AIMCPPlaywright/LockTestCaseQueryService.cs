using System;
using System.Linq;
using System.Text;
using System.Data.Common;
using System.Linq.Expressions;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using System.Diagnostics;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-26 14:08
    /// 描 述：服务类
    /// </summary>
    public class LockTestCaseQueryService : RepositoryFactory
    {
        // 多行 INSERT 会将所有 nvarchar(max) 脚本拼进同一条 SQL；超过该体积时，
        // SQL Server 的参数处理与日志写入成本会显著高于逐条写入。
        private const int MaxBatchPayloadChars = 64 * 1024;

        #region 获取数据
        /// <param name="suiteId">Tier B: &gt;0 仅当前 Suite；0 不按 Suite 过滤（兼容旧调用）。</param>
        public async Task<List<LockTestCaseQueryEntity>> GetLockedStepsLightweight(long testCaseId, long suiteId = 0)
        {
            string sql = @"SELECT TestSteps, TestScript, StepNo
                           FROM [dbo].[LockTestCaseQueryEntity]
                           WHERE TestCaseId = @TestCaseId AND IsStepLock = 1";
            var parameters = new List<Microsoft.Data.SqlClient.SqlParameter>
            {
                new Microsoft.Data.SqlClient.SqlParameter("@TestCaseId", testCaseId)
            };
            if (suiteId > 0)
            {
                sql += " AND SuiteId = @SuiteId";
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@SuiteId", suiteId));
            }
            var list = await this.BaseRepository().FindList<LockTestCaseQueryEntity>(sql, parameters.ToArray());
            return list.ToList();
        }

        public virtual async Task<List<LockTestCaseQueryEntity>> GetList(LockTestCaseQueryListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<LockTestCaseQueryEntity>> GetPageList(LockTestCaseQueryListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<LockTestCaseQueryEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<LockTestCaseQueryEntity>(id);
        }
        /// <summary>
        /// 
        /// </summary>
        /// <param name="TestCaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        public async Task<TData> DeleteLockedQuery(long TestCaseId, string environmentId, long suiteId = 0)
        {
            try
            {
                string sql = "DELETE FROM [dbo].[LockTestCaseQueryEntity] WHERE TestCaseId = @TestCaseId";
                var parameters = new List<DbParameter>
                {
                    new Microsoft.Data.SqlClient.SqlParameter("@TestCaseId", TestCaseId)
                };

                if (!string.IsNullOrWhiteSpace(environmentId))
                {
                    sql += " AND EnvironmentId = @EnvironmentId";
                    parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@EnvironmentId", environmentId.ParseToLong()));
                }
                if (suiteId > 0)
                {
                    sql += " AND SuiteId = @SuiteId";
                    parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@SuiteId", suiteId));
                }

                await this.BaseRepository().ExecuteBySql(sql, parameters.ToArray());
                return new TData() { Tag = 1 };
            }
            catch (Exception ex)
            {
                return new TData() { Tag = 0, Message = ex.Message };
            }
        }
        #endregion

        #region 提交数据
        public virtual async Task SaveForm(LockTestCaseQueryEntity entity)
        {
            if (entity.Id.IsNullOrZero())
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
            else
            {
                var currentEntity = await this.BaseRepository().FindEntity<LockTestCaseQueryEntity>(entity.Id.Value);
                if (currentEntity != null && currentEntity.LockVersion != entity.LockVersion)
                {
                    throw new InvalidOperationException(
                        $"Optimistic lock conflict: LockTestCaseQuery Id={entity.Id}, Expected={entity.LockVersion}, Actual={currentEntity.LockVersion}");
                }

                entity.LockVersion++;
                await entity.Modify();
                await this.BaseRepository().Update(entity);
            }
        }

        /// <summary>
        /// 写入锁记录。小负载新增记录一次 Insert；大脚本负载使用逐条 Insert，
        /// 避免 EF 生成包含多个 nvarchar(max) 的巨型多行 SQL。
        /// 已有记录仍沿用乐观锁校验的单条更新。
        /// </summary>
        public async Task SaveFormsAsync(List<LockTestCaseQueryEntity> entities)
        {
            if (entities == null || !entities.Any())
            {
                return;
            }

            var inserts = entities.Where(entity => entity.Id.IsNullOrZero()).ToList();
            var updates = entities.Where(entity => !entity.Id.IsNullOrZero()).ToList();

            foreach (var entity in inserts)
            {
                await entity.Create();
            }

            if (inserts.Any())
            {
                var payloadChars = inserts.Sum(GetLargeTextPayloadChars);
                if (payloadChars > MaxBatchPayloadChars)
                {
                    LogHelper.Info(
                        $"[LockTiming] SaveFormsAsync: large lock payload ({payloadChars} chars, {inserts.Count} rows); " +
                        "using sequential inserts to avoid a giant nvarchar(max) batch.");
                    foreach (var entity in inserts)
                    {
                        await this.BaseRepository().Insert(entity);
                    }
                }
                else
                {
                    await this.BaseRepository().Insert(inserts);
                }
            }

            // 保持既有的乐观锁冲突检测语义，避免批量覆盖并发更新的 GenPhase 脚本。
            foreach (var entity in updates)
            {
                await SaveForm(entity);
            }
        }

        private static int GetLargeTextPayloadChars(LockTestCaseQueryEntity entity)
        {
            return (entity.TestScript?.Length ?? 0)
                + (entity.GenPhase_TestScript?.Length ?? 0)
                + (entity.ActualResult?.Length ?? 0)
                + (entity.TestCase?.Length ?? 0)
                + (entity.MCPToolCallInput?.Length ?? 0);
        }

        public virtual async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<LockTestCaseQueryEntity>(idArr);
        }

        /// <summary>
        /// P0-Perf-LockTestCaseQuery: 一次表达式删除非 StepLock 记录，替代逐条 DeleteForm。
        /// SuiteId&gt;0 时与 GetList 过滤一致；SuiteId=0 时不按 Suite 过滤（同 ListFilter）。
        /// </summary>
        public async Task DeleteNonStepLocksAsync(long testCaseId, long suiteId = 0)
        {
            var expression = LinqExtensions.True<LockTestCaseQueryEntity>();
            expression = expression.And(a => a.TestCaseId == testCaseId);
            expression = expression.And(a => !a.IsStepLock);
            if (!suiteId.IsNullOrZero())
            {
                expression = expression.And(a => a.SuiteId == suiteId);
            }
            await this.BaseRepository().Delete(expression);
        }

        /// <summary>
        /// 按 LogicalRunGuid 批量更新 Lock 表的 RunGuid 字段。
        /// Run Standard 时调用：Lock 表记录不删除，只把 RunGuid 更新成新 run 的值，
        /// 使 Lock 表与 RunHistory 的 RunGuid 保持一致。
        /// 依据：LogicalRunGuid 按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变。
        /// </summary>
        public async Task<int> UpdateRunGuidByLogicalRunGuidAsync(string logicalRunGuid, string newRunGuid)
        {
            if (string.IsNullOrEmpty(logicalRunGuid) || string.IsNullOrEmpty(newRunGuid))
                return 0;
            try
            {
                string sql = @"update [dbo].[LockTestCaseQueryEntity]
                               set RunGuid=@NewRunGuid
                               where LogicalRunGuid=@LogicalRunGuid";
                var parameters = new DbParameter[]
                {
                    new Microsoft.Data.SqlClient.SqlParameter("@LogicalRunGuid", logicalRunGuid),
                    new Microsoft.Data.SqlClient.SqlParameter("@NewRunGuid", newRunGuid)
                };
                int updated = await this.BaseRepository().ExecuteBySql(sql, parameters);
                return updated;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"UpdateRunGuidByLogicalRunGuidAsync failed: LogicalRunGuid={logicalRunGuid}, NewRunGuid={newRunGuid}, Error={ex.Message}");
                return 0;
            }
        }
        #endregion

        #region 私有方法
        private Expression<Func<LockTestCaseQueryEntity, bool>> ListFilter(LockTestCaseQueryListParam param)
        {
            var expression = LinqExtensions.True<LockTestCaseQueryEntity>();
            if (param != null)
            {
                if (!string.IsNullOrEmpty(param.RunGuid))
                {
                    expression = expression.And(x => x.RunGuid == param.RunGuid);
                }
                if (!string.IsNullOrEmpty(param.LogicalRunGuid))
                {
                    expression = expression.And(x => x.LogicalRunGuid == param.LogicalRunGuid);
                }
                if (param.TestCaseId > 0)
                {
                    expression = expression.And(x => x.TestCaseId == param.TestCaseId);
                }
                if (param.TestScript == "null")
                {
                    expression = expression.And(x => !String.IsNullOrEmpty(x.TestScript));
                }
                if (!param.EnvironmentId.IsNullOrZero())
                {
                    expression = expression.And(x => x.EnvironmentId == param.EnvironmentId.ParseToLong());
                }
                if (!param.SuiteId.IsNullOrZero())
                {
                    expression = expression.And(x => x.SuiteId == param.SuiteId);
                }
            }
            return expression;
        }
        #endregion
    }
}
