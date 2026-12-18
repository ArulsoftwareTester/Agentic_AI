using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Entity.SystemManage;
using YiSha.Model.Param.SystemManage;
using YiSha.Service.SystemManage;
using YiSha.Util;

namespace YiSha.Business.SystemManage
{
    public class EmailSendBLL
    {
        private EmailSenderAccountService emailSenderAccountService = new EmailSenderAccountService();
        private EmailSendListService emailSendListService = new EmailSendListService();
        private EmailSendLogService emailSendLogService = new EmailSendLogService();

        public async Task SendEmail()
        {
            var sendList = await emailSendListService.GetList(new EmailSendListListParam { IsSend = 0 });
            if (sendList.Any())
            {
                foreach (var sentItem in sendList)
                {
                    var act = await emailSenderAccountService.GetEntity(sentItem.SenderAccountId);
                    if (act != null)
                    {
                        var sendResult = EmailHelper.Send(
                            act.Host,
                            act.Port,
                            act.Account,
                            act.PassWord,
                            act.DisplayName,
                            sentItem.To.Split(";").ToList(),
                            sentItem.CC.Split(";").ToList(),
                            sentItem.Subject,
                            sentItem.Content,
                            sentItem.Attachment.Split(";").ToList(),
                            sentItem.IsHtml == 1
                            );
                        sentItem.IsSend = 1;
                        if (string.IsNullOrEmpty(sendResult))
                        {
                            sentItem.IsSuccess = 1;
                            await emailSendLogService.SaveForm(new EmailSendLogEntity
                            {
                                EmailId = sentItem.Id.Value,
                                SendStatus = 1,
                                Message = "发送成功"
                            });
                        }
                        else
                        {
                            sentItem.IsSuccess = 0;
                            await emailSendLogService.SaveForm(new EmailSendLogEntity
                            {
                                EmailId = sentItem.Id.Value,
                                SendStatus = 0,
                                Message = sendResult
                            });
                        }
                        await emailSendListService.SaveForm(sentItem);
                    }
                    else
                    {
                        await emailSendLogService.SaveForm(new EmailSendLogEntity
                        {
                            EmailId = sentItem.Id.Value,
                            SendStatus = 0,
                            Message = "未查询到发送账号"
                        });
                    }
                }
            }
        }
    }
}
