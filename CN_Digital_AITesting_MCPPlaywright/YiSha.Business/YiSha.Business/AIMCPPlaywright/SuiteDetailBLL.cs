using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Model;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.SuiteTestCaseDetai;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 套件详情业务层（独立文件，避免冲突）
    /// </summary>
    public class SuiteDetailBLL
    {
        // 依赖原有SuiteService（仅调用，不修改）
        private readonly SuiteDetailService _suiteDetailService = new SuiteDetailService();
        private readonly TestCaseBLL _testCaseBLL = new TestCaseBLL();
        private readonly BatchRunRelationShipService _batchRunRelationShipService = new BatchRunRelationShipService();
    }
}