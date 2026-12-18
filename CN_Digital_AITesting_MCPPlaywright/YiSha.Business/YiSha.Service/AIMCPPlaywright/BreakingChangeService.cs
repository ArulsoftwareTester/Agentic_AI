using Microsoft.EntityFrameworkCore;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Linq.Expressions;
using System.Threading.Tasks;
using YiSha.Data.EF.Migrations;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.BreakingChange;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-10-22 14:21
    /// 描 述：服务类
    /// </summary>
    public class BreakingChangeService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<BreakingChangeEntity>> GetList(BreakingChangeListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<BreakingChangeEntity>> GetPageList(BreakingChangeListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<BreakingChangeEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<BreakingChangeEntity>(id);
        }
        /// <summary>
        /// 查询该module下的所有版本号
        /// </summary>
        /// <param name="module"></param>
        /// <returns></returns>
        public async Task<List<VersionListResult>> GetVersionList(string projectId)
        {
            List<VersionListResult> versionListResults = new List<VersionListResult>();
            var expression = LinqExtensions.True<BreakingChangeEntity>();
            expression = expression.And(t => t.BaseIsDelete == 0 && t.ProjectId == projectId.ParseToLong());

            // 获取所有版本号及其对应的创建时间、总数量和batchId
            var versionInfo = await this.BaseRepository().IQueryable(expression)
                .GroupBy(g => g.ReleaseVersion)
                .Select(g => new
                {
                    Version = g.Key,
                    Count = g.Count(),
                    // 获取每个版本的最早创建时间
                    CreateTime = g.Min(t => t.BaseCreateTime),
                    // 获取每个版本的batchId（使用第一个记录的batchId）
                    BatchId = g.First().BatchId.ToString()
                })
                .ToListAsync();

            // 版本号列表和相关数量
            Dictionary<string, int> versionDic = versionInfo.ToDictionary(k => k.Version, v => v.Count);

            expression = expression.And(t => t.ChangeStatus == Enum.AIMCPPlaywright.ChangeStatusEnum.Completed);
            //版本号和进行中数量
            Dictionary<string, int> versionCompletedDic = this.BaseRepository().IQueryable(expression).GroupBy(g => g.ReleaseVersion).ToDictionary(k => k.Key, v => v.Count());

            // 按照创建时间排序版本号
            var sortedVersionInfo = versionInfo.OrderByDescending(v => v.CreateTime).ToList();

            foreach (var versionItem in sortedVersionInfo)
            {
                //当前版本的状态
                ChangeStatusEnum changeStatus = ChangeStatusEnum.Pending;
                if (versionCompletedDic.ContainsKey(versionItem.Version))
                {
                    //完成的数量一致 那么就是都完成了
                    if (versionCompletedDic[versionItem.Version] == versionDic[versionItem.Version])
                    {
                        changeStatus = ChangeStatusEnum.Completed;
                    }
                    //已完成的不等于0，那么就是进行中了
                    else if (versionCompletedDic[versionItem.Version] != 0)
                    {
                        changeStatus = ChangeStatusEnum.Processing;
                    }
                }
                versionListResults.Add(new VersionListResult()
                {
                    Version = versionItem.Version,
                    ChangeStatus = changeStatus,
                    batchId = versionItem.BatchId
                });
            }

            return versionListResults;
        }
        /// <summary>
        /// 查询BreakingChange统计结果
        /// </summary>
        /// <param name="module"></param>
        /// <param name="releaseVersion"></param>
        /// <returns></returns>
        public async Task<BreakingChangeStatisticsResult> GetBreakingChangeStatistics(string batchId, string releaseVersion)
        {
            BreakingChangeStatisticsResult breakingChangeStatisticsResult = new();

            // 1. 根据batchId和releaseVersion查询出所有的BreakingChangeEntity表的主键id
            var breakingChangeExpression = LinqExtensions.True<BreakingChangeEntity>();
            breakingChangeExpression = breakingChangeExpression.And(t => t.BaseIsDelete == 0 && t.ReleaseVersion == releaseVersion && t.BatchId == batchId.ParseToLong());

            var breakingChangeIds = await this.BaseRepository().IQueryable(breakingChangeExpression)
                .Select(t => t.Id.Value)
                .ToListAsync();

            if (!breakingChangeIds.Any())
            {
                // 如果没有找到对应的BreakingChange记录，返回空统计结果
                return breakingChangeStatisticsResult;
            }

            // 2. 查询BreakingChangeAndTestCaseMappingEntity表中关联的数据
            var mappingExpression = LinqExtensions.True<BreakingChangeAndTestCaseMappingEntity>();
            mappingExpression = mappingExpression.And(t => t.BaseIsDelete == 0 && breakingChangeIds.Contains(t.BreakingChangeID));

            var mappingList = await this.BaseRepository().IQueryable(mappingExpression).ToListAsync();

            // 3. 查询TestCaseTempEntity表中关联的数据
            var tempExpression = LinqExtensions.True<TestCaseTempEntity>();
            tempExpression = tempExpression.And(t => breakingChangeIds.Contains(t.BrckingChangeId));

            var tempList = await this.BaseRepository().IQueryable(tempExpression).ToListAsync();

            // 4. 计算TotalBreakingChangeImpactedTestCases：BreakingChangeAndTestCaseMappingEntity和TestCaseTempEntity的总数
            breakingChangeStatisticsResult.TotalBreakingChangeImpactedTestCases = mappingList.Count + tempList.Count;

            // 5. 计算UpdatedTestCases：BreakingChangeAndTestCaseMappingEntity表中Type为Update的数据
            breakingChangeStatisticsResult.UpdatedTestCases = mappingList.Count(m => m.Type == CompareStatusEnum.Update);

            // 6. 计算DeletedTestCases：BreakingChangeAndTestCaseMappingEntity表中Type为Delete的数据
            breakingChangeStatisticsResult.DeletedTestCases = mappingList.Count(m => m.Type == CompareStatusEnum.Delete);

            // 7. 计算NewCreatedTestCases：TestCaseTempEntity表中的数据
            breakingChangeStatisticsResult.NewCreatedTestCases = tempList.Count;

            return breakingChangeStatisticsResult;
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(BreakingChangeEntity entity)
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

        public async Task SaveForm(List<BreakingChangeEntity> entitys)
        {
            foreach (var item in entitys)
            {
                await item.Create();
            }
            await this.BaseRepository().Insert(entitys);
        }
        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<BreakingChangeEntity>(idArr);
        }
        /// <summary>
        /// 根据批次ID删除数据
        /// </summary>
        /// <param name="batchId">批次ID</param>
        /// <param name="type">删除类型：1-BreakingChangeEntity表，2-BreakingChangeImportHistoryEntity表</param>
        /// <returns></returns>
        public async Task DeleteFormModuleAndVersion(string batchId, string type)
        {
            long batchIdValue = batchId.ParseToLong();

            // 根据type参数决定删除哪个表的数据
            if (type == "1")
            {
                // 删除BreakingChangeEntity表的数据
                var expression = LinqExtensions.True<BreakingChangeEntity>();
                expression = expression.And(t => t.BaseIsDelete == 0 && t.BatchId == batchIdValue);
                //查询出所有需要删除的ID列表
                long[] idList = this.BaseRepository().IQueryable(expression).Select(s => s.Id.Value).ToArray();
                if (idList.Length > 0)
                {
                    await this.BaseRepository().Delete<BreakingChangeEntity>(idList);
                }
            }
            else if (type == "2")
            {
                // 删除BreakingChangeImportHistoryEntity表的数据
                var historyExpression = LinqExtensions.True<BreakingChangeImportHistoryEntity>();
                historyExpression = historyExpression.And(t => t.BatchId == batchIdValue);
                //查询出所有需要删除的ID列表
                long[] historyIdList = this.BaseRepository().IQueryable(historyExpression).Select(s => s.Id.Value).ToArray();
                if (historyIdList.Length > 0)
                {
                    await this.BaseRepository().Delete<BreakingChangeImportHistoryEntity>(historyIdList);
                }
            }
        }
        /// <summary>
        /// RollBack接口：根据releaseVersion和BatchId从BreakingChangeImportHistoryEntity表查询数据，
        /// 然后替换到BreakingChangeEntity表中
        /// </summary>
        /// <param name="releaseVersion">版本号</param>
        /// <param name="batchId">批次ID</param>
        /// <returns></returns>
        public async Task<TData<object>> RollBackData(string releaseVersion, string batchId)
        {
            TData<object> result = new TData<object>();
            try
            {
                // 参数验证
                if (string.IsNullOrEmpty(releaseVersion) || string.IsNullOrEmpty(batchId))
                {
                    result.Tag = 0;
                    result.Message = "版本号和批次ID不能为空";
                    return result;
                }

                long batchIdValue = batchId.ParseToLong();

                // 1. 从BreakingChangeImportHistoryEntity表查询数据
                var historyExpression = LinqExtensions.True<BreakingChangeImportHistoryEntity>();
                historyExpression = historyExpression.And(t => t.BaseIsDelete == 0 &&
                    t.ReleaseVersion == releaseVersion && t.BatchId == batchIdValue);

                var historyData = await this.BaseRepository().IQueryable(historyExpression).ToListAsync();

                if (historyData == null || !historyData.Any())
                {
                    result.Tag = 0;
                    result.Message = $"在BreakingChangeImportHistoryEntity表中未找到版本号{releaseVersion}、批次ID{batchId}的数据";
                    return result;
                }

                // 2. 查询BreakingChangeEntity表中相同批次的数据
                var breakingChangeExpression = LinqExtensions.True<BreakingChangeEntity>();
                breakingChangeExpression = breakingChangeExpression.And(t => t.BaseIsDelete == 0 &&
                    t.ReleaseVersion == releaseVersion && t.BatchId == batchIdValue);

                var existingData = await this.BaseRepository().IQueryable(breakingChangeExpression).ToListAsync();

                // 3. 如果BreakingChangeEntity中已有数据，先删除
                if (existingData != null && existingData.Any())
                {
                    long[] idList = existingData.Select(s => s.Id.Value).ToArray();
                    await this.BaseRepository().Delete<BreakingChangeEntity>(idList);
                }

                // 4. 将历史数据转换为BreakingChangeEntity并插入
                var entityList = new List<BreakingChangeEntity>();
                foreach (var historyItem in historyData)
                {
                    var entity = new BreakingChangeEntity
                    {
                        ChangeName = historyItem.ChangeName,
                        ChangeDescription = historyItem.ChangeDescription,
                        ChangeStatus = historyItem.ChangeStatus,
                        ReleaseVersion = historyItem.ReleaseVersion,
                        ChangeID = historyItem.ChangeID,
                        Module = historyItem.Module,
                        ChangeType = historyItem.ChangeType,
                        ChangeTitle = historyItem.ChangeTitle,
                        CompareStatus = historyItem.CompareStatus,
                        BatchId = historyItem.BatchId,
                        BaseCreateTime = historyItem.BaseCreateTime,
                        BaseCreatorId = historyItem.BaseCreatorId,
                        BaseIsDelete = historyItem.BaseIsDelete,
                        BaseVersion = historyItem.BaseVersion
                    };

                    // 设置创建信息
                    await entity.Create();
                    entityList.Add(entity);
                }

                // 批量插入数据
                if (entityList.Any())
                {
                    await this.BaseRepository().Insert(entityList);
                }

                result.Tag = 1;
                result.Message = $"RollBack成功，共处理{entityList.Count}条记录";
                result.Data = new { RollBackCount = entityList.Count };
                return result;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"RollBack失败：{ex.Message}";
                LogHelper.Error(ex);
                return result;
            }
        }
        #endregion

        #region 私有方法
        private Expression<Func<BreakingChangeEntity, bool>> ListFilter(BreakingChangeListParam param)
        {
            var expression = LinqExtensions.True<BreakingChangeEntity>();
            if (param != null)
            {
                if (!param.ChangeID.IsNullOrZero())
                {
                    expression = expression.And(e => e.ChangeID == param.ChangeID);
                }
                if (!param.Module.IsNullOrZero())
                {
                    expression = expression.And(e => e.Module.Contains(param.Module));
                }
                if (!param.ReleaseVersion.IsNullOrZero())
                {
                    expression = expression.And(e => e.ReleaseVersion.Contains(param.ReleaseVersion));
                }
                if (param.ChangeStatus.HasValue)
                {
                    expression = expression.And(e => e.ChangeStatus == param.ChangeStatus);
                }
                if (param.CompareStatus.HasValue)
                {
                    expression = expression.And(e => e.CompareStatus == param.CompareStatus);
                }
                if (!param.BatchId.IsNullOrZero())
                {
                    expression = expression.And(e => e.BatchId == param.BatchId.ParseToLong());
                }
            }
            return expression;
        }
        #endregion
    }
}
