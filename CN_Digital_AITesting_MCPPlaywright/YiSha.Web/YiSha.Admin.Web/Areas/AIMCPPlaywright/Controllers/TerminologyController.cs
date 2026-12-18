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
    /// 日 期：2025-11-13 16:52
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TerminologyController :  BaseController
    {
        private TerminologyBLL terminologyBLL = new TerminologyBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:terminology:view")]
        public ActionResult TerminologyIndex()
        {
            return View();
        }

        public ActionResult TerminologyForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:terminology:search")]
        public async Task<ActionResult> GetListJson(TerminologyListParam param)
        {
            TData<List<TerminologyEntity>> obj = await terminologyBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:terminology:search")]
        public async Task<ActionResult> GetPageListJson(TerminologyListParam param, Pagination pagination)
        {
            TData<List<TerminologyEntity>> obj = await terminologyBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TerminologyEntity> obj = await terminologyBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:terminology:add,aimcpplaywright:terminology:edit")]
        public async Task<ActionResult> SaveFormJson(TerminologyEntity entity)
        {
            TData<string> obj = await terminologyBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:terminology:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await terminologyBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
