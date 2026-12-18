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
    /// 日 期：2026-01-29 16:13
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestingPhaseController :  BaseController
    {
        private TestingPhaseBLL testingPhaseBLL = new TestingPhaseBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testingphase:view")]
        public ActionResult TestingPhaseIndex()
        {
            return View();
        }

        public ActionResult TestingPhaseForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testingphase:search")]
        public async Task<ActionResult> GetListJson(TestingPhaseListParam param)
        {
            TData<List<TestingPhaseEntity>> obj = await testingPhaseBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testingphase:search")]
        public async Task<ActionResult> GetPageListJson(TestingPhaseListParam param, Pagination pagination)
        {
            TData<List<TestingPhaseEntity>> obj = await testingPhaseBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestingPhaseEntity> obj = await testingPhaseBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testingphase:add,aimcpplaywright:testingphase:edit")]
        public async Task<ActionResult> SaveFormJson(TestingPhaseEntity entity)
        {
            TData<string> obj = await testingPhaseBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testingphase:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testingPhaseBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
