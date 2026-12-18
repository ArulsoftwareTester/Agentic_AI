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
    /// 日 期：2025-12-29 11:06
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class CaseArchiveController :  BaseController
    {
        private CaseArchiveBLL caseArchiveBLL = new CaseArchiveBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:casearchive:view")]
        public ActionResult CaseArchiveIndex()
        {
            return View();
        }

        public ActionResult CaseArchiveForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:casearchive:search")]
        public async Task<ActionResult> GetListJson(CaseArchiveListParam param)
        {
            TData<List<CaseArchiveEntity>> obj = await caseArchiveBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:casearchive:search")]
        public async Task<ActionResult> GetPageListJson(CaseArchiveListParam param, Pagination pagination)
        {
            TData<List<CaseArchiveEntity>> obj = await caseArchiveBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<CaseArchiveEntity> obj = await caseArchiveBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:casearchive:add,aimcpplaywright:casearchive:edit")]
        public async Task<ActionResult> SaveFormJson(CaseArchiveEntity entity)
        {
            TData<string> obj = await caseArchiveBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:casearchive:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await caseArchiveBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
