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
    /// 日 期：2025-11-13 16:52
    /// 描 述：服务类
    /// </summary>
    public class TerminologyService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TerminologyEntity>> GetList(TerminologyListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TerminologyEntity>> GetPageList(TerminologyListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TerminologyEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TerminologyEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TerminologyEntity entity)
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
            await this.BaseRepository().Delete<TerminologyEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TerminologyEntity, bool>> ListFilter(TerminologyListParam param)
        {
            var expression = LinqExtensions.True<TerminologyEntity>();
            if (param != null)
            {
                expression = expression.And(x => x.ProjectId == param.ProjectId.ParseToLong());
                if (param.MCPTool != null)
                {
                    expression = expression.And(x => x.MCPTool == param.MCPTool);
                }
                if (!string.IsNullOrEmpty(param.Word))
                {
                    expression = expression.And(x => x.Word.Contains(param.Word));
                }
                if (param.FirstCharList != null && param.FirstCharList.Any())
                {
                    expression = expression.And(x => param.FirstCharList.Contains(x.FirstChar));
                }
            }
            return expression;
        }
        #endregion
    }
}
