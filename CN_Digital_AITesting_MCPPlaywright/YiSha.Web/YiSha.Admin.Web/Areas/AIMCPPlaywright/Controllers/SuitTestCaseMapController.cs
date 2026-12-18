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
    /// 日 期：2025-06-10 17:06
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class SuitTestCaseMapController :  BaseController
    {
        private SuitTestCaseMapBLL suitTestCaseMapBLL = new SuitTestCaseMapBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:suittestcasemap:view")]
        public ActionResult SuitTestCaseMapIndex()
        {
            return View();
        }

        public ActionResult SuitTestCaseMapForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:suittestcasemap:search")]
        public async Task<ActionResult> GetListJson(SuitTestCaseMapListParam param)
        {
            TData<List<SuitTestCaseMapEntity>> obj = await suitTestCaseMapBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:suittestcasemap:search")]
        public async Task<ActionResult> GetPageListJson(SuitTestCaseMapListParam param, Pagination pagination)
        {
            TData<List<SuitTestCaseMapEntity>> obj = await suitTestCaseMapBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<SuitTestCaseMapEntity> obj = await suitTestCaseMapBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:suittestcasemap:add,aimcpplaywright:suittestcasemap:edit")]
        public async Task<ActionResult> SaveFormJson(SuitTestCaseMapEntity entity)
        {
            TData<string> obj = await suitTestCaseMapBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:suittestcasemap:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await suitTestCaseMapBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
