using System;
using System.Linq;
using System.Linq.Expressions;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Data.Common;
using Microsoft.Data.SqlClient;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Service.AIMCPPlaywright
{
    public class DebugInfoService : RepositoryFactory
    {
        #region Get Data
        public async Task<List<DebugInfoEntity>> GetList(long suiteId, long? testCaseId = null, int? timeRangeDays = null)
        {
            var expression = BuildFilter(suiteId, testCaseId, timeRangeDays);
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(e => e.BaseCreateTime).ToList();
        }

        public async Task<List<DebugInfoEntity>> GetRunDebugInfoByGuid(string runGuid)
        {
            var expression = BuildFilter(null, null, null);
            expression = expression.And(e => e.RunGuid == runGuid);
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(e => e.BaseCreateTime).ToList();
        }

        /// <summary>
        /// Returns ALL DebugInfo entries for a runGuid including soft-deleted ones
        /// (BaseIsDelete=1). Used by SmartHint Ghost Hint to count historical
        /// step failures across runs — ClearTestCaseDebugInfo soft-deletes old
        /// entries on each new run start, so filtering them out would prevent
        /// the threshold (3+ failures) from ever being reached.
        /// </summary>
        public async Task<List<DebugInfoEntity>> GetRunDebugInfoByGuidIncludeDeleted(string runGuid)
        {
            var expression = LinqExtensions.True<DebugInfoEntity>();
            expression = expression.And(e => e.RunGuid == runGuid);
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(e => e.BaseCreateTime).ToList();
        }

        /// <summary>
        /// Returns ALL error-level DebugInfo entries for a TestCaseId including
        /// soft-deleted ones, across ALL runs. Used by SmartHint Ghost Hint to
        /// count historical step failures across runs when RunHistory only
        /// retains the latest run (older RunGuids are lost from RunHistory but
        /// their DebugInfo entries persist with BaseIsDelete=1).
        /// </summary>
        public async Task<List<DebugInfoEntity>> GetErrorEntriesByTestCaseIdIncludeDeleted(long testCaseId)
        {
            var expression = LinqExtensions.True<DebugInfoEntity>();
            expression = expression.And(e => e.TestCaseId == testCaseId);
            expression = expression.And(e => e.Severity >= (int)DebugInfoSeverity.Error);
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(e => e.BaseCreateTime).ToList();
        }

        public async Task<DebugInfoEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<DebugInfoEntity>(id);
        }

        public async Task<int> GetUnreadCount(long suiteId, int maxLevel, bool isAdmin)
        {
            var expression = BuildFilter(suiteId, null, null);
            var list = await this.BaseRepository().FindList(expression);
            var filtered = list.Where(e => !e.IsRead);
            if (!isAdmin)
            {
                filtered = filtered.Where(e => e.Category <= maxLevel);
            }
            return filtered.Count();
        }
        #endregion

        #region Submit Data
        public async Task SaveForm(DebugInfoEntity entity)
        {
            if (entity.Id.IsNullOrZero())
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
            else
            {
                await entity.Modify();
                await this.BaseRepository().Update(entity);
            }
        }

        public async Task SaveList(List<DebugInfoEntity> entities)
        {
            foreach (var entity in entities)
            {
                await SaveForm(entity);
            }
        }

        public async Task MarkAsRead(List<long> entryIds)
        {
            foreach (var id in entryIds)
            {
                var entity = await GetEntity(id);
                if (entity != null)
                {
                    entity.IsRead = true;
                    await entity.Modify();
                    await this.BaseRepository().Update(entity);
                }
            }
        }

        public async Task ClearSuiteDebugInfo(long suiteId)
        {
            var expression = BuildFilter(suiteId, null, null);
            var list = await this.BaseRepository().FindList(expression);
            foreach (var entity in list)
            {
                entity.BaseIsDelete = 1;
                await this.BaseRepository().Update(entity);
            }
        }

        public async Task ClearTestCaseDebugInfo(long testCaseId, long suiteId)
        {
            const string sql = @"update [dbo].[DebugInfoEntity]
                                 set BaseIsDelete=1, BaseModifyTime=GETDATE()
                                 where TestCaseId=@TestCaseId
                                   and SuiteId=@SuiteId
                                   and BaseIsDelete=0";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@TestCaseId", testCaseId),
                new SqlParameter("@SuiteId", suiteId)
            };
            await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// P-Fix-DebugCleanupByRunGuid: soft-delete all DebugInfo of one RunGuid.
        /// RunGuid is stable for the lifetime of a reused RunHistory record
        /// (single-owner-session-lifecycle Change 5), so re-enqueue must wipe
        /// previous waves under the same RunGuid. The TestCaseId+SuiteId cleanup
        /// cannot match historical orphan rows written with SuiteId=0 (SuiteId
        /// drift); deleting by RunGuid is immune to that drift — same rationale
        /// as ExecutionTraceService.DeleteByRunGuidAsync (P-Fix-TraceCleanupByRunGuid).
        /// </summary>
        public async Task ClearDebugInfoByRunGuid(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return;
            const string sql = @"update [dbo].[DebugInfoEntity]
                                 set BaseIsDelete=1, BaseModifyTime=GETDATE()
                                 where RunGuid=@RunGuid
                                   and BaseIsDelete=0";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@RunGuid", runGuid)
            };
            await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        public async Task CleanupOldEntries(int retentionDays)
        {
            /* P3-DataRetention: 辅助信息只保留 retentionDays 天（默认 7 天）。
             * 无论已读/未读，超期即软删除——避免 DebugInfo 表无限增长影响查询性能。
             * 之前仅清理 IsRead==true 的记录，导致未读错误长期堆积。 */
            var cutoff = DateTime.Now.AddDays(-retentionDays);
            var expression = LinqExtensions.True<DebugInfoEntity>();
            expression = expression.And(e => e.BaseCreateTime < cutoff);
            expression = expression.And(e => e.BaseIsDelete == 0);
            var list = await this.BaseRepository().FindList(expression);
            foreach (var entity in list)
            {
                entity.BaseIsDelete = 1;
                await this.BaseRepository().Update(entity);
            }
        }
        #endregion

        private Expression<Func<DebugInfoEntity, bool>> BuildFilter(long? suiteId, long? testCaseId, int? timeRangeDays)
        {
            var expression = LinqExtensions.True<DebugInfoEntity>();
            if (suiteId.HasValue)
            {
                expression = expression.And(e => e.SuiteId == suiteId.Value);
            }
            expression = expression.And(e => e.BaseIsDelete == 0);
            if (testCaseId.HasValue)
            {
                expression = expression.And(e => e.TestCaseId == testCaseId.Value);
            }
            if (timeRangeDays.HasValue)
            {
                var cutoff = DateTime.Now.AddDays(-timeRangeDays.Value);
                expression = expression.And(e => e.BaseCreateTime >= cutoff);
            }
            return expression;
        }
    }
}
