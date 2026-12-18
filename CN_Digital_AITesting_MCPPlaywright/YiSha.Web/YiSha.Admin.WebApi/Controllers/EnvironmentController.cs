using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Linq;
using System.Web;
using Microsoft.AspNetCore.Mvc;
using YiSha.Util;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Admin.Web.Areas.AIMCPPlaywright.Controllers
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-11 15:13
    /// 描 述：环境信息控制器类
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class EnvironmentController : ControllerBase
    {
        private TestCaseRunHistoryEntityBLL testCaseRunHistoryEntityBLL = new TestCaseRunHistoryEntityBLL();
        private TestCaseCurrentRunningBLL testCaseCurrentRunningBLL = new TestCaseCurrentRunningBLL();
        private TestCaseRunResultBLL testCaseRunResultBLL = new TestCaseRunResultBLL();
        private BatchRunBLL batchRunBLL = new BatchRunBLL();
        private AgentAccountSecretBLL agentAccountSecretBLL = new AgentAccountSecretBLL();
        private LockTestCaseQueryService lockTestCaseQueryService = new LockTestCaseQueryService();
        private EnvironmentBLL environmentBLL = new EnvironmentBLL();

        #region 获取数据
        /// <summary>
        /// 查询环境信息列表
        /// </summary>
        /// <param name="param"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<EnvironmentEntity>>> GetListJson([FromQuery] EnvironmentListParam param)
        {
            TData<List<EnvironmentEntity>> obj = await environmentBLL.GetList(param);
            return obj;
        }

        /// <summary>
        /// 分页查询环境信息列表
        /// </summary>
        /// <param name="param"></param>
        /// <param name="pagination"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<EnvironmentEntity>>> GetPageListJson([FromQuery] EnvironmentListParam param, [FromQuery] Pagination pagination)
        {
            TData<List<EnvironmentEntity>> obj = await environmentBLL.GetPageList(param, pagination);
            return obj;
        }


        /// <summary>
        /// 单个查询环境信息
        /// </summary>
        /// <param name="id"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<EnvironmentEntity>> GetFormJson([FromQuery] long id)
        {
            TData<EnvironmentEntity> obj = await environmentBLL.GetEntity(id);
            return obj;
        }
        #endregion

        #region 提交数据

        /// <summary>
        /// 增加或更新环境信息
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> SaveFormJson([FromBody] EnvironmentEntity entity)
        {
            TData<string> obj = await environmentBLL.SaveForm(entity);
            return obj;
        }

        /// <summary>
        /// 删除环境信息
        /// </summary>
        /// <param name="ids"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteFormJson([FromQuery] string ids)
        {
            TData obj = new TData();
            try
            {
                // 验证环境是否被使用
                var environmentIds = ids.Split(',', StringSplitOptions.RemoveEmptyEntries).Select(long.Parse).ToList();


                foreach (var environmentId in environmentIds)
                {
                    // 检查TestCaseRunHistoryEntity
                    var historyList = await testCaseRunHistoryEntityBLL.GetList(new TestCaseRunHistoryParam { EnvironmentId = environmentId });
                    if (historyList.Data != null && historyList.Data.Any())
                    {
                        obj.Tag = 0;
                        obj.Message = $"环境 {environmentId} 已被测试用例运行历史引用，无法删除";
                        return obj;
                    }

                    // 检查BatchRunEntity
                    var batchRunList = await batchRunBLL.GetList(new BatchRunListParam { EnvironmentId = environmentId });
                    if (batchRunList.Data != null && batchRunList.Data.Any())
                    {
                        obj.Tag = 0;
                        obj.Message = $"环境 {environmentId} 已被批量运行引用，无法删除";
                        return obj;
                    }

                    // 检查LockTestCaseQueryEntity
                    var lockTestCaseQueryList = await lockTestCaseQueryService.GetList(new LockTestCaseQueryListParam { EnvironmentId = environmentId });
                    if (lockTestCaseQueryList != null && lockTestCaseQueryList.Any())
                    {
                        obj.Tag = 0;
                        obj.Message = $"环境 {environmentId} 已被锁定的测试用例查询引用，无法删除";
                        return obj;
                    }
                }

                // 所有验证通过，执行删除
                obj = await environmentBLL.DeleteForm(ids);
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "删除失败：" + ex.Message;
            }
            return obj;
        }
        #endregion
    }
}
