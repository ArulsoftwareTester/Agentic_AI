using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations.Schema;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("LockTestCaseQueryEntity")]
    public class LockTestCaseQueryEntity: BaseTestCaseRunResultEntity
    {
        public bool IsStepLock { get; set; } = false;
        public int StepNo { get; set; }
        public int LockVersion { get; set; } = 0;
    }
}
