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
    /// 日 期：2025-05-14 16:56
    /// 描 述：服务类
    /// </summary>
    public class MetaDataService :  RepositoryFactory
    {
        #region 获取数据
        public async Task<List<MetaDataEntity>> GetList(MetaDataListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<MetaDataEntity>> GetPageList(MetaDataListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list= await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<MetaDataEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<MetaDataEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(MetaDataEntity entity)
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
            await this.BaseRepository().Delete<MetaDataEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<MetaDataEntity, bool>> ListFilter(MetaDataListParam param)
        {
            var expression = LinqExtensions.True<MetaDataEntity>();
            if (param != null)
            {
            }
            return expression;
        }
        #endregion
    }
}
