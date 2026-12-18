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
    /// 日 期：2026-03-20 09:13
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestGroupRunHistoryController :  BaseController
    {
        private TestGroupRunHistoryBLL testGroupRunHistoryBLL = new TestGroupRunHistoryBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testgrouprunhistory:view")]
        public ActionResult TestGroupRunHistoryIndex()
        {
            return View();
        }

        public ActionResult TestGroupRunHistoryForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testgrouprunhistory:search")]
        public async Task<ActionResult> GetListJson(TestGroupRunHistoryListParam param)
        {
            TData<List<TestGroupRunHistoryEntity>> obj = await testGroupRunHistoryBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testgrouprunhistory:search")]
        public async Task<ActionResult> GetPageListJson(TestGroupRunHistoryListParam param, Pagination pagination)
        {
            TData<List<TestGroupRunHistoryEntity>> obj = await testGroupRunHistoryBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestGroupRunHistoryEntity> obj = await testGroupRunHistoryBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testgrouprunhistory:add,aimcpplaywright:testgrouprunhistory:edit")]
        public async Task<ActionResult> SaveFormJson(TestGroupRunHistoryEntity entity)
        {
            TData<string> obj = await testGroupRunHistoryBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testgrouprunhistory:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testGroupRunHistoryBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
