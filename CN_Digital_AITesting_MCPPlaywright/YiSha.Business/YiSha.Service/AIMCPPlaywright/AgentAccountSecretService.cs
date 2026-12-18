using System;
using System.Linq;
using System.Text;
using System.Data.Common;
using System.Linq.Expressions;
using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.Data.SqlClient;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-11 15:10
    /// 描 述：平台账号信息服务类
    /// </summary>
    public class AgentAccountSecretService : RepositoryFactory
    {
        #region 获取数据
        /// <summary>
        /// 根据TestCaseRunHistoryEntity查询相关AgentAccountSecretEntity
        /// </summary>
        /// <param name="testCaseRunHistoryEntity"></param>
        /// <returns></returns>
        public virtual async Task<AgentAccountSecretEntity> GetAgentAccountSecretByTestCaseRunHistoryEntity(TestCaseRunHistoryEntity testCaseRunHistoryEntity)
        {
            // 优先级 1: RunHistory.AgentAccountId (set by OrchestratorEngine on first run,
            // or by harness pipeline import via TestCaseEnqueueService). This is the
            // fastest path — direct PK lookup, no IQueryable.
            if (!testCaseRunHistoryEntity.AgentAccountId.IsNullOrZero())
            {
                return await this.BaseRepository().FindEntity<AgentAccountSecretEntity>(testCaseRunHistoryEntity.AgentAccountId);
            }

            // 读取 TestCaseEntity（供优先级 2/3/4 使用）
            TestCaseEntity testCase = null;
            if (!testCaseRunHistoryEntity.TestCaseId.IsNullOrZero())
            {
                testCase = await this.BaseRepository().FindEntity<TestCaseEntity>(testCaseRunHistoryEntity.TestCaseId);
            }

            // 优先级 2: TestCaseEntity.RoleId 精确匹配环境账号的 RoleId
            // P-Fix-RoleBasedSelection (2026-08-21): User-set Role on the test case page
            // is the strongest intent signal — it must drive account selection. This
            // runs BEFORE the AccountId fallback so that changing Role on the page
            // always re-selects an account matching the new Role, instead of being
            // masked by a previously-persisted AccountId.
            // Match rule: case-insensitive exact equality on RoleId.
            if (testCase != null && !string.IsNullOrEmpty(testCase.RoleId) && !testCaseRunHistoryEntity.EnvironmentId.IsNullOrZero())
            {
                var roleExpression = LinqExtensions.True<AgentAccountSecretEntity>()
                    .And(w => w.EnvironmentId == testCaseRunHistoryEntity.EnvironmentId)
                    .And(w => w.RoleId == testCase.RoleId);
                var roleMatch = this.BaseRepository().IQueryable(roleExpression).FirstOrDefault();
                if (roleMatch != null)
                {
                    return roleMatch;
                }
            }

            // 优先级 3: TestCaseEntity.AccountId (set by harness pipeline case_importer
            // via _resolve_default_account_id, or auto-persisted by OrchestratorEngine).
            // Durable link — survives RunHistory resets. Used when user has NOT set a
            // RoleId on the test case (or Role match found nothing).
            if (testCase != null && !testCase.AccountId.IsNullOrZero())
            {
                var byTestCaseAccount = await this.BaseRepository().FindEntity<AgentAccountSecretEntity>(testCase.AccountId);
                if (byTestCaseAccount != null)
                {
                    return byTestCaseAccount;
                }
            }

            // 优先级 4: EnvironmentId + Default/First (fallback selection logic).
            // P-Enhance-AutoSelectAdmin (2026-08-21): When none of the above resolve,
            // select from the environment's account list using the following priority:
            //   1. Only one account → use it
            //   2. Multiple accounts → prefer IsDefault=True (non-placeholder)
            //   3. Fallback → first non-placeholder account
            //   4. Last resort → IsDefault=True (including placeholder, legacy behavior)
            // NOTE: hardcoded "admin" string matching was removed — Role-based
            // selection is now driven by TestCaseEntity.RoleId (priority 2) instead of
            // guessing account roles by name.
            if (!testCaseRunHistoryEntity.EnvironmentId.IsNullOrZero())
            {
                var expression = LinqExtensions.True<AgentAccountSecretEntity>()
                    .And(w => w.EnvironmentId == testCaseRunHistoryEntity.EnvironmentId);

                // P-Fix-PlaceholderAccount (2026-08-17): Filter out placeholder account
                // names (INVALID!@#$, test, etc.) so the fallback never returns a
                // placeholder that CredentialValidator will reject.
                // Mirrors CredentialValidator.PlaceholderExact in
                // YiSha.Business/AIMCPPlaywright/CredentialValidator.cs.
                var placeholderNames = new[]
                {
                    "INVALID!@#$", "test", "test123", "password", "<placeholder>",
                    "TODO", "TBD", "changeme", "your_password_here", "xxx", "yyy"
                };

                // Get all non-placeholder accounts for this environment
                var allAccounts = this.BaseRepository().IQueryable(
                    expression.And(w => !placeholderNames.Contains(w.AccountName)))
                    .ToList();

                if (allAccounts.Count == 1)
                {
                    // Only one account — use it
                    return allAccounts[0];
                }

                if (allAccounts.Count > 1)
                {
                    // Prefer IsDefault=True (non-placeholder)
                    var defaultAccount = allAccounts.FirstOrDefault(a => a.IsDefault == true);
                    if (defaultAccount != null)
                    {
                        return defaultAccount;
                    }

                    // Fallback: first account
                    return allAccounts[0];
                }

                // Last resort: if no non-placeholder account exists, return the
                // original IsDefault=True account (legacy behavior). This will be
                // caught by CredentialValidator and fail fast with a clear message.
                var legacyDefaultExpression = expression.And(w => w.IsDefault == true);
                return this.BaseRepository().IQueryable(legacyDefaultExpression).FirstOrDefault();
            }

            // 未找到账号
            return null;
        }
        public async Task<List<AgentAccountSecretEntity>> GetList(AgentAccountSecretListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<AgentAccountSecretEntity>> GetPageList(AgentAccountSecretListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<AgentAccountSecretEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<AgentAccountSecretEntity>(id);
        }

        /// <summary>
        /// Restore AccountName using B2 optimistic lock (Task 5: Account Snapshot Protection).
        /// Updates the row only if AccountName still matches <paramref name="currentAccountName"/>.
        /// If affected_rows == 0, a concurrent modification happened between the caller's
        /// SELECT and this UPDATE — caller should log skip_restore and NOT retry (avoid
        /// overwriting the concurrent case's legitimate change).
        /// </summary>
        /// <param name="accountId">Primary key of the AgentAccountSecret row.</param>
        /// <param name="snapshotAccountName">AccountName captured before the case ran.</param>
        /// <param name="currentAccountName">AccountName just re-read from the row.</param>
        /// <returns>Number of rows affected (0 = concurrent modification detected).</returns>
        public async Task<int> RestoreAccountNameOptimisticAsync(
            long accountId, string snapshotAccountName, string currentAccountName)
        {
            if (accountId <= 0 || string.IsNullOrEmpty(snapshotAccountName))
            {
                return 0;
            }
            // B2 optimistic lock: WHERE clause re-checks currentAccountName. If
            // another case modified the row between the caller's SELECT and
            // this UPDATE, affected_rows will be 0.
            string sql = "UPDATE AgentAccountSecret SET AccountName = @SnapshotName " +
                         "WHERE Id = @Id AND AccountName = @CurrentName";
            return await this.BaseRepository().ExecuteBySql(sql, new[]
            {
                new SqlParameter("@SnapshotName", snapshotAccountName),
                new SqlParameter("@Id", accountId),
                new SqlParameter("@CurrentName", currentAccountName ?? string.Empty)
            });
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(AgentAccountSecretEntity entity)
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

        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<AgentAccountSecretEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<AgentAccountSecretEntity, bool>> ListFilter(AgentAccountSecretListParam param)
        {
            var expression = LinqExtensions.True<AgentAccountSecretEntity>();
            if (param != null)
            {
                if (!param.AccountName.IsNullOrZero())
                {
                    expression = expression.And(w => w.AccountName.Contains(param.AccountName));
                }
                if (!param.EnvironmentId.IsNullOrZero())
                {
                    expression = expression.And(w => w.EnvironmentId == param.EnvironmentId);
                }
                else if (!param.ProjectId.IsNullOrZero())
                {
                    // 如果EnvironmentId不存在但ProjectId存在，需要查询该项目下所有环境的账号
                    // 由于AgentAccountSecretEntity没有直接关联ProjectId，需要通过EnvironmentEntity关联
                    // 这里先获取该项目下所有环境的ID，然后过滤账号
                    var environmentIds = this.BaseRepository().IQueryable<EnvironmentEntity>(LinqExtensions.True<EnvironmentEntity>())
                        .Where(e => e.ProjectId == param.ProjectId)
                        .Select(e => e.Id)
                        .ToList();
                    if (environmentIds.Any())
                    {
                        expression = expression.And(w => environmentIds.Contains(w.EnvironmentId.Value));
                    }
                    else
                    {
                        // 如果该项目下没有环境，返回空结果
                        expression = expression.And(w => false);
                    }
                }
                if (!param.IsDefault.IsNullOrZero())
                {
                    expression = expression.And(w => w.IsDefault == param.IsDefault);
                }
                if (!param.RoleId.IsNullOrZero())
                {
                    expression = expression.And(w => w.RoleId == param.RoleId);
                }
            }
            return expression;
        }
        #endregion
    }
}
