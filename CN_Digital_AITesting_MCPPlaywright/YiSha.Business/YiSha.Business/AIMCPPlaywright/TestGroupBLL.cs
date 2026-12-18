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
    /// 日 期：2026-03-20 09:12
    /// 描 述：业务类
    /// </summary>
    public class TestGroupBLL
    {
        private TestGroupService testGroupService = new TestGroupService();

        #region 获取数据
        public async Task<TData<List<TestGroupEntity>>> GetList(TestGroupListParam param)
        {
            TData<List<TestGroupEntity>> obj = new TData<List<TestGroupEntity>>();
            obj.Data = await testGroupService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestGroupEntity>>> GetPageList(TestGroupListParam param, Pagination pagination)
        {
            TData<List<TestGroupEntity>> obj = new TData<List<TestGroupEntity>>();
            obj.Data = await testGroupService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestGroupEntity>> GetEntity(long id)
        {
            TData<TestGroupEntity> obj = new TData<TestGroupEntity>();
            obj.Data = await testGroupService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<bool> ExistByName(long projectId, string groupname, long? excludeId = null)
        {
            return await testGroupService.ExistByName(projectId, groupname, excludeId);
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestGroupEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testGroupService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testGroupService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
