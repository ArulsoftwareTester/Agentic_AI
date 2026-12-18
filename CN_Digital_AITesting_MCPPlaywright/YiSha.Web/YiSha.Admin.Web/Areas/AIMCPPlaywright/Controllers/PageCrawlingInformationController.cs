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
    /// 日 期：2025-12-16 14:30
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class PageCrawlingInformationController :  BaseController
    {
        private PageCrawlingInformationBLL pageCrawlingInformationBLL = new PageCrawlingInformationBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:pagecrawlinginformation:view")]
        public ActionResult PageCrawlingInformationIndex()
        {
            return View();
        }

        public ActionResult PageCrawlingInformationForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:pagecrawlinginformation:search")]
        public async Task<ActionResult> GetListJson(PageCrawlingInformationListParam param)
        {
            TData<List<PageCrawlingInformationEntity>> obj = await pageCrawlingInformationBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:pagecrawlinginformation:search")]
        public async Task<ActionResult> GetPageListJson(PageCrawlingInformationListParam param, Pagination pagination)
        {
            TData<List<PageCrawlingInformationEntity>> obj = await pageCrawlingInformationBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<PageCrawlingInformationEntity> obj = await pageCrawlingInformationBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:pagecrawlinginformation:add,aimcpplaywright:pagecrawlinginformation:edit")]
        public async Task<ActionResult> SaveFormJson(PageCrawlingInformationEntity entity)
        {
            TData<string> obj = await pageCrawlingInformationBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:pagecrawlinginformation:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await pageCrawlingInformationBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
