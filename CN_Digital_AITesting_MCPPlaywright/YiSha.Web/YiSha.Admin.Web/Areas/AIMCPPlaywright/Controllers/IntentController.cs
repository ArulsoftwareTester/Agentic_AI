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
    /// 日 期：2026-03-26 10:28
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class IntentController :  BaseController
    {
        private IntentBLL intentBLL = new IntentBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:intent:view")]
        public ActionResult IntentIndex()
        {
            return View();
        }

        public ActionResult IntentForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:intent:search")]
        public async Task<ActionResult> GetListJson(IntentListParam param)
        {
            TData<List<IntentEntity>> obj = await intentBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:intent:search")]
        public async Task<ActionResult> GetPageListJson(IntentListParam param, Pagination pagination)
        {
            TData<List<IntentEntity>> obj = await intentBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<IntentEntity> obj = await intentBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:intent:add,aimcpplaywright:intent:edit")]
        public async Task<ActionResult> SaveFormJson(IntentEntity entity)
        {
            TData<string> obj = await intentBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:intent:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await intentBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
