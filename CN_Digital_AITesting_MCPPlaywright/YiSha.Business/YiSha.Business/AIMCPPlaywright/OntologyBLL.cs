using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Http;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Ontology business logic — Phase P1-E (harness-semantic-layer-solidification spec).
    ///
    /// Responsibilities:
    ///   1. InferAsync  — call Python ontology_inference.py to pre-fill ontology from source code
    ///   2. SaveAsync   — persist ontology JSON to config/scan_profiles/{project}.ontology.yaml
    ///   3. LoadAsync   — load stored ontology; return 404-style response if absent
    ///   4. UploadDocumentsAsync — save user-uploaded PRD/spec/API docs for inference improvement
    ///
    /// Python invocation: Process.Start("python", "-m semantic_harness._05_ontology.ontology_inference ...")
    /// Fallback strategy: when the Python module is not yet implemented (which is the case during
    /// Phase P1-E), returns a degraded inferred ontology with sensible defaults so the frontend
    /// UI can still render and the user can review/correct.
    ///
    /// Storage location: &lt;repo_root&gt;/CN_Digital_AITesting_MCPPlaywrightCMP/config/scan_profiles/
    /// Repo root resolved by CmpRepoPaths (appsettings Orchestrator:Harness:CmpRepoRoot).
    /// </summary>
    public class OntologyBLL
    {
        // Path resolution: see CmpRepoPaths (appsettings Orchestrator:Harness:CmpRepoRoot).
        private static string CmpRoot => CmpRepoPaths.CmpRoot;
        private static string ScanProfilesDir => Path.Combine(CmpRoot, "config", "scan_profiles");

        /// <summary>
        /// Normalize project name for file path construction.
        /// Frontend passes display name (e.g. "Testing Coworker"), but ontology files are
        /// stored as slug format (e.g. "testing_coworker.ontology.yaml").
        /// P-Fix-CopyDrift: delegates to canonical ProjectService.NormalizeProjectName
        /// (was a private copy of the simple slug rule).
        /// </summary>
        private static string NormalizeProjectName(string projectName)
            => ProjectService.NormalizeProjectName(projectName);

        // Allowed file extensions for document upload (defensive — reject unexpected file types).
        private static readonly HashSet<string> AllowedExtensions = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            ".md", ".docx", ".yaml", ".yml", ".json", ".xlsx", ".csv", ".png", ".drawio", ".txt"
        };

        /// <summary>
        /// Infer ontology for the given project by calling the Python ontology_inference module.
        /// Falls back to a degraded inferred ontology on failure (Python module missing, etc.)
        /// </summary>
        public async Task<TData<Dictionary<string, object>>> InferAsync(string projectName)
        {
            var result = new TData<Dictionary<string, object>>();
            try
            {
                // Try Python invocation first (the canonical path once Phase 0 lands).
                var pythonResult = await TryInvokePythonInference(projectName);
                if (pythonResult != null)
                {
                    result.Data = pythonResult;
                    result.Tag = 1;
                    result.Message = "Inferred ontology via ontology_inference.py";
                    return result;
                }

                // Fallback: return degraded inferred ontology with sensible defaults.
                result.Data = BuildFallbackInferredOntology(projectName);
                result.Tag = 1;
                result.Message = "Inferred ontology (fallback: Python module not available, using degraded defaults)";
                LogHelper.Warn(
                    $"[Ontology-Infer] Python ontology_inference.py not available for project '{projectName}'; " +
                    "returned fallback inferred ontology (degraded mode per spec §0).");
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"Infer failed: {ex.Message}";
                LogHelper.Error($"[Ontology-Infer] project='{projectName}', error={ex.Message}");
            }
            return await Task.FromResult(result);
        }

        /// <summary>
        /// Save the ontology JSON to config/scan_profiles/{project}.ontology.yaml.
        /// Validation: when Python ontology_loader.py is available, run Pydantic schema validation;
        /// otherwise, basic structural validation (must contain entity_hierarchy / test_data_naming / core_flows).
        /// </summary>
        public async Task<TData<string>> SaveAsync(string projectName, Dictionary<string, object> ontology)
        {
            var result = new TData<string>();
            try
            {
                // Basic structural validation (the authoritative Pydantic validation runs in
                // ontology_loader.py at pipeline start; here we just sanity-check top-level keys).
                var validationError = ValidateOntologyStructure(ontology);
                if (validationError != null)
                {
                    result.Tag = 0;
                    result.Message = validationError;
                    return result;
                }

                // Ensure the scan_profiles directory exists.
                Directory.CreateDirectory(ScanProfilesDir);

                // Persist as JSON-as-YAML (YAML is a superset of JSON; PyYAML parses it transparently).
                var filePath = Path.Combine(ScanProfilesDir, $"{NormalizeProjectName(projectName)}.ontology.yaml");
                var jsonOptions = new JsonSerializerOptions
                {
                    WriteIndented = true,
                    // Match Python's default camelCase keys for round-trip consistency.
                    PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
                };
                var jsonContent = JsonSerializer.Serialize(ontology, jsonOptions);
                await File.WriteAllTextAsync(filePath, jsonContent);

                result.Data = filePath;
                result.Tag = 1;
                result.Message = $"Ontology saved to {filePath}";
                LogHelper.Info($"[Ontology-Save] project='{projectName}', file='{filePath}'");
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"Save failed: {ex.Message}";
                LogHelper.Error($"[Ontology-Save] project='{projectName}', error={ex.Message}");
            }
            return result;
        }

        /// <summary>
        /// Load the stored ontology for the given project.
        /// Returns Tag=0 with a clear "not configured" message when the YAML file is absent
        /// (so the frontend can trigger the infer flow).
        ///
        /// P-WorkflowIoC: Now with Python CLI --full fallback for hand-written YAML files
        /// (which the C# JSON parser cannot handle due to comments/YAML syntax).
        /// Mirrors the GetTriplesAsync fallback strategy.
        /// </summary>
        public async Task<TData<Dictionary<string, object>>> LoadAsync(string projectName)
        {
            var result = new TData<Dictionary<string, object>>();
            try
            {
                var filePath = Path.Combine(ScanProfilesDir, $"{NormalizeProjectName(projectName)}.ontology.yaml");
                if (!File.Exists(filePath))
                {
                    result.Tag = 0;
                    result.Message = $"Ontology not configured for project '{projectName}' (file not found: {filePath}). " +
                                      "Call GET /api/ontology/infer to pre-fill, then POST /api/ontology/save to persist.";
                    return result;
                }

                // 1. Try C# JSON parsing (works for JSON-saved ontologies).
                var jsonContent = await File.ReadAllTextAsync(filePath);
                Dictionary<string, object> ontology = null;
                try
                {
                    ontology = JsonSerializer.Deserialize<Dictionary<string, object>>(jsonContent);
                }
                catch (JsonException)
                {
                    // JSON parse failed — likely a hand-written YAML file with comments.
                    // Fall through to Python CLI fallback.
                }

                if (ontology != null)
                {
                    result.Data = ontology;
                    result.Tag = 1;
                    result.Message = $"Ontology loaded from {filePath} (JSON parse)";
                    return result;
                }

                // 2. Fallback: Python CLI --full (for hand-written YAML files).
                var pythonOntology = await TryInvokePythonLoadFullAsync(projectName);
                if (pythonOntology != null)
                {
                    result.Data = pythonOntology;
                    result.Tag = 1;
                    result.Message = $"Ontology loaded from {filePath} (Python YAML parse)";
                    return result;
                }

                // 3. Both failed.
                result.Tag = 0;
                result.Message = $"Ontology file '{filePath}' could not be parsed (JSON and Python YAML both failed).";
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"Load failed: {ex.Message}";
                LogHelper.Error($"[Ontology-Load] project='{projectName}', error={ex.Message}");
            }
            return result;
        }

        /// <summary>
        /// Try to invoke the Python ontology_triples_cli with --full flag to load
        /// the complete ontology as JSON. Used as a fallback when C# JSON parser
        /// cannot parse hand-written YAML files (same strategy as TryInvokePythonTriplesCli).
        ///
        /// NOTE: project name is normalized (lowercase + spaces→underscores) before
        /// passing to Python so that ontology_yaml_path() in ontology_manager.py
        /// finds the correct file (e.g. "Testing Coworker" → "testing_coworker").
        /// </summary>
        private async Task<Dictionary<string, object>> TryInvokePythonLoadFullAsync(string projectName)
        {
            try
            {
                var slug = NormalizeProjectName(projectName);
                var psi = new ProcessStartInfo
                {
                    FileName = CmpRepoPaths.PythonExecutable,
                    Arguments = $"-m semantic_harness._05_ontology.ontology_triples_cli --project {slug} --full",
                    WorkingDirectory = CmpRoot,
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true,
                };
                psi.EnvironmentVariables["PYTHONPATH"] = Path.Combine(CmpRoot, "scripts");

                using var process = Process.Start(psi);
                if (process == null) return null;

                var stdoutTask = process.StandardOutput.ReadToEndAsync();
                var stderrTask = process.StandardError.ReadToEndAsync();
                var exited = process.WaitForExit(30000);
                if (!exited)
                {
                    try { process.Kill(); } catch { /* ignore */ }
                    return null;
                }

                var stdout = await stdoutTask;
                var stderr = await stderrTask;

                if (process.ExitCode != 0)
                {
                    LogHelper.Warn($"[Ontology-Load] python CLI --full exited {process.ExitCode}: {stderr}");
                    return null;
                }

                if (string.IsNullOrWhiteSpace(stdout)) return null;

                var parsed = JsonSerializer.Deserialize<Dictionary<string, object>>(stdout);
                if (parsed == null) return null;

                // Check tag field — Python outputs {tag: 1, data: {...}}
                if (parsed.TryGetValue("tag", out var tagRaw) && tagRaw is JsonElement tagEl)
                {
                    var tagVal = tagEl.ValueKind == JsonValueKind.Number ? tagEl.GetInt32() : 0;
                    if (tagVal != 1) return null;
                }

                // Extract the "data" field — this is the full ontology dict.
                if (parsed.TryGetValue("data", out var dataRaw) && dataRaw is JsonElement dataEl && dataEl.ValueKind == JsonValueKind.Object)
                {
                    var ontology = new Dictionary<string, object>();
                    foreach (var prop in dataEl.EnumerateObject())
                    {
                        // Convert JsonElement to POCO (nested Dictionary/List/scalars).
                        // Cannot keep JsonElement (serializes as {"ValueKind":1}) or
                        // JsonNode (Newtonsoft.Json detects Parent self-reference loop).
                        // POCO is serializer-agnostic and works with both Newtonsoft.Json
                        // (controller response) and BuildTriplesFromOntology (via AsJsonElement).
                        ontology[prop.Name] = JsonElementToObject(prop.Value);
                    }
                    return ontology;
                }

                return null;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[Ontology-Load] python CLI --full invocation failed: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// Save uploaded documents (PRD/spec/API docs) to config/scan_profiles/uploads/{project}/.
        /// These documents are then passed to ontology_inference.py (via --documents-dir flag)
        /// to improve inference accuracy.
        /// </summary>
        public async Task<TData<OntologyUploadResult>> UploadDocumentsAsync(
            string projectName, List<IFormFile> files)
        {
            var result = new TData<OntologyUploadResult>();
            try
            {
                var uploadDir = Path.Combine(ScanProfilesDir, "uploads", NormalizeProjectName(projectName));
                Directory.CreateDirectory(uploadDir);

                var savedFiles = new List<string>();
                foreach (var file in files)
                {
                    if (file == null || file.Length == 0) continue;

                    var extension = Path.GetExtension(file.FileName);
                    if (!AllowedExtensions.Contains(extension))
                    {
                        LogHelper.Warn(
                            $"[Ontology-Upload] skipped file '{file.FileName}': extension '{extension}' not allowed");
                        continue;
                    }

                    // Sanitize file name (defensive — no path traversal).
                    var safeName = Path.GetFileName(file.FileName);
                    var destPath = Path.Combine(uploadDir, safeName);
                    using (var stream = new FileStream(destPath, FileMode.Create))
                    {
                        await file.CopyToAsync(stream);
                    }
                    savedFiles.Add(safeName);
                }

                result.Data = new OntologyUploadResult
                {
                    DocumentsDir = uploadDir,
                    FileCount = savedFiles.Count,
                    SavedFiles = savedFiles,
                };
                result.Tag = 1;
                result.Message = $"Saved {savedFiles.Count} file(s) to {uploadDir}";
                LogHelper.Info(
                    $"[Ontology-Upload] project='{projectName}', files={savedFiles.Count}, dir='{uploadDir}'");
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"Upload failed: {ex.Message}";
                LogHelper.Error($"[Ontology-Upload] project='{projectName}', error={ex.Message}");
            }
            return result;
        }

        // ─── Private helpers ───────────────────────────────────────────────

        /// <summary>
        /// Try to invoke the Python ontology_inference module.
        /// Returns the parsed JSON dict on success, or null if Python is unavailable
        /// or the module is not yet implemented.
        ///
        /// NOTE: project name is normalized (lowercase + spaces→underscores) before
        /// passing to Python so that ontology_yaml_path() in ontology_manager.py
        /// finds the correct file (e.g. "Testing Coworker" → "testing_coworker").
        /// </summary>
        private async Task<Dictionary<string, object>> TryInvokePythonInference(string projectName)
        {
            try
            {
                var slug = NormalizeProjectName(projectName);
                var psi = new ProcessStartInfo
                {
                    FileName = CmpRepoPaths.PythonExecutable,
                    Arguments = $"-m semantic_harness._05_ontology.ontology_inference --project {slug} --json",
                    WorkingDirectory = CmpRoot,
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true,
                };

                using var process = Process.Start(psi);
                if (process == null) return null;

                var stdoutTask = process.StandardOutput.ReadToEndAsync();
                var stderrTask = process.StandardError.ReadToEndAsync();
                // 30s timeout — inference should be fast (source scanning + simple regex extraction).
                var exited = process.WaitForExit(30000);
                if (!exited)
                {
                    try { process.Kill(); } catch { /* ignore */ }
                    return null;
                }

                var stdout = await stdoutTask;
                var stderr = await stderrTask;

                if (process.ExitCode != 0)
                {
                    LogHelper.Warn(
                        $"[Ontology-Infer] python exited {process.ExitCode}: {stderr}");
                    return null;
                }

                if (string.IsNullOrWhiteSpace(stdout)) return null;

                return JsonSerializer.Deserialize<Dictionary<string, object>>(stdout);
            }
            catch (Exception ex)
            {
                // Python not on PATH, module not implemented, etc. — caller will fall back.
                LogHelper.Warn(
                    $"[Ontology-Infer] python invocation failed (likely module not yet implemented): {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// Build a degraded inferred ontology with sensible defaults.
        /// This is the "degradation strategy" specified in spec §0:
        ///   - entity_hierarchy: inferred from useParams() / navigate(state) — here we return empty
        ///     placeholders so the frontend can prompt the user to confirm/correct.
        ///   - test_data_naming: defaults to {prefix} + {timestamp} format.
        ///   - core_flows: all pages equal weight (no Pareto ranking) — empty list, user fills.
        /// </summary>
        private Dictionary<string, object> BuildFallbackInferredOntology(string projectName)
        {
            return new Dictionary<string, object>
            {
                ["project"] = projectName,
                ["source"] = "fallback_inference",
                ["entity_hierarchy"] = new Dictionary<string, object>
                {
                    ["page_dependencies"] = new List<object>(),     // user fills (or pipeline infers)
                    ["entities"] = new List<object>(),             // user confirms from BLL entities
                },
                ["test_data_naming"] = new Dictionary<string, object>
                {
                    ["prefix"] = "AutoTest",
                    ["unique_strategy"] = "timestamp",
                    ["format"] = "{prefix}-{timestamp}",
                    ["preview"] = $"AutoTest-{DateTime.Now:yyyyMMddHHmmss}",
                },
                ["core_flows"] = new List<object>(),  // user picks top-3 from route scan
                ["warnings"] = new List<string>
                {
                    "ontology_inference.py not yet available — using degraded defaults per spec §0",
                    "page_dependencies empty — case_generator will skip precondition step generation",
                    "core_flows empty — gap_aggregator will treat all pages as equal priority (no Pareto weighting)",
                },
            };
        }

        /// <summary>
        /// Get the unified triple list for the project's ontology.
        /// Merges explicit triples + page_dependencies (DEPENDS_ON) + entity.parent (HAS_PARENT).
        /// Mirrors Python's Ontology.to_triples() — gives downstream a single relationship API.
        /// Returns Tag=0 if ontology not configured.
        ///
        /// Implementation: tries C# JSON parsing first (for JSON-saved ontologies);
        /// falls back to Python CLI (for hand-written YAML files that JSON parser can't read).
        /// </summary>
        public async Task<TData<List<Dictionary<string, object>>>> GetTriplesAsync(string projectName)
        {
            var result = new TData<List<Dictionary<string, object>>>();
            try
            {
                // 1. Try C# JSON parsing (works for JSON-saved ontologies).
                var loadResult = await LoadAsync(projectName);
                if (loadResult.Tag == 1 && loadResult.Data != null)
                {
                    var triples = BuildTriplesFromOntology(loadResult.Data);
                    result.Data = triples;
                    result.Tag = 1;
                    result.Message = $"{triples.Count} triple(s) derived from ontology '{projectName}' (JSON parse)";
                    return result;
                }

                // 2. Fallback: Python CLI (for hand-written YAML files).
                var pythonTriples = await TryInvokePythonTriplesCli(projectName);
                if (pythonTriples != null)
                {
                    result.Data = pythonTriples;
                    result.Tag = 1;
                    result.Message = $"{pythonTriples.Count} triple(s) derived from ontology '{projectName}' (Python YAML parse)";
                    return result;
                }

                // 3. Both failed — ontology not configured or unparseable.
                result.Tag = 0;
                result.Message = loadResult?.Message ?? $"Ontology not configured for project '{projectName}'";
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"GetTriples failed: {ex.Message}";
                LogHelper.Error($"[Ontology-Triples] project='{projectName}', error={ex.Message}");
            }
            return result;
        }

        /// <summary>
        /// Try to invoke the Python ontology_triples_cli module to load YAML ontology
        /// and compute triples. Returns the parsed triples list on success, or null on failure.
        /// Used as a fallback when C# JSON parser cannot parse hand-written YAML files.
        ///
        /// NOTE: project name is normalized (lowercase + spaces→underscores) before
        /// passing to Python so that ontology_yaml_path() in ontology_manager.py
        /// finds the correct file (e.g. "Testing Coworker" → "testing_coworker").
        /// </summary>
        private async Task<List<Dictionary<string, object>>> TryInvokePythonTriplesCli(string projectName)
        {
            try
            {
                var slug = NormalizeProjectName(projectName);
                var psi = new ProcessStartInfo
                {
                    FileName = CmpRepoPaths.PythonExecutable,
                    Arguments = $"-m semantic_harness._05_ontology.ontology_triples_cli --project {slug}",
                    WorkingDirectory = CmpRoot,
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true,
                };
                // Set PYTHONPATH so Python can find the semantic_harness package
                // (located at <CmpRoot>/scripts/semantic_harness/).
                psi.EnvironmentVariables["PYTHONPATH"] = Path.Combine(CmpRoot, "scripts");

                using var process = Process.Start(psi);
                if (process == null) return null;

                var stdoutTask = process.StandardOutput.ReadToEndAsync();
                var stderrTask = process.StandardError.ReadToEndAsync();
                var exited = process.WaitForExit(30000);
                if (!exited)
                {
                    try { process.Kill(); } catch { /* ignore */ }
                    return null;
                }

                var stdout = await stdoutTask;
                var stderr = await stderrTask;

                if (process.ExitCode != 0)
                {
                    LogHelper.Warn(
                        $"[Ontology-Triples] python CLI exited {process.ExitCode}: {stderr}");
                    return null;
                }

                if (string.IsNullOrWhiteSpace(stdout)) return null;

                var parsed = JsonSerializer.Deserialize<Dictionary<string, object>>(stdout);
                if (parsed == null) return null;

                // Check tag field — Python outputs {tag: 1, data: [...]}
                if (parsed.TryGetValue("tag", out var tagRaw) && tagRaw is JsonElement tagEl)
                {
                    var tagVal = tagEl.ValueKind == JsonValueKind.Number ? tagEl.GetInt32() : 0;
                    if (tagVal != 1) return null;
                }

                if (parsed.TryGetValue("data", out var dataRaw) && dataRaw is JsonElement dataEl && dataEl.ValueKind == JsonValueKind.Array)
                {
                    var triples = new List<Dictionary<string, object>>();
                    foreach (var item in dataEl.EnumerateArray())
                    {
                        if (item.ValueKind != JsonValueKind.Object) continue;
                        var triple = new Dictionary<string, object>();
                        foreach (var prop in item.EnumerateObject())
                        {
                            triple[prop.Name] = prop.Value.ValueKind == JsonValueKind.String
                                ? prop.Value.GetString()
                                : prop.Value.GetRawText();
                        }
                        triples.Add(triple);
                    }
                    return triples;
                }

                return null;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[Ontology-Triples] python CLI invocation failed: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// Get the raw YAML file content for the project's ontology.
        /// Returns the file text as-is (for the frontend YAML viewer tab).
        /// Returns Tag=0 if ontology not configured.
        /// </summary>
        public async Task<TData<string>> GetRawYamlAsync(string projectName)
        {
            var result = new TData<string>();
            try
            {
                var filePath = Path.Combine(ScanProfilesDir, $"{NormalizeProjectName(projectName)}.ontology.yaml");
                if (!File.Exists(filePath))
                {
                    result.Tag = 0;
                    result.Message = $"Ontology not configured for project '{projectName}' (file not found).";
                    return result;
                }

                result.Data = await File.ReadAllTextAsync(filePath);
                result.Tag = 1;
                result.Message = $"Raw YAML loaded from {filePath}";
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"GetRawYaml failed: {ex.Message}";
                LogHelper.Error($"[Ontology-RawYaml] project='{projectName}', error={ex.Message}");
            }
            return result;
        }

        /// <summary>
        /// Build the unified triple list from an ontology dict.
        /// Mirrors Python Ontology.to_triples():
        ///   1. Explicit triples (ontology["triples"]) — highest precedence
        ///   2. page_dependencies → DEPENDS_ON triples
        ///   3. entity.parent → HAS_PARENT triples (with id_field/label_field attributes)
        /// Deduplicates by (subject, predicate, object).
        ///
        /// Supports both JsonElement and JsonNode values — LoadAsync may store
        /// either type depending on whether the ontology came from C# JSON parse
        /// (JsonElement) or Python CLI --full fallback (JsonNode for arrays/objects).
        /// </summary>
        private List<Dictionary<string, object>> BuildTriplesFromOntology(Dictionary<string, object> ontology)
        {
            var triples = new List<Dictionary<string, object>>();
            var seen = new HashSet<string>();

            // Helper to add a triple if not duplicated.
            void AddTriple(string subject, string predicate, string obj, Dictionary<string, object> attrs = null)
            {
                if (string.IsNullOrEmpty(subject) || string.IsNullOrEmpty(obj)) return;
                var key = $"{subject}|{predicate}|{obj}";
                if (seen.Contains(key)) return;
                seen.Add(key);
                var triple = new Dictionary<string, object>
                {
                    ["subject"] = subject,
                    ["predicate"] = predicate,
                    ["object"] = obj,
                };
                if (attrs != null && attrs.Count > 0)
                {
                    triple["attributes"] = attrs;
                }
                triples.Add(triple);
            }

            // 1. Explicit triples
            if (ontology.TryGetValue("triples", out var triplesRaw)
                && AsJsonElement(triplesRaw) is { } triplesEl
                && triplesEl.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in triplesEl.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    var subject = GetJsonString(item, "subject");
                    var predicate = GetJsonString(item, "predicate");
                    var obj = GetJsonString(item, "object");
                    if (string.IsNullOrEmpty(subject) || string.IsNullOrEmpty(predicate) || string.IsNullOrEmpty(obj)) continue;
                    var attrs = new Dictionary<string, object>();
                    if (item.TryGetProperty("attributes", out var attrsEl) && attrsEl.ValueKind == JsonValueKind.Object)
                    {
                        foreach (var prop in attrsEl.EnumerateObject())
                        {
                            attrs[prop.Name] = prop.Value.ValueKind == JsonValueKind.String
                                ? prop.Value.GetString()
                                : prop.Value.GetRawText();
                        }
                    }
                    AddTriple(subject, predicate, obj, attrs.Count > 0 ? attrs : null);
                }
            }

            // 2. page_dependencies → DEPENDS_ON triples
            if (ontology.TryGetValue("entity_hierarchy", out var ehRaw)
                && AsJsonElement(ehRaw) is { } ehEl
                && ehEl.ValueKind == JsonValueKind.Object)
            {
                if (ehEl.TryGetProperty("page_dependencies", out var depsEl) && depsEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var dep in depsEl.EnumerateArray())
                    {
                        if (dep.ValueKind != JsonValueKind.Object) continue;
                        var page = GetJsonString(dep, "page");
                        if (string.IsNullOrEmpty(page)) continue;
                        if (dep.TryGetProperty("depends_on", out var dependsOnEl) && dependsOnEl.ValueKind == JsonValueKind.Array)
                        {
                            foreach (var parent in dependsOnEl.EnumerateArray())
                            {
                                var parentName = parent.ValueKind == JsonValueKind.String ? parent.GetString() : parent.GetRawText();
                                if (!string.IsNullOrEmpty(parentName))
                                {
                                    AddTriple(page, "depends_on", parentName);
                                }
                            }
                        }
                    }
                }

                // 3. entity.parent → HAS_PARENT triples (with id_field/label_field attrs)
                if (ehEl.TryGetProperty("entities", out var entitiesEl) && entitiesEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var entity in entitiesEl.EnumerateArray())
                    {
                        if (entity.ValueKind != JsonValueKind.Object) continue;
                        var name = GetJsonString(entity, "name");
                        var parent = GetJsonString(entity, "parent");
                        if (string.IsNullOrEmpty(name) || string.IsNullOrEmpty(parent)) continue;
                        var attrs = new Dictionary<string, object>();
                        var idField = GetJsonString(entity, "id_field");
                        var labelField = GetJsonString(entity, "label_field");
                        if (!string.IsNullOrEmpty(idField)) attrs["id_field"] = idField;
                        if (!string.IsNullOrEmpty(labelField)) attrs["label_field"] = labelField;
                        AddTriple(name, "has_parent", parent, attrs.Count > 0 ? attrs : null);
                    }
                }
            }

            return triples;
        }

        /// <summary>
        /// Normalize a dictionary value to JsonElement. LoadAsync may store
        /// POCO (Dictionary/List/scalars from Python CLI --full fallback) or
        /// JsonElement (from C# JSON parse). This helper lets
        /// BuildTriplesFromOntology use a single JsonElement-based code path
        /// regardless of the value's runtime type.
        /// </summary>
        private static JsonElement? AsJsonElement(object value)
        {
            return value switch
            {
                JsonElement je => je,
                JsonNode jn => jn.Deserialize<JsonElement>(),
                // POCO from TryInvokePythonLoadFullAsync — round-trip through
                // System.Text.Json to get a JsonElement that BuildTriplesFromOntology
                // can inspect (ValueKind/EnumerateArray/EnumerateObject).
                Dictionary<string, object> d => JsonSerializer.SerializeToElement(d),
                List<object> l => JsonSerializer.SerializeToElement(l),
                _ => null
            };
        }

        /// <summary>
        /// Convert a JsonElement to serializer-agnostic POCO (nested
        /// Dictionary&lt;string, object&gt; / List&lt;object&gt; / scalars).
        ///
        /// Used by TryInvokePythonLoadFullAsync because neither JsonElement
        /// (serializes as {"ValueKind":1}) nor JsonNode (Newtonsoft.Json
        /// detects Parent self-reference loop) can be returned directly in a
        /// Dictionary&lt;string, object&gt; response.
        /// </summary>
        private static object JsonElementToObject(JsonElement el)
        {
            switch (el.ValueKind)
            {
                case JsonValueKind.String:
                    return el.GetString();
                case JsonValueKind.Number:
                    return el.TryGetInt64(out var l) ? l : (object)el.GetDouble();
                case JsonValueKind.True:
                    return true;
                case JsonValueKind.False:
                    return false;
                case JsonValueKind.Null:
                    return null;
                case JsonValueKind.Array:
                    var list = new List<object>();
                    foreach (var item in el.EnumerateArray())
                        list.Add(JsonElementToObject(item));
                    return list;
                case JsonValueKind.Object:
                    var dict = new Dictionary<string, object>();
                    foreach (var prop in el.EnumerateObject())
                        dict[prop.Name] = JsonElementToObject(prop.Value);
                    return dict;
                default:
                    return el.GetRawText();
            }
        }

        /// <summary>Safe string extraction from a JsonElement object property.</summary>
        private static string GetJsonString(JsonElement obj, string propertyName)
        {
            if (obj.ValueKind != JsonValueKind.Object) return null;
            return obj.TryGetProperty(propertyName, out var prop) && prop.ValueKind == JsonValueKind.String
                ? prop.GetString()
                : null;
        }

        /// <summary>
        /// Basic structural validation. The authoritative Pydantic validation runs in
        /// ontology_loader.py at pipeline start; this is a defensive pre-check before persisting.
        /// </summary>
        private string ValidateOntologyStructure(Dictionary<string, object> ontology)
        {
            if (ontology == null || ontology.Count == 0)
            {
                return "Ontology body is empty.";
            }

            var requiredKeys = new[] { "entity_hierarchy", "test_data_naming", "core_flows" };
            var missing = requiredKeys.Where(k => !ontology.ContainsKey(k)).ToList();
            if (missing.Count > 0)
            {
                return $"Ontology missing required top-level key(s): {string.Join(", ", missing)}. " +
                       "Required: entity_hierarchy, test_data_naming, core_flows.";
            }

            return null;
        }

        // ───────────────────────────────────────────────────────────────────
        // P-WorkflowIoC: Ontology impact context for BreakingChange handlers.
        // Hybrid approach (user decision): C# pre-filter (预筛) + LLM precision
        // judgment (精判). C# side matches changeText against ontology entity
        // names extracted from triples; LLM gets the pre-filter results +
        // ontology summary to make final case-level impact judgment.
        // ───────────────────────────────────────────────────────────────────

        /// <summary>
        /// Build an ontology impact context for a change text (breaking change
        /// title + description). Performs C#-side pre-filtering (混合方案):
        ///   1. Loads ontology triples (handles hand-written YAML via Python CLI fallback)
        ///   2. Extracts entity names from triple subjects + objects
        ///   3. Matches entity names against changeText (case-insensitive Contains)
        ///   4. Collects related triples (triples mentioning affected entities)
        ///   5. Builds a human-readable ontology summary for LLM context injection
        ///
        /// Returns Tag=0 if ontology not configured (caller proceeds WITHOUT
        /// ontology context — graceful degradation, NOT a hard block, per spec
        /// soft-gate decision).
        /// </summary>
        public async Task<TData<OntologyImpactContext>> BuildImpactContextAsync(
            string projectName, string changeText)
        {
            var result = new TData<OntologyImpactContext>();
            try
            {
                // 1. Get triples (handles hand-written YAML via Python CLI fallback).
                var triplesResult = await GetTriplesAsync(projectName);
                if (triplesResult.Tag != 1 || triplesResult.Data == null || triplesResult.Data.Count == 0)
                {
                    result.Tag = 0;
                    result.Message = triplesResult.Message ?? $"No triples for project '{projectName}'";
                    return result;
                }

                var triples = triplesResult.Data;
                var context = new OntologyImpactContext();

                // 2. Extract candidate entity names from triple subjects + objects.
                var allNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var triple in triples)
                {
                    if (triple.TryGetValue("subject", out var subj) && subj is string s && !string.IsNullOrEmpty(s))
                        allNames.Add(s);
                    if (triple.TryGetValue("object", out var obj) && obj is string o && !string.IsNullOrEmpty(o))
                        allNames.Add(o);
                }

                // 3. Match entity names against changeText (case-insensitive Contains).
                //    Skip very short names (< 3 chars) to avoid false positives on
                //    common substrings like "Id" or "UI".
                if (!string.IsNullOrEmpty(changeText))
                {
                    foreach (var name in allNames)
                    {
                        if (name.Length < 3) continue;
                        if (changeText.IndexOf(name, StringComparison.OrdinalIgnoreCase) >= 0)
                        {
                            context.AffectedEntities.Add(name);
                        }
                    }
                }

                // 4. Collect related triples (triples mentioning affected entities).
                var affectedSet = new HashSet<string>(context.AffectedEntities, StringComparer.OrdinalIgnoreCase);
                foreach (var triple in triples)
                {
                    var subj = triple.TryGetValue("subject", out var sv) ? sv as string : null;
                    var obj = triple.TryGetValue("object", out var ov) ? ov as string : null;
                    if ((subj != null && affectedSet.Contains(subj)) ||
                        (obj != null && affectedSet.Contains(obj)))
                    {
                        context.RelatedTriples.Add(triple);
                    }
                }

                // 5. Build ontology summary (human-readable text for LLM context).
                context.OntologySummary = BuildOntologySummary(triples, allNames);

                result.Data = context;
                result.Tag = 1;
                result.Message = $"Impact context: {context.AffectedEntities.Count} affected entities, " +
                                 $"{context.RelatedTriples.Count} related triples (of {triples.Count} total)";
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"BuildImpactContext failed: {ex.Message}";
                LogHelper.Error($"[Ontology-Impact] project='{projectName}', error={ex.Message}");
            }
            return result;
        }

        /// <summary>
        /// Build a human-readable ontology summary for LLM context injection.
        /// Format: entity list + relationship summary, capped at 50 triples to
        /// limit token consumption.
        /// </summary>
        private static string BuildOntologySummary(
            List<Dictionary<string, object>> triples, HashSet<string> allNames)
        {
            var sb = new System.Text.StringBuilder();
            sb.AppendLine("=== Ontology Context ===");
            sb.AppendLine($"Entities ({allNames.Count}): {string.Join(", ", allNames.OrderBy(n => n))}");
            sb.AppendLine($"Relationships ({triples.Count}):");
            foreach (var triple in triples.Take(50))
            {
                var subj = triple.TryGetValue("subject", out var s) ? s as string : "?";
                var pred = triple.TryGetValue("predicate", out var p) ? p as string : "?";
                var obj = triple.TryGetValue("object", out var o) ? o as string : "?";
                sb.AppendLine($"  {subj} --{pred}--> {obj}");
            }
            if (triples.Count > 50)
            {
                sb.AppendLine($"  ... ({triples.Count - 50} more, truncated to limit tokens)");
            }
            return sb.ToString();
        }
    }

    /// <summary>
    /// Ontology impact context for breaking-change analysis (混合方案: C# 预筛 + LLM 精判).
    /// Produced by OntologyBLL.BuildImpactContextAsync, consumed by BreakingChange
    /// handlers to inject into Dify workflow inputs.
    ///
    /// Serialization: ToDifyInputJson() produces a compact JSON string suitable for
    /// the Dify inputs dict (which requires string values).
    /// </summary>
    public class OntologyImpactContext
    {
        /// <summary>Entity names matched against the change text (C# pre-filter / 预筛).</summary>
        public List<string> AffectedEntities { get; set; } = new List<string>();

        /// <summary>Flow names matched against the change text (currently empty —
        /// core_flow names are not in triples; future enhancement can load them
        /// from ontology["core_flows"] directly).</summary>
        public List<string> AffectedFlows { get; set; } = new List<string>();

        /// <summary>Triples mentioning affected entities (for LLM precision judgment).</summary>
        public List<Dictionary<string, object>> RelatedTriples { get; set; } = new List<Dictionary<string, object>>();

        /// <summary>Human-readable ontology summary (injected into Dify prompt as context).</summary>
        public string OntologySummary { get; set; } = string.Empty;

        /// <summary>Serialize to a compact JSON string for Dify input injection.</summary>
        public string ToDifyInputJson()
        {
            return System.Text.Json.JsonSerializer.Serialize(new
            {
                affectedEntities = AffectedEntities,
                affectedFlows = AffectedFlows,
                relatedTriples = RelatedTriples.Select(t => new
                {
                    subject = t.TryGetValue("subject", out var s) ? s : null,
                    predicate = t.TryGetValue("predicate", out var p) ? p : null,
                    obj = t.TryGetValue("object", out var o) ? o : null,
                }),
                summary = OntologySummary,
            }, new System.Text.Json.JsonSerializerOptions
            {
                WriteIndented = false,
            });
        }
    }
}
