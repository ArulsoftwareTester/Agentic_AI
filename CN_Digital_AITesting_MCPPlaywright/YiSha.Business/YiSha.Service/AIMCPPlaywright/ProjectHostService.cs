using System;
using System.Collections.Generic;
using System.Linq;
using System.Linq.Expressions;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// ProjectHostService — data access for ProjectHost entities.
    /// Spec: rebuild-home-and-add-ai-native-project-host/spec.md Section 2 / Section 4.
    /// Wraps RepositoryFactory CRUD for ProjectHostEntity / ProjectHostStepEntity / ProjectHostStepOutputEntity.
    /// </summary>
    public class ProjectHostService : RepositoryFactory
    {
        #region ProjectHostEntity

        public async Task<List<ProjectHostEntity>> GetListAsync()
        {
            var list = await this.BaseRepository().FindList<ProjectHostEntity>(p => true);
            return list.OrderBy(p => p.BaseCreateTime).ToList();
        }

        public async Task<ProjectHostEntity> GetEntityAsync(long id)
        {
            return await this.BaseRepository().FindEntity<ProjectHostEntity>(id);
        }

        public async Task SaveProjectAsync(ProjectHostEntity entity)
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

        public async Task DeleteProjectAsync(long id)
        {
            await this.BaseRepository().Delete<ProjectHostEntity>(id);
        }

        #endregion

        #region ProjectHostStepEntity

        public async Task<List<ProjectHostStepEntity>> GetStepsByProjectAsync(long projectHostId)
        {
            var list = await this.BaseRepository().FindList<ProjectHostStepEntity>(
                s => s.ProjectHostId == projectHostId && s.BaseIsDelete == 0);
            return list.OrderBy(s => s.Wave).ToList();
        }

        public async Task<ProjectHostStepEntity> GetStepAsync(long stepEntityId)
        {
            return await this.BaseRepository().FindEntity<ProjectHostStepEntity>(stepEntityId);
        }

        public async Task<ProjectHostStepEntity> GetStepByStepIdAsync(long projectHostId, string stepId)
        {
            return await this.BaseRepository().FindEntity<ProjectHostStepEntity>(
                s => s.ProjectHostId == projectHostId && s.StepId == stepId && s.BaseIsDelete == 0);
        }

        public async Task SaveStepAsync(ProjectHostStepEntity entity)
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

        public async Task InsertStepsAsync(List<ProjectHostStepEntity> steps)
        {
            foreach (var step in steps)
            {
                await step.Create();
            }
            await this.BaseRepository().Insert<ProjectHostStepEntity>(steps);
        }

        #endregion

        #region ProjectHostStepOutputEntity

        public async Task<List<ProjectHostStepOutputEntity>> GetOutputsByStepAsync(long stepEntityId)
        {
            var list = await this.BaseRepository().FindList<ProjectHostStepOutputEntity>(
                o => o.StepId == stepEntityId && o.BaseIsDelete == 0);
            return list.OrderBy(o => o.SubmittedAt).ToList();
        }

        public async Task SaveOutputAsync(ProjectHostStepOutputEntity entity)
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

        #endregion
    }
}
