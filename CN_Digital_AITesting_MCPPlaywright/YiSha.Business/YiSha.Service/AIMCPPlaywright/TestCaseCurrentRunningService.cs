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

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-16 13:38
    /// 描 述：服务类
    /// </summary>
    public class TestCaseCurrentRunningService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TestCaseCurrentRunningEntity>> GetList(TestCaseCurrentRunningListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }
      
        public async Task<List<TestCaseCurrentRunningEntity>> GetPageList(TestCaseCurrentRunningListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestCaseCurrentRunningEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseCurrentRunningEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TestCaseCurrentRunningEntity entity)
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
            await this.BaseRepository().Delete<TestCaseCurrentRunningEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestCaseCurrentRunningEntity, bool>> ListFilter(TestCaseCurrentRunningListParam param)
        {
            var expression = LinqExtensions.True<TestCaseCurrentRunningEntity>();
            if (param != null)
            {
                if (param.TestCaseId > 0)
                {
                    expression = expression.And(x => x.TestCaseId == param.TestCaseId);
                }
                if (param.EnvironmentId > 0)
                {
                    expression = expression.And(x => x.EnvironmentId == param.EnvironmentId);
                }
                if (param.ProjectId > 0)
                {
                    expression = expression.And(x => x.ProjectId == param.ProjectId);
                }
                if (param.ScreenName != null)
                {
                    expression = expression.And(x => x.ScreenName == param.ScreenName);
                }
                if (!param.SuiteId.IsNullOrZero())
                {
                    expression = expression.And(x => x.SuiteId == param.SuiteId);
                }
            }
            return expression;
        }

        /// <summary>
        ///
        /// </summary>
        /// <param name="testcaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        public async Task<TData> DeleteByTestCaseId(long testcaseId, string environmentId)
        {
            try
            {
                var expression = LinqExtensions.True<TestCaseCurrentRunningEntity>();
                expression = expression.And(a => a.TestCaseId == testcaseId);
                //是否有环境ID
                if (!string.IsNullOrWhiteSpace(environmentId))
                {
                    expression = expression.And(a => a.EnvironmentId == environmentId.ParseToLong());
                }
                await this.BaseRepository().Delete(expression);

                //string sql = $"Delete from [dbo].[TestCaseCurrentRunningEntity] where TestCaseId={testcaseId}";
                //var result = await this.BaseRepository().ExecuteBySql(sql);
                return new TData() { Tag = 1 };
            }
            catch (Exception ex)
            {
                return new TData() { Tag = 0, Message = ex.Message };
            }
        }

        /// <summary>
        /// P2.1 — 按 RunGuid 清理 TestCaseCurrentRunning 记录。
        ///
        /// 用途：close_browser 时 MCP 调用后端 /api/caserun/complete 通知 case 结束，
        /// 后端按 RunGuid 删除当前 running 记录，避免 case 结束后记录残留导致并发已满假象。
        ///
        /// 返回：受影响行数（deleted count）。找不到返回 0 也算成功（幂等）。
        /// </summary>
        public async Task<TData<int>> DeleteByRunGuid(string runGuid)
        {
            var result = new TData<int>();
            if (string.IsNullOrWhiteSpace(runGuid))
            {
                result.Tag = 0;
                result.Message = "runGuid 不能为空";
                return result;
            }
            try
            {
                var expression = LinqExtensions.True<TestCaseCurrentRunningEntity>();
                expression = expression.And(a => a.RunGuid == runGuid);
                var deleted = await this.BaseRepository().Delete(expression);
                result.Tag = 1;
                result.Data = deleted;
                result.Message = "deleted";
                return result;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                return result;
            }
        }
        #endregion
    }
}
