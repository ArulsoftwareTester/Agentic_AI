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
    public class EmailSendLogController :  BaseController
    {
        private EmailSendLogBLL emailSendLogBLL = new EmailSendLogBLL();

        #region 视图功能
        [AuthorizeFilter("system:emailsendlog:view")]
        public ActionResult EmailSendLogIndex()
        {
            return View();
        }

        public ActionResult EmailSendLogForm()
        {
            return View();
        }
        #endregion

        #region 获取数据
        [HttpGet]
        [AuthorizeFilter("system:emailsendlog:search")]
        public async Task<ActionResult> GetListJson(EmailSendLogListParam param)
        {
            TData<List<EmailSendLogEntity>> obj = await emailSendLogBLL.GetList(param);
            return Json(obj);
        }

        [HttpGet]
        [AuthorizeFilter("system:emailsendlog:search")]
        public async Task<ActionResult> GetPageListJson(EmailSendLogListParam param, Pagination pagination)
        {
            TData<List<EmailSendLogEntity>> obj = await emailSendLogBLL.GetPageList(param, pagination);
            return Json(obj);
        }

        [HttpGet]
        public async Task<ActionResult> GetFormJson(long id)
        {
            TData<EmailSendLogEntity> obj = await emailSendLogBLL.GetEntity(id);
            return Json(obj);
        }
        #endregion

        #region 提交数据
        [HttpPost]
        [AuthorizeFilter("system:emailsendlog:add,system:emailsendlog:edit")]
        public async Task<ActionResult> SaveFormJson(EmailSendLogEntity entity)
        {
            TData<string> obj = await emailSendLogBLL.SaveForm(entity);
            return Json(obj);
        }

        [HttpPost]
        [AuthorizeFilter("system:emailsendlog:delete")]
        public async Task<ActionResult> DeleteFormJson(string ids)
        {
            TData obj = await emailSendLogBLL.DeleteForm(ids);
            return Json(obj);
        }
        #endregion
    }
}
