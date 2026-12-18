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
    /// 日 期：2025-05-12 10:24
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class LibraryController :  BaseController
    {
        private LibraryBLL libraryBLL = new LibraryBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:library:view")]
        public ActionResult LibraryIndex()
        {
            return View();
        }

        public ActionResult LibraryForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:library:search")]
        public async Task<ActionResult> GetListJson(LibraryListParam param)
        {
            TData<List<LibraryEntity>> obj = await libraryBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:library:search")]
        public async Task<ActionResult> GetPageListJson(LibraryListParam param, Pagination pagination)
        {
            TData<List<LibraryEntity>> obj = await libraryBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<LibraryEntity> obj = await libraryBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:library:add,aimcpplaywright:library:edit")]
        public async Task<ActionResult> SaveFormJson(LibraryEntity entity)
        {
            TData<string> obj = await libraryBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:library:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await libraryBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
