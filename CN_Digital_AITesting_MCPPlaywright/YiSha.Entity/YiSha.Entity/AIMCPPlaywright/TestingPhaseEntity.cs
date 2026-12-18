using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations.Schema;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestingPhaseEntity")]
    public class TestingPhaseEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 测试阶段名称
        /// </summary>
        public string TestingPhaseName { get; set; }
        /// <summary>
        /// 项目ID
        /// </summary>
        public long ProjectId { get; set; }
    }
}
