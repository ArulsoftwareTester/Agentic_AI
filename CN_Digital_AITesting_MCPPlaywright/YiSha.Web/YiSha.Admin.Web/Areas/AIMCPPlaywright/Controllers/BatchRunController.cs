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
    /// 日 期：2026-01-29 16:13
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class BatchRunController :  BaseController
    {
        private BatchRunBLL batchRunBLL = new BatchRunBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:batchrun:view")]
        public ActionResult BatchRunIndex()
        {
            return View();
        }

        public ActionResult BatchRunForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:batchrun:search")]
        public async Task<ActionResult> GetListJson(BatchRunListParam param)
        {
            TData<List<BatchRunEntity>> obj = await batchRunBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:batchrun:search")]
        public async Task<ActionResult> GetPageListJson(BatchRunListParam param, Pagination pagination)
        {
            TData<List<BatchRunEntity>> obj = await batchRunBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<BatchRunEntity> obj = await batchRunBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:batchrun:add,aimcpplaywright:batchrun:edit")]
        public async Task<ActionResult> SaveFormJson(BatchRunEntity entity)
        {
            TData<string> obj = await batchRunBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:batchrun:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await batchRunBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
