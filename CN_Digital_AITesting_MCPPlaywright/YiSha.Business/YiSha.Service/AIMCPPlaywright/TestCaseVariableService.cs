using System;
using System.Collections.Generic;
using System.Linq;
using System.Linq.Expressions;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 测试用例变量服务
    /// </summary>
    public class TestCaseVariableService : RepositoryFactory
    {
        private DependencyResolverService _dependencyResolverService;

        public void SetDependencyResolverService(DependencyResolverService depResolver)
        {
            _dependencyResolverService = depResolver;
        }

        private DependencyResolverService GetDependencyResolverService()
        {
            if (_dependencyResolverService == null)
            {
                _dependencyResolverService = new DependencyResolverService(this);
            }
            return _dependencyResolverService;
        }

        #region 获取数据
        /// <summary>
        /// 获取变量契约列表
        /// </summary>
        /// <param name="param">查询参数</param>
        /// <returns>变量契约列表</returns>
        /// <remarks>
        /// 功能说明：根据查询参数获取变量契约列表
        /// 输入：
        /// - param：查询参数，包含TestCaseId、ContractType、UserVarName等
        /// 输出：
        /// - 变量契约列表
        /// </remarks>
        public async Task<List<TestCaseVariableEntity>> GetList(TestCaseVariableListParam param)
        {
            var expression = LinqExtensions.True<TestCaseVariableEntity>();
            if (param != null)
            {
                if (param.TestCaseId != null)
                {
                    expression = expression.And(t => t.TestCaseId == param.TestCaseId);
                }
                if (param.ContractType != null)
                {
                    expression = expression.And(t => t.ContractType == param.ContractType);
                }
                if (!string.IsNullOrEmpty(param.UserVarName))
                {
                    expression = expression.And(t => t.UserVarName == param.UserVarName);
                }
                if (!param.SuiteId.IsNullOrZero())
                {
                    expression = expression.And(t => t.SuiteId == param.SuiteId);
                }
                if (!string.IsNullOrEmpty(param.LastRunBatchGuid))
                {
                    expression = expression.And(t => t.LastRunBatchGuid == param.LastRunBatchGuid);
                }
            }
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        /// <summary>
        /// 获取变量契约实体
        /// </summary>
        /// <param name="id">变量契约ID</param>
        /// <returns>变量契约实体</returns>
        /// <remarks>
        /// 功能说明：根据ID获取变量契约实体
        /// 输入：
        /// - id：变量契约ID
        /// 输出：
        /// - 变量契约实体
        /// </remarks>
        public async Task<TestCaseVariableEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseVariableEntity>(id);
        }

        /// <summary>
        /// 根据测试用例ID获取变量契约列表
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <returns>变量契约列表</returns>
        /// <remarks>
        /// 功能说明：根据测试用例ID获取所有相关的变量契约
        /// 输入：
        /// - testCaseId：测试用例ID
        /// 输出：
        /// - 变量契约列表
        /// </remarks>
        public async Task<List<TestCaseVariableEntity>> GetByTestCaseId(long testCaseId, long suiteId = 0)
        {
            var expression = BuildTestCaseIdExpression(testCaseId);
            if (suiteId > 0)
            {
                expression = expression.And(t => t.SuiteId == suiteId);
            }
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        /// <summary>
        /// 根据套件ID获取变量契约列表
        /// </summary>
        /// <param name="suiteId">套件ID</param>
        /// <param name="contractType">契约类型（可选）</param>
        /// <returns>变量契约列表</returns>
        /// <remarks>
        /// 功能说明：根据套件ID获取所有相关的变量契约，支持按契约类型筛选
        /// 输入：
        /// - suiteId：套件ID
        /// - contractType：契约类型（可选），如 VariableContractTypeEnum.In 或 VariableContractTypeEnum.Out
        /// 输出：
        /// - 变量契约列表
        /// 页面使用：DynamicExecutionPlanModal组件调用，获取套件的变量契约
        /// </remarks>
        public async Task<List<TestCaseVariableEntity>> GetBySuiteId(long suiteId, VariableContractTypeEnum? contractType = null)
        {
            var expression = BuildSuiteIdExpression(suiteId, contractType);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        /// <summary>
        /// 根据 (TestCaseId, SuiteId, step_no) 获取单个变量契约（Phase B Task B7）
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID（&lt;=0 时不参与筛选）</param>
        /// <param name="stepNo">步骤序号</param>
        /// <returns>匹配的变量契约实体，未找到时返回 null</returns>
        /// <remarks>
        /// 功能说明：UPSERT/DELETE 单条契约时定位已有行。若同一 step_no 存在多行（不同 UserVarName/ContractType），
        /// 返回第一条匹配；前端按 step_no 单契约模型管理，故此场景下不会有多行。
        /// </remarks>
        public async Task<TestCaseVariableEntity> GetByTestCaseIdAndStepNo(long testCaseId, long suiteId, int stepNo)
        {
            var expression = LinqExtensions.True<TestCaseVariableEntity>();
            expression = expression.And(t => t.TestCaseId == testCaseId);
            if (suiteId > 0)
            {
                expression = expression.And(t => t.SuiteId == suiteId);
            }
            expression = expression.And(t => t.step_no == stepNo);
            expression = expression.And(t => t.BaseIsDelete == 0);
            var list = await this.BaseRepository().FindList(expression);
            return list?.FirstOrDefault();
        }

        /// <summary>
        /// 根据 (TestCaseId, SuiteId, step_no) 删除变量契约（Phase B Task B7.2）
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID（&lt;=0 时不参与筛选）</param>
        /// <param name="stepNo">步骤序号</param>
        /// <returns>受影响行数</returns>
        public async Task<int> DeleteByTestCaseIdAndStepNo(long testCaseId, long suiteId, int stepNo)
        {
            var strSql = @"UPDATE TestCaseVariableEntity 
                           SET BaseIsDelete = 1, BaseModifyTime = @modifyTime 
                           WHERE TestCaseId = @testCaseId AND step_no = @stepNo AND BaseIsDelete = 0";
            var parameters = new List<System.Data.Common.DbParameter>
            {
                new Microsoft.Data.SqlClient.SqlParameter("@testCaseId", testCaseId),
                new Microsoft.Data.SqlClient.SqlParameter("@stepNo", stepNo),
                new Microsoft.Data.SqlClient.SqlParameter("@modifyTime", DateTime.UtcNow)
            };
            if (suiteId > 0)
            {
                strSql += " AND SuiteId = @suiteId";
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@suiteId", suiteId));
            }
            return await this.BaseRepository().ExecuteBySql(strSql, parameters.ToArray());
        }
        #endregion

        #region 提交数据
        /// <summary>
        /// 保存变量契约
        /// </summary>
        /// <param name="entity">变量契约实体</param>
        /// <remarks>
        /// 功能说明：保存变量契约，新增或更新
        /// 输入：
        /// - entity：变量契约实体
        /// </remarks>
        public async Task SaveForm(TestCaseVariableEntity entity)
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

        public async Task UpdateResolvedValueAsync(long id, string resolvedValue, string lastRunBatchGuid)
        {
            if (id.IsNullOrZero())
            {
                return;
            }
            var strSql = @"UPDATE TestCaseVariableEntity 
                           SET ResolvedValue = @resolvedValue, LastRunGuid = @lastRunBatchGuid, BaseModifyTime = @modifyTime 
                           WHERE Id = @id";
            var parameters = new System.Data.Common.DbParameter[]
            {
                new Microsoft.Data.SqlClient.SqlParameter("@resolvedValue", resolvedValue ?? (object)System.DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@lastRunBatchGuid", lastRunBatchGuid ?? (object)System.DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@modifyTime", DateTime.UtcNow),
                new Microsoft.Data.SqlClient.SqlParameter("@id", id)
            };
            await this.BaseRepository().ExecuteBySql(strSql, parameters);
        }

        public async Task<bool> SaveResolvedValueAtomic(long variableId, string value,
            int expectedVersion, int source, string lastRunBatchGuid = null)
        {
            var newVersion = expectedVersion + 1;
            var strSql = @"UPDATE TestCaseVariableEntity 
                           SET ResolvedValue = @value, 
                               ResolvedValueVersion = @newVersion, 
                               ResolvedValueSource = @source,
                               LastRunGuid = @lastRunBatchGuid,
                               BaseModifyTime = @modifyTime 
                           WHERE Id = @id AND ResolvedValueVersion = @expectedVersion";
            var parameters = new System.Data.Common.DbParameter[]
            {
                new Microsoft.Data.SqlClient.SqlParameter("@value", value ?? (object)System.DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@newVersion", newVersion),
                new Microsoft.Data.SqlClient.SqlParameter("@source", source),
                new Microsoft.Data.SqlClient.SqlParameter("@lastRunBatchGuid", lastRunBatchGuid ?? (object)System.DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@modifyTime", DateTime.UtcNow),
                new Microsoft.Data.SqlClient.SqlParameter("@id", variableId),
                new Microsoft.Data.SqlClient.SqlParameter("@expectedVersion", expectedVersion)
            };
            var rowsAffected = await this.BaseRepository().ExecuteBySql(strSql, parameters);
            return rowsAffected > 0;
        }

        public async Task BatchUpdateResolvedValueAsync(List<(long Id, string ResolvedValue, string LastRunBatchGuid)> updates)
        {
            if (updates == null || !updates.Any())
            {
                LogHelper.Warn("[BatchUpdateResolvedValueAsync] Called with null or empty updates");
                return;
            }
            LogHelper.Info($"[BatchUpdateResolvedValueAsync] Called with {updates.Count} updates, Ids=[{string.Join(",", updates.Select(u => u.Id))}]");
            var validUpdates = updates.Where(u => u.Id > 0).ToList();
            if (!validUpdates.Any())
            {
                LogHelper.Warn($"[BatchUpdateResolvedValueAsync] No valid updates (all Ids are 0), raw updates: {string.Join(",", updates.Select(u => $"Id={u.Id},RV={u.ResolvedValue},RG={u.LastRunBatchGuid}"))}");
                return;
            }
            var modifyTime = DateTime.UtcNow;
            await this.BaseRepository().ExecuteTransAsync(async db =>
            {
                const int BATCH_SIZE = 50;
                for (int batchStart = 0; batchStart < validUpdates.Count; batchStart += BATCH_SIZE)
                {
                    var batch = validUpdates.Skip(batchStart).Take(BATCH_SIZE).ToList();
                    var setClauses = new List<string>();
                    var sqlParams = new List<System.Data.Common.DbParameter>
                    {
                        new Microsoft.Data.SqlClient.SqlParameter("@modifyTime", modifyTime)
                    };
                    for (int i = 0; i < batch.Count; i++)
                    {
                        setClauses.Add($"WHEN @id{i} THEN @resolvedValue{i}");
                        sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter($"@id{i}", batch[i].Id));
                        sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter($"@resolvedValue{i}", batch[i].ResolvedValue ?? (object)System.DBNull.Value));
                    }
                    var guidClauses = new List<string>();
                    for (int i = 0; i < batch.Count; i++)
                    {
                        guidClauses.Add($"WHEN @id{i} THEN @lastRunBatchGuid{i}");
                        sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter($"@lastRunBatchGuid{i}", batch[i].LastRunBatchGuid ?? (object)System.DBNull.Value));
                    }
                    var idParams = new List<string>();
                    for (int i = 0; i < batch.Count; i++)
                    {
                        idParams.Add($"@id{i}");
                    }
                    var strSql = $@"UPDATE TestCaseVariableEntity
                                   SET ResolvedValue = CASE Id {string.Join(" ", setClauses)} END,
                                       LastRunGuid = CASE Id {string.Join(" ", guidClauses)} END,
                                       BaseModifyTime = @modifyTime
                                   WHERE Id IN ({string.Join(", ", idParams)})";
                    await db.ExecuteBySql(strSql, sqlParams.ToArray());
                }
            });
            LogHelper.Info($"[BatchUpdateResolvedValueAsync] Committed {validUpdates.Count} updates successfully");

            var verifyDb = this.BaseRepository();
            foreach (var upd in validUpdates.Take(3))
            {
                var verifyEntity = await verifyDb.FindEntity<TestCaseVariableEntity>(upd.Item1);
                if (verifyEntity != null)
                {
                    LogHelper.Info($"[BatchUpdateResolvedValueAsync] Verify Id={upd.Item1}: ResolvedValue={verifyEntity.ResolvedValue}, LastRunBatchGuid={verifyEntity.LastRunBatchGuid}");
                }
                else
                {
                    LogHelper.Warn($"[BatchUpdateResolvedValueAsync] Verify failed: Id={upd.Item1} not found in DB");
                }
            }
        }

        public async Task BatchUpdateOriginalValueAsync(List<(long Id, string OriginalValue)> updates)
        {
            if (updates == null || !updates.Any())
            {
                return;
            }

            var validUpdates = updates.Where(u => u.Id > 0).ToList();
            if (!validUpdates.Any())
            {
                return;
            }

            var modifyTime = DateTime.UtcNow;
            await this.BaseRepository().ExecuteTransAsync(async db =>
            {
                const int BATCH_SIZE = 50;
                for (int batchStart = 0; batchStart < validUpdates.Count; batchStart += BATCH_SIZE)
                {
                    var batch = validUpdates.Skip(batchStart).Take(BATCH_SIZE).ToList();
                    var setClauses = new List<string>();
                    var sqlParams = new List<System.Data.Common.DbParameter>
                    {
                        new Microsoft.Data.SqlClient.SqlParameter("@modifyTime", modifyTime)
                    };
                    for (int i = 0; i < batch.Count; i++)
                    {
                        setClauses.Add($"WHEN @id{i} THEN @originalValue{i}");
                        sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter($"@id{i}", batch[i].Id));
                        sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter($"@originalValue{i}", batch[i].OriginalValue ?? (object)System.DBNull.Value));
                    }
                    var idParams = new List<string>();
                    for (int i = 0; i < batch.Count; i++)
                    {
                        idParams.Add($"@id{i}");
                    }
                    var strSql = $@"UPDATE TestCaseVariableEntity
                                   SET OriginalValue = CASE Id {string.Join(" ", setClauses)} END,
                                       BaseModifyTime = @modifyTime
                                   WHERE Id IN ({string.Join(", ", idParams)})";
                    await db.ExecuteBySql(strSql, sqlParams.ToArray());
                }
            });
            LogHelper.Info($"[BatchUpdateOriginalValueAsync] Committed {validUpdates.Count} OriginalValue updates successfully");
        }

        /// <summary>
        /// 删除变量契约
        /// </summary>
        /// <param name="ids">变量契约ID列表，逗号分隔</param>
        /// <remarks>
        /// 功能说明：根据ID列表删除变量契约
        /// 输入：
        /// - ids：变量契约ID列表，逗号分隔
        /// </remarks>
        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<TestCaseVariableEntity>(idArr);
        }

        /// <summary>
        /// 保存变量契约JSON
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID</param>
        /// <param name="variableContracts">变量契约JSON</param>
        /// <remarks>
        /// 功能说明：解析变量契约JSON并保存
        /// 实现步骤：
        /// 1. 先解析并校验变量契约
        /// 2. 在事务中删除现有契约并保存新契约（失败回滚）
        /// 输入：
        /// - testCaseId：测试用例ID
        /// - suiteId：套件ID
        /// - variableContracts：变量契约JSON字符串
        /// 页面使用：TestCaseDetail页面调用，保存测试用例的变量契约
        /// </remarks>
        public async Task SaveVariableContracts(long testCaseId, long suiteId, string variableContracts)
        {
            if (string.IsNullOrEmpty(variableContracts))
            {
                return;
            }

            VariableContracts variableContractsObj;
            try
            {
                // 使用 Newtonsoft.Json 解析，与前端保持一致
                variableContractsObj = Newtonsoft.Json.JsonConvert.DeserializeObject<VariableContracts>(variableContracts);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"Variable contract JSON parse failed, TestCaseId: {testCaseId}, SuiteId: {suiteId}, RawJSON: {variableContracts}", ex);
                throw new Exception($"Variable contract processing failed: {ex.Message}", ex);
            }

            var variables = variableContractsObj?.Variables ?? new List<VariableContract>();

            // 先做校验，避免“校验失败但旧数据已删除”
            await ValidateVariableContracts(testCaseId, suiteId, variables);

            // 删除+新增放入同一事务，保证原子性
            try
            {
                await this.BaseRepository().ExecuteTransAsync(async db =>
                {
                // BUGFIX: Filter by SuiteId and BaseIsDelete==0 to prevent:
                // 1. Cross-suite interference: contracts from other suites have the same
                //    (TestCaseId, ContractType, UserVarName, step_no) unique key but should
                //    not be loaded/deleted by this suite's save operation.
                // 2. Soft-deleted records: BuildTestCaseIdExpression previously loaded
                //    BaseIsDelete=1 rows, which still occupy the unique index. When a new
                //    row is INSERTed with the same key, the unique index is violated even
                //    though the soft-deleted row is logically gone. Filtering them out here
                //    ensures only active contracts participate in the lookup/orphan logic.
                var existingVariables = await db.FindList(BuildTestCaseIdAndSuiteIdExpression(testCaseId, suiteId));
                var existingList = existingVariables?.ToList() ?? new List<TestCaseVariableEntity>();

                /* Guard: empty incoming must not wipe existing contracts.
                 * Run Standard / enqueue may call Save with Variables=[] when steps lost parameter,
                 * which previously orphan-deleted AT2/AJ2 and broke suite dependency scheduling. */
                if (ShouldSkipEmptyContractOverwrite(variables.Count, existingList.Count))
                {
                    /* Only reads happened in this transaction so far, so exiting the
                     * lambda now makes the wrapper's commit an empty no-op — same net
                     * effect as the legacy rollback. Do NOT RollbackTrans here: the
                     * wrapper commits on normal completion and the context is disposed
                     * by Close(), so a manual rollback would break the commit flow. */
                    LogHelper.Warn(
                        $"SaveVariableContracts: skip empty overwrite that would delete {existingList.Count} existing contracts. " +
                        $"TestCaseId={testCaseId}, SuiteId={suiteId}");
                    return;
                }

                var existingLookup = new Dictionary<string, TestCaseVariableEntity>(StringComparer.OrdinalIgnoreCase);
                foreach (var ev in existingList)
                {
                    if (string.IsNullOrEmpty(ev.UserVarName)) continue;
                    var key = $"{(int)ev.ContractType}_{ev.UserVarName}_{ev.step_no ?? 0}";
                    // Prefer BaseIsDelete==0 (active) records over soft-deleted ones.
                    // If we already have an active record for this key, keep it.
                    // If the existing entry is soft-deleted and current is active, replace it.
                    if (!existingLookup.TryGetValue(key, out var currentEntry))
                    {
                        existingLookup[key] = ev;
                    }
                    else if (currentEntry.BaseIsDelete != 0 && ev.BaseIsDelete == 0)
                    {
                        existingLookup[key] = ev;
                    }
                }

                var incomingKeys = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                var migratedValues = new Dictionary<string, (string OriginalValue, string ResolvedValue, string LastRunBatchGuid)>(StringComparer.OrdinalIgnoreCase);

                foreach (var variable in variables)
                {
                    VariableContractTypeEnum contractType;
                    if (!System.Enum.TryParse<VariableContractTypeEnum>(variable.ContractType, true, out contractType))
                    {
                        throw new Exception($"Variable contract validation failed: invalid ContractType value: {variable.ContractType}");
                    }

                    string originalValue = variable.OriginalValue;
                    string resolvedValue = null;
                    var key = $"{(int)contractType}_{variable.UserVarName}_{variable.step_no ?? 0}";
                    incomingKeys.Add(key);

                    if (existingLookup.TryGetValue(key, out var existingVar))
                    {
                        if (string.IsNullOrEmpty(originalValue))
                        {
                            originalValue = existingVar.OriginalValue;
                        }
                        if (contractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(variable.UserVarName))
                        {
                        }

                        bool originalValueChanged = !string.IsNullOrEmpty(existingVar.OriginalValue)
                            && !string.IsNullOrEmpty(variable.OriginalValue)
                            && existingVar.OriginalValue != variable.OriginalValue;

                        string lastRunGuid = existingVar.LastRunBatchGuid;

                        if (!string.IsNullOrEmpty(variable.ResolvedValue))
                        {
                            resolvedValue = variable.ResolvedValue;
                        }
                        else
                        {
                            resolvedValue = existingVar.ResolvedValue;
                        }

                        existingVar.ContractType = contractType;
                        existingVar.McpParamName = !string.IsNullOrEmpty(variable.McpParamName) ? variable.McpParamName : existingVar.McpParamName;
                        existingVar.OriginalValue = originalValue;
                        existingVar.ResolvedValue = resolvedValue;
                        existingVar.LastRunBatchGuid = lastRunGuid;
                        existingVar.step_no = variable.step_no;
                        existingVar.SuiteId = suiteId;
                        // Restore soft-deleted records: if existingVar was BaseIsDelete=1 (soft-deleted),
                        // the unique index still blocks INSERTs. By restoring it to BaseIsDelete=0 and
                        // UPDATEing in place, we reuse the index slot instead of creating a duplicate.
                        if (existingVar.BaseIsDelete != 0)
                        {
                            existingVar.BaseIsDelete = 0;
                        }
                        SetBuiltinFields(existingVar, originalValue);
                        await existingVar.Modify();
                        await db.Update(existingVar);
                    }
                    else
                    {
                        // BUGFIX: UpdateContract API renames variables by (TestCaseId, SuiteId, step_no),
                        // but SaveVariableContracts matches by (TestCaseId, ContractType, UserVarName, step_no).
                        // When a variable is renamed via UpdateContract, the DB has the NEW name but the
                        // frontend ref may still have the OLD name. When SaveVariableContracts runs, the
                        // incoming OLD name doesn't match the DB's NEW name → INSERT path → duplicate key
                        // because the (TestCaseId, ContractType, step_no) slot is already occupied.
                        // Fix: before INSERT, check if there's an existing record with the same
                        // (TestCaseId, ContractType, step_no) but different UserVarName. If found, UPDATE
                        // it to the new name instead of INSERTing a duplicate.
                        var existingBySlot = existingList.FirstOrDefault(ev =>
                            ev.BaseIsDelete == 0 &&
                            ev.ContractType == contractType &&
                            ev.step_no == variable.step_no &&
                            !string.Equals(ev.UserVarName, variable.UserVarName, StringComparison.OrdinalIgnoreCase));
                        if (existingBySlot != null)
                        {
                            // Reuse this slot: UPDATE UserVarName instead of INSERT
                            existingBySlot.UserVarName = variable.UserVarName;
                            existingBySlot.McpParamName = !string.IsNullOrEmpty(variable.McpParamName) ? variable.McpParamName : existingBySlot.McpParamName;
                            existingBySlot.OriginalValue = originalValue;
                            existingBySlot.ResolvedValue = resolvedValue;
                            existingBySlot.SuiteId = suiteId;
                            SetBuiltinFields(existingBySlot, originalValue);
                            await existingBySlot.Modify();
                            await db.Update(existingBySlot);
                        }
                        else
                        {
                        if (string.IsNullOrEmpty(originalValue))
                        {
                            var migrateKey = $"{(int)contractType}_{variable.step_no ?? 0}";
                            if (migratedValues.TryGetValue(migrateKey, out var migrated))
                            {
                                originalValue = migrated.OriginalValue;
                            }
                            else
                            {
                                var closestMatch = existingList.FirstOrDefault(ev =>
                                    ev.ContractType == contractType &&
                                    ev.step_no == variable.step_no &&
                                    !incomingKeys.Contains($"{(int)ev.ContractType}_{ev.UserVarName}_{ev.step_no ?? 0}"));
                                if (closestMatch != null)
                                {
                                    originalValue = closestMatch.OriginalValue;
                                    migratedValues[$"{(int)contractType}_{variable.step_no ?? 0}"] = (closestMatch.OriginalValue, closestMatch.ResolvedValue, closestMatch.LastRunBatchGuid);
                                }
                            }
                        }

                        if (contractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(variable.UserVarName))
                        {
                        }

                        var testCaseVariable = new TestCaseVariableEntity
                        {
                            TestCaseId = testCaseId,
                            SuiteId = suiteId,
                            ContractType = contractType,
                            UserVarName = variable.UserVarName,
                            McpParamName = variable.McpParamName,
                            OriginalValue = originalValue,
                            ResolvedValue = resolvedValue,
                            LastRunBatchGuid = migratedValues.TryGetValue($"{(int)contractType}_{variable.step_no ?? 0}", out var mv) ? mv.LastRunBatchGuid : null,
                            step_no = variable.step_no
                        };
                        SetBuiltinFields(testCaseVariable, originalValue);
                        await testCaseVariable.Create();
                        await db.Insert(testCaseVariable);
                        } // end else (no slot-match)
                    }
                }

                var orphanedVariables = existingList.Where(ev =>
                    ev.BaseIsDelete == 0 &&  // Only orphan active records; skip already soft-deleted ones
                    !string.IsNullOrEmpty(ev.UserVarName) &&
                    !incomingKeys.Contains($"{(int)ev.ContractType}_{ev.UserVarName}_{ev.step_no ?? 0}")).ToList();

                foreach (var orphan in orphanedVariables)
                {
                    await db.Delete<TestCaseVariableEntity>(orphan.Id.Value);
                }
                }); // end ExecuteTransAsync

                GetDependencyResolverService().ClearCache(suiteId);
            }
            catch (Exception saveEx)
            {
                LogHelper.Error($"SaveVariableContracts failed for TestCaseId={testCaseId}: {saveEx.Message}");
                throw;
            }
        }

        /// <summary>
        /// When incoming variable list is empty but DB already has contracts, skip overwrite
        /// so orphan-delete does not wipe In/Out contracts (e.g. AT2/AJ2) used by suite scheduling.
        /// </summary>
        public static bool ShouldSkipEmptyContractOverwrite(int incomingVariableCount, int existingContractCount)
        {
            return incomingVariableCount == 0 && existingContractCount > 0;
        }

        /// <summary>
        /// 构建测试用例ID查询表达式
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <returns>查询表达式</returns>
        private Expression<Func<TestCaseVariableEntity, bool>> BuildTestCaseIdExpression(long testCaseId)
        {
            var expression = LinqExtensions.True<TestCaseVariableEntity>();
            expression = expression.And(t => t.TestCaseId == testCaseId);
            return expression;
        }

        /// <summary>
        /// Build a (TestCaseId, SuiteId) filter expression for SaveVariableContracts.
        ///
        /// IMPORTANT: Do NOT filter BaseIsDelete==0 here. Soft-deleted records (BaseIsDelete=1)
        /// still occupy the unique index IX_TestCaseVariableEntity_UniqueContract. If we filter
        /// them out, incoming variables with the same key will take the INSERT path and hit
        /// a duplicate key violation. Instead, we load ALL records (including soft-deleted),
        /// and in SaveVariableContracts we:
        ///   - Prefer BaseIsDelete==0 records in existingLookup
        ///   - Restore (un-delete) BaseIsDelete==1 records when UPDATEd by an incoming variable
        ///   - Only orphan-delete BaseIsDelete==0 records (skip already-deleted ones)
        /// </summary>
        private Expression<Func<TestCaseVariableEntity, bool>> BuildTestCaseIdAndSuiteIdExpression(long testCaseId, long suiteId)
        {
            var expression = LinqExtensions.True<TestCaseVariableEntity>();
            expression = expression.And(t => t.TestCaseId == testCaseId);
            if (suiteId > 0)
            {
                expression = expression.And(t => t.SuiteId == suiteId);
            }
            return expression;
        }

        /// <summary>
        /// 构建套件ID查询表达式
        /// </summary>
        /// <param name="suiteId">套件ID</param>
        /// <param name="contractType">契约类型（可选）</param>
        /// <returns>查询表达式</returns>
        private Expression<Func<TestCaseVariableEntity, bool>> BuildSuiteIdExpression(long suiteId, VariableContractTypeEnum? contractType = null)
        {
            var expression = LinqExtensions.True<TestCaseVariableEntity>();
            expression = expression.And(t => t.SuiteId == suiteId);
            // P-Fix-BaseIsDeleteFilter: YiSha BaseRepository().FindList does NOT auto-filter
            // BaseIsDelete for this entity. Without this filter, soft-deleted records are
            // returned, causing ValidateSuiteOutVariableUniquenessAsync to detect duplicates
            // from already-deleted records (runGuid evidence 2026-07-30 22:38).
            expression = expression.And(t => t.BaseIsDelete == 0);
            if (contractType != null)
            {
                expression = expression.And(t => t.ContractType == contractType);
            }
            return expression;
        }

        private void SetBuiltinFields(TestCaseVariableEntity entity, string originalValue)
        {
            var builtinManager = GlobalContext.ServiceProvider?.GetService<BuiltinVariableManager>() ?? BuiltinVariableManager.Instance;
            if (!string.IsNullOrEmpty(originalValue))
            {
                var detectedBuiltinVars = builtinManager.DetectBuiltinVariables(originalValue);
                entity.ContainsBuiltin = detectedBuiltinVars != null && detectedBuiltinVars.Any();
                entity.BuiltinExpression = entity.ContainsBuiltin
                    ? string.Join(",", detectedBuiltinVars)
                    : null;
            }
            else
            {
                entity.ContainsBuiltin = false;
                entity.BuiltinExpression = null;
            }
        }
        
        /// <summary>
        /// 验证变量契约输入
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID</param>
        /// <param name="variables">变量契约列表</param>
        /// <remarks>
        /// 功能说明：验证变量契约输入的合法性
        /// 验证规则：
        /// 1. ContractType 必须是 "In" 或 "Out"
        /// 2. UserVarName 不能为空
        /// 3. 不能存在重复的 UserVarName（排除当前测试用例的变量）
        /// 输入：
        /// - testCaseId：当前测试用例ID
        /// - suiteId：套件ID
        /// - variables：变量契约列表
        /// 输出：
        /// - 验证失败时抛出异常
        /// </remarks>
        private async Task ValidateVariableContracts(long testCaseId, long suiteId, List<VariableContract> variables)
        {
            if (variables == null || variables.Count == 0)
            {
                return;
            }
            
            var outUserVarNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            
            if (suiteId > 0)
            {
                var existingVariables = await this.BaseRepository().FindList<TestCaseVariableEntity>(
                    v => v.SuiteId == suiteId && 
                         v.ContractType == VariableContractTypeEnum.Out && 
                         v.TestCaseId != testCaseId);
                foreach (var existingVariable in existingVariables)
                {
                    outUserVarNames.Add(existingVariable.UserVarName);
                }
            }
            
            foreach (var variable in variables)
            {
                if (string.IsNullOrEmpty(variable.ContractType))
                {
                    throw new Exception("Variable contract validation failed: ContractType cannot be empty");
                }
                
                VariableContractTypeEnum contractType;
                if (!System.Enum.TryParse<VariableContractTypeEnum>(variable.ContractType, true, out contractType)
                    || !System.Enum.IsDefined(typeof(VariableContractTypeEnum), contractType))
                {
                    throw new Exception($"Variable contract validation failed: invalid ContractType value: {variable.ContractType}");
                }
                
                if (string.IsNullOrEmpty(variable.UserVarName))
                {
                    throw new Exception("Variable contract validation failed: UserVarName cannot be empty");
                }
                
                if (contractType == VariableContractTypeEnum.Out)
                {
                    if (outUserVarNames.Contains(variable.UserVarName))
                    {
                        // Suite-level Out variable uniqueness: each Out variable name must be
                        // unique within a suite. Duplicate names cause ambiguous value resolution
                        // at runtime (which case's value wins?). Block save with clear error so
                        // the user renames the variable.
                        throw new Exception($"Duplicate Out variable '{variable.UserVarName}' in suite scope (SuiteId={suiteId}). Each Out variable name must be unique within a suite. Please rename it in TestCaseId={testCaseId}.");
                    }
                    outUserVarNames.Add(variable.UserVarName);
                }
            }
        }
        #endregion

        #region 私有方法
        #endregion
    }
}