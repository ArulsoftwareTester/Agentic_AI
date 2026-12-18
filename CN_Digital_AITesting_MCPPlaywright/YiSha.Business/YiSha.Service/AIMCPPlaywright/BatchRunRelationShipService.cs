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

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-02-03 10:37
    /// 描 述：服务类
    /// </summary>
    public class BatchRunRelationShipService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<BatchRunRelationShipEntity>> GetList(BatchRunRelationShipListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }


        /// <summary>
        /// 根据BatchRunId查询关联的批次关系列表
        /// </summary>
        /// <param name="batchRunId">批次运行ID</param>
        /// <returns>批次关系实体列表</returns>
        public async Task<List<BatchRunRelationShipEntity>> GetByBatchRunId(long batchRunId)
        {
            // 复用现有过滤逻辑，构建查询参数
            var param = new BatchRunRelationShipListParam
            {
                BatchRunId = batchRunId
            };
            // 调用已有GetList方法，保证过滤逻辑统一
            return await GetList(param);
        }

        public async Task<List<BatchRunRelationShipEntity>> GetPageList(BatchRunRelationShipListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<BatchRunRelationShipEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<BatchRunRelationShipEntity>(id);
        }

        public async Task<BatchRunRelationShipEntity> GetEntityByBatchIdAndModule(long batchRunId, string module)
        {
            var expression = LinqExtensions.True<BatchRunRelationShipEntity>();
            expression = expression.And(t => t.BatchRunId == batchRunId);
            if (!module.IsEmpty())
            {
                expression = expression.And(t => t.Module == module);
            }
            var list = await this.BaseRepository().FindList(expression);
            return list.FirstOrDefault();
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(BatchRunRelationShipEntity entity)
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

        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<BatchRunRelationShipEntity>(idArr);
        }

        public async Task DeleteByModule(string module, long batchId)
        {
            var expression = LinqExtensions.True<BatchRunRelationShipEntity>();
            if (!module.IsEmpty())
            {
                expression = expression.And(t => t.Module == module);
            }
            if (batchId > 0)
            {
                expression = expression.And(t => t.BatchRunId == batchId);
            }
            await this.BaseRepository().Delete(expression);
        }
        #endregion

        #region 私有方法
        private Expression<Func<BatchRunRelationShipEntity, bool>> ListFilter(BatchRunRelationShipListParam param)
        {
            var expression = LinqExtensions.True<BatchRunRelationShipEntity>();
            if (param != null)
            {
                if (param.BatchRunId.HasValue)
                {
                    expression = expression.And(t => t.BatchRunId == param.BatchRunId);
                }
                if (!param.Tester.IsEmpty())
                {
                    expression = expression.And(t => t.Tester.Contains(param.Tester));
                }
                if (!param.Module.IsEmpty())
                {
                    expression = expression.And(t => t.Module.Contains(param.Module));
                }
            }
            return expression;
        }
        #endregion
    }
}
