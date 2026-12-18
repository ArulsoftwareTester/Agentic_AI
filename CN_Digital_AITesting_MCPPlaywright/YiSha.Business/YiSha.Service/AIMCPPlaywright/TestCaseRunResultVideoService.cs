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
    /// 日 期：2025-06-10 09:51
    /// 描 述：服务类
    /// </summary>
    public class TestCaseRunResultVideoService :  RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TestCaseRunResultVideoEntity>> GetList(TestCaseRunResultVideoListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TestCaseRunResultVideoEntity>> GetPageList(TestCaseRunResultVideoListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list= await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestCaseRunResultVideoEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseRunResultVideoEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TestCaseRunResultVideoEntity entity)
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
            await this.BaseRepository().Delete<TestCaseRunResultVideoEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestCaseRunResultVideoEntity, bool>> ListFilter(TestCaseRunResultVideoListParam param)
        {
            var expression = LinqExtensions.True<TestCaseRunResultVideoEntity>();
            if (param != null)
            {
            }
            return expression;
        }
        #endregion
    }
}
