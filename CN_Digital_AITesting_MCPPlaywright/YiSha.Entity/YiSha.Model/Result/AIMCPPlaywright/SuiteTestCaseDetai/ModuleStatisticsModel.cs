using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.Result.AIMCPPlaywright.SuiteTestCaseDetai
{
    public class ModuleStatisticsModel
    {
        public string Module { get; set; }
        public string Tester { get; set; }
        public int Pass { get; set; } = 0;
        public int Fail { get; set; } = 0;

        public string PassRate { get; set; } = "0%";

        public string Completed { get; set; } = "0%";
    }
}
