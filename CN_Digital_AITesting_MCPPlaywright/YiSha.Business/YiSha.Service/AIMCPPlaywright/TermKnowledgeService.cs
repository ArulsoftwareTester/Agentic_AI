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
    /// 日 期：2025-07-07 15:39
    /// 描 述：服务类
    /// </summary>
    public class TermKnowledgeService :  RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TermKnowledgeEntity>> GetList(TermKnowledgeListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TermKnowledgeEntity>> GetPageList(TermKnowledgeListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list= await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TermKnowledgeEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TermKnowledgeEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TermKnowledgeEntity entity)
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
            await this.BaseRepository().Delete<TermKnowledgeEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TermKnowledgeEntity, bool>> ListFilter(TermKnowledgeListParam param)
        {
            var expression = LinqExtensions.True<TermKnowledgeEntity>();
            if (param != null)
            {
                if (!string.IsNullOrEmpty(param.ProjectId))
                {
                    expression = expression.And(x => x.ProjectId == param.ProjectId.ParseToLong());
                }
                if (!string.IsNullOrEmpty(param.KnowledgeName))
                {
                    expression = expression.And(x => x.TermKnowledge.Contains(param.KnowledgeName));
                }
                if (!string.IsNullOrEmpty(param.SuiteId))
                {
                    expression = expression.And(x => x.SuiteId == param.SuiteId.ParseToLong());
                }
                if (!string.IsNullOrEmpty(param.TestcaseName))
                {
                    expression = expression.And(x => x.TestCaseId == param.TestcaseName.ParseToLong());
                }
                if (!string.IsNullOrEmpty(param.StareCreateTime.ToString()))
                {
                    expression = expression.And(x => x.BaseCreateTime >= param.StareCreateTime);
                }
                if (!string.IsNullOrEmpty(param.EndCreateTime.ToString()))
                {
                    expression = expression.And(x => x.BaseCreateTime <= param.EndCreateTime);
                }
            }
            return expression;
        }
        #endregion
    }
}
