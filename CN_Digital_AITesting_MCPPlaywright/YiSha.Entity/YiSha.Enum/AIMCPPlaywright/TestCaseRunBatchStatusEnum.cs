using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
namespace YiSha.Enum.AIMCPPlaywright
{
    public enum TestCaseRunBatchStatusEnum
    {
        /// <summary>
        /// 0 --Pending 1 --Running 2 --Finish 3--Pause
        /// </summary>
        [Description("Pending")]
        Pending =0,
        [Description("Running")]
        Running =1,
        [Description("Finish")]
        Finish =2,
        [Description("Pause")]
        Pause =3
    }
}
