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
    /// 日 期：2025-05-09 13:56
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class FileUploadController :  BaseController
    {
        private FileUploadBLL fileUploadBLL = new FileUploadBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:fileupload:view")]
        public ActionResult FileUploadIndex()
        {
            return View();
        }

        public ActionResult FileUploadForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:fileupload:search")]
        public async Task<ActionResult> GetListJson(FileUploadListParam param)
        {
            TData<List<FileUploadEntity>> obj = await fileUploadBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:fileupload:search")]
        public async Task<ActionResult> GetPageListJson(FileUploadListParam param, Pagination pagination)
        {
            TData<List<FileUploadEntity>> obj = await fileUploadBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<FileUploadEntity> obj = await fileUploadBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:fileupload:add,aimcpplaywright:fileupload:edit")]
        public async Task<ActionResult> SaveFormJson(FileUploadEntity entity)
        {
            TData<string> obj = await fileUploadBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:fileupload:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await fileUploadBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
