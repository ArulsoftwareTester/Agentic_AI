using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Extension;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// spec: harness-business-content-persist-to-db EF-migration
    ///
    /// HarnessCanonicalFileService — DB persistence layer for
    /// HarnessCanonicalFileEntity. Stores canonical file content (ontology.yaml,
    /// doc_rules.json, etc.) so the executor reads the same content across
    /// machines. DB is the truth; local files are cache.
    ///
    /// Python quarantine_manager._upsert_canonical_file_to_db now calls
    /// POST /api/Harness/SaveCanonicalFile which delegates to this service's
    /// UpsertByProjectAndFileNameAsync (EF Core, replaces raw SQL MERGE).
    /// </summary>
    public class HarnessCanonicalFileService : RepositoryFactory
    {
        /// <summary>
        /// Get a canonical file by ProjectId + FileName. Returns null if not found.
        /// </summary>
        public virtual async Task<HarnessCanonicalFileEntity> GetByProjectAndFileNameAsync(
            long projectId, string fileName)
        {
            if (projectId <= 0 || string.IsNullOrEmpty(fileName))
                return null;
            var list = await this.BaseRepository()
                .FindList<HarnessCanonicalFileEntity>(x =>
                    x.ProjectId == projectId
                    && x.FileName == fileName
                    && x.BaseIsDelete == 0);
            return list.FirstOrDefault();
        }

        /// <summary>
        /// List all canonical files for a project. Returns empty list if none.
        /// </summary>
        public virtual async Task<List<HarnessCanonicalFileEntity>> ListByProjectAsync(
            long projectId)
        {
            if (projectId <= 0) return new List<HarnessCanonicalFileEntity>();
            var list = await this.BaseRepository()
                .FindList<HarnessCanonicalFileEntity>(x =>
                    x.ProjectId == projectId
                    && x.BaseIsDelete == 0);
            return list
                .OrderByDescending(x => x.LastUpdatedTime)
                .ToList();
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Upsert a canonical file by ProjectId + FileName (EF Core).
        /// Replaces the Python-side direct SQL MERGE in quarantine_manager.
        /// _upsert_canonical_file_to_db — Python now calls POST /api/Harness/
        /// SaveCanonicalFile which delegates to this method.
        ///
        /// Behavior:
        ///   - Compute MD5 checksum of content
        ///   - If a row with same ProjectId + FileName exists:
        ///     - If checksum unchanged → no-op (skip update)
        ///     - Else → update Content, increment Version, update timestamps
        ///   - Else → Insert a new row with Version=1
        /// </summary>
        public virtual async Task<bool> UpsertByProjectAndFileNameAsync(
            long projectId,
            string fileName,
            string content,
            string source = "rule")
        {
            if (projectId <= 0 || string.IsNullOrEmpty(fileName) || content == null)
                return false;

            // Use basename to normalize (matches Python's Path(name).name)
            var fileNameOnly = System.IO.Path.GetFileName(fileName);

            var checksum = ComputeMd5(content);
            var existing = await GetByProjectAndFileNameAsync(projectId, fileNameOnly);
            if (existing != null)
            {
                // No-op if content unchanged (saves DB write + avoids bumping version)
                if (existing.Checksum == checksum)
                    return true;

                existing.Content = content;
                existing.Version = existing.Version + 1;
                existing.Source = source;
                existing.Checksum = checksum;
                existing.LastUpdatedTime = DateTime.Now;
                await existing.Modify();
                await this.BaseRepository().Update<HarnessCanonicalFileEntity>(existing);
                return true;
            }
            // Insert new row
            var entity = new HarnessCanonicalFileEntity
            {
                ProjectId = projectId,
                FileName = fileNameOnly,
                Content = content,
                Version = 1,
                Source = source ?? "rule",
                Checksum = checksum,
                LastUpdatedTime = DateTime.Now,
            };
            await entity.Create();
            await this.BaseRepository().Insert<HarnessCanonicalFileEntity>(entity);
            return true;
        }

        /// <summary>
        /// Compute MD5 hash of content (first 16 chars — quick "did content change?" check).
        /// </summary>
        private static string ComputeMd5(string content)
        {
            if (content == null) return "";
            using (var md5 = MD5.Create())
            {
                var bytes = md5.ComputeHash(Encoding.UTF8.GetBytes(content));
                var sb = new StringBuilder();
                for (int i = 0; i < bytes.Length; i++)
                {
                    sb.Append(bytes[i].ToString("x2"));
                    if (sb.Length >= 16) break;
                }
                return sb.ToString();
            }
        }
    }
}
