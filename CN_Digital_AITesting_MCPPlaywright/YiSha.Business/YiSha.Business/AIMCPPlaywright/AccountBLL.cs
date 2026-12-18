using System;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-06-09 13:03
    /// 描 述：业务类
    /// </summary>
    public class AccountBLL
    {
        private AccountService accountService = new AccountService();

        #region 获取数据
        public async Task<TData<List<AccountEntity>>> GetList(AccountListParam param)
        {
            TData<List<AccountEntity>> obj = new TData<List<AccountEntity>>();
            obj.Data = await accountService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<AccountEntity>>> GetPageList(AccountListParam param, Pagination pagination)
        {
            TData<List<AccountEntity>> obj = new TData<List<AccountEntity>>();
            obj.Data = await accountService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<AccountEntity>> GetEntity(long id)
        {
            TData<AccountEntity> obj = new TData<AccountEntity>();
            obj.Data = await accountService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(AccountEntity entity)
        {
            TData<string> obj = new TData<string>();
            await accountService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await accountService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
