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
using NPOI.POIFS.FileSystem;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-09 13:58
    /// 描 述：业务类
    /// </summary>
    public class TestCasePreProcessBLL
    {
        private TestCasePreProcessService testCasePreProcessService = new TestCasePreProcessService();

        #region 获取数据
        public async Task<TData<List<TestCasePreProcessEntity>>> GetList(TestCasePreProcessListParam param)
        {
            TData<List<TestCasePreProcessEntity>> obj = new TData<List<TestCasePreProcessEntity>>();
            obj.Data = await testCasePreProcessService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestCasePreProcessEntity>>> GetPageList(TestCasePreProcessListParam param, Pagination pagination)
        {
            TData<List<TestCasePreProcessEntity>> obj = new TData<List<TestCasePreProcessEntity>>();
            obj.Data = await testCasePreProcessService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestCasePreProcessEntity>> GetEntity(long id)
        {
            TData<TestCasePreProcessEntity> obj = new TData<TestCasePreProcessEntity>();
            obj.Data = await testCasePreProcessService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData> CheckIsRepeated(long FileUploadId)
        {
            await testCasePreProcessService.CheckIsRepeated(FileUploadId);
            return new TData { };
        }
        public async Task<TData<string>> MakeSureImportBatchTestCase(long FileUploadId, Dictionary<string, long> moduleToLibraryMap, long ProjectId, long TestAccountId)
        {
            TData<string> obj = new TData<string>();
            await testCasePreProcessService.MakeSureImportBatchTestCase(FileUploadId, moduleToLibraryMap, ProjectId, TestAccountId);
        
            obj.Tag = 1;
            return obj;
        }
        public async Task<TData<string>> SaveForm(TestCasePreProcessEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCasePreProcessService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCasePreProcessService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
