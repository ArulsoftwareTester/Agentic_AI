using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// Ontology API — Phase P1-E (harness-semantic-layer-solidification spec).
    ///
    /// Endpoints:
    ///   GET  /api/ontology/infer?project={name}    — return inferred ontology JSON (degradation strategy when user hasn't provided ontology)
    ///   POST /api/ontology/save                    — accept ontology JSON, validate, persist to config/scan_profiles/{project}.ontology.yaml
    ///   GET  /api/ontology/load?project={name}     — load stored ontology (404 if not configured)
    ///   POST /api/ontology/upload                  — multipart file upload (PRD/spec/API docs to improve inference), returns documents_dir path
    ///
    /// Implementation note: ontology inference + Pydantic validation live in the Python
    /// module `scripts/semantic_harness/_05_ontology/` (ontology_inference.py / ontology_loader.py).
    /// The C# backend invokes Python via Process.Start; when the Python module is not yet
    /// implemented, a fallback inferred ontology is returned so the frontend UI can still
    /// render with sensible pre-filled defaults.
    /// </summary>
    [Route("api/ontology")]
    [ApiController]
    [AllowAnonymous]
    public class OntologyController
    {
        OntologyBLL _bll = new OntologyBLL();
        // Used by the "auto" generation mode to query existing case count.
        TestCaseBLL _testCaseBLL = new TestCaseBLL();

        /// <summary>
        /// GET /api/ontology/infer?project={name}
        /// Returns inferred ontology JSON (page_dependencies / entities / test_data_naming / core_flows).
        /// Calls Python ontology_inference.py; falls back to a degraded inferred ontology on failure.
        /// </summary>
        [HttpGet("infer")]
        public async Task<TData<Dictionary<string, object>>> Infer([FromQuery] string project)
        {
            if (string.IsNullOrWhiteSpace(project))
            {
                return new TData<Dictionary<string, object>> { Tag = 0, Message = "project query parameter is required" };
            }
            return await _bll.InferAsync(project);
        }

        /// <summary>
        /// POST /api/ontology/save
        /// Body: OntologySaveRequest { project, ontology }
        /// Validates against Pydantic schema (via Python ontology_loader) and persists to
        /// config/scan_profiles/{project}.ontology.yaml.
        /// </summary>
        [HttpPost("save")]
        public async Task<TData<string>> Save([FromBody] OntologySaveRequest req)
        {
            if (req == null || string.IsNullOrWhiteSpace(req.Project))
            {
                return new TData<string> { Tag = 0, Message = "project field is required" };
            }
            if (req.Ontology == null)
            {
                return new TData<string> { Tag = 0, Message = "ontology field is required" };
            }
            return await _bll.SaveAsync(req.Project, req.Ontology);
        }

        /// <summary>
        /// GET /api/ontology/load?project={name}
        /// Loads stored ontology from config/scan_profiles/{project}.ontology.yaml.
        /// Returns Tag=0 (with descriptive message) if not configured, triggering inference on the frontend.
        /// </summary>
        [HttpGet("load")]
        public async Task<TData<Dictionary<string, object>>> Load([FromQuery] string project)
        {
            if (string.IsNullOrWhiteSpace(project))
            {
                return new TData<Dictionary<string, object>> { Tag = 0, Message = "project query parameter is required" };
            }
            return await _bll.LoadAsync(project);
        }

        /// <summary>
        /// POST /api/ontology/upload
        /// Multipart file upload. Accepts PRD/spec/API docs (.md, .docx, .yaml, .json, .xlsx, .csv, .png, .drawio)
        /// to improve inference accuracy. Files saved to config/scan_profiles/uploads/{project}/.
        /// Returns the documents_dir path for use in subsequent inference call.
        /// </summary>
        [HttpPost("upload")]
        public async Task<TData<OntologyUploadResult>> Upload([FromQuery] string project, List<IFormFile> files)
        {
            if (string.IsNullOrWhiteSpace(project))
            {
                return new TData<OntologyUploadResult> { Tag = 0, Message = "project query parameter is required" };
            }
            if (files == null || files.Count == 0)
            {
                return new TData<OntologyUploadResult> { Tag = 0, Message = "at least one file is required" };
            }
            return await _bll.UploadDocumentsAsync(project, files);
        }

        /// <summary>
        /// GET /api/ontology/triples?project={name}
        /// Returns the unified triple list (subject-predicate-object) derived from the ontology.
        /// Merges explicit triples + page_dependencies (DEPENDS_ON) + entity.parent (HAS_PARENT).
        /// Used by the OntologyBrowser Graph + Triples tabs.
        /// Returns Tag=0 if ontology not configured.
        /// </summary>
        [HttpGet("triples")]
        public async Task<TData<List<Dictionary<string, object>>>> Triples([FromQuery] string project)
        {
            if (string.IsNullOrWhiteSpace(project))
            {
                return new TData<List<Dictionary<string, object>>> { Tag = 0, Message = "project query parameter is required" };
            }
            return await _bll.GetTriplesAsync(project);
        }

        /// <summary>
        /// GET /api/ontology/raw-yaml?project={name}
        /// Returns the raw YAML file content for the project's ontology.
        /// Used by the OntologyBrowser YAML viewer tab.
        /// Returns Tag=0 if ontology not configured.
        /// </summary>
        [HttpGet("raw-yaml")]
        public async Task<TData<string>> RawYaml([FromQuery] string project)
        {
            if (string.IsNullOrWhiteSpace(project))
            {
                return new TData<string> { Tag = 0, Message = "project query parameter is required" };
            }
            return await _bll.GetRawYamlAsync(project);
        }

        // ─── Task 14: Test-Data Analysis & Case Generation ──────────────────

        /// <summary>
        /// POST /api/ontology/analyze-test-data
        /// Analyzes uploaded test-data files (Excel workbooks) by invoking the
        /// Python `relationship_miner.py` module. Returns discovered entity
        /// relationships and concrete data instances extracted from the files.
        /// On Python invocation failure, returns HTTP 500 with the stderr.
        /// </summary>
        [HttpPost("analyze-test-data")]
        public async Task<IActionResult> AnalyzeTestData([FromBody] AnalyzeTestDataRequest request)
        {
            if (request == null || request.ProjectId <= 0)
            {
                return new BadRequestObjectResult(new { error = "ProjectId is required." });
            }
            if (request.FilePaths == null || request.FilePaths.Count == 0)
            {
                return new BadRequestObjectResult(new { error = "FilePaths must contain at least one path." });
            }

            try
            {
                var relationships = new List<RelationshipDto>();
                var dataInstances = new List<DataInstanceDto>();

                // relationship_miner.py accepts a single positional .xlsx path;
                // invoke once per file and aggregate the discovered signals.
                foreach (var filePath in request.FilePaths)
                {
                    if (string.IsNullOrWhiteSpace(filePath)) continue;

                    var (exitCode, stdout, stderr) = await ExecutePythonScript(
                        "semantic_harness._05_ontology.relationship_miner",
                        $"\"{filePath}\"");

                    if (exitCode != 0)
                    {
                        LogHelper.Error(
                            $"[Ontology-AnalyzeTestData] relationship_miner failed for '{filePath}': exit={exitCode}, stderr={stderr}");
                        return new ObjectResult(new { error = $"relationship_miner failed for '{filePath}': {stderr}" })
                        {
                            StatusCode = StatusCodes.Status500InternalServerError,
                        };
                    }

                    if (string.IsNullOrWhiteSpace(stdout)) continue;

                    using var doc = JsonDocument.Parse(stdout);
                    var root = doc.RootElement;

                    if (root.TryGetProperty("relationships", out var relsEl) && relsEl.ValueKind == JsonValueKind.Array)
                    {
                        foreach (var rel in relsEl.EnumerateArray())
                        {
                            if (rel.ValueKind != JsonValueKind.Object) continue;
                            relationships.Add(new RelationshipDto
                            {
                                SourceEntity = GetJsonString(rel, "source_entity"),
                                SourceField = GetJsonString(rel, "source_field"),
                                TargetEntity = GetJsonString(rel, "target_entity"),
                                TargetField = GetJsonString(rel, "target_field"),
                                Confidence = rel.TryGetProperty("confidence", out var c) && c.ValueKind == JsonValueKind.Number
                                    ? c.GetDouble()
                                    : 0.0,
                            });
                        }
                    }

                    if (root.TryGetProperty("data_instances", out var instEl) && instEl.ValueKind == JsonValueKind.Array)
                    {
                        foreach (var inst in instEl.EnumerateArray())
                        {
                            if (inst.ValueKind != JsonValueKind.Object) continue;
                            dataInstances.Add(new DataInstanceDto
                            {
                                Entity = GetJsonString(inst, "entity"),
                                IdValue = inst.TryGetProperty("id_value", out var idEl) ? JsonElementToValue(idEl) : null,
                                NameValue = inst.TryGetProperty("name_value", out var nameEl) ? JsonElementToValue(nameEl) : null,
                            });
                        }
                    }
                }

                return new OkObjectResult(new AnalyzeTestDataResponse
                {
                    Relationships = relationships,
                    DataInstances = dataInstances,
                });
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Ontology-AnalyzeTestData] project={request.ProjectId}, error={ex.Message}");
                return new ObjectResult(new { error = ex.Message })
                {
                    StatusCode = StatusCodes.Status500InternalServerError,
                };
            }
        }

        /// <summary>
        /// POST /api/ontology/generate-cases-from-data
        /// Generates test cases from test-data by invoking the Python pipeline
        /// (`run_pipeline.py`). GenerationMode:
        ///   "full" → --import-mode insert (fresh import)
        ///   "auto" → query existing case count; if 0 use insert, else incremental
        /// Returns HTTP 500 on pipeline failure.
        /// </summary>
        [HttpPost("generate-cases-from-data")]
        public async Task<IActionResult> GenerateCasesFromData([FromBody] GenerateCasesRequest request)
        {
            if (request == null || request.ProjectId <= 0)
            {
                return new BadRequestObjectResult(new { error = "ProjectId is required." });
            }
            if (request.FilePaths == null || request.FilePaths.Count == 0)
            {
                return new BadRequestObjectResult(new { error = "FilePaths must contain at least one path." });
            }

            var mode = string.IsNullOrWhiteSpace(request.GenerationMode)
                ? "auto"
                : request.GenerationMode.ToLowerInvariant();

            // Generation Profile (spec: generation-profile-ui-selection):
            // debug/standard/full — forwarded to run_pipeline, which gates
            // case complexity (debug) and LLM augmentation (standard) in the
            // case_generator stage. Unknown values fall back to "full".
            var profile = string.IsNullOrWhiteSpace(request.GenerationProfile)
                ? "full"
                : request.GenerationProfile.Trim().ToLowerInvariant();
            if (profile != "debug" && profile != "standard" && profile != "full")
            {
                return new BadRequestObjectResult(new
                {
                    error = "GenerationProfile must be one of: debug, standard, full.",
                });
            }

            try
            {
                string importMode;
                if (mode == "full")
                {
                    importMode = "insert";
                }
                else // "auto" — decide based on existing case count
                {
                    var existing = await GetExistingCaseCountAsync(request.ProjectId);
                    importMode = existing > 0 ? "incremental" : "insert";
                    LogHelper.Info(
                        $"[Ontology-GenerateCases] project={request.ProjectId}, mode=auto, " +
                        $"existing={existing} → import-mode={importMode}");
                }

                // The pipeline runs against the project; FilePaths are consumed by the
                // prior analyze step (relationship_miner). run_pipeline reads already
                // imported data via --api-base.
                var (exitCode, stdout, stderr) = await ExecutePythonScript(
                    "semantic_harness._90_pipeline.run_pipeline",
                    $"--project {request.ProjectId} --import-mode {importMode} " +
                    $"--generation-profile {profile} --api-base {ApiBase}",
                    timeoutMs: 600000);

                if (exitCode != 0)
                {
                    LogHelper.Error(
                        $"[Ontology-GenerateCases] run_pipeline failed: exit={exitCode}, stderr={stderr}");
                    return new ObjectResult(new { error = stderr, stdout })
                    {
                        StatusCode = StatusCodes.Status500InternalServerError,
                    };
                }

                var (newCases, preservedCases) = TryExtractCounts(stdout);
                return new OkObjectResult(new GenerateCasesResponse
                {
                    NewCases = newCases,
                    PreservedCases = preservedCases,
                });
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Ontology-GenerateCases] project={request.ProjectId}, error={ex.Message}");
                return new ObjectResult(new { error = ex.Message })
                {
                    StatusCode = StatusCodes.Status500InternalServerError,
                };
            }
        }

        // ─── Private helpers (Task 14) ──────────────────────────────────────

        private static string CmpRoot => CmpRepoPaths.CmpRoot;
        private static string ScriptsDir => CmpRepoPaths.ScriptsDir;

        // Backend API base used by run_pipeline (matches its --api-base default).
        private static string ApiBase =>
            Environment.GetEnvironmentVariable("ONTOLOGY_API_BASE")
            ?? "http://localhost:5001";

        /// <summary>
        /// Query the existing test-case count for a project (used by the "auto"
        /// generation mode to choose between insert and incremental import).
        /// Returns 0 on query failure (caller will then use insert).
        /// </summary>
        private async Task<int> GetExistingCaseCountAsync(long projectId)
        {
            try
            {
                var param = new TestCaseListParam
                {
                    ProjectId = projectId.ToString(),
                    PageIndex = 1,
                    PageSize = 1,
                };
                var list = await _testCaseBLL.GetPageList(param, (Pagination)param);
                return list?.Total ?? 0;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[Ontology-GenerateCases] could not query existing cases for project {projectId}: {ex.Message}; defaulting to 0 (will use insert).");
                return 0;
            }
        }

        /// <summary>
        /// Invoke a Python module via `python -m &lt;scriptPath&gt; &lt;arguments&gt;`
        /// using Process.Start. Captures stdout/stderr and returns them along
        /// with the process exit code. Throws on failure to start or timeout.
        /// </summary>
        private async Task<(int ExitCode, string Stdout, string Stderr)> ExecutePythonScript(
            string scriptPath, string arguments, int timeoutMs = 300000)
        {
            var psi = new ProcessStartInfo
            {
                FileName = CmpRepoPaths.PythonExecutable,
                Arguments = $"-m {scriptPath} {arguments}",
                WorkingDirectory = CmpRoot,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
            };
            // Make the semantic_harness package importable.
            psi.EnvironmentVariables["PYTHONPATH"] = ScriptsDir;

            using var process = Process.Start(psi);
            if (process == null)
            {
                throw new InvalidOperationException($"Failed to start python for '{scriptPath}'.");
            }

            var stdoutTask = process.StandardOutput.ReadToEndAsync();
            var stderrTask = process.StandardError.ReadToEndAsync();
            var exited = process.WaitForExit(timeoutMs);
            if (!exited)
            {
                try { process.Kill(); } catch { /* ignore */ }
                throw new TimeoutException($"Python script '{scriptPath}' timed out after {timeoutMs}ms.");
            }

            var stdout = await stdoutTask;
            var stderr = await stderrTask;
            return (process.ExitCode, stdout, stderr);
        }

        /// <summary>
        /// Best-effort extraction of NewCases / PreservedCases from the pipeline
        /// stdout. run_pipeline prints human-readable logs today, so when stdout
        /// is not JSON the counts default to 0 (the run itself still succeeded).
        /// </summary>
        private static (int NewCases, int PreservedCases) TryExtractCounts(string stdout)
        {
            if (string.IsNullOrWhiteSpace(stdout)) return (0, 0);
            try
            {
                using var doc = JsonDocument.Parse(stdout);
                var root = doc.RootElement;
                if (root.ValueKind != JsonValueKind.Object) return (0, 0);

                var nc = GetIntField(root, "new_cases")
                         ?? GetIntField(root, "newCases")
                         ?? GetIntField(root, "imported")
                         ?? 0;
                var pc = GetIntField(root, "preserved")
                         ?? GetIntField(root, "preserved_cases")
                         ?? GetIntField(root, "preservedCases")
                         ?? 0;
                return (nc, pc);
            }
            catch (JsonException)
            {
                // stdout is not JSON (e.g. log lines) — counts unavailable.
                return (0, 0);
            }
        }

        private static int? GetIntField(JsonElement obj, string name)
        {
            if (obj.ValueKind != JsonValueKind.Object) return null;
            return obj.TryGetProperty(name, out var el) && el.ValueKind == JsonValueKind.Number
                ? (el.TryGetInt32(out var i) ? i : (int?)null)
                : null;
        }

        private static string GetJsonString(JsonElement obj, string propertyName)
        {
            if (obj.ValueKind != JsonValueKind.Object) return null;
            return obj.TryGetProperty(propertyName, out var prop) && prop.ValueKind == JsonValueKind.String
                ? prop.GetString()
                : null;
        }

        /// <summary>
        /// Convert a JsonElement scalar to a serializer-agnostic POCO so that
        /// DataInstanceDto.IdValue/NameValue (typed `object`) serialize cleanly
        /// (a raw JsonElement would serialize as {"ValueKind":...}).
        /// </summary>
        private static object JsonElementToValue(JsonElement el)
        {
            switch (el.ValueKind)
            {
                case JsonValueKind.String: return el.GetString();
                case JsonValueKind.Number: return el.TryGetInt64(out var l) ? (object)l : el.GetDouble();
                case JsonValueKind.True: return true;
                case JsonValueKind.False: return false;
                case JsonValueKind.Null: return null;
                default: return el.GetRawText();
            }
        }
    }

    // ─── Task 14 DTOs ──────────────────────────────────────────────────────

    /// <summary>POST /api/ontology/analyze-test-data request body</summary>
    public class AnalyzeTestDataRequest
    {
        public long ProjectId { get; set; }
        public List<string> FilePaths { get; set; }
    }

    /// <summary>POST /api/ontology/analyze-test-data response</summary>
    public class AnalyzeTestDataResponse
    {
        public List<RelationshipDto> Relationships { get; set; }
        public List<DataInstanceDto> DataInstances { get; set; }
    }

    public class RelationshipDto
    {
        public string SourceEntity { get; set; }
        public string SourceField { get; set; }
        public string TargetEntity { get; set; }
        public string TargetField { get; set; }
        public double Confidence { get; set; }
    }

    public class DataInstanceDto
    {
        public string Entity { get; set; }
        public object IdValue { get; set; }
        public object NameValue { get; set; }
    }

    /// <summary>POST /api/ontology/generate-cases-from-data request body</summary>
    public class GenerateCasesRequest
    {
        public long ProjectId { get; set; }
        public List<string> FilePaths { get; set; }
        public string GenerationMode { get; set; } = "auto";
        /// <summary>
        /// Case-generation scope (spec: generation-profile-ui-selection):
        /// "debug" = simple single-page cases only (new-project debugging
        /// phase), "standard" = rule-based full coverage (no LLM),
        /// "full" = everything incl. LLM augmentation (default).
        /// </summary>
        public string GenerationProfile { get; set; } = "full";
    }

    /// <summary>POST /api/ontology/generate-cases-from-data response</summary>
    public class GenerateCasesResponse
    {
        public int NewCases { get; set; }
        public int PreservedCases { get; set; }
    }
}
