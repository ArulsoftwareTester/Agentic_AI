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
    /// 日 期：2025-05-22 09:54
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class AIWorkFlowController :  BaseController
    {
        private AIWorkFlowBLL aIWorkFlowBLL = new AIWorkFlowBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:aiworkflow:view")]
        public ActionResult AIWorkFlowIndex()
        {
            return View();
        }

        public ActionResult AIWorkFlowForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:aiworkflow:search")]
        public async Task<ActionResult> GetListJson(AIWorkFlowListParam param)
        {
            TData<List<AIWorkFlowEntity>> obj = await aIWorkFlowBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:aiworkflow:search")]
        public async Task<ActionResult> GetPageListJson(AIWorkFlowListParam param, Pagination pagination)
        {
            TData<List<AIWorkFlowEntity>> obj = await aIWorkFlowBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<AIWorkFlowEntity> obj = await aIWorkFlowBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:aiworkflow:add,aimcpplaywright:aiworkflow:edit")]
        public async Task<ActionResult> SaveFormJson(AIWorkFlowEntity entity)
        {
            TData<string> obj = await aIWorkFlowBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:aiworkflow:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await aIWorkFlowBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
