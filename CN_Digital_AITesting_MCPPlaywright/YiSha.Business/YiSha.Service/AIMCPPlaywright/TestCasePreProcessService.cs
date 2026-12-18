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
    /// 日 期：2025-05-09 13:58
    /// 描 述：服务类
    /// </summary>
    public class TestCasePreProcessService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TestCasePreProcessEntity>> GetList(TestCasePreProcessListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TestCasePreProcessEntity>> GetPageList(TestCasePreProcessListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestCasePreProcessEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCasePreProcessEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task CheckIsRepeated(long FileUploadId)
        {
            // 基于ProjectId、TestName、ExpectedResult和TestCaseDetail判断重复
            string sqlStr = @"update t1 
                              set t1.IsRepeated = 1 
                              from [dbo].[TestCasePreProcessEntity] t1
                              inner join [dbo].[TestCaseEntity] t2 
                              on t1.ProjectId = t2.ProjectId 
                              and t1.TestName = t2.TestName 
                              and t1.ExpectedResult = t2.ExpectedResult 
                              and t1.TestCaseDetail = t2.TestCaseDetail
                              where t1.FileUploadId = {0}";
            await this.BaseRepository().ExecuteBySql(string.Format(sqlStr, FileUploadId));
        }
        public async Task MakeSureImportBatchTestCase(long FileUploadId, Dictionary<string, long> moduleToLibraryMap, long ProjectId, long TestAccountId)
        {
            try
            {
                foreach (var module in moduleToLibraryMap)
                {
                    string moduleName = module.Key;
                    long libraryId = module.Value;
                    
                    // 使用参数化查询避免SQL注入
                    string insertSql = @"INSERT INTO [TestCaseEntity](Id,RunStatus,RunResult,IsLockQuery,ExpectedResult,LibraryId,AccountId,Module,Priority,Status,ProjectId,FileUploadId,TestId,TestName,TestCaseDetail,BaseCreateTime,BaseCreatorId,BaseVersion,BaseModifyTime,BaseModifierId,MD5,Preconditions,RoleId,NewCreate,IsAutomation) 
                        Select A.Id,0,0,0,A.ExpectedResult,@LibraryId,@TestAccountId,A.Module,A.Priority,A.Status,@ProjectId,A.FileUploadId,A.TestId,A.TestName,A.TestCaseDetail,A.BaseCreateTime,A.BaseCreatorId,A.BaseVersion,A.BaseModifyTime,A.BaseModifierId,A.MD5,A.Preconditions,A.Role,1,1 
                        From [TestCasePreProcessEntity] A 
                        Join [FileUploadEntity] B ON A.FileUploadId=B.Id  
                        where A.FileUploadId=@FileUploadId And A.IsRepeated=0 And B.UploadStatus=0 And A.Module=@Module";
                    
                    var parameters = new[]
                    {
                        new Microsoft.Data.SqlClient.SqlParameter("@LibraryId", libraryId),
                        new Microsoft.Data.SqlClient.SqlParameter("@TestAccountId", TestAccountId),
                        new Microsoft.Data.SqlClient.SqlParameter("@ProjectId", ProjectId),
                        new Microsoft.Data.SqlClient.SqlParameter("@FileUploadId", FileUploadId),
                        new Microsoft.Data.SqlClient.SqlParameter("@Module", moduleName)
                    };
                    
                    await this.BaseRepository().ExecuteBySql(insertSql, parameters);
                }
                
                // 添加更新文件上传状态的语句
                string updateSql = "UPDATE [FileUploadEntity] SET UploadStatus=1 where Id=@FileUploadId";
                var updateParams = new[]
                {
                    new Microsoft.Data.SqlClient.SqlParameter("@FileUploadId", FileUploadId)
                };
                await this.BaseRepository().ExecuteBySql(updateSql, updateParams);
            }
            catch (Exception ex)
            {
                LogHelper.Error(ex);
                throw;
            }
        }
        public async Task SaveForm(TestCasePreProcessEntity entity)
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
            await this.BaseRepository().Delete<TestCasePreProcessEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestCasePreProcessEntity, bool>> ListFilter(TestCasePreProcessListParam param)
        {
            var expression = LinqExtensions.True<TestCasePreProcessEntity>();
            if (param != null)
            {
                if (param.FileUploadId > 0)
                {
                    expression = expression.And(x => x.FileUploadId == param.FileUploadId);
                }
            }
            return expression;
        }
        #endregion
    }
}
