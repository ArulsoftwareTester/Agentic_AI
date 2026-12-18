using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Linq;
using System.Web;
using Microsoft.AspNetCore.Mvc;
using YiSha.Util;
using YiSha.Util.Model;
using YiSha.Entity;
using YiSha.Model;
using YiSha.Admin.Web.Controllers;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Admin.Web.Areas.AIMCPPlaywright.Controllers
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-12 10:25
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class SuiteController :  BaseController
    {
        private SuiteBLL suiteBLL = new SuiteBLL();
        private ExecutionPlanService executionPlanService = new ExecutionPlanService();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:suite:view")]
        public ActionResult SuiteIndex()
        {
            return View();
        }

        public ActionResult SuiteForm()
        {
            return View();
        }

        /// <summary>
        /// P7 (autojob-and-queue-redesign/spec.md v1.1.2):
        /// Suite batch progress detail page — shows aggregate counts
        /// (Running/NoStart/Pass/Fail/Blocked) and a Running-first sorted
        /// case list with 5s auto-refresh polling.
        /// </summary>
        [AuthorizeFilter("aimcpplaywright:suite:view")]
        public ActionResult SuiteDetail(long id)
        {
            ViewBag.SuiteId = id;
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:suite:search")]
        public async Task<ActionResult> GetListJson(SuiteListParam param)
        {
            TData<List<SuiteEntity>> obj = await suiteBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:suite:search")]
        public async Task<ActionResult> GetPageListJson(SuiteListParam param, Pagination pagination)
        {
            TData<List<SuiteEntity>> obj = await suiteBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<SuiteEntity> obj = await suiteBLL.GetEntity(id);
            return Json(obj);
        }

        /// <summary>
        /// P7 (autojob-and-queue-redesign/spec.md v1.1.2):
        /// Returns aggregate batch progress (Running/NoStart/Pass/Fail/Blocked
        /// counts) and a Running-first sorted case list for the SuiteDetail page.
        /// Called by frontend every 5s for live polling.
        /// </summary>
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:suite:search")]
        public async Task<ActionResult> GetSuiteBatchProgressJson(long suiteId)
        {
            if (suiteId <= 0)
            {
                return Json(new TData<YiSha.Business.AIMCPPlaywright.SuiteBatchProgressPayload>
                {
                    Tag = 0,
                    Message = "suiteId is required"
                });
            }
            try
            {
                var runHistoryService = new TestCaseRunHistoryEntityService();
                var progressService = new SuiteBatchProgressService(runHistoryService);
                var payload = await progressService.GetSuiteBatchProgressAsync(suiteId);
                return Json(new TData<YiSha.Business.AIMCPPlaywright.SuiteBatchProgressPayload>
                {
                    Tag = 1,
                    Data = payload
                });
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[GetSuiteBatchProgressJson] SuiteId={suiteId} failed: {ex.Message}", ex);
                return Json(new TData<YiSha.Business.AIMCPPlaywright.SuiteBatchProgressPayload>
                {
                    Tag = 0,
                    Message = ex.Message
                });
            }
        }

        /// <summary>
        /// Task 6 (batch-run-zero-pass-rate-fix/specs tasks.md):
        /// Returns cross-suite aggregate progress (Total Suites / Active Batch Runs /
        /// Pass / Fail / Running / NoStart) for the SuiteIndex aggregate cards.
        /// Called by frontend every 30s for live polling.
        ///
        /// totalSuites is sourced from SuiteBLL.GetList so this endpoint stays in
        /// the existing SuiteController DI scope (no new ctor dependency).
        /// </summary>
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:suite:search")]
        public async Task<ActionResult> GetAllSuitesBatchProgressJson()
        {
            try
            {
                // Total suites count from SuiteBLL (in-scope, no new dependency).
                var suitesResult = await suiteBLL.GetList(new SuiteListParam());
                var totalSuites = suitesResult?.Data?.Count ?? 0;

                var runHistoryService = new TestCaseRunHistoryEntityService();
                var progressService = new SuiteBatchProgressService(runHistoryService);
                var payload = await progressService.GetAllSuitesBatchProgressAsync(totalSuites);
                return Json(new TData<YiSha.Business.AIMCPPlaywright.AllSuitesBatchProgressPayload>
                {
                    Tag = 1,
                    Data = payload
                });
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[GetAllSuitesBatchProgressJson] failed: {ex.Message}", ex);
                return Json(new TData<YiSha.Business.AIMCPPlaywright.AllSuitesBatchProgressPayload>
                {
                    Tag = 0,
                    Message = ex.Message
                });
            }
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:suite:add,aimcpplaywright:suite:edit")]
        public async Task<ActionResult> SaveFormJson(SuiteEntity entity)
        {
            if (entity == null)
            {
                return Json(new TData<string> { Tag = 0, Message = "参数不能为空" });
            }

            if (string.IsNullOrEmpty(entity.Name))
            {
                return Json(new TData<string> { Tag = 0, Message = "Suite名称不能为空" });
            }

            if (!entity.Id.HasValue || entity.Id.Value == 0)
            {
                if (entity.ProjectId <= 0)
                {
                    return Json(new TData<string> { Tag = 0, Message = "新增Suite时ProjectId不能为0" });
                }
            }

            TData<string> obj = await suiteBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:suite:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await suiteBLL.DeleteForm(ids);
            return Json(obj);
        }

        #region 变量管理
        [HttpGet]
        public async Task<ActionResult> GetExecutionPlanJson(long suiteId)
        {
            TData<ExecutionPlan> obj = new TData<ExecutionPlan>();
            var suite = await suiteBLL.GetEntity(suiteId);
            if (suite.Data != null)
            {
                // 生成执行计划
                var plan = await executionPlanService.GenerateExecutionPlan(suiteId);
                obj.Data = plan;
                obj.Tag = 1;
            }
            return Json(obj);
        }

        [HttpGet]
        public ActionResult GetVariableStatusJson(long suiteId)
        {
            TData<VariableStatus> obj = new TData<VariableStatus>();
            var status = executionPlanService.GetVariableStatus(suiteId);
            obj.Data = status;
            obj.Tag = 1;
            return Json(obj);
        }

        [HttpPost]
        public async Task<ActionResult> UpdateDebugModeJson(long suiteId, byte debugMode)
        {
            var result = await suiteBLL.UpdateDebugMode(suiteId, debugMode);
            return Json(result);
        }

        [HttpGet]
        public async Task<ActionResult> PreCheckExecutionJson(long suiteId)
        {
            TData obj = new TData();
            // TODO: 实现执行前检查逻辑
            obj.Tag = 1;
            obj.Message = "检查通过";
            return Json(obj);
        }
        #endregion
        #endregion
    }
}
