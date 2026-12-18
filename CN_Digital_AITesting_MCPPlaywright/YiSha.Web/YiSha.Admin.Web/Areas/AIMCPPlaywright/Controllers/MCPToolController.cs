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
    public class MCPToolController :  BaseController
    {
        private MCPToolBLL mCPToolBLL = new MCPToolBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:mcptool:view")]
        public ActionResult MCPToolIndex()
        {
            return View();
        }

        public ActionResult MCPToolForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:mcptool:search")]
        public async Task<ActionResult> GetListJson(MCPToolListParam param)
        {
            TData<List<MCPToolEntity>> obj = await mCPToolBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:mcptool:search")]
        public async Task<ActionResult> GetPageListJson(MCPToolListParam param, Pagination pagination)
        {
            TData<List<MCPToolEntity>> obj = await mCPToolBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<MCPToolEntity> obj = await mCPToolBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:mcptool:add,aimcpplaywright:mcptool:edit")]
        public async Task<ActionResult> SaveFormJson(MCPToolEntity entity)
        {
            TData<string> obj = await mCPToolBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:mcptool:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await mCPToolBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
