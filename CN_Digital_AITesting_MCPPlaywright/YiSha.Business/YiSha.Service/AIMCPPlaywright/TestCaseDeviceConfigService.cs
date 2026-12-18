using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// Data access for TestCaseDeviceConfig (spec:
    /// appium-device-routing-by-role-design §3.1-3.3).
    ///
    /// Lookup contract: GetByRoleId matches the trimmed RoleId on non-deleted
    /// rows only (BaseIsDelete = 0, same scope as the filtered unique index
    /// UX_TestCaseDeviceConfig_RoleId). The "active-only" read consumers rely on
    /// (IsActive=1) is enforced by TestCaseDeviceConfigBLL.GetEntityByRoleId.
    /// </summary>
    public class TestCaseDeviceConfigService : RepositoryFactory
    {
        /// <summary>
        /// Insert (Id unset → entity.Create() assigns the snowflake Id) or update.
        /// </summary>
        public virtual async Task SaveForm(TestCaseDeviceConfigEntity entity)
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

        /// <summary>
        /// Single non-deleted row by Id; null when unknown or soft-deleted.
        /// </summary>
        public virtual async Task<TestCaseDeviceConfigEntity> GetEntity(long id)
        {
            var entity = await this.BaseRepository().FindEntity<TestCaseDeviceConfigEntity>(
                e => e.Id == id && e.BaseIsDelete == 0);
            return entity;
        }

        /// <summary>
        /// Single non-deleted row by RoleId (any IsActive); null when absent.
        /// roleId must be trimmed by the caller (BLL normalizes).
        /// </summary>
        public virtual async Task<TestCaseDeviceConfigEntity> GetByRoleId(string roleId)
        {
            var entity = await this.BaseRepository().FindEntity<TestCaseDeviceConfigEntity>(
                e => e.RoleId == roleId && e.BaseIsDelete == 0);
            return entity;
        }

        /// <summary>
        /// Non-deleted list, newest first. keyword (when non-empty) filters
        /// RoleId by substring; includeInactive=false keeps active rows only.
        /// </summary>
        public virtual async Task<List<TestCaseDeviceConfigEntity>> GetList(string keyword, bool includeInactive)
        {
            var list = await this.BaseRepository().FindList<TestCaseDeviceConfigEntity>(e =>
                e.BaseIsDelete == 0
                && (includeInactive || e.IsActive)
                && (string.IsNullOrEmpty(keyword) || e.RoleId.Contains(keyword)));
            return list?.OrderByDescending(e => e.BaseCreateTime).ToList()
                   ?? new List<TestCaseDeviceConfigEntity>();
        }
    }
}
