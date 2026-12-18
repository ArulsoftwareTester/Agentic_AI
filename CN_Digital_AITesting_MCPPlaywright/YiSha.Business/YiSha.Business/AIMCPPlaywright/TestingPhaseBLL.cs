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
    /// 日 期：2026-01-29 16:13
    /// 描 述：业务类
    /// </summary>
    public class TestingPhaseBLL
    {
        private TestingPhaseService testingPhaseService = new TestingPhaseService();

        #region 获取数据
        public async Task<TData<List<TestingPhaseEntity>>> GetList(TestingPhaseListParam param)
        {
            TData<List<TestingPhaseEntity>> obj = new TData<List<TestingPhaseEntity>>();
            obj.Data = await testingPhaseService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestingPhaseEntity>>> GetPageList(TestingPhaseListParam param, Pagination pagination)
        {
            TData<List<TestingPhaseEntity>> obj = new TData<List<TestingPhaseEntity>>();
            obj.Data = await testingPhaseService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestingPhaseEntity>> GetEntity(long id)
        {
            TData<TestingPhaseEntity> obj = new TData<TestingPhaseEntity>();
            obj.Data = await testingPhaseService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestingPhaseEntity entity)
        {
            TData<string> obj = new TData<string>();
            try
            {
                await testingPhaseService.SaveForm(entity);
                obj.Data = entity.Id.ParseToString();
                obj.Tag = 1;
                obj.Message = entity.Id.IsNullOrZero() ? "新增成功" : "修改成功";
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "保存失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testingPhaseService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
