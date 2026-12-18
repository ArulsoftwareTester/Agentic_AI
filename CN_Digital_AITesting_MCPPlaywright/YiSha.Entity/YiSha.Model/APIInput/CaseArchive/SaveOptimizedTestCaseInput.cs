

namespace YiSha.Model.APIInput.CaseArchive
{
    public class SaveOptimizedTestCaseInput
    {
        public string Id { get; set; }


        /// <summary>
        /// 测试用例ID
        /// </summary>
        public string TestCaseId { get; set; }

        /// <summary>
        /// 优化后的测试用例详情
        /// </summary>
        public string OptimizedTestCaseDetail { get; set; }

        /// <summary>
        /// 优化后的预期结果
        /// </summary>
        public string OptimizedExpectedResult { get; set; }

        /// <summary>
        /// 优化后的前置条件
        /// </summary>
        public string OptimizedPreconditions { get; set; }

        /// <summary>
        /// 优化后的模块
        /// </summary>
        public string OptimizedModule { get; set; }

        /// <summary>
        /// 优化后的优先级
        /// </summary>
        public int? OptimizedPriority { get; set; }

        /// <summary>
        /// 优化后的角色ID
        /// </summary>
        public string OptimizedRoleId { get; set; }
    }
}
