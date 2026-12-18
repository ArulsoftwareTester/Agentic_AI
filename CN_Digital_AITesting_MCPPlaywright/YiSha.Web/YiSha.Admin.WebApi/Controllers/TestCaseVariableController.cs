using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// TestCaseVariable single-contract CRUD API (Phase B Task B7).
    ///
    /// Auth: handled by the global AuthorizeFilterAttribute (custom token filter),
    /// NOT by the standard ASP.NET Core [Authorize] attribute. The project does not
    /// call app.UseAuthorization(), so [Authorize] would throw InvalidOperationException.
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class TestCaseVariableController : ControllerBase
    {
        private readonly TestCaseVariableBLL testCaseVariableBLL = new TestCaseVariableBLL();

        #region 获取数据

        /// <summary>
        /// 获取指定 (TestCaseId, SuiteId) 的全部变量契约 (B7.3)
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID（可选，&lt;=0 时不参与筛选）</param>
        /// <returns>变量契约列表</returns>
        /// <remarks>
        /// 页面使用：StepEditor 进入时拉取已有契约行渲染表格。
        /// Mock数据：
        /// 输入：GET /TestCaseVariable/GetContracts?testCaseId=1&amp;suiteId=2
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Total": 1,
        ///   "Data": [
        ///     {
        ///       "Id": "1001",
        ///       "TestCaseId": "1",
        ///       "SuiteId": "2",
        ///       "step_no": 1,
        ///       "UserVarName": "btnName",
        ///       "ContractType": 1,
        ///       "OriginalValue": "",
        ///       "ResolvedValue": null
        ///     }
        ///   ]
        /// }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetContracts(long testCaseId, long suiteId = 0)
        {
            var result = await testCaseVariableBLL.GetContractsAsync(testCaseId, suiteId);
            return Ok(result);
        }

        #endregion

        #region 提交数据

        /// <summary>
        /// UPSERT 单条变量契约 (B7.1)
        /// 按 (TestCaseId, SuiteId, step_no) 定位行：存在则更新 UserVarName / ContractType，否则插入新行。
        /// </summary>
        /// <param name="input">契约输入</param>
        /// <returns>操作结果，Data 为实体 Id 字符串</returns>
        /// <remarks>
        /// 输入 Body：
        /// {
        ///   "TestCaseId": 1,
        ///   "SuiteId": 2,
        ///   "step_no": 3,
        ///   "UserVarName": "btnName",
        ///   "ContractType": "In"
        /// }
        /// 输出：
        /// { "Tag": 1, "Message": "", "Data": "1001" }
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> UpdateContract([FromBody] TestCaseVariableContractInput input)
        {
            var result = await testCaseVariableBLL.UpdateContractAsync(input);
            return Ok(result);
        }

        /// <summary>
        /// 删除单条变量契约 (B7.2)
        /// 按 (TestCaseId, SuiteId, step_no) 软删除匹配行。
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID（可选，&lt;=0 时不参与筛选）</param>
        /// <param name="stepNo">步骤序号</param>
        /// <returns>操作结果，Description 包含受影响行数</returns>
        /// <remarks>
        /// 输入：DELETE /TestCaseVariable/DeleteContract?testCaseId=1&amp;suiteId=2&amp;stepNo=3
        /// 输出：{ "Tag": 1, "Message": "", "Description": "Deleted 1 row(s)" }
        /// </remarks>
        [HttpDelete]
        public async Task<IActionResult> DeleteContract(long testCaseId, long suiteId, int stepNo)
        {
            var result = await testCaseVariableBLL.DeleteContractAsync(testCaseId, suiteId, stepNo);
            return Ok(result);
        }

        #endregion
    }
}
