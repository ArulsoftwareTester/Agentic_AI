using System;
using System.Collections.Generic;
using System.Linq;
using System.Linq.Expressions;
using System.Reflection;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Extension;

// 移除无用的 YiSha.Util.Extension 引用（因为不再依赖Expressionable）
// using YiSha.Util.Extension;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 套件详情服务层（独立扩展，不修改原有SuiteService）
    /// </summary>
    public class SuiteDetailService : RepositoryFactory
    {
        /// <summary>
        /// 查询所有套件（改用.NET原生表达式，替代Expressionable）
        /// </summary>
        /// <returns>套件列表</returns>
        public async Task<List<SuiteEntity>> GetAllSuiteList()
        {
            // 原生写法：创建"恒为true"的表达式 → 查询所有数据（无过滤条件）
            Expression<Func<SuiteEntity, bool>> emptyExpression = t => true;
            var list = await BaseRepository().FindList(emptyExpression);
            return list.ToList();

        }

        /// <summary>
        /// 根据ID列表查询套件（改用.NET原生Contains，替代Expressionable.In）
        /// </summary>
        /// <param name="ids">ID列表</param>
        /// <returns>套件列表</returns>
        public async Task<List<SuiteEntity>> GetSuiteListByIds(List<long> ids)
        {
            // 1. 空列表直接返回，避免无效查询
            if (ids == null || ids.Count == 0)
            {
                return new List<SuiteEntity>();
            }

            // 2. 手动构建 "t.Id IN (ids)" 的表达式树（核心：解决CS1503）
            // 定义参数 t（代表SuiteEntity）
            ParameterExpression param = Expression.Parameter(typeof(SuiteEntity), "t");
            // 获取 t.Id 属性（非空long类型，无需转换）
            MemberExpression idProperty = Expression.Property(param, nameof(SuiteEntity.Id));
            // 定义常量：传入的ids列表
            ConstantExpression idsConstant = Expression.Constant(ids);
            // 获取 List<long>.Contains(long) 方法（精准匹配非空long类型）
            MethodInfo containsMethod = typeof(List<long>).GetMethod(
                nameof(List<long>.Contains),
                new[] { typeof(long) } // 严格匹配参数类型为long（非空）
            );
            UnaryExpression idValue = Expression.Convert(idProperty, typeof(long));
            // 构建方法调用：ids.Contains(t.Id)
            MethodCallExpression containsCall = Expression.Call(
                idsConstant,   // 调用者：ids列表
                containsMethod,// 调用的方法：Contains
                idValue     // 方法参数：t.Id（非空long，类型完全匹配）
            );

            // 3. 封装为最终的表达式树
            Expression<Func<SuiteEntity, bool>> inExpression =
                Expression.Lambda<Func<SuiteEntity, bool>>(containsCall, param);
            var list = await BaseRepository().FindList(inExpression);
            return list.ToList();
        }

        /// <summary>
        /// 根据BatchRunId获取锁定状态的测试用例数据
        /// </summary>
        /// <param name="batchRunId">批次运行ID</param>
        /// <param name="environmentId">环境ID</param>
        /// <param name="status">筛选状态：1=pass, 2=fail, 3=Request resolution不为空</param>
        /// <returns>锁定状态的测试用例数据列表</returns>
        public async Task<List<TestCaseRunHistoryEntity>> GetLockedTestCasesByBatchRunId(long batchRunId, string environmentId, int? status = null, string tester = null, string module = null)
        {
            try
            {
                // 1. 解析环境ID
                if (!long.TryParse(environmentId, out long envId))
                {
                    throw new Exception("环境ID格式无效");
                }

                // 2. 根据BatchRunId查询BatchRunEntity，获取SelectedTestCaseIds
                List<long> selectedTestCaseIds = new List<long>();
                var batchRunService = new BatchRunService();
                var batchRunEntity = await batchRunService.GetEntity(batchRunId);
                if (batchRunEntity != null && !string.IsNullOrEmpty(batchRunEntity.SelectedTestCaseIds))
                {
                    selectedTestCaseIds = batchRunEntity.SelectedTestCaseIds
                        .Split(',', StringSplitOptions.RemoveEmptyEntries)
                        .Select(id => id.Trim().ParseToLong())
                        .Where(id => id > 0)
                        .ToList();
                }

                // 3. 根据BatchRunId查询BatchRunRelationShipEntity获取Module和Tester
                var batchRunRelationShipService = new BatchRunRelationShipService();
                var relationShipList = await batchRunRelationShipService.GetList(new YiSha.Model.Param.AIMCPPlaywright.BatchRunRelationShipListParam { BatchRunId = batchRunId });
                if (relationShipList == null || relationShipList.Count == 0)
                {
                    return new List<TestCaseRunHistoryEntity>();
                }

                // 4. 根据tester参数筛选关系列表
                if (!string.IsNullOrEmpty(tester))
                {
                    relationShipList = relationShipList.Where(r => r.Tester == tester).ToList();
                    if (relationShipList.Count == 0)
                    {
                        return new List<TestCaseRunHistoryEntity>();
                    }
                }

                // 5. 获取所有Module并去重
                var modules = relationShipList.Select(r => r.Module ?? "未分类").Distinct().ToList();
                if (!modules.Any())
                {
                    return new List<TestCaseRunHistoryEntity>();
                }

                // 6. 如果指定了module参数，筛选模块
                if (!string.IsNullOrEmpty(module))
                {
                    var moduleList = module.Split(',', StringSplitOptions.RemoveEmptyEntries).Select(m => m.Trim()).ToList();
                    if (moduleList.Any())
                    {
                        // 只保留存在的模块（交集）
                        modules = modules.Intersect(moduleList).ToList();
                        if (!modules.Any())
                        {
                            return new List<TestCaseRunHistoryEntity>();
                        }
                    }
                }

                // 7. 根据Module批量查询测试用例
                var testCaseService = new TestCaseService();
                var testCaseParam = new YiSha.Model.Param.AIMCPPlaywright.TestCaseListParam { ModuleList = modules };
                var filteredTestCases = await testCaseService.GetList(testCaseParam);
                if (!filteredTestCases.Any())
                {
                    return new List<TestCaseRunHistoryEntity>();
                }

                // 8. 如果有用户勾选的测试用例，只保留这些测试用例
                if (selectedTestCaseIds.Any())
                {
                    filteredTestCases = filteredTestCases.Where(tc => selectedTestCaseIds.Contains(tc.Id.ParseToLong())).ToList();
                    if (!filteredTestCases.Any())
                    {
                        return new List<TestCaseRunHistoryEntity>();
                    }
                }

                // 9. 批量查询测试用例运行历史
                var testCaseIds = filteredTestCases.Select(tc => tc.Id.ParseToLong()).ToList();
                var testCaseRunHistoryService = new TestCaseRunHistoryEntityService();
                var runHistoryList = await testCaseRunHistoryService.GetListByTestCaseIds(testCaseIds, envId);

                // 10. 筛选锁定状态的测试用例，并根据status参数过滤
                var lockedTestCases = runHistoryList
                    .Where(rh => rh.IsLockQuery)
                    .Where(rh =>
                    {
                        if (!status.HasValue) return true;

                        switch (status.Value)
                        {
                            case 1: // pass
                                return rh.RunResult.ParseToInt() == 1;
                            case 2: // fail
                                return rh.RunResult.ParseToInt() == 2;
                            case 3: // Request resolution不为空
                                var testCase = filteredTestCases.FirstOrDefault(tc => tc.Id.ParseToLong() == rh.TestCaseId);
                                return testCase != null && !string.IsNullOrEmpty(testCase.Requestresolution);
                            default:
                                return true;
                        }
                    })
                    .ToList();

                return lockedTestCases;
            }
            catch (Exception ex)
            {
                YiSha.Util.LogHelper.Error(ex);
                throw;
            }
        }
    }
}