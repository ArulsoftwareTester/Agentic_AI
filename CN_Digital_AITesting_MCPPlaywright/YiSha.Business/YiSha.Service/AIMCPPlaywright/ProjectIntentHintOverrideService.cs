using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// P0: 项目级 IntentHint 覆写规则数据访问层。
    /// 提供按 ProjectId 加载覆写规则、匹配 stepDescription 等基础能力。
    /// </summary>
    public class ProjectIntentHintOverrideService : RepositoryFactory
    {
        /// <summary>
        /// 加载指定项目的全部启用的覆写规则，按 Priority 降序返回
        /// </summary>
        public virtual async Task<List<ProjectIntentHintOverrideEntity>> GetEnabledByProjectAsync(long projectId)
        {
            var list = await this.BaseRepository().FindList<ProjectIntentHintOverrideEntity>(
                e => e.BaseIsDelete == 0
                     && e.Enabled == true
                     && (e.ProjectId == projectId || e.ProjectId == 0));
            return list.OrderByDescending(e => e.Priority).ToList();
        }

        public async Task SaveForm(ProjectIntentHintOverrideEntity entity)
        {
            if (entity.Id > 0)
            {
                await this.BaseRepository().Update(entity);
            }
            else
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
        }
    }
}
