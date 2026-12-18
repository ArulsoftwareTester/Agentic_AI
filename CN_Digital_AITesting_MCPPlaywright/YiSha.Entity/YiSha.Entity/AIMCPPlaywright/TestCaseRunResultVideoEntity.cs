using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations.Schema;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCaseRunResultVideoEntity")]
    public class TestCaseRunResultVideoEntity : BaseExtensionEntity
    {
        public string RunGuid { get; set; }
        public string VideoUrl { get; set; }
    }
}
