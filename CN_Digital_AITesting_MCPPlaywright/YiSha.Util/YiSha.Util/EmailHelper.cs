using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Mail;
using System.Net.Mime;
using System.Text;

namespace YiSha.Util
{
    public static class EmailHelper
    {
        /// <summary>
        /// 发送邮件
        /// </summary>
        /// <param name="host"></param>
        /// <param name="port"></param>
        /// <param name="account"></param>
        /// <param name="password"></param>
        /// <param name="displayName"></param>
        /// <param name="to"></param>
        /// <param name="cc"></param>
        /// <param name="subject"></param>
        /// <param name="body"></param>
        /// <param name="attachments"></param>
        /// <param name="isHtml"></param>
        /// <param name="enableSsl"></param>
        /// <returns>if null then success else fail </returns>
        public static string Send(string host, int port, string account, string password, string displayName, List<string> to, List<string> cc, string subject, string body, List<string> attachments, bool isHtml = false, bool enableSsl = true)
        {

            MailMessage mailMsg = new MailMessage();//实例化对象
            mailMsg.From = new MailAddress(account, displayName);//源邮件地址和发件人
            mailMsg.Subject = subject;//发送邮件的标题
            //收件人地址
            if (to.Any())
            {
                foreach (var item in to)
                {
                    mailMsg.To.Add(new MailAddress(item));
                }
            }
            if (cc.Any())
            {
                foreach (var item in cc)
                {
                    mailMsg.CC.Add(new MailAddress(item));
                }
            }

            //附件
            if (attachments.Any())
            {
                foreach (var fileName in attachments)
                {
                    if (!string.IsNullOrEmpty(fileName) && FileHelper.SelectFile(fileName))
                    {

                        //附件
                        Attachment myAttachment = new System.Net.Mail.Attachment(fileName, MediaTypeNames.Application.Octet);

                        //MIME协议下的一个对象，用以设置附件的创建时间，修改时间以及读取时间  
                        ContentDisposition disposition = myAttachment.ContentDisposition;
                        disposition.CreationDate = File.GetCreationTime(fileName);
                        disposition.ModificationDate = File.GetLastWriteTime(fileName);
                        disposition.ReadDate = File.GetLastAccessTime(fileName);

                        //用smtpclient对象里attachments属性，添加上面设置好的myattachment  

                        mailMsg.Attachments.Add(myAttachment);
                    }
                }
            }
            mailMsg.Body = body;//发送邮件的内容
            //指定smtp服务地址（根据发件人邮箱指定对应SMTP服务器地址）
            SmtpClient client = new SmtpClient();//格式：smtp.126.com  smtp.164.com
            client.Host = host;
            //要用587端口
            client.Port = port;//端口
            //加密
            client.EnableSsl = enableSsl;
            //通过用户名和密码验证发件人身份
            client.Credentials = new NetworkCredential(account, password); // 
            //发送邮件
            try
            {
                client.Send(mailMsg);
                return string.Empty;
            }
            catch (SmtpException ex)
            {
                return ex.Message;
            }
        }

    }
}
