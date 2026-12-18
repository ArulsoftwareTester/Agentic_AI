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
    /// 日 期：2026-03-26 10:29
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class IntentMappingController :  BaseController
    {
        private IntentMappingBLL intentMappingBLL = new IntentMappingBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:intentmapping:view")]
        public ActionResult IntentMappingIndex()
        {
            return View();
        }

        public ActionResult IntentMappingForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:intentmapping:search")]
        public async Task<ActionResult> GetListJson(IntentMappingListParam param)
        {
            TData<List<IntentMappingEntity>> obj = await intentMappingBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:intentmapping:search")]
        public async Task<ActionResult> GetPageListJson(IntentMappingListParam param, Pagination pagination)
        {
            TData<List<IntentMappingEntity>> obj = await intentMappingBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<IntentMappingEntity> obj = await intentMappingBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:intentmapping:add,aimcpplaywright:intentmapping:edit")]
        public async Task<ActionResult> SaveFormJson(IntentMappingEntity entity)
        {
            TData<string> obj = await intentMappingBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:intentmapping:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await intentMappingBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
