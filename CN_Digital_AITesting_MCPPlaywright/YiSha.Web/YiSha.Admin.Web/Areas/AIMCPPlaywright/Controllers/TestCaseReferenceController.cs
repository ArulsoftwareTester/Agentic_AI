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
    /// 日 期：2025-08-19 15:14
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestCaseReferenceController :  BaseController
    {
        private TestCaseReferenceBLL testCaseReferenceBLL = new TestCaseReferenceBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testcasereference:view")]
        public ActionResult TestCaseReferenceIndex()
        {
            return View();
        }

        public ActionResult TestCaseReferenceForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcasereference:search")]
        public async Task<ActionResult> GetListJson(TestCaseReferenceListParam param)
        {
            TData<List<TestCaseReferenceEntity>> obj = await testCaseReferenceBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcasereference:search")]
        public async Task<ActionResult> GetPageListJson(TestCaseReferenceListParam param, Pagination pagination)
        {
            TData<List<TestCaseReferenceEntity>> obj = await testCaseReferenceBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestCaseReferenceEntity> obj = await testCaseReferenceBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcasereference:add,aimcpplaywright:testcasereference:edit")]
        public async Task<ActionResult> SaveFormJson(TestCaseReferenceEntity entity)
        {
            TData<string> obj = await testCaseReferenceBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcasereference:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testCaseReferenceBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
