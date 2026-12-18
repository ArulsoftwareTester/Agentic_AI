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
    /// 日 期：2026-02-03 10:37
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class BatchRunRelationShipController :  BaseController
    {
        private BatchRunRelationShipBLL batchRunRelationShipBLL = new BatchRunRelationShipBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:batchrunrelationship:view")]
        public ActionResult BatchRunRelationShipIndex()
        {
            return View();
        }

        public ActionResult BatchRunRelationShipForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:batchrunrelationship:search")]
        public async Task<ActionResult> GetListJson(BatchRunRelationShipListParam param)
        {
            TData<List<BatchRunRelationShipEntity>> obj = await batchRunRelationShipBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:batchrunrelationship:search")]
        public async Task<ActionResult> GetPageListJson(BatchRunRelationShipListParam param, Pagination pagination)
        {
            TData<List<BatchRunRelationShipEntity>> obj = await batchRunRelationShipBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<BatchRunRelationShipEntity> obj = await batchRunRelationShipBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:batchrunrelationship:add,aimcpplaywright:batchrunrelationship:edit")]
        public async Task<ActionResult> SaveFormJson(BatchRunRelationShipEntity entity)
        {
            TData<string> obj = await batchRunRelationShipBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:batchrunrelationship:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await batchRunRelationShipBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
