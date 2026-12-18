using System;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.SystemManage;
using YiSha.Model.Param.SystemManage;
using YiSha.Service.SystemManage;

namespace YiSha.Business.SystemManage
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2022-03-30 10:37
    /// 描 述：业务类
    /// </summary>
    public class EmailSenderAccountBLL
    {
        private EmailSenderAccountService emailSenderAccountService = new EmailSenderAccountService();

        #region 获取数据
        public async Task<TData<List<EmailSenderAccountEntity>>> GetList(EmailSenderAccountListParam param)
        {
            TData<List<EmailSenderAccountEntity>> obj = new TData<List<EmailSenderAccountEntity>>();
            obj.Data = await emailSenderAccountService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<EmailSenderAccountEntity>>> GetPageList(EmailSenderAccountListParam param, Pagination pagination)
        {
            TData<List<EmailSenderAccountEntity>> obj = new TData<List<EmailSenderAccountEntity>>();
            obj.Data = await emailSenderAccountService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<EmailSenderAccountEntity>> GetEntity(long id)
        {
            TData<EmailSenderAccountEntity> obj = new TData<EmailSenderAccountEntity>();
            obj.Data = await emailSenderAccountService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(EmailSenderAccountEntity entity)
        {
            TData<string> obj = new TData<string>();
            await emailSenderAccountService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await emailSenderAccountService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
