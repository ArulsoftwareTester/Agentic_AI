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
    public class OptimizeInsightController :  BaseController
    {
        private OptimizeInsightBLL optimizeInsightBLL = new OptimizeInsightBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:optimizeinsight:view")]
        public ActionResult OptimizeInsightIndex()
        {
            return View();
        }

        public ActionResult OptimizeInsightForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:optimizeinsight:search")]
        public async Task<ActionResult> GetListJson(OptimizeInsightListParam param)
        {
            TData<List<OptimizeInsightEntity>> obj = await optimizeInsightBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:optimizeinsight:search")]
        public async Task<ActionResult> GetPageListJson(OptimizeInsightListParam param, Pagination pagination)
        {
            TData<List<OptimizeInsightEntity>> obj = await optimizeInsightBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<OptimizeInsightEntity> obj = await optimizeInsightBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:optimizeinsight:add,aimcpplaywright:optimizeinsight:edit")]
        public async Task<ActionResult> SaveFormJson(OptimizeInsightEntity entity)
        {
            TData<string> obj = await optimizeInsightBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:optimizeinsight:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await optimizeInsightBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
