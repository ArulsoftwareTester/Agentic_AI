﻿﻿﻿using System;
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
    /// 日 期：2025-12-29 11:06
    /// 描 述：服务类
    /// </summary>
    public class CaseArchiveService :  RepositoryFactory
    {
        #region 获取数据
        public async Task<List<CaseArchiveEntity>> GetList(CaseArchiveListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<CaseArchiveEntity>> GetPageList(CaseArchiveListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list= await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<CaseArchiveEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<CaseArchiveEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(CaseArchiveEntity entity)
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
            await this.BaseRepository().Delete<CaseArchiveEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<CaseArchiveEntity, bool>> ListFilter(CaseArchiveListParam param)
        {
            var expression = LinqExtensions.True<CaseArchiveEntity>();
            if (param != null)
            {
                if (param.OptimizeBatchLogId.HasValue)
                {
                    expression = expression.And(t => t.OptimizeBatchLogId == param.OptimizeBatchLogId);
                }
                if (param.FileUploadId > 0)
                {
                    expression = expression.And(t => t.FileUploadId == param.FileUploadId);
                }
                if (!string.IsNullOrEmpty(param.testCaseId))
                {
                    expression = expression.And(t => t.TestId.Contains(param.testCaseId));
                }
                if (!string.IsNullOrEmpty(param.TestcaseName))
                {
                    expression = expression.And(t => t.TestName.Contains(param.TestcaseName));
                }
                if (!string.IsNullOrEmpty(param.TestStep))
                {
                    expression = expression.And(t => t.TestCaseDetail.Contains(param.TestStep));
                }
                if (!string.IsNullOrEmpty(param.Module))
                {
                    expression = expression.And(t => t.Module.Contains(param.Module));
                }
                if (!string.IsNullOrEmpty(param.Role))
                {
                    expression = expression.And(t => t.RoleId.Contains(param.Role));
                }
                if (!string.IsNullOrEmpty(param.Priority))
                {
                    expression = expression.And(t => t.Priority.ToString().Contains(param.Priority));
                }
            }
            return expression;
        }
        // 临时类用于包装字符串结果
        private class StringResult
        {
            public string Module { get; set; }
        }

        public async Task<List<string>> GetDistinctModules(string projectId)
        {
            string sql = "SELECT DISTINCT Module FROM [dbo].[TestCaseEntity] WHERE Module IS NOT NULL AND Module != '' ORDER BY Module";
            // 如果提供了projectId，则添加查询条件
            if (!string.IsNullOrEmpty(projectId) && long.TryParse(projectId, out long projectIdLong))
            {
                sql += $" AND ProjectId = {projectIdLong}";
            }
            sql += " ORDER BY Module";
            try
            {
                // 使用临时类StringResult来接收查询结果
                var resultList = await this.BaseRepository().FindList<StringResult>(sql);
                // 转换为字符串列表
                var moduleList = resultList.Select(r => r.Module).ToList();
                return moduleList;
            }
            catch (Exception ex)
            {
                throw;
            }
        }
        #endregion
    }
}
