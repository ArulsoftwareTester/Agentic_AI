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
    /// 日 期：2025-12-29 12:03
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class CaseTempController :  BaseController
    {
        private CaseTempBLL caseTempBLL = new CaseTempBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:casetemp:view")]
        public ActionResult CaseTempIndex()
        {
            return View();
        }

        public ActionResult CaseTempForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:casetemp:search")]
        public async Task<ActionResult> GetListJson(CaseTempListParam param)
        {
            TData<List<CaseTempEntity>> obj = await caseTempBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:casetemp:search")]
        public async Task<ActionResult> GetPageListJson(CaseTempListParam param, Pagination pagination)
        {
            TData<List<CaseTempEntity>> obj = await caseTempBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<CaseTempEntity> obj = await caseTempBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:casetemp:add,aimcpplaywright:casetemp:edit")]
        public async Task<ActionResult> SaveFormJson(CaseTempEntity entity)
        {
            TData<string> obj = await caseTempBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:casetemp:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await caseTempBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
