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
    /// 日 期：2025-06-10 09:51
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestCaseRunResultVideoController :  BaseController
    {
        private TestCaseRunResultVideoBLL testCaseRunResultVideoBLL = new TestCaseRunResultVideoBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testcaserunresultvideo:view")]
        public ActionResult TestCaseRunResultVideoIndex()
        {
            return View();
        }

        public ActionResult TestCaseRunResultVideoForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcaserunresultvideo:search")]
        public async Task<ActionResult> GetListJson(TestCaseRunResultVideoListParam param)
        {
            TData<List<TestCaseRunResultVideoEntity>> obj = await testCaseRunResultVideoBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcaserunresultvideo:search")]
        public async Task<ActionResult> GetPageListJson(TestCaseRunResultVideoListParam param, Pagination pagination)
        {
            TData<List<TestCaseRunResultVideoEntity>> obj = await testCaseRunResultVideoBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestCaseRunResultVideoEntity> obj = await testCaseRunResultVideoBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcaserunresultvideo:add,aimcpplaywright:testcaserunresultvideo:edit")]
        public async Task<ActionResult> SaveFormJson(TestCaseRunResultVideoEntity entity)
        {
            TData<string> obj = await testCaseRunResultVideoBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcaserunresultvideo:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testCaseRunResultVideoBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
