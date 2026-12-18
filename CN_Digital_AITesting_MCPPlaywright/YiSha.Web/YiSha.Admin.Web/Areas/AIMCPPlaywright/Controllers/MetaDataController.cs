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
    /// 日 期：2025-05-14 16:56
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class MetaDataController :  BaseController
    {
        private MetaDataBLL metaDataBLL = new MetaDataBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:metadata:view")]
        public ActionResult MetaDataIndex()
        {
            return View();
        }

        public ActionResult MetaDataForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:metadata:search")]
        public async Task<ActionResult> GetListJson(MetaDataListParam param)
        {
            TData<List<MetaDataEntity>> obj = await metaDataBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:metadata:search")]
        public async Task<ActionResult> GetPageListJson(MetaDataListParam param, Pagination pagination)
        {
            TData<List<MetaDataEntity>> obj = await metaDataBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<MetaDataEntity> obj = await metaDataBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:metadata:add,aimcpplaywright:metadata:edit")]
        public async Task<ActionResult> SaveFormJson(MetaDataEntity entity)
        {
            TData<string> obj = await metaDataBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:metadata:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await metaDataBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
