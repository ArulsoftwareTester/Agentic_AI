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
    public class BreakingChangeImportHistoryController :  BaseController
    {
        private BreakingChangeImportHistoryBLL breakingChangeImportHistoryBLL = new BreakingChangeImportHistoryBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:breakingchangeimporthistory:view")]
        public ActionResult BreakingChangeImportHistoryIndex()
        {
            return View();
        }

        public ActionResult BreakingChangeImportHistoryForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:breakingchangeimporthistory:search")]
        public async Task<ActionResult> GetListJson(BreakingChangeImportHistoryListParam param)
        {
            TData<List<BreakingChangeImportHistoryEntity>> obj = await breakingChangeImportHistoryBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:breakingchangeimporthistory:search")]
        public async Task<ActionResult> GetPageListJson(BreakingChangeImportHistoryListParam param, Pagination pagination)
        {
            TData<List<BreakingChangeImportHistoryEntity>> obj = await breakingChangeImportHistoryBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<BreakingChangeImportHistoryEntity> obj = await breakingChangeImportHistoryBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:breakingchangeimporthistory:add,aimcpplaywright:breakingchangeimporthistory:edit")]
        public async Task<ActionResult> SaveFormJson(BreakingChangeImportHistoryEntity entity)
        {
            TData<string> obj = await breakingChangeImportHistoryBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:breakingchangeimporthistory:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await breakingChangeImportHistoryBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
