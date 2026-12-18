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
    /// 日 期：2025-07-07 15:39
    /// 描 述：控制器类
    /// </summary>
    [Area("AIMCPPlaywright")]
    public class TermKnowledgeController :  BaseController
    {
        private TermKnowledgeBLL termKnowledgeBLL = new TermKnowledgeBLL();

        #region 视图功能
        [AuthorizeFilter("aimcpplaywright:termknowledge:view")]
        public ActionResult TermKnowledgeIndex()
        {
            return View();
        }

        public ActionResult TermKnowledgeForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:termknowledge:search")]
        public async Task<ActionResult> GetListJson(TermKnowledgeListParam param)
        {
            TData<List<TermKnowledgeEntity>> obj = await termKnowledgeBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("aimcpplaywright:termknowledge:search")]
        public async Task<ActionResult> GetPageListJson(TermKnowledgeListParam param, Pagination pagination)
        {
            TData<List<TermKnowledgeEntity>> obj = await termKnowledgeBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<TermKnowledgeEntity> obj = await termKnowledgeBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:termknowledge:add,aimcpplaywright:termknowledge:edit")]
        public async Task<ActionResult> SaveFormJson(TermKnowledgeEntity entity)
        {
            TData<string> obj = await termKnowledgeBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("aimcpplaywright:termknowledge:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await termKnowledgeBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
