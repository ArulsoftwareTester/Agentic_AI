using System;
using System.Collections.Generic;
using System.Linq;
using System.Linq.Expressions;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 测试用例变量历史服务
    /// </summary>
    public class TestCaseVariableHistoryService : RepositoryFactory
    {
        #region 获取数据
        /// <summary>
        /// 获取变量历史列表
        /// </summary>
        /// <param name="param">查询参数</param>
        /// <returns>变量历史列表</returns>
        /// <remarks>
        /// 功能说明：根据查询参数获取变量历史列表
        /// 输入：
        /// - param：查询参数，包含TestCaseId、UserVarName、ChangeType等
        /// 输出：
        /// - 变量历史列表
        /// </remarks>
        public async Task<List<TestCaseVariableHistoryEntity>> GetList(TestCaseVariableHistoryListParam param)
        {
            var expression = LinqExtensions.True<TestCaseVariableHistoryEntity>();
            if (param != null)
            {
                if (param.TestCaseId != null)
                {
                    expression = expression.And(t => t.TestCaseId == param.TestCaseId);
                }
                if (!string.IsNullOrEmpty(param.UserVarName))
                {
                    expression = expression.And(t => t.UserVarName == param.UserVarName);
                }
                if (!string.IsNullOrEmpty(param.ChangeType))
                {
                    expression = expression.And(t => t.ChangeType == param.ChangeType);
                }
            }
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        /// <summary>
        /// 获取变量历史实体
        /// </summary>
        /// <param name="id">变量历史ID</param>
        /// <returns>变量历史实体</returns>
        /// <remarks>
        /// 功能说明：根据ID获取变量历史实体
        /// 输入：
        /// - id：变量历史ID
        /// 输出：
        /// - 变量历史实体
        /// </remarks>
        public async Task<TestCaseVariableHistoryEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseVariableHistoryEntity>(id);
        }

        /// <summary>
        /// 根据测试用例ID获取变量历史列表
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <returns>变量历史列表</returns>
        /// <remarks>
        /// 功能说明：根据测试用例ID获取所有相关的变量历史
        /// 输入：
        /// - testCaseId：测试用例ID
        /// 输出：
        /// - 变量历史列表
        /// </remarks>
        public async Task<List<TestCaseVariableHistoryEntity>> GetByTestCaseId(long testCaseId)
        {
            var expression = LinqExtensions.True<TestCaseVariableHistoryEntity>();
            expression = expression.And(t => t.TestCaseId == testCaseId);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }
        #endregion

        #region 提交数据
        /// <summary>
        /// 保存变量历史
        /// </summary>
        /// <param name="entity">变量历史实体</param>
        /// <remarks>
        /// 功能说明：保存变量历史，新增或更新
        /// 输入：
        /// - entity：变量历史实体
        /// </remarks>
        public async Task SaveForm(TestCaseVariableHistoryEntity entity)
        {
            if (entity.Id.IsNullOrZero())
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
            else
            {
                await entity.Modify();
                await this.BaseRepository().Update(entity);
            }
        }

        /// <summary>
        /// 删除变量历史
        /// </summary>
        /// <param name="ids">变量历史ID列表，逗号分隔</param>
        /// <remarks>
        /// 功能说明：根据ID列表删除变量历史
        /// 输入：
        /// - ids：变量历史ID列表，逗号分隔
        /// </remarks>
        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<TestCaseVariableHistoryEntity>(idArr);
        }

        /// <summary>
        /// 记录变量变更
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="userVarName">用户变量名</param>
        /// <param name="variableValue">变量值</param>
        /// <param name="changeType">变更类型</param>
        /// <param name="changer">变更人</param>
        /// <param name="changeReason">变更原因</param>
        /// <remarks>
        /// 功能说明：记录变量的变更历史
        /// 输入：
        /// - testCaseId：测试用例ID
        /// - userVarName：用户变量名
        /// - variableValue：变量值
        /// - changeType：变更类型
        /// - changer：变更人
        /// - changeReason：变更原因
        /// </remarks>
        public async Task RecordVariableChange(long testCaseId, string userVarName, string variableValue, string changeType, string changer, string changeReason)
        {
            var entity = new TestCaseVariableHistoryEntity
            {
                TestCaseId = testCaseId,
                UserVarName = userVarName,
                VariableValue = variableValue,
                ChangeType = changeType,
                ChangeTime = DateTime.Now,
                Changer = changer,
                ChangeReason = changeReason
            };
            await entity.Create();
            await this.BaseRepository().Insert(entity);
        }
        #endregion

        #region 私有方法
        #endregion
    }
}