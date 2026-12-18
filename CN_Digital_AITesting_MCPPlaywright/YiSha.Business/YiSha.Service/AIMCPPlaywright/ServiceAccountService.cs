using System;
using System.Linq;
using System.Linq.Expressions;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.ServiceAccount;

namespace YiSha.Service.AIMCPPlaywright
{
    public class ServiceAccountService : RepositoryFactory
    {
        #region Get Data
        public async Task<List<ServiceAccountEntity>> GetList(ServiceAccountListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<ServiceAccountEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<ServiceAccountEntity>(id);
        }

        public async Task<ServiceAccountEntity> GetByApiKeyPrefixAsync(string apiKeyPrefix)
        {
            var expression = LinqExtensions.True<ServiceAccountEntity>();
            expression = expression.And(a => a.ApiKeyPrefix == apiKeyPrefix);
            var list = await this.BaseRepository().FindList(expression);
            return list.FirstOrDefault();
        }
        #endregion

        #region Submit Data
        public async Task SaveForm(ServiceAccountEntity entity)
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
            await this.BaseRepository().Delete<ServiceAccountEntity>(idArr);
        }

        public async Task UpdateLastUsedAtAsync(long id)
        {
            var entity = await this.BaseRepository().FindEntity<ServiceAccountEntity>(id);
            if (entity != null)
            {
                entity.LastUsedAt = DateTime.Now;
                await this.BaseRepository().Update(entity);
            }
        }
        #endregion

        #region Private Methods
        private Expression<Func<ServiceAccountEntity, bool>> ListFilter(ServiceAccountListParam param)
        {
            var expression = LinqExtensions.True<ServiceAccountEntity>();
            if (param != null)
            {
                if (param.ProjectId.HasValue)
                {
                    expression = expression.And(a => a.ProjectId == param.ProjectId.Value);
                }
            }
            return expression;
        }
        #endregion
    }
}
