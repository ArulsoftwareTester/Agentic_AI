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
    /// 日 期：2025-05-09 13:58
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestCasePreProcessController :  BaseController
    {
        private TestCasePreProcessBLL testCasePreProcessBLL = new TestCasePreProcessBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testcasepreprocess:view")]
        public ActionResult TestCasePreProcessIndex()
        {
            return View();
        }

        public ActionResult TestCasePreProcessForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcasepreprocess:search")]
        public async Task<ActionResult> GetListJson(TestCasePreProcessListParam param)
        {
            TData<List<TestCasePreProcessEntity>> obj = await testCasePreProcessBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcasepreprocess:search")]
        public async Task<ActionResult> GetPageListJson(TestCasePreProcessListParam param, Pagination pagination)
        {
            TData<List<TestCasePreProcessEntity>> obj = await testCasePreProcessBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestCasePreProcessEntity> obj = await testCasePreProcessBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcasepreprocess:add,aimcpplaywright:testcasepreprocess:edit")]
        public async Task<ActionResult> SaveFormJson(TestCasePreProcessEntity entity)
        {
            TData<string> obj = await testCasePreProcessBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcasepreprocess:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testCasePreProcessBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
