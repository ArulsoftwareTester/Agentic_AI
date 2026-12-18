using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Web;

namespace YiSha.Model.APIInput.TestCaseResult
{
    public class TestCaseRunResultCreateInput
    {
        public string BatchDetailId { get; set; }
        public string Scheme { get; set; }
        public string TestCase { get; set; }
        public string Certificate { get; set; }
        public string TestSteps { get; set; }
        public string ExpectResult { get; set; }
        public string TestScript { get; set; }
        public string ActualResult { get; set; }
        public string MCPToolCallName { get; set; }
        public string MCPToolCallInput { get; set; }
        public int UseMCPToolCall { get; set; }
        public string DomeFileUrl { get; set; }
        public string ScreenShortUrl { get; set; }
        public string EnvironmentId { get; set; }
        public string TestCaseId { get; set; }
        /// <summary>
        /// 变量契约JSON字符串
        /// </summary>
        public string VariableContracts { get; set; }
        /// <summary>
        /// 生成阶段的测试脚本（包含用户变量名）
        /// </summary>
        public string GenPhase_TestScript { get; set; }
    }
}