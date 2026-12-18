using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.APIInput.Suite
{
    public class SuiteEntityModel
    {
        public string? Id { get; set; }
        public string ProjectId { get; set; }
        public string Name { get; set; }
        public string URL { get; set; }
        public string Role { get; set; }
        public string SiteMap { get; set; }
        public string SiteMapPath { get; set; }
        public string AccountName { get; set; }
        public string Password { get; set; }
        public string OTPKey { get; set; }
        public string WorkFlowId { get; set; }
        public int Count { get; set; } = 0;
        public int Pass { get; set; } = 0;
        public int Fail { get; set; } = 0;
        public int Pending { get; set; } = 0;
        public int Running { get; set; } = 0;
        public int NoStartCount { get; set; } = 0;
        public int NoRunCount { get; set; } = 0;
        public int CancelledCount { get; set; } = 0;
        public DateTime? BaseCreateTime { get; set; }
        public DateTime? BaseModifyTime { get; set; }
        public int Maxmum { get; set; }
        public DateTime? RunTime { get; set; }
        public string? Description { get; set; }
        public string TestPhase { get; set; }
        public bool IsBVT { get; set; }
        public string Tester { get; set; }
    }
}
