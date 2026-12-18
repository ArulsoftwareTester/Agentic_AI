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
    /// 日 期：2025-06-09 13:03
    /// 描 述：服务类
    /// </summary>
    public class AccountService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<AccountEntity>> GetList(AccountListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<AccountEntity>> GetPageList(AccountListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<AccountEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<AccountEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(AccountEntity entity)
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
            await this.BaseRepository().Delete<AccountEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<AccountEntity, bool>> ListFilter(AccountListParam param)
        {
            var expression = LinqExtensions.True<AccountEntity>();
            if (param != null)
            {
                if (!string.IsNullOrEmpty(param.AccountId))
                {
                    expression = expression.And(x => x.Id == param.AccountId.ParseToLong());
                }
                if (!string.IsNullOrEmpty(param.URL))
                {
                    expression = expression.And(x => x.URL == param.URL);
                }
                if (!string.IsNullOrEmpty(param.Role))
                {
                    expression = expression.And(x => x.Role == param.Role);
                }
                if (!string.IsNullOrEmpty(param.SiteMap))
                {
                    expression = expression.And(x => x.SiteMap == param.SiteMap);
                }
                if (!string.IsNullOrEmpty(param.SiteMapPath))
                {
                    expression = expression.And(x => x.SiteMapPath == param.SiteMapPath);
                }
                if (!string.IsNullOrEmpty(param.AccountName))
                {
                    expression = expression.And(x => x.AccountName == param.AccountName);
                }
                if (!string.IsNullOrEmpty(param.Password))
                {
                    expression = expression.And(x => x.Password == param.Password);
                }
                if (!string.IsNullOrEmpty(param.OTPKey))
                {
                    expression = expression.And(x => x.OTPKey == param.OTPKey);
                }
            }
            return expression;
        }
        #endregion
    }
}
