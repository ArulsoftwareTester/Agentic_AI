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
    /// 日 期：2025-10-22 14:21
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class BreakingChangeController :  BaseController
    {
        private BreakingChangeBLL breakingChangeBLL = new BreakingChangeBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:breakingchange:view")]
        public ActionResult BreakingChangeIndex()
        {
            return View();
        }

        public ActionResult BreakingChangeForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:breakingchange:search")]
        public async Task<ActionResult> GetListJson(BreakingChangeListParam param)
        {
            TData<List<BreakingChangeEntity>> obj = await breakingChangeBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:breakingchange:search")]
        public async Task<ActionResult> GetPageListJson(BreakingChangeListParam param, Pagination pagination)
        {
            TData<List<BreakingChangeEntity>> obj = await breakingChangeBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<BreakingChangeEntity> obj = await breakingChangeBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:breakingchange:add,aimcpplaywright:breakingchange:edit")]
        public async Task<ActionResult> SaveFormJson(BreakingChangeEntity entity)
        {
            TData<string> obj = await breakingChangeBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:breakingchange:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await breakingChangeBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
