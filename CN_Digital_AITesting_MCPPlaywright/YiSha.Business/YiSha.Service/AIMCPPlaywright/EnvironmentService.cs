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
    /// 日 期：2025-11-11 15:13
    /// 描 述：环境信息服务类
    /// </summary>
    public class EnvironmentService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<EnvironmentEntity>> GetList(EnvironmentListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<EnvironmentEntity>> GetPageList(EnvironmentListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public virtual async Task<EnvironmentEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<EnvironmentEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(EnvironmentEntity entity)
        {
            // 校验：在一个projectId下只能存在一个默认环境
            if (entity.IsDefault == true)
            {
                var expression = LinqExtensions.True<EnvironmentEntity>();
                expression = expression.And(e => e.ProjectId == entity.ProjectId);
                expression = expression.And(e => e.IsDefault == true);
                
                // 如果是编辑操作，排除当前环境
                if (!entity.Id.IsNullOrZero())
                {
                    expression = expression.And(e => e.Id != entity.Id);
                }
                
                var existingDefaultEnvironment = await this.BaseRepository().FindEntity(expression);
                if (existingDefaultEnvironment != null)
                {
                    throw new Exception($"项目 {entity.ProjectId} 下已存在默认环境：{existingDefaultEnvironment.EnvironmentName}，一个项目只能有一个默认环境");
                }
            }
            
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
            await this.BaseRepository().Delete<EnvironmentEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<EnvironmentEntity, bool>> ListFilter(EnvironmentListParam param)
        {
            var expression = LinqExtensions.True<EnvironmentEntity>();
            if (param != null)
            {
                if (!param.EnvironmentName.IsNullOrZero())
                {
                    expression = expression.And(w => w.EnvironmentName.Contains(param.EnvironmentName));
                }
                if (!param.IsDefault.IsNullOrZero())
                {
                    expression = expression.And(w => w.IsDefault == param.IsDefault);
                }
                if (!param.TargetServerURL.IsNullOrZero())
                {
                    expression = expression.And(w => w.TargetServerURL.Contains(param.TargetServerURL));
                }
                if (!string.IsNullOrEmpty(param.ProjectId))
                {
                    expression = expression.And(w => w.ProjectId == param.ProjectId.ParseToLong());
                }
            }
            return expression;
        }
        #endregion
    }
}
