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
    /// 日 期：2025-10-22 14:23
    /// 描 述：业务类
    /// </summary>
    public class TestCaseTempBLL
    {
        private TestCaseTempService testCaseTempService = new TestCaseTempService();

        #region 获取数据
        public async Task<TData<List<TestCaseTempEntity>>> GetList(TestCaseTempListParam param)
        {
            TData<List<TestCaseTempEntity>> obj = new TData<List<TestCaseTempEntity>>();
            obj.Data = await testCaseTempService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestCaseTempEntity>>> GetPageList(TestCaseTempListParam param, Pagination pagination)
        {
            TData<List<TestCaseTempEntity>> obj = new TData<List<TestCaseTempEntity>>();
            obj.Data = await testCaseTempService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestCaseTempEntity>> GetEntity(long id)
        {
            TData<TestCaseTempEntity> obj = new TData<TestCaseTempEntity>();
            obj.Data = await testCaseTempService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestCaseTempEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCaseTempService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }
        public async Task<TData<List<TestCaseTempEntity>>> SaveForm(List<TestCaseTempEntity> entitys)
        {
            TData<List<TestCaseTempEntity>> obj = new TData<List<TestCaseTempEntity>>();
            await testCaseTempService.SaveForm(entitys);
            obj.Data = entitys;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCaseTempService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
