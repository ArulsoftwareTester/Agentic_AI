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
    /// 日 期：2026-03-31 16:16
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class MCPToolScreenshotController :  BaseController
    {
        private MCPToolScreenshotBLL mCPToolScreenshotBLL = new MCPToolScreenshotBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:mcptoolscreenshot:view")]
        public ActionResult MCPToolScreenshotIndex()
        {
            return View();
        }

        public ActionResult MCPToolScreenshotForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:mcptoolscreenshot:search")]
        public async Task<ActionResult> GetListJson(MCPToolScreenshotListParam param)
        {
            TData<List<MCPToolScreenshotEntity>> obj = await mCPToolScreenshotBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:mcptoolscreenshot:search")]
        public async Task<ActionResult> GetPageListJson(MCPToolScreenshotListParam param, Pagination pagination)
        {
            TData<List<MCPToolScreenshotEntity>> obj = await mCPToolScreenshotBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<MCPToolScreenshotEntity> obj = await mCPToolScreenshotBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:mcptoolscreenshot:add,aimcpplaywright:mcptoolscreenshot:edit")]
        public async Task<ActionResult> SaveFormJson(MCPToolScreenshotEntity entity)
        {
            TData<string> obj = await mCPToolScreenshotBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:mcptoolscreenshot:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await mCPToolScreenshotBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
