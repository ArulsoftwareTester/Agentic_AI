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
    /// 日 期：2026-03-31 16:19
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class MCPToolTestCaseStepRelationshipController :  BaseController
    {
        private MCPToolTestCaseStepRelationshipBLL mCPToolTestCaseStepRelationshipBLL = new MCPToolTestCaseStepRelationshipBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:mcptooltestcasesteprelationship:view")]
        public ActionResult MCPToolTestCaseStepRelationshipIndex()
        {
            return View();
        }

        public ActionResult MCPToolTestCaseStepRelationshipForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:mcptooltestcasesteprelationship:search")]
        public async Task<ActionResult> GetListJson(MCPToolTestCaseStepRelationshipListParam param)
        {
            TData<List<MCPToolTestCaseStepRelationshipEntity>> obj = await mCPToolTestCaseStepRelationshipBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:mcptooltestcasesteprelationship:search")]
        public async Task<ActionResult> GetPageListJson(MCPToolTestCaseStepRelationshipListParam param, Pagination pagination)
        {
            TData<List<MCPToolTestCaseStepRelationshipEntity>> obj = await mCPToolTestCaseStepRelationshipBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<MCPToolTestCaseStepRelationshipEntity> obj = await mCPToolTestCaseStepRelationshipBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:mcptooltestcasesteprelationship:add,aimcpplaywright:mcptooltestcasesteprelationship:edit")]
        public async Task<ActionResult> SaveFormJson(MCPToolTestCaseStepRelationshipEntity entity)
        {
            TData<string> obj = await mCPToolTestCaseStepRelationshipBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:mcptooltestcasesteprelationship:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await mCPToolTestCaseStepRelationshipBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
