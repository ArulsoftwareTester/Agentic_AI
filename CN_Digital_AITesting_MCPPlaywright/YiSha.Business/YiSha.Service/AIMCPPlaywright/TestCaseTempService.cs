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
    /// 日 期：2025-10-22 14:23
    /// 描 述：服务类
    /// </summary>
    public class TestCaseTempService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TestCaseTempEntity>> GetList(TestCaseTempListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TestCaseTempEntity>> GetPageList(TestCaseTempListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestCaseTempEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseTempEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TestCaseTempEntity entity)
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
        public async Task SaveForm(List<TestCaseTempEntity> entitys)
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
            await this.BaseRepository().Delete<TestCaseTempEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestCaseTempEntity, bool>> ListFilter(TestCaseTempListParam param)
        {
            var expression = LinqExtensions.True<TestCaseTempEntity>();
            if (param != null)
            {
                if (param.RunStatus.HasValue)
                {
                    expression = expression.And(x => x.RunStatus == param.RunStatus);
                }
                if (!param.RunStatuList.IsNullOrZero())
                {
                    expression = expression.And(x => param.RunStatuList.Contains(x.RunStatus));
                }
            }
            return expression;
        }
        #endregion
    }
}
