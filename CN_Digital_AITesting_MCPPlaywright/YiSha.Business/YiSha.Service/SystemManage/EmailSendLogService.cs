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
using YiSha.Entity.SystemManage;
using YiSha.Model.Param.SystemManage;

namespace YiSha.Service.SystemManage
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2022-03-30 10:38
    /// 描 述：服务类
    /// </summary>
    public class EmailSendLogService :  RepositoryFactory
    {
        #region 获取数据
        public async Task<List<EmailSendLogEntity>> GetList(EmailSendLogListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<EmailSendLogEntity>> GetPageList(EmailSendLogListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list= await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<EmailSendLogEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<EmailSendLogEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(EmailSendLogEntity entity)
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
            await this.BaseRepository().Delete<EmailSendLogEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<EmailSendLogEntity, bool>> ListFilter(EmailSendLogListParam param)
        {
            var expression = LinqExtensions.True<EmailSendLogEntity>();
            if (param != null)
            {
            }
            return expression;
        }
        #endregion
    }
}
