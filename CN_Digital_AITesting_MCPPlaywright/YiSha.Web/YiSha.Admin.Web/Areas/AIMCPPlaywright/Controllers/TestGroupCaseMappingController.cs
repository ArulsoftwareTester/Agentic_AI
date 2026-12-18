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
    public class TestGroupCaseMappingController :  BaseController
    {
        private TestGroupCaseMappingBLL testGroupCaseMappingBLL = new TestGroupCaseMappingBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testgroupcasemapping:view")]
        public ActionResult TestGroupCaseMappingIndex()
        {
            return View();
        }

        public ActionResult TestGroupCaseMappingForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testgroupcasemapping:search")]
        public async Task<ActionResult> GetListJson(TestGroupCaseMappingListParam param)
        {
            TData<List<TestGroupCaseMappingEntity>> obj = await testGroupCaseMappingBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testgroupcasemapping:search")]
        public async Task<ActionResult> GetPageListJson(TestGroupCaseMappingListParam param, Pagination pagination)
        {
            TData<List<TestGroupCaseMappingEntity>> obj = await testGroupCaseMappingBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestGroupCaseMappingEntity> obj = await testGroupCaseMappingBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testgroupcasemapping:add,aimcpplaywright:testgroupcasemapping:edit")]
        public async Task<ActionResult> SaveFormJson(TestGroupCaseMappingEntity entity)
        {
            TData<string> obj = await testGroupCaseMappingBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testgroupcasemapping:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testGroupCaseMappingBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
