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
    /// TestCase whole-case validation service.
    ///
    /// Persists Stage 6.5 whole_case_validation results from the harness to DB,
    /// replacing sidecar JSON files as the authoritative store.
    /// Spec: whole_case_validation Stage 6.5 — Option C (DB persist).
    /// </summary>
    public class TestCaseValidationService : RepositoryFactory
    {
        #region Get data

        /// <summary>
        /// Get validation entity by primary key.
        /// </summary>
        public async Task<TestCaseValidationEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseValidationEntity>(id);
        }

        /// <summary>
        /// Get validation entity by TestCaseId (1:1 relationship).
        /// Returns null when the case has not been validated by harness yet.
        /// </summary>
        public async Task<TestCaseValidationEntity> GetByTestCaseId(long testCaseId)
        {
            if (testCaseId <= 0)
            {
                return null;
            }
            var expression = LinqExtensions.True<TestCaseValidationEntity>();
            expression = expression.And(t => t.TestCaseId == testCaseId);
            var list = await this.BaseRepository().FindList(expression);
            return list.FirstOrDefault();
        }

        /// <summary>
        /// List validation entities by ProjectId (for project-level UI filtering).
        /// </summary>
        public async Task<List<TestCaseValidationEntity>> GetListByProjectId(long projectId, bool onlyShouldFail = false)
        {
            var expression = LinqExtensions.True<TestCaseValidationEntity>();
            if (projectId > 0)
            {
                expression = expression.And(t => t.ProjectId == projectId);
            }
            if (onlyShouldFail)
            {
                expression = expression.And(t => t.ShouldFail == true);
            }
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        /// <summary>
        /// List validation entities by HarnessRunGuid (trace which harness run
        /// produced each validation result).
        /// </summary>
        public async Task<List<TestCaseValidationEntity>> GetListByHarnessRunGuid(string harnessRunGuid)
        {
            if (string.IsNullOrEmpty(harnessRunGuid))
            {
                return new List<TestCaseValidationEntity>();
            }
            var expression = LinqExtensions.True<TestCaseValidationEntity>();
            expression = expression.And(t => t.HarnessRunGuid == harnessRunGuid);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        #endregion

        #region Submit data

        /// <summary>
        /// Save (insert or update) a validation entity.
        /// When entity.Id == 0 → Insert (new row).
        /// When entity.Id != 0 → Update (existing row, refresh BaseModifyTime).
        /// </summary>
        public async Task SaveForm(TestCaseValidationEntity entity)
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

        /// <summary>
        /// UPSERT by TestCaseId (1:1).
        /// If a validation row exists for the given TestCaseId, update its
        /// fields; otherwise insert a new row. This is the primary entry point
        /// for harness to persist validation results.
        /// </summary>
        public async Task<TestCaseValidationEntity> UpsertByTestCaseIdAsync(TestCaseValidationEntity entity)
        {
            if (entity == null || entity.TestCaseId <= 0)
            {
                return null;
            }

            var existing = await GetByTestCaseId(entity.TestCaseId);
            if (existing != null)
            {
                // Update existing row (preserve Id, refresh audit fields)
                existing.ProjectId = entity.ProjectId;
                existing.TotalWarnings = entity.TotalWarnings;
                existing.ShouldFail = entity.ShouldFail;
                existing.CategoryAFailCount = entity.CategoryAFailCount;
                existing.CategoryCountsJson = entity.CategoryCountsJson;
                existing.WarningsJson = entity.WarningsJson;
                existing.HarnessRunGuid = entity.HarnessRunGuid;
                existing.ValidatedAt = entity.ValidatedAt;
                existing.ValidatorVersion = entity.ValidatorVersion;
                await existing.Modify();
                await this.BaseRepository().Update(existing);
                return existing;
            }
            else
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
                return entity;
            }
        }

        /// <summary>
        /// Delete validation row by TestCaseId (soft delete via BaseIsDelete).
        /// Called when a TestCase is deleted to keep the 1:1 relationship consistent.
        /// </summary>
        public async Task DeleteByTestCaseId(long testCaseId)
        {
            var existing = await GetByTestCaseId(testCaseId);
            if (existing != null)
            {
                await this.BaseRepository().Delete(existing);
            }
        }

        #endregion
    }
}
