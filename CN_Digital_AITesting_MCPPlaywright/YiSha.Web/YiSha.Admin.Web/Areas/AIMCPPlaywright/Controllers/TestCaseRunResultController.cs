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
    /// 日 期：2025-05-12 10:04
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestCaseRunResultController :  BaseController
    {
        private TestCaseRunResultBLL testCaseRunResultBLL = new TestCaseRunResultBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testcaserunresult:view")]
        public ActionResult TestCaseRunResultIndex()
        {
            return View();
        }

        public ActionResult TestCaseRunResultForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcaserunresult:search")]
        public async Task<ActionResult> GetListJson(TestCaseRunResultListParam param)
        {
            TData<List<TestCaseRunResultEntity>> obj = await testCaseRunResultBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcaserunresult:search")]
        public async Task<ActionResult> GetPageListJson(TestCaseRunResultListParam param, Pagination pagination)
        {
            TData<List<TestCaseRunResultEntity>> obj = await testCaseRunResultBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestCaseRunResultEntity> obj = await testCaseRunResultBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcaserunresult:add,aimcpplaywright:testcaserunresult:edit")]
        public async Task<ActionResult> SaveFormJson(TestCaseRunResultEntity entity)
        {
            TData<string> obj = await testCaseRunResultBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcaserunresult:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testCaseRunResultBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
