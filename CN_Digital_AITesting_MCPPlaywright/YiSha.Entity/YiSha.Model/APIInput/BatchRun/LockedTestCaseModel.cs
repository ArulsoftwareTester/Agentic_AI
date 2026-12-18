using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.APIInput.BatchRun
{
    /// <summary>
    /// 锁定测试用例模型
    /// </summary>
    public class LockedTestCaseModel
    {     /// <summary>
          /// 测试用例ID
          /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        /// <summary>
        /// 测试ID
        /// </summary>
        public string TestId { get; set; }

        /// <summary>
        /// 测试名称
        /// </summary>
        public string TestName { get; set; }

        /// <summary>
        /// 模块
        /// </summary>
        public string Module { get; set; }

        /// <summary>
        /// 优先级
        /// </summary>
        public int? Priority { get; set; }

        /// <summary>
        /// 运行结果
        /// </summary>
        public int? RunResult { get; set; }

        /// <summary>
        /// 运行状态
        /// </summary>
        public int? RunStatus { get; set; }

        /// <summary>
        /// 是否锁定查询
        /// </summary>
        public bool IsLockQuery { get; set; }

        /// <summary>
        /// 环境ID
        /// </summary>
        public string EnvironmentId { get; set; }

        /// <summary>
        /// 运行时间
        /// <summary>
        public DateTime? RunTime { get; set; }
        /// <summary>
        /// 是否自动化
        /// </summary>
        public int IsAutomation { get; set; }
        /// <summary>
        /// 请求解决
        /// </summary>
        public string Requestresolution { get; set; }
    }
}
