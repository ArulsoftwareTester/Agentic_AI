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
    /// 日 期：2025-12-29 12:03
    /// 描 述：服务类
    /// </summary>
    public class CaseTempService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<CaseTempEntity>> GetList(CaseTempListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<CaseTempEntity>> GetPageList(CaseTempListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<CaseTempEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<CaseTempEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(CaseTempEntity entity)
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
            await this.BaseRepository().Delete<CaseTempEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<CaseTempEntity, bool>> ListFilter(CaseTempListParam param)
        {
            var expression = LinqExtensions.True<CaseTempEntity>();
            if (param != null)
            {
                if (param.OptimizeBatchLogId.HasValue)
                {
                    expression = expression.And(t => t.OptimizeBatchLogId == param.OptimizeBatchLogId);
                }
                if (param.Status.HasValue)
                {
                    expression = expression.And(t => t.Status == param.Status);
                }
                if (!string.IsNullOrEmpty(param.testCaseId))
                {
                    expression = expression.And(t => t.TestId.Contains(param.testCaseId));
                }
                if (!string.IsNullOrEmpty(param.TestcaseName))
                {
                    expression = expression.And(t => t.TestName.Contains(param.TestcaseName));
                }
                if (!string.IsNullOrEmpty(param.TestStep))
                {
                    expression = expression.And(t => t.TestCaseDetail.Contains(param.TestStep));
                }
                if (!string.IsNullOrEmpty(param.Module))
                {
                    expression = expression.And(t => t.Module.Contains(param.Module));
                }
                if (!string.IsNullOrEmpty(param.Role))
                {
                    expression = expression.And(t => t.RoleId.Contains(param.Role));
                }
                if (!string.IsNullOrEmpty(param.Priority))
                {
                    expression = expression.And(t => t.Priority.ToString().Contains(param.Priority));
                }
                if (param.StatusList != null && param.StatusList.Count > 0)
                {
                    expression = expression.And(t => param.StatusList.Contains(t.Status.Value));
                }
                if (param.CaseArchiveId.HasValue)
                {
                    expression = expression.And(t => t.CaseArchiveId == param.CaseArchiveId);
                }
            }
            return expression;
        }
        #endregion
    }
}
