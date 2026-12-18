using System.Collections.Generic;
using System.ComponentModel.DataAnnotations;
using YiSha.Util.Model;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：ymw
    /// 日 期：2026-02-04 10:25
    /// 描 述：套件测试用例详情查询参数（-1标识全部套件）
    /// </summary>
    public class SuiteDetailListParam : Pagination
    {
        public List<string> Modules { get; set; } = new List<string>();

        [Required(ErrorMessage = "EnvironmentId不能为空")]
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
    }
}
