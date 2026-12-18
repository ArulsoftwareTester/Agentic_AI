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

namespace YiSha.Admin.Web.Areas.AIMCPPlaywright.Controllers
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-10-22 14:23
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class BreakingChangeAndTestCaseMappingController :  BaseController
    {
        private BreakingChangeAndTestCaseMappingBLL breakingChangeAndTestCaseMappingBLL = new BreakingChangeAndTestCaseMappingBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:breakingchangeandtestcasemapping:view")]
        public ActionResult BreakingChangeAndTestCaseMappingIndex()
        {
            return View();
        }

        public ActionResult BreakingChangeAndTestCaseMappingForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:breakingchangeandtestcasemapping:search")]
        public async Task<ActionResult> GetListJson(BreakingChangeAndTestCaseMappingListParam param)
        {
            TData<List<BreakingChangeAndTestCaseMappingEntity>> obj = await breakingChangeAndTestCaseMappingBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:breakingchangeandtestcasemapping:search")]
        public async Task<ActionResult> GetPageListJson(BreakingChangeAndTestCaseMappingListParam param, Pagination pagination)
        {
            TData<List<BreakingChangeAndTestCaseMappingEntity>> obj = await breakingChangeAndTestCaseMappingBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<BreakingChangeAndTestCaseMappingEntity> obj = await breakingChangeAndTestCaseMappingBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:breakingchangeandtestcasemapping:add,aimcpplaywright:breakingchangeandtestcasemapping:edit")]
        public async Task<ActionResult> SaveFormJson(BreakingChangeAndTestCaseMappingEntity entity)
        {
            TData<string> obj = await breakingChangeAndTestCaseMappingBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:breakingchangeandtestcasemapping:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await breakingChangeAndTestCaseMappingBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
