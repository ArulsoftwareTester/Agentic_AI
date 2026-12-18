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
    public class ProjectController :  BaseController
    {
        private ProjectBLL projectBLL = new ProjectBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:project:view")]
        public ActionResult ProjectIndex()
        {
            return View();
        }

        public ActionResult ProjectForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:project:search")]
        public async Task<ActionResult> GetListJson(ProjectListParam param)
        {
            TData<List<ProjectEntity>> obj = await projectBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:project:search")]
        public async Task<ActionResult> GetPageListJson(ProjectListParam param, Pagination pagination)
        {
            TData<List<ProjectEntity>> obj = await projectBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<ProjectEntity> obj = await projectBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:project:add,aimcpplaywright:project:edit")]
        public async Task<ActionResult> SaveFormJson(ProjectEntity entity)
        {
            TData<string> obj = await projectBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:project:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await projectBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
