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
    /// 日 期：2025-12-29 12:04
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class OptimizeBatchLogController :  BaseController
    {
        private OptimizeBatchLogBLL optimizeBatchLogBLL = new OptimizeBatchLogBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:optimizebatchlog:view")]
        public ActionResult OptimizeBatchLogIndex()
        {
            return View();
        }

        public ActionResult OptimizeBatchLogForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:optimizebatchlog:search")]
        public async Task<ActionResult> GetListJson(OptimizeBatchLogListParam param)
        {
            TData<List<OptimizeBatchLogEntity>> obj = await optimizeBatchLogBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:optimizebatchlog:search")]
        public async Task<ActionResult> GetPageListJson(OptimizeBatchLogListParam param, Pagination pagination)
        {
            TData<List<OptimizeBatchLogEntity>> obj = await optimizeBatchLogBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<OptimizeBatchLogEntity> obj = await optimizeBatchLogBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:optimizebatchlog:add,aimcpplaywright:optimizebatchlog:edit")]
        public async Task<ActionResult> SaveFormJson(OptimizeBatchLogEntity entity)
        {
            TData<string> obj = await optimizeBatchLogBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:optimizebatchlog:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await optimizeBatchLogBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
