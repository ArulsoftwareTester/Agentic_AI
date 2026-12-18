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
    /// 日 期：2025-08-19 15:14
    /// 描 述：业务类
    /// </summary>
    public class TestCaseReferenceBLL
    {
        private TestCaseReferenceService testCaseReferenceService = new TestCaseReferenceService();

        #region 获取数据
        public async Task<TData<List<TestCaseReferenceEntity>>> GetList(TestCaseReferenceListParam param)
        {
            TData<List<TestCaseReferenceEntity>> obj = new TData<List<TestCaseReferenceEntity>>();
            obj.Data = await testCaseReferenceService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestCaseReferenceEntity>>> GetPageList(TestCaseReferenceListParam param, Pagination pagination)
        {
            TData<List<TestCaseReferenceEntity>> obj = new TData<List<TestCaseReferenceEntity>>();
            obj.Data = await testCaseReferenceService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestCaseReferenceEntity>> GetEntity(long id)
        {
            TData<TestCaseReferenceEntity> obj = new TData<TestCaseReferenceEntity>();
            obj.Data = await testCaseReferenceService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestCaseReferenceEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCaseReferenceService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCaseReferenceService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
