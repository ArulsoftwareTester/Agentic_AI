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
    /// 日 期：2026-03-31 16:21
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class MCPServerController :  BaseController
    {
        private MCPServerBLL mCPServerBLL = new MCPServerBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:mcpserver:view")]
        public ActionResult MCPServerIndex()
        {
            return View();
        }

        public ActionResult MCPServerForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:mcpserver:search")]
        public async Task<ActionResult> GetListJson(MCPServerListParam param)
        {
            TData<List<MCPServerEntity>> obj = await mCPServerBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:mcpserver:search")]
        public async Task<ActionResult> GetPageListJson(MCPServerListParam param, Pagination pagination)
        {
            TData<List<MCPServerEntity>> obj = await mCPServerBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<MCPServerEntity> obj = await mCPServerBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:mcpserver:add,aimcpplaywright:mcpserver:edit")]
        public async Task<ActionResult> SaveFormJson(MCPServerEntity entity)
        {
            TData<string> obj = await mCPServerBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:mcpserver:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await mCPServerBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
