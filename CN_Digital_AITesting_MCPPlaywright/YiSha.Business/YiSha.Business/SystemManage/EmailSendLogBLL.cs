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
    /// 日 期：2022-03-30 10:38
    /// 描 述：业务类
    /// </summary>
    public class EmailSendLogBLL
    {
        private EmailSendLogService emailSendLogService = new EmailSendLogService();

        #region 获取数据
        public async Task<TData<List<EmailSendLogEntity>>> GetList(EmailSendLogListParam param)
        {
            TData<List<EmailSendLogEntity>> obj = new TData<List<EmailSendLogEntity>>();
            obj.Data = await emailSendLogService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<EmailSendLogEntity>>> GetPageList(EmailSendLogListParam param, Pagination pagination)
        {
            TData<List<EmailSendLogEntity>> obj = new TData<List<EmailSendLogEntity>>();
            obj.Data = await emailSendLogService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<EmailSendLogEntity>> GetEntity(long id)
        {
            TData<EmailSendLogEntity> obj = new TData<EmailSendLogEntity>();
            obj.Data = await emailSendLogService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(EmailSendLogEntity entity)
        {
            TData<string> obj = new TData<string>();
            await emailSendLogService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await emailSendLogService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
