using System;
using System.Collections.Generic;
using System.IO;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// CQ Inventory API — spec §15.3 + §15.4 (Task 33.2).
    ///
    /// Surfaces the Competency Question inventory + coverage report produced by
    /// the harness pipeline so the frontend CqInventory page can visualize
    /// which CQs are covered by existing cases and which have zero coverage.
    ///
    /// Endpoint:
    ///   GET /api/cq/inventory?projectId={id}
    ///     Reads notes/{project}/harness/cq_inventory.json +
    ///                notes/{project}/harness/cq_coverage_report.json +
    ///                notes/{project}/harness/cq_rejected.json (optional)
    ///     and returns a merged { summary, suites, cqs, rejected } payload
    ///     (snake_case keys, matching the on-disk JSON shape).
    ///     Returns Tag=0 when the project or CQ files are not yet generated
    ///     (the frontend renders an empty state).
    ///
    /// Notes on serialization: the API pipeline uses Newtonsoft.Json with
    /// DefaultContractResolver (PascalCase by default). To keep the response
    /// keys aligned with the snake_case on-disk JSON (and the frontend TS
    /// interfaces), every DTO property carries an explicit [JsonProperty]
    /// attribute naming the snake_case key. The file-reading path uses
    /// JsonConvert.DeserializeObject so the same attributes drive both
    /// deserialization (snake_case JSON → POCO) and response serialization
    /// (POCO → snake_case JSON). Raw passthrough lists (cq_inventory.json,
    /// cq_rejected.json) use JArray so Newtonsoft serializes them verbatim.
    /// </summary>
    [Route("api/cq")]
    [ApiController]
    [AllowAnonymous]
    public class CqInventoryController
    {
        private readonly ProjectBLL _projectBLL;

        public CqInventoryController(ProjectBLL projectBLL = null)
        {
            _projectBLL = projectBLL ?? new ProjectBLL();
        }

        /// <summary>
        /// GET /api/cq/inventory?projectId={id}
        /// Returns merged CQ inventory + coverage + rejected payload.
        /// projectId can be a numeric DB id OR a pre-normalized project slug.
        /// </summary>
        [HttpGet("inventory")]
        public async Task<TData<CqInventoryPayload>> Inventory([FromQuery] string projectId)
        {
            if (string.IsNullOrWhiteSpace(projectId))
            {
                return new TData<CqInventoryPayload>
                {
                    Tag = 0,
                    Message = "projectId query parameter is required",
                };
            }

            // 1. Resolve project slug (e.g. "testing_coworker") from the DB.
            string projectSlug = await ResolveProjectNameAsync(projectId);
            if (string.IsNullOrEmpty(projectSlug) || projectSlug == "unknown")
            {
                return new TData<CqInventoryPayload>
                {
                    Tag = 0,
                    Message = $"Cannot resolve project for projectId={projectId}",
                };
            }

            // 2. Locate the harness notes directory for this project.
            string harnessDir = ResolveHarnessDir(projectSlug);
            string inventoryPath = Path.Combine(harnessDir, "cq_inventory.json");
            string coveragePath = Path.Combine(harnessDir, "cq_coverage_report.json");
            string rejectedPath = Path.Combine(harnessDir, "cq_rejected.json");

            if (!File.Exists(inventoryPath) && !File.Exists(coveragePath))
            {
                // Neither file exists — CQ pipeline stage has not run yet.
                return new TData<CqInventoryPayload>
                {
                    Tag = 0,
                    Message = $"CQ inventory not yet generated for project '{projectSlug}'. Run the harness pipeline first.",
                };
            }

            // 3. Read + merge the three JSON files (each read is independent —
            // a missing coverage/rejected file must not clobber the inventory).
            var payload = new CqInventoryPayload { project = projectSlug };

            JArray inventoryArray = null;
            try
            {
                inventoryArray = ReadJsonArray(inventoryPath);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[CqInventory] failed to read cq_inventory.json: {ex.Message}");
            }

            CqCoverageReport coverage = null;
            try
            {
                coverage = ReadCoverageReport(coveragePath);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[CqInventory] failed to read cq_coverage_report.json: {ex.Message}");
            }
            payload.coverage = coverage;

            JArray rejectedArray = null;
            try
            {
                rejectedArray = ReadJsonArray(rejectedPath);
            }
            catch (Exception ex)
            {
                // cq_rejected.json is optional (only produced when the quality
                // gate stage ran). Missing file → empty rejected list.
                LogHelper.Info($"[CqInventory] cq_rejected.json not available: {ex.Message}");
            }

            // 4. Build the merged summary + per-CQ covered flag for the
            // frontend list view (avoids the frontend having to walk the
            // coverage_report.suites[].cq_details[] tree to find a CQ).
            payload.summary = BuildSummary(inventoryArray, coverage);
            payload.cqs = BuildMergedCqs(inventoryArray, coverage);

            // Raw passthrough (for debugging / advanced frontend use). JArray
            // serializes verbatim via Newtonsoft, preserving the on-disk shape.
            payload.inventory = inventoryArray ?? new JArray();
            payload.rejected = rejectedArray ?? new JArray();

            return new TData<CqInventoryPayload>
            {
                Tag = 1,
                Data = payload,
            };
        }

        // ─── Helpers ──────────────────────────────────────────────────────

        /// <summary>
        /// Resolve the project slug (e.g. "testing_coworker") from the DB
        /// ProjectEntity.Name using the same normalization rule as
        /// PrecheckRerunBLL.ResolveProjectNameAsync.
        /// Accepts either a numeric projectId or a pre-normalized slug.
        /// </summary>
        private async Task<string> ResolveProjectNameAsync(string projectId)
        {
            // If the caller already passed a slug (non-numeric), use it directly.
            // This mirrors the OntologyController pattern which accepts the
            // project name verbatim.
            if (!long.TryParse(projectId, out var id))
            {
                return NormalizeSlug(projectId);
            }

            try
            {
                var result = await _projectBLL.GetEntity(id);
                if (result?.Data == null || string.IsNullOrEmpty(result.Data.Name))
                {
                    return "unknown";
                }
                return NormalizeSlug(result.Data.Name);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[CqInventory] ResolveProjectNameAsync failed for projectId={projectId}: {ex.Message}");
                return "unknown";
            }
        }

        // P-Fix-CopyDrift: delegates to canonical ProjectService.NormalizeProjectName
        // (was an inline copy of the simple slug rule).
        private static string NormalizeSlug(string name)
        {
            return ProjectService.NormalizeProjectName(name);
        }

        /// <summary>
        /// Resolve the absolute path to notes/{project}/harness/.
        /// Priority mirrors SemanticFeedbackController.ResolveFeedbackPath:
        ///   1. env var CQ_INVENTORY_REPO_ROOT (points to repo root)
        ///   2. walk up from ContentRootPath for a sibling
        ///      CN_Digital_AITesting_MCPPlaywrightCMP marker directory
        ///   3. fall back to a path relative to ContentRootPath
        /// </summary>
        private static string ResolveHarnessDir(string projectSlug)
        {
            string relativePath = Path.Combine(
                "CN_Digital_AITesting_MCPPlaywrightCMP",
                "notes", projectSlug, "harness");

            var envRoot = Environment.GetEnvironmentVariable("CQ_INVENTORY_REPO_ROOT");
            if (!string.IsNullOrEmpty(envRoot))
            {
                return Path.Combine(envRoot, relativePath);
            }

            var startDir = GlobalContext.HostingEnvironment?.ContentRootPath ?? AppContext.BaseDirectory;
            var dir = new DirectoryInfo(startDir);
            while (dir != null)
            {
                var markerDir = Path.Combine(dir.FullName, "CN_Digital_AITesting_MCPPlaywrightCMP");
                if (Directory.Exists(markerDir))
                {
                    return Path.Combine(dir.FullName, relativePath);
                }
                dir = dir.Parent;
            }
            return Path.Combine(startDir, relativePath);
        }

        private static JArray ReadJsonArray(string path)
        {
            if (!File.Exists(path)) return null;
            var token = JToken.Parse(File.ReadAllText(path, System.Text.Encoding.UTF8));
            return token as JArray;
        }

        private static CqCoverageReport ReadCoverageReport(string path)
        {
            if (!File.Exists(path)) return null;
            return JsonConvert.DeserializeObject<CqCoverageReport>(
                File.ReadAllText(path, System.Text.Encoding.UTF8));
        }

        /// <summary>
        /// Build the summary block. Prefer the coverage_report.summary when
        /// present; otherwise derive counts from the inventory list.
        /// </summary>
        private static CqSummary BuildSummary(JArray inventory, CqCoverageReport coverage)
        {
            if (coverage?.summary != null)
            {
                return coverage.summary;
            }
            // Fallback when coverage report is missing — only total_cqs is known.
            return new CqSummary
            {
                total_cqs = inventory?.Count ?? 0,
                covered_cqs = 0,
                zero_coverage = inventory?.Count ?? 0,
                coverage_rate = 0,
            };
        }

        /// <summary>
        /// Merge each inventory CQ with its covered flag + matched case names
        /// from the coverage report. Walks the suites[].cq_details[] tree to
        /// build a cq_id → details index, then attaches coverage info to each
        /// inventory CQ entry.
        /// </summary>
        private static List<CqDetail> BuildMergedCqs(JArray inventory, CqCoverageReport coverage)
        {
            // Index coverage details by cq_id (case-insensitive for tolerant lookup).
            var detailByCqId = new Dictionary<string, CqDetail>(StringComparer.OrdinalIgnoreCase);
            if (coverage?.suites != null)
            {
                foreach (var suite in coverage.suites)
                {
                    if (suite.cq_details == null) continue;
                    foreach (var d in suite.cq_details)
                    {
                        if (string.IsNullOrEmpty(d.cq_id)) continue;
                        if (!detailByCqId.ContainsKey(d.cq_id))
                        {
                            d.suite_name = d.suite_name ?? suite.suite_name;
                            d.domain_name = d.domain_name ?? suite.domain_name;
                            detailByCqId[d.cq_id] = d;
                        }
                    }
                }
            }

            var merged = new List<CqDetail>();
            if (inventory == null) return merged;

            foreach (var inv in inventory)
            {
                var cqId = inv.Value<string>("cq_id");
                var detail = new CqDetail
                {
                    cq_id = cqId,
                    domain_id = inv.Value<string>("domain_id"),
                    domain_name = inv.Value<string>("domain_name"),
                    question = inv.Value<string>("question"),
                    scenario = inv.Value<string>("scenario"),
                    page = inv.Value<string>("page"),
                };
                var related = inv["related_case_ids"] as JArray;
                detail.related_case_ids = ToStringList(related);

                if (!string.IsNullOrEmpty(cqId) && detailByCqId.TryGetValue(cqId, out var cov))
                {
                    detail.covered = cov.covered;
                    detail.matched_case_names = cov.matched_case_names ?? new List<string>();
                    detail.matched_case_indices = cov.matched_case_indices ?? new List<string>();
                    detail.suite_name = cov.suite_name ?? detail.suite_name;
                    detail.domain_name = cov.domain_name ?? detail.domain_name;
                }
                else
                {
                    detail.covered = false;
                    detail.matched_case_names = new List<string>();
                    detail.matched_case_indices = new List<string>();
                }
                merged.Add(detail);
            }
            return merged;
        }

        private static List<string> ToStringList(JArray arr)
        {
            var list = new List<string>();
            if (arr == null) return list;
            foreach (var item in arr)
            {
                if (item.Type == JTokenType.String) list.Add(item.Value<string>());
            }
            return list;
        }
    }

    // ─── DTOs (snake_case via [JsonProperty] — matches on-disk JSON + frontend) ─

    public class CqInventoryPayload
    {
        [JsonProperty("project")]
        public string project { get; set; }

        [JsonProperty("summary")]
        public CqSummary summary { get; set; }

        [JsonProperty("cqs")]
        public List<CqDetail> cqs { get; set; } = new List<CqDetail>();

        [JsonProperty("coverage")]
        public CqCoverageReport coverage { get; set; }

        [JsonProperty("inventory")]
        public JArray inventory { get; set; } = new JArray();

        [JsonProperty("rejected")]
        public JArray rejected { get; set; } = new JArray();
    }

    public class CqSummary
    {
        [JsonProperty("total_cqs")]
        public int total_cqs { get; set; }

        [JsonProperty("covered_cqs")]
        public int covered_cqs { get; set; }

        [JsonProperty("zero_coverage")]
        public int zero_coverage { get; set; }

        [JsonProperty("coverage_rate")]
        public double coverage_rate { get; set; }

        [JsonProperty("total_suites")]
        public int? total_suites { get; set; }

        [JsonProperty("suites_with_cases")]
        public int? suites_with_cases { get; set; }

        [JsonProperty("suites_zero_coverage")]
        public int? suites_zero_coverage { get; set; }

        [JsonProperty("total_cases")]
        public int? total_cases { get; set; }
    }

    public class CqCoverageReport
    {
        [JsonProperty("project")]
        public string project { get; set; }

        [JsonProperty("generated_at")]
        public string generated_at { get; set; }

        [JsonProperty("summary")]
        public CqSummary summary { get; set; }

        [JsonProperty("suites")]
        public List<CqSuite> suites { get; set; }
    }

    public class CqSuite
    {
        [JsonProperty("suite_name")]
        public string suite_name { get; set; }

        [JsonProperty("domain_id")]
        public string domain_id { get; set; }

        [JsonProperty("domain_name")]
        public string domain_name { get; set; }

        [JsonProperty("total_cqs")]
        public int total_cqs { get; set; }

        [JsonProperty("covered_cqs")]
        public int covered_cqs { get; set; }

        [JsonProperty("zero_coverage_cqs")]
        public List<CqZeroCoverage> zero_coverage_cqs { get; set; }

        [JsonProperty("case_count")]
        public int case_count { get; set; }

        [JsonProperty("has_cases")]
        public bool has_cases { get; set; }

        [JsonProperty("cq_details")]
        public List<CqDetail> cq_details { get; set; }
    }

    public class CqZeroCoverage
    {
        [JsonProperty("cq_id")]
        public string cq_id { get; set; }

        [JsonProperty("question")]
        public string question { get; set; }
    }

    public class CqDetail
    {
        [JsonProperty("cq_id")]
        public string cq_id { get; set; }

        [JsonProperty("domain_id")]
        public string domain_id { get; set; }

        [JsonProperty("domain_name")]
        public string domain_name { get; set; }

        [JsonProperty("question")]
        public string question { get; set; }

        [JsonProperty("scenario")]
        public string scenario { get; set; }

        [JsonProperty("page")]
        public string page { get; set; }

        [JsonProperty("covered")]
        public bool covered { get; set; }

        [JsonProperty("suite_name")]
        public string suite_name { get; set; }

        [JsonProperty("matched_case_names")]
        public List<string> matched_case_names { get; set; } = new List<string>();

        [JsonProperty("matched_case_indices")]
        public List<string> matched_case_indices { get; set; } = new List<string>();

        [JsonProperty("related_case_ids")]
        public List<string> related_case_ids { get; set; } = new List<string>();
    }
}
