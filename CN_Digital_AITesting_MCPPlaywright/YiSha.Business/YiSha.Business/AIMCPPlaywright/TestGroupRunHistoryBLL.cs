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
    /// 日 期：2026-03-20 09:13
    /// 描 述：业务类
    /// </summary>
    public class TestGroupRunHistoryBLL
    {
        private TestGroupRunHistoryService testGroupRunHistoryService = new TestGroupRunHistoryService();

        #region 获取数据
        public async Task<TData<List<TestGroupRunHistoryEntity>>> GetList(TestGroupRunHistoryListParam param)
        {
            TData<List<TestGroupRunHistoryEntity>> obj = new TData<List<TestGroupRunHistoryEntity>>();
            obj.Data = await testGroupRunHistoryService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestGroupRunHistoryEntity>>> GetPageList(TestGroupRunHistoryListParam param, Pagination pagination)
        {
            TData<List<TestGroupRunHistoryEntity>> obj = new TData<List<TestGroupRunHistoryEntity>>();
            obj.Data = await testGroupRunHistoryService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestGroupRunHistoryEntity>> GetEntity(long id)
        {
            TData<TestGroupRunHistoryEntity> obj = new TData<TestGroupRunHistoryEntity>();
            obj.Data = await testGroupRunHistoryService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestGroupRunHistoryEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testGroupRunHistoryService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testGroupRunHistoryService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
