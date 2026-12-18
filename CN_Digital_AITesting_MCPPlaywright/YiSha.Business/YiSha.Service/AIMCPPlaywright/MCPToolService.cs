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
    /// 日 期：2026-03-31 16:21
    /// 描 述：服务类
    /// </summary>
    public class MCPToolService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<MCPToolEntity>> GetList(MCPToolListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<MCPToolEntity>> GetPageList(MCPToolListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<MCPToolEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<MCPToolEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(MCPToolEntity entity)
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
            await this.BaseRepository().Delete<MCPToolEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<MCPToolEntity, bool>> ListFilter(MCPToolListParam param)
        {
            var expression = LinqExtensions.True<MCPToolEntity>();
            if (param != null)
            {
                if (param.MCPServerId > 0)
                {
                    expression = expression.And(t => t.MCPServerId == param.MCPServerId);
                }
                if (!param.ToolName.IsNullOrZero())
                {
                    expression = expression.And(t => t.ToolName == param.ToolName);
                }
            }
            return expression;
        }
        #endregion
    }
}
