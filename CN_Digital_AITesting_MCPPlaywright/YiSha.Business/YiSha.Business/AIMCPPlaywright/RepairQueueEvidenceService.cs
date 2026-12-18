using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Repair-queue evidence reader for the case-detail API (spec:
    /// repair-cases-only-pipeline-drop-gates, subtask 5.3 — "human consumer").
    ///
    /// The Python harness pipeline writes
    /// ``notes/{project}/harness/repair_queue.json`` per project run. Flagged
    /// cases carry structured evidence entries; this service matches entries
    /// by case identity (entry.case_id == TestCaseEntity.TestName) so the
    /// existing case-detail endpoint (TestCaseController.GetTestcase) can
    /// attach them to the response. The frontend renders them as read-only
    /// rows inside the existing verification-results card — no new page, no
    /// new DB columns, no new API endpoint.
    ///
    /// Entry shapes handled (defensive — the artifact evolves):
    ///   - current: { case_id, step_no, root_cause, stage, evidence, suggested_fix,
    ///     fixable, entry_key, first_seen, last_verified } where evidence is
    ///     {type:"static", file, lines, excerpt} or {type:"probe", probe, target,
    ///     expected, actual, timestamp, screenshot?}
    ///   - legacy:  { case_id, reason } (top-level "flagged_cases" array)
    ///
    /// All failures are non-blocking (missing file / bad JSON → empty result).
    /// </summary>
    public static class RepairQueueEvidenceService
    {
        /// <summary>Max entries attached per case (a legacy queue may contain duplicate rows).</summary>
        private const int MaxEntriesPerCase = 10;

        private static string CmpRoot => CmpRepoPaths.CmpRoot;

        /// <summary>
        /// Load repair-queue entries matching the given case name for a project.
        /// Returns a normalized JArray (possibly empty — never null, never throws).
        /// </summary>
        /// <param name="projectId">Numeric project id (used to resolve the notes/{slug} directory).</param>
        /// <param name="caseName">Case identity (TestCaseEntity.TestName) matched against entry.case_id.</param>
        public static JArray GetEntriesForCase(long projectId, string caseName)
        {
            var empty = new JArray();
            if (projectId <= 0 || string.IsNullOrWhiteSpace(caseName))
            {
                return empty;
            }
            try
            {
                var path = ResolveQueuePath(projectId);
                if (path == null || !File.Exists(path))
                {
                    return empty;
                }
                // DateParseHandling.None: JSON.NET's default would parse ISO-8601
                // timestamps (last_verified, evidence.timestamp) into DateTime and
                // re-serialize them in server culture — the display contract must
                // carry the pipeline's original ISO strings unchanged.
                var queueJson = File.ReadAllText(path);
                JObject root;
                using (var reader = new JsonTextReader(new StringReader(queueJson))
                {
                    DateParseHandling = DateParseHandling.None
                })
                {
                    root = JObject.Load(reader);
                }
                var rawEntries = CollectRawEntries(root);
                var matched = new JArray();
                var seen = new HashSet<string>(StringComparer.Ordinal);
                foreach (var raw in rawEntries)
                {
                    if (!(raw is JObject obj))
                    {
                        continue;
                    }
                    var entryCaseId = obj.Value<string>("case_id");
                    if (string.IsNullOrEmpty(entryCaseId)
                        || !string.Equals(entryCaseId, caseName, StringComparison.OrdinalIgnoreCase))
                    {
                        continue;
                    }
                    var normalized = NormalizeEntry(obj);
                    // Dedup identical normalized rows (legacy queues repeat the
                    // same flagged case per pipeline stage artifact).
                    var key = normalized.ToString(Formatting.None);
                    if (!seen.Add(key))
                    {
                        continue;
                    }
                    matched.Add(normalized);
                    if (matched.Count >= MaxEntriesPerCase)
                    {
                        break;
                    }
                }
                return matched;
            }
            catch (Exception ex)
            {
                // Observability must not break case detail — log and return empty.
                LogHelper.Warn(
                    $"[RepairQueueEvidence] Failed to load entries for projectId={projectId}, " +
                    $"case='{caseName}' (non-blocking): {ex.Message}");
                return empty;
            }
        }

        /// <summary>Resolve notes/{slug}/harness/repair_queue.json from the project slug.</summary>
        private static string ResolveQueuePath(long projectId)
        {
            var projectBll = new ProjectBLL();
            var result = projectBll.GetEntity(projectId).GetAwaiter().GetResult();
            var name = result?.Data?.Name;
            if (string.IsNullOrWhiteSpace(name))
            {
                return null;
            }
            var slug = ProjectService.NormalizeProjectName(name);
            if (string.IsNullOrWhiteSpace(slug))
            {
                return null;
            }
            return Path.Combine(CmpRoot, "notes", slug, "harness", "repair_queue.json");
        }

        /// <summary>
        /// Gather raw entries from both shapes: current "entries" array and
        /// legacy "flagged_cases" array (converted so nothing is silently dropped).
        /// </summary>
        private static IEnumerable<JToken> CollectRawEntries(JObject root)
        {
            var entries = root["entries"] as JArray;
            if (entries != null && entries.Count > 0)
            {
                return entries;
            }
            var legacy = root["flagged_cases"] as JArray;
            if (legacy != null)
            {
                return legacy;
            }
            return Enumerable.Empty<JToken>();
        }

        /// <summary>
        /// Normalize one raw entry into a stable display contract:
        /// { stage, step_no, root_cause, evidence, suggested_fix, fixable,
        ///   last_verified }. suggested_fix is coerced to a string (the writer
        /// may emit a string or an action object). Legacy {case_id, reason}
        /// rows map to stage="import_postprocess" with no evidence.
        /// </summary>
        private static JObject NormalizeEntry(JObject raw)
        {
            var normalized = new JObject
            {
                ["stage"] = (string)raw["stage"] ?? "import_postprocess",
                ["step_no"] = raw["step_no"] != null ? raw["step_no"].Value<int?>() ?? 0 : 0,
                ["root_cause"] = (string)raw["root_cause"] ?? (string)raw["reason"] ?? string.Empty,
            };
            var evidence = raw["evidence"];
            if (evidence is JObject)
            {
                normalized["evidence"] = evidence;
            }
            else if (evidence is JArray && evidence.HasValues)
            {
                // Defensive: if the writer emitted multiple evidence objects,
                // keep the first one so the display contract stays single-object.
                normalized["evidence"] = evidence.First;
            }
            var fix = raw["suggested_fix"];
            if (fix != null && fix.Type != JTokenType.Null)
            {
                normalized["suggested_fix"] = fix.Type == JTokenType.String
                    ? fix.Value<string>()
                    : fix.ToString(Formatting.None);
            }
            var fixable = raw.Value<string>("fixable");
            if (!string.IsNullOrEmpty(fixable))
            {
                normalized["fixable"] = fixable;
            }
            var lastVerified = raw.Value<string>("last_verified");
            if (!string.IsNullOrEmpty(lastVerified))
            {
                normalized["last_verified"] = lastVerified;
            }
            return normalized;
        }
    }
}
