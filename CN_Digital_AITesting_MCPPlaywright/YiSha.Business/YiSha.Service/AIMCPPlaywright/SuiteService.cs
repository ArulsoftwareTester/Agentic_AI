using System;
using System.Linq;
using System.Text;
using System.Data.Common;
using System.Linq.Expressions;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using Microsoft.IdentityModel.Tokens;
using Microsoft.Data.SqlClient;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-12 10:25
    /// 描 述：服务类
    /// </summary>
    public class SuiteService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<SuiteEntity>> GetList(SuiteListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<SuiteEntity>> GetPageList(SuiteListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<List<SuiteEntity>> GetPageListForSuiteList(SuiteListParam param, Pagination pagination, bool includeTestCaseIds)
        {
            var parameters = new List<DbParameter>();
            var whereParts = new List<string> { "ProjectId > 0" };

            if (param != null)
            {
                if (!string.IsNullOrEmpty(param.ProjectId))
                {
                    whereParts.Add("ProjectId = @ProjectId");
                    parameters.Add(new SqlParameter("@ProjectId", param.ProjectId.ParseToLong()));
                }
                if (!string.IsNullOrEmpty(param.Name))
                {
                    whereParts.Add("Name LIKE @Name");
                    parameters.Add(new SqlParameter("@Name", $"%{param.Name}%"));
                }
                if (!string.IsNullOrEmpty(param.TestCaseIds))
                {
                    var testCaseIdList = param.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries);
                    if (testCaseIdList.Length > 0)
                    {
                        var likeParts = new List<string>();
                        for (int i = 0; i < testCaseIdList.Length; i++)
                        {
                            var parameterName = $"@TestCaseId{i}";
                            likeParts.Add($"TestCaseIds LIKE {parameterName}");
                            parameters.Add(new SqlParameter(parameterName, $"%{testCaseIdList[i]}%"));
                        }
                        whereParts.Add($"({string.Join(" OR ", likeParts)})");
                    }
                }
                if (!string.IsNullOrEmpty(param.SuiteIds))
                {
                    var suiteIdList = TextHelper.SplitToArray<long>(param.SuiteIds, ',');
                    if (suiteIdList.Length > 0)
                    {
                        var suiteIdParameters = new List<string>();
                        for (int i = 0; i < suiteIdList.Length; i++)
                        {
                            var parameterName = $"@SuiteId{i}";
                            suiteIdParameters.Add(parameterName);
                            parameters.Add(new SqlParameter(parameterName, suiteIdList[i]));
                        }
                        whereParts.Add($"Id IN ({string.Join(",", suiteIdParameters)})");
                    }
                }
            }

            var whereClause = string.Join(" AND ", whereParts);
            var countSql = $"SELECT COUNT(1) AS Count FROM [dbo].[SuiteEntity] WHERE {whereClause}";
            var countResult = (await this.BaseRepository().FindList<CountResult>(countSql, parameters.ToArray())).FirstOrDefault();
            pagination.TotalCount = countResult?.Count ?? 0;

            var sortColumn = ResolveSuiteSortColumn(pagination.Sort);
            var sortDirection = string.Equals(pagination.SortType?.Trim(), "asc", StringComparison.OrdinalIgnoreCase) ? "ASC" : "DESC";
            var offset = Math.Max(pagination.PageIndex - 1, 0) * pagination.PageSize;

            var pageParameters = new List<DbParameter>(parameters)
            {
                new SqlParameter("@Offset", offset),
                new SqlParameter("@PageSize", pagination.PageSize)
            };

            var testCaseIdsColumn = includeTestCaseIds
                ? "TestCaseIds"
                : "CAST(NULL AS nvarchar(max)) AS TestCaseIds";

            var sql = $@"
SELECT Id, ProjectId, Name, Description, Maxmum, {testCaseIdsColumn}, Role, RunTime,
       TestPhase, IsBVT, DebugMode, DebugInfoLevel, EnableLoginMutex,
       BaseVersion, BaseModifyTime, BaseModifierId, BaseCreateTime, BaseCreatorId, BaseIsDelete
FROM [dbo].[SuiteEntity]
WHERE {whereClause}
ORDER BY {sortColumn} {sortDirection}
OFFSET @Offset ROWS FETCH NEXT @PageSize ROWS ONLY";

            var list = await this.BaseRepository().FindList<SuiteEntity>(sql, pageParameters.ToArray());
            return list.ToList();
        }

        public async Task<SuiteEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<SuiteEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(SuiteEntity entity)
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
            await this.BaseRepository().Delete<SuiteEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<SuiteEntity, bool>> ListFilter(SuiteListParam param)
        {
            var expression = LinqExtensions.True<SuiteEntity>();
            if (param != null)
            {
                if (!string.IsNullOrEmpty(param.ProjectId))
                {
                    expression = expression.And(t => t.ProjectId == param.ProjectId.ParseToLong() && t.ProjectId > 0);
                }
                if (!string.IsNullOrEmpty(param.Name))
                {
                    expression = expression.And(t => t.Name.Contains(param.Name) && t.Name != "");
                }
                if (!string.IsNullOrEmpty(param.TestCaseIds))
                {
                    // 拆分传入的TestCaseIds，检查套件的TestCaseIds是否包含任何一个
                    var testCaseIdList = param.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries);
                    if (testCaseIdList.Length > 0)
                    {
                        expression = expression.And(t => testCaseIdList.Any(id => t.TestCaseIds != null && t.TestCaseIds.Contains(id)));
                    }
                }
                if (!string.IsNullOrEmpty(param.SuiteIds))
                {
                    var suiteIdList = TextHelper.SplitToArray<long>(param.SuiteIds, ',');
                    if (suiteIdList.Length > 0)
                    {
                        expression = expression.And(t => suiteIdList.Contains(t.Id.Value));
                    }
                }
                expression = expression.And(t => t.ProjectId > 0);
            }
            return expression;
        }

        private static string ResolveSuiteSortColumn(string sort)
        {
            return sort?.Trim().ToLowerInvariant() switch
            {
                "name" => "Name",
                "basemodifytime" => "BaseModifyTime",
                "basecreatetime" => "BaseCreateTime",
                "runtime" => "RunTime",
                "projectid" => "ProjectId",
                _ => "Id"
            };
        }

        private class CountResult
        {
            public int Count { get; set; }
        }
        #endregion
    }
}
