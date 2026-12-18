using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-06-09 13:03
    /// 描 述：实体查询类
    /// </summary>
    public class AccountListParam
    {
        public string URL { get; set; }
       public string Id { get; set; }
        public string Role { get; set; }

        public string SiteMap { get; set; }
        public string SiteMapPath { get; set; }
        public string AccountName { get; set; }
        public string Password { get; set; }
        public string OTPKey { get; set; }
        public string WorkFlowId { get; set; }
        public string AccountId { get; set; }
        public string LibraryId { get; set; }
    }
}
