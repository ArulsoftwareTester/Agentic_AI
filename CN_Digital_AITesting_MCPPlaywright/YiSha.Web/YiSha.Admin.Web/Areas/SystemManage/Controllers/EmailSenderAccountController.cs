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
using YiSha.Entity.SystemManage;
using YiSha.Business.SystemManage;
using YiSha.Model.Param.SystemManage;

namespace YiSha.Admin.Web.Areas.SystemManage.Controllers
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2022-03-30 10:37
    /// 描 述：控制器类
    /// </summary>
    [Area("SystemManage")]
    public class EmailSenderAccountController :  BaseController
    {
        private EmailSenderAccountBLL emailSenderAccountBLL = new EmailSenderAccountBLL();

        #region 视图功能
        [AuthorizeFilter("system:emailsenderaccount:view")]
        public ActionResult EmailSenderAccountIndex()
        {
            return View();
        }

        public ActionResult EmailSenderAccountForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("system:emailsenderaccount:search")]
        public async Task<ActionResult> GetListJson(EmailSenderAccountListParam param)
        {
            TData<List<EmailSenderAccountEntity>> obj = await emailSenderAccountBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("system:emailsenderaccount:search")]
        public async Task<ActionResult> GetPageListJson(EmailSenderAccountListParam param, Pagination pagination)
        {
            TData<List<EmailSenderAccountEntity>> obj = await emailSenderAccountBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<EmailSenderAccountEntity> obj = await emailSenderAccountBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("system:emailsenderaccount:add,system:emailsenderaccount:edit")]
        public async Task<ActionResult> SaveFormJson(EmailSenderAccountEntity entity)
        {
            TData<string> obj = await emailSenderAccountBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("system:emailsenderaccount:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await emailSenderAccountBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
