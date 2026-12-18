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
    /// 日 期：2022-03-30 10:38
    /// 描 述：控制器类
    /// </summary>
    [Area("SystemManage")]
    public class EmailSendListController : BaseController
    {
        private EmailSendListBLL emailSendListBLL = new EmailSendListBLL();
        private EmailSendBLL emailSendBLL = new EmailSendBLL();

        #region 视图功能
        [AuthorizeFilter("system:emailsendlist:view")]
        public ActionResult EmailSendListIndex()
        {
            return View();
        }

        public ActionResult EmailSendListForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("system:emailsendlist:search")]
        public async Task<ActionResult> GetListJson(EmailSendListListParam param)
        {
            TData<List<EmailSendListEntity>> obj = await emailSendListBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("system:emailsendlist:search")]
        public async Task<ActionResult> GetPageListJson(EmailSendListListParam param, Pagination pagination)
        {
            TData<List<EmailSendListEntity>> obj = await emailSendListBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<EmailSendListEntity> obj = await emailSendListBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("system:emailsendlist:add,system:emailsendlist:edit")]
        public ActionResult SaveFormJson(EmailSendListEntity entity)
        {
            TData<string> obj = emailSendListBLL.SaveForm(entity).Result;
            if (obj.Tag == 1)
            {
                //启动邮件发送线程
                Task.Factory.StartNew(async () =>
                {
                    await emailSendBLL.SendEmail();
                });
            }
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("system:emailsendlist:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await emailSendListBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
