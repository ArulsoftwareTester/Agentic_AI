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
    /// 日 期：2025-05-16 13:38
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestCaseCurrentRunningController :  BaseController
    {
        private TestCaseCurrentRunningBLL testCaseCurrentRunningBLL = new TestCaseCurrentRunningBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testcasecurrentrunning:view")]
        public ActionResult TestCaseCurrentRunningIndex()
        {
            return View();
        }

        public ActionResult TestCaseCurrentRunningForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcasecurrentrunning:search")]
        public async Task<ActionResult> GetListJson(TestCaseCurrentRunningListParam param)
        {
            TData<List<TestCaseCurrentRunningEntity>> obj = await testCaseCurrentRunningBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcasecurrentrunning:search")]
        public async Task<ActionResult> GetPageListJson(TestCaseCurrentRunningListParam param, Pagination pagination)
        {
            TData<List<TestCaseCurrentRunningEntity>> obj = await testCaseCurrentRunningBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestCaseCurrentRunningEntity> obj = await testCaseCurrentRunningBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcasecurrentrunning:add,aimcpplaywright:testcasecurrentrunning:edit")]
        public async Task<ActionResult> SaveFormJson(TestCaseCurrentRunningEntity entity)
        {
            TData<string> obj = await testCaseCurrentRunningBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcasecurrentrunning:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testCaseCurrentRunningBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
