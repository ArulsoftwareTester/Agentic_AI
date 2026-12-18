using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.APIInput.BatchRun
{
    public class ModuleWithLockedCount
    {
        /// <summary>
        /// Module
        /// </summary>
        public string Module { get; set; }
        /// <summary>
        /// 项目ID
        /// </summary>
        public string ProjectId { get; set; }
        /// <summary>
        /// 锁定的case数量
        /// </summary>
        public int LockedCaseCount { get; set; }
        /// <summary>
        /// 测试人员
        /// </summary>
        public string Tester { get; set; }
    }
}
