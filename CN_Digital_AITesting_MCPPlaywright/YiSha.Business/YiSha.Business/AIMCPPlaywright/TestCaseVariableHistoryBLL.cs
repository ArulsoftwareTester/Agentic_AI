using System;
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
    public class TestCaseVariableHistoryBLL
    {
        private TestCaseVariableHistoryService testCaseVariableHistoryService = new TestCaseVariableHistoryService();

        #region 获取数据
        public async Task<TData<List<TestCaseVariableHistoryEntity>>> GetList(TestCaseVariableHistoryListParam param)
        {
            TData<List<TestCaseVariableHistoryEntity>> obj = new TData<List<TestCaseVariableHistoryEntity>>();
            obj.Data = await testCaseVariableHistoryService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestCaseVariableHistoryEntity>> GetEntity(long id)
        {
            TData<TestCaseVariableHistoryEntity> obj = new TData<TestCaseVariableHistoryEntity>();
            obj.Data = await testCaseVariableHistoryService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData<List<TestCaseVariableHistoryEntity>>> GetByTestCaseId(long testCaseId)
        {
            TData<List<TestCaseVariableHistoryEntity>> obj = new TData<List<TestCaseVariableHistoryEntity>>();
            obj.Data = await testCaseVariableHistoryService.GetByTestCaseId(testCaseId);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestCaseVariableHistoryEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCaseVariableHistoryService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCaseVariableHistoryService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> RecordVariableChange(long testCaseId, string userVarName, string variableValue, string changeType, string changer, string changeReason)
        {
            TData obj = new TData();
            await testCaseVariableHistoryService.RecordVariableChange(testCaseId, userVarName, variableValue, changeType, changer, changeReason);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}