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
    /// 日 期：2025-10-22 14:23
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TestCaseTempController :  BaseController
    {
        private TestCaseTempBLL testCaseTempBLL = new TestCaseTempBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:testcasetemp:view")]
        public ActionResult TestCaseTempIndex()
        {
            return View();
        }

        public ActionResult TestCaseTempForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcasetemp:search")]
        public async Task<ActionResult> GetListJson(TestCaseTempListParam param)
        {
            TData<List<TestCaseTempEntity>> obj = await testCaseTempBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:testcasetemp:search")]
        public async Task<ActionResult> GetPageListJson(TestCaseTempListParam param, Pagination pagination)
        {
            TData<List<TestCaseTempEntity>> obj = await testCaseTempBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TestCaseTempEntity> obj = await testCaseTempBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcasetemp:add,aimcpplaywright:testcasetemp:edit")]
        public async Task<ActionResult> SaveFormJson(TestCaseTempEntity entity)
        {
            TData<string> obj = await testCaseTempBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:testcasetemp:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await testCaseTempBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
