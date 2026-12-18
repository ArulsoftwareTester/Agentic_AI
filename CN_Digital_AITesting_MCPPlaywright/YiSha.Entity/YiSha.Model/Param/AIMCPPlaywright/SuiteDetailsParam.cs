using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    public class SuiteDetailsParam : Pagination
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long? BatchRunId { get; set; }

        [Required(ErrorMessage = "EnvironmentId不能为空")]
        public long EnvironmentId { get; set; }

        public long? ProjectId { get; set; }
    }
}
