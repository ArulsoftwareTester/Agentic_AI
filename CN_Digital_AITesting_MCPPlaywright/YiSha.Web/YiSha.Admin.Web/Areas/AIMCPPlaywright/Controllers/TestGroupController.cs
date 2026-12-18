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
    /// 日 期：2026-03-20 09:12
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestGroupController :  BaseController
    {
        private TestGroupBLL testGroupBLL = new TestGroupBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testgroup:view")]
        public ActionResult TestGroupIndex()
        {
            return View();
        }

        public ActionResult TestGroupForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testgroup:search")]
        public async Task<ActionResult> GetListJson(TestGroupListParam param)
        {
            TData<List<TestGroupEntity>> obj = await testGroupBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testgroup:search")]
        public async Task<ActionResult> GetPageListJson(TestGroupListParam param, Pagination pagination)
        {
            TData<List<TestGroupEntity>> obj = await testGroupBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestGroupEntity> obj = await testGroupBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testgroup:add,aimcpplaywright:testgroup:edit")]
        public async Task<ActionResult> SaveFormJson(TestGroupEntity entity)
        {
            TData<string> obj = await testGroupBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testgroup:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testGroupBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
