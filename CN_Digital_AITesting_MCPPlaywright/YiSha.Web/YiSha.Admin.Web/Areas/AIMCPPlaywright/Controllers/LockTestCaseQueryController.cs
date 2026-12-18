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
    /// 日 期：2025-05-26 14:08
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class LockTestCaseQueryController :  BaseController
    {
        private readonly ILockStatusProvider _lockStatusProvider;
        private readonly LockTestCaseQueryService _lockTestCaseQueryService = new LockTestCaseQueryService();

        public LockTestCaseQueryController(ILockStatusProvider lockStatusProvider)
        {
            _lockStatusProvider = lockStatusProvider;
        }

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:locktestcasequery:view")]
        public ActionResult LockTestCaseQueryIndex()
        {
            return View();
        }

        public ActionResult LockTestCaseQueryForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:locktestcasequery:search")]
        public async Task<ActionResult> GetListJson(LockTestCaseQueryListParam param)
        {
            if (param.TestCaseId > 0)
            {
                TData<List<LockTestCaseQueryEntity>> obj = await _lockStatusProvider.GetLockedStepsAsync(param.TestCaseId);
                return Json(obj);
            }
            else
            {
                var list = await _lockTestCaseQueryService.GetList(param);
                TData<List<LockTestCaseQueryEntity>> obj = new TData<List<LockTestCaseQueryEntity>>();
                obj.Data = list;
                obj.Total = list.Count;
                obj.Tag = 1;
                return Json(obj);
            }
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:locktestcasequery:search")]
        public async Task<ActionResult> GetPageListJson(LockTestCaseQueryListParam param, Pagination pagination)
        {
            var list = await _lockTestCaseQueryService.GetPageList(param, pagination);
            TData<List<LockTestCaseQueryEntity>> obj = new TData<List<LockTestCaseQueryEntity>>();
            obj.Data = list;
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            var entity = await _lockTestCaseQueryService.GetEntity(id);
            TData<LockTestCaseQueryEntity> obj = new TData<LockTestCaseQueryEntity>();
            obj.Data = entity;
            if (entity != null)
            {
                obj.Tag = 1;
            }
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:locktestcasequery:add,aimcpplaywright:locktestcasequery:edit")]
        public async Task<ActionResult> SaveFormJson(LockTestCaseQueryEntity entity)
        {
            await _lockTestCaseQueryService.SaveForm(entity);
            TData<string> obj = new TData<string>();
            obj.Data = entity.Id?.ToString() ?? string.Empty;
            obj.Tag = 1;
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:locktestcasequery:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            await _lockTestCaseQueryService.DeleteForm(ids);
            TData obj = new TData();
            obj.Tag = 1;
            return Json(obj);
        }
        #endregion
    }
}
