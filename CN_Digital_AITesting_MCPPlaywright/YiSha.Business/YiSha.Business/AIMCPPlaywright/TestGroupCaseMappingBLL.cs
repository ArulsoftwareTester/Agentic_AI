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
    public class TestGroupCaseMappingBLL
    {
        private TestGroupCaseMappingService testGroupCaseMappingService = new TestGroupCaseMappingService();

        #region 获取数据
        public async Task<TData<List<TestGroupCaseMappingEntity>>> GetList(TestGroupCaseMappingListParam param)
        {
            TData<List<TestGroupCaseMappingEntity>> obj = new TData<List<TestGroupCaseMappingEntity>>();
            obj.Data = await testGroupCaseMappingService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestGroupCaseMappingEntity>>> GetPageList(TestGroupCaseMappingListParam param, Pagination pagination)
        {
            TData<List<TestGroupCaseMappingEntity>> obj = new TData<List<TestGroupCaseMappingEntity>>();
            obj.Data = await testGroupCaseMappingService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestGroupCaseMappingEntity>> GetEntity(long id)
        {
            TData<TestGroupCaseMappingEntity> obj = new TData<TestGroupCaseMappingEntity>();
            obj.Data = await testGroupCaseMappingService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestGroupCaseMappingEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testGroupCaseMappingService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testGroupCaseMappingService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteByTestGroupId(long testGroupId)
        {
            TData obj = new TData();
            await testGroupCaseMappingService.DeleteByTestGroupId(testGroupId);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
