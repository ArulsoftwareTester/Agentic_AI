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
    /// 日 期：2026-03-31 16:19
    /// 描 述：业务类
    /// </summary>
    public class MCPToolTestCaseStepRelationshipBLL
    {
        private MCPToolTestCaseStepRelationshipService mCPToolTestCaseStepRelationshipService = new MCPToolTestCaseStepRelationshipService();

        #region 获取数据
        public async Task<TData<List<MCPToolTestCaseStepRelationshipEntity>>> GetList(MCPToolTestCaseStepRelationshipListParam param)
        {
            TData<List<MCPToolTestCaseStepRelationshipEntity>> obj = new TData<List<MCPToolTestCaseStepRelationshipEntity>>();
            obj.Data = await mCPToolTestCaseStepRelationshipService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<MCPToolTestCaseStepRelationshipEntity>>> GetPageList(MCPToolTestCaseStepRelationshipListParam param, Pagination pagination)
        {
            TData<List<MCPToolTestCaseStepRelationshipEntity>> obj = new TData<List<MCPToolTestCaseStepRelationshipEntity>>();
            obj.Data = await mCPToolTestCaseStepRelationshipService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<MCPToolTestCaseStepRelationshipEntity>> GetEntity(long id)
        {
            TData<MCPToolTestCaseStepRelationshipEntity> obj = new TData<MCPToolTestCaseStepRelationshipEntity>();
            obj.Data = await mCPToolTestCaseStepRelationshipService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData<List<MCPToolTestCaseStepRelationshipEntity>>> GetListByTestCaseStepIds(List<long> testCaseStepIds)
        {
            TData<List<MCPToolTestCaseStepRelationshipEntity>> obj = new TData<List<MCPToolTestCaseStepRelationshipEntity>>();
            obj.Data = await mCPToolTestCaseStepRelationshipService.GetListByTestCaseStepIds(testCaseStepIds);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(MCPToolTestCaseStepRelationshipEntity entity)
        {
            TData<string> obj = new TData<string>();
            await mCPToolTestCaseStepRelationshipService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await mCPToolTestCaseStepRelationshipService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
