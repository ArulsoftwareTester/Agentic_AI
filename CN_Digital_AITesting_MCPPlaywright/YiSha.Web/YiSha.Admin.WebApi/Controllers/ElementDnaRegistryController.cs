using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Microsoft.AspNetCore.Mvc;
using YamlDotNet.Serialization;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// Element DNA Registry — read-only API for the human-maintained YAML catalog of
    /// dynamic-text control localization strategies (spec: element-dna-registry).
    ///
    /// DNA (Dynamic Natural Anchor) stores static localization strategy chains for
    /// controls that semantic_locator fields cannot locate (e.g. project switcher
    /// whose trigger text changes with the current selection). The YAML files are
    /// maintained by humans and promoted from per_project after manual review, so
    /// this controller exposes only read endpoints plus a cache-reload action —
    /// no CRUD (edits happen in the YAML files on disk).
    ///
    /// Endpoints:
    ///   GET  /api/elementdna/list?project=testing_coworker
    ///        — list DNA elements from the project YAML (falls back to "global")
    ///   GET  /api/elementdna/get?id=project_selector&amp;project=testing_coworker
    ///        — single DNA element by id
    ///   POST /api/elementdna/reload
    ///        — clear in-memory cache (next access re-reads from disk)
    ///
    /// Auth: the global AuthorizeFilterAttribute (registered in Startup) enforces JWT
    /// on every controller — do NOT add [AllowAnonymous] here.
    ///
    /// Response format mirrors ElementAliasDictionaryController: Tag=1 success,
    /// Tag=0 failure, Message holds the human-readable reason.
    ///
    /// Storage: &lt;repo_root&gt;/CN_Digital_AITesting_MCPPlaywrightCMP/scripts/semantic_harness/_00_config/element_dna/{project}.yaml
    /// Path resolution priority:
    ///   1. env var DNA_REPO_ROOT (points to the repo root containing both sub-projects)
    ///   2. walk up from GlobalContext.HostingEnvironment.ContentRootPath looking for a
    ///      sibling directory named "CN_Digital_AITesting_MCPPlaywrightCMP"
    ///   3. fall back to a relative path from ContentRootPath (last resort)
    /// </summary>
    [Route("api/elementdna")]
    [ApiController]
    public class ElementDnaRegistryController : ControllerBase
    {
        /// <summary>
        /// GET /api/elementdna/list?project=testing_coworker
        /// Returns the elements array from the project DNA YAML. Falls back to "global"
        /// when project is omitted. Returns Tag=0 when the YAML file is missing or invalid.
        /// </summary>
        [HttpGet("list")]
        public TData<List<Dictionary<string, object>>> List([FromQuery] string project)
        {
            try
            {
                var safeProject = NormalizeProject(project);
                var doc = DnaYamlLoader.Load(safeProject);
                if (doc == null)
                {
                    return new TData<List<Dictionary<string, object>>>
                    {
                        Tag = 0,
                        Message = $"DNA YAML not found for project '{safeProject}'"
                    };
                }

                return new TData<List<Dictionary<string, object>>>
                {
                    Tag = 1,
                    Total = doc.Elements.Count,
                    Data = doc.Elements,
                    Description = $"project={safeProject}, version={doc.Version}, last_updated={doc.LastUpdated}"
                };
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[ElementDna-List] project='{project}', error={ex.Message}");
                return new TData<List<Dictionary<string, object>>>
                {
                    Tag = 0,
                    Message = $"Failed to load DNA list: {ex.Message}"
                };
            }
        }

        /// <summary>
        /// GET /api/elementdna/get?id=project_selector&amp;project=testing_coworker
        /// Returns a single DNA element by id (case-insensitive match on the element's
        /// "id" field). Returns Tag=0 when the element or the project YAML is not found.
        /// </summary>
        [HttpGet("get")]
        public TData<Dictionary<string, object>> Get([FromQuery] string id, [FromQuery] string project)
        {
            if (string.IsNullOrWhiteSpace(id))
            {
                return new TData<Dictionary<string, object>> { Tag = 0, Message = "id is required" };
            }

            try
            {
                var safeProject = NormalizeProject(project);
                var doc = DnaYamlLoader.Load(safeProject);
                if (doc == null)
                {
                    return new TData<Dictionary<string, object>>
                    {
                        Tag = 0,
                        Message = $"DNA YAML not found for project '{safeProject}'"
                    };
                }

                var element = doc.Elements.FirstOrDefault(e =>
                    e.TryGetValue("id", out var idVal) &&
                    string.Equals(idVal?.ToString(), id, StringComparison.OrdinalIgnoreCase));

                if (element == null)
                {
                    return new TData<Dictionary<string, object>>
                    {
                        Tag = 0,
                        Message = $"DNA element '{id}' not found in project '{safeProject}'"
                    };
                }

                return new TData<Dictionary<string, object>>
                {
                    Tag = 1,
                    Data = element,
                    Description = $"project={safeProject}, version={doc.Version}"
                };
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[ElementDna-Get] id='{id}', project='{project}', error={ex.Message}");
                return new TData<Dictionary<string, object>>
                {
                    Tag = 0,
                    Message = $"Failed to load DNA element: {ex.Message}"
                };
            }
        }

        /// <summary>
        /// POST /api/elementdna/reload
        /// Clears the in-memory cache so the next list/get call re-reads the YAML from
        /// disk. Use this after a human edits the YAML file to pick up changes without
        /// restarting the backend.
        /// </summary>
        [HttpPost("reload")]
        public TData Reload()
        {
            try
            {
                var cleared = DnaYamlLoader.ClearCache();
                return new TData
                {
                    Tag = 1,
                    Message = $"DNA cache cleared ({cleared} project(s) evicted). Next access will re-read from disk."
                };
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[ElementDna-Reload] error={ex.Message}");
                return new TData { Tag = 0, Message = $"Failed to reload DNA cache: {ex.Message}" };
            }
        }

        // ---- Helpers ----

        /// <summary>
        /// Normalize the project query param into a safe YAML filename stem.
        /// Default: "global". The result is validated against a strict allow-list pattern
        /// (alphanumeric + underscore + hyphen) to prevent path traversal via "../".
        /// </summary>
        private static string NormalizeProject(string project)
        {
            var p = (project ?? string.Empty).Trim().ToLowerInvariant();
            if (string.IsNullOrEmpty(p))
            {
                p = "global";
            }

            foreach (var ch in p)
            {
                if (!(char.IsLetterOrDigit(ch) || ch == '_' || ch == '-'))
                {
                    throw new InvalidOperationException(
                        $"Invalid project name '{project}': only alphanumeric characters, underscores, and hyphens are allowed.");
                }
            }

            return p;
        }

        // ---- In-memory cache + YAML loader ----

        // NOTE: _cache is a static ConcurrentDictionary, which is process-local.
        // In multi-instance deployment (e.g. Azure App Service with multiple workers),
        // each instance maintains its own cache. The "Reload from Disk" endpoint only
        // clears the local cache; other instances will still serve stale data until
        // their cache expires (currently no TTL — see TODO below).
        //
        // TODO (Wave 4): Consider migrating to IDistributedCache (Redis) for multi-instance.
        // For now, single-instance deployment is assumed.
        private static class DnaYamlLoader
        {
            private static readonly ConcurrentDictionary<string, DnaDocument> _cache =
                new ConcurrentDictionary<string, DnaDocument>(StringComparer.OrdinalIgnoreCase);

            private static readonly IDeserializer _yamlDeserializer = new DeserializerBuilder().Build();

            /// <summary>
            /// Load (and cache) the DNA document for the given project.
            /// Returns null when the YAML file does not exist (so the caller can return
            /// a Tag=0 "not found" response). Throws on YAML parse errors.
            ///
            /// Implementation note: avoids ConcurrentDictionary.GetOrAdd with a null-returning
            /// valueFactory because .NET Core 3.0+ throws ArgumentNullException when the
            /// factory returns null. Uses TryGetValue + explicit indexer assignment instead,
            /// and does NOT cache null results (so a later file creation is picked up on
            /// the next call, or via the reload endpoint).
            /// </summary>
            public static DnaDocument Load(string project)
            {
                if (_cache.TryGetValue(project, out var cached) && cached != null)
                {
                    return cached;
                }

                var doc = LoadFromDisk(project);
                if (doc != null)
                {
                    // Only cache non-null results. Null (file missing) is not cached so
                    // that a later file creation is picked up without requiring a reload.
                    _cache[project] = doc;
                }
                return doc;
            }

            /// <summary>
            /// Read and parse the DNA YAML for the given project from disk.
            /// Returns null when the YAML file does not exist. Throws on YAML parse errors.
            /// </summary>
            private static DnaDocument LoadFromDisk(string project)
            {
                var filePath = ResolveYamlPath(project);
                // Use System.IO.File fully qualified: ControllerBase.File (inherited method)
                // shadows the unqualified "File" name inside this nested class.
                if (!System.IO.File.Exists(filePath))
                {
                    return null;
                }

                var yaml = System.IO.File.ReadAllText(filePath);
                var raw = _yamlDeserializer.Deserialize<object>(yaml);
                var normalized = NormalizeYamlObject(raw) as Dictionary<string, object>;
                if (normalized == null)
                {
                    throw new InvalidDataException(
                        $"DNA YAML root is not a mapping (project='{project}', file='{filePath}')");
                }

                var doc = new DnaDocument
                {
                    Version = TryGetString(normalized, "version"),
                    LastUpdated = TryGetString(normalized, "last_updated"),
                    Project = TryGetString(normalized, "project"),
                    Elements = new List<Dictionary<string, object>>()
                };

                if (normalized.TryGetValue("elements", out var elementsObj) &&
                    elementsObj is List<object> elementsList)
                {
                    foreach (var item in elementsList)
                    {
                        if (item is Dictionary<string, object> elementDict)
                        {
                            doc.Elements.Add(elementDict);
                        }
                    }
                }

                return doc;
            }

            /// <summary>
            /// Clear the entire cache. Returns the number of entries evicted.
            /// </summary>
            public static int ClearCache()
            {
                var count = _cache.Count;
                _cache.Clear();
                return count;
            }

            // ---- Path resolution ----

            /// <summary>
            /// Resolve the absolute path to the project DNA YAML file.
            /// See controller-level XML doc for the resolution priority.
            /// </summary>
            private static string ResolveYamlPath(string project)
            {
                var fileName = $"{project}.yaml";
                var relativePath = Path.Combine(
                    "CN_Digital_AITesting_MCPPlaywrightCMP",
                    "scripts", "semantic_harness", "_00_config", "element_dna", fileName);

                // 1. env var override
                var envRoot = Environment.GetEnvironmentVariable("DNA_REPO_ROOT");
                if (!string.IsNullOrEmpty(envRoot))
                {
                    return Path.Combine(envRoot, relativePath);
                }

                // 2. Walk up from ContentRootPath to find the CN_Digital_AITesting_MCPPlaywrightCMP marker
                var startDir = GlobalContext.HostingEnvironment?.ContentRootPath ?? AppContext.BaseDirectory;
                var dir = new DirectoryInfo(startDir);
                while (dir != null)
                {
                    var candidate = Path.Combine(dir.FullName, relativePath);
                    // Found the file directly — return immediately.
                    if (System.IO.File.Exists(candidate))
                    {
                        return candidate;
                    }
                    // Found the marker directory — return the path even if the file does not
                    // exist yet (caller checks File.Exists and returns a clean "not found").
                    var markerDir = Path.Combine(dir.FullName, "CN_Digital_AITesting_MCPPlaywrightCMP");
                    if (Directory.Exists(markerDir))
                    {
                        return candidate;
                    }
                    dir = dir.Parent;
                }

                // 3. Last resort: relative to the start directory.
                return Path.Combine(startDir, relativePath);
            }

            // ---- YAML normalization helpers ----

            /// <summary>
            /// Recursively normalize YamlDotNet's default containers
            /// (Dictionary&lt;object, object&gt;, List&lt;object&gt;) into JSON-friendly
            /// containers (Dictionary&lt;string, object&gt;, List&lt;object&gt;) so the
            /// Newtonsoft.Json serializer can emit clean output without object keys.
            ///
            /// Leaf scalar strings are also coerced to double/bool/int when they match
            /// those formats. YamlDotNet's default DeserializerBuilder deserializes
            /// untyped mappings into Dictionary&lt;object, object&gt; with string leaves
            /// (even for YAML scalars like 0.9 / true / 42). Without this coercion the
            /// frontend receives "0.9" as a JSON string, which crashes
            /// renderConfidence(v.toFixed) and makes confidence thresholds unreachable.
            /// </summary>
            private static object NormalizeYamlObject(object obj)
            {
                if (obj is IDictionary<object, object> dict)
                {
                    var result = new Dictionary<string, object>();
                    foreach (var kv in dict)
                    {
                        result[kv.Key?.ToString() ?? string.Empty] = NormalizeYamlObject(kv.Value);
                    }
                    return result;
                }

                if (obj is IList<object> list)
                {
                    var result = new List<object>(list.Count);
                    foreach (var item in list)
                    {
                        result.Add(NormalizeYamlObject(item));
                    }
                    return result;
                }

                // Coerce scalar strings to their typed equivalents so JSON consumers
                // receive numbers/booleans instead of strings. This is critical for
                // fields like confidence (0.9), needs_human_review (true), and
                // numeric counts — without this, frontend numeric ops crash.
                // Use InvariantCulture so date strings (e.g. "2026-08-18") are NOT
                // misparsed as numbers in locales that accept '-' as a numeric separator.
                if (obj is string s)
                {
                    if (bool.TryParse(s, out var b)) return b;
                    if (int.TryParse(s, System.Globalization.NumberStyles.Integer,
                        System.Globalization.CultureInfo.InvariantCulture, out var i)) return i;
                    if (double.TryParse(s, System.Globalization.NumberStyles.Float,
                        System.Globalization.CultureInfo.InvariantCulture, out var d)) return d;
                }

                return obj;
            }

            private static string TryGetString(Dictionary<string, object> dict, string key)
            {
                if (dict.TryGetValue(key, out var val) && val != null)
                {
                    return val.ToString();
                }
                return null;
            }
        }

        /// <summary>
        /// In-memory representation of a parsed DNA YAML document.
        /// Only the top-level metadata fields are strongly typed; the elements array
        /// keeps its full Dictionary&lt;string, object&gt; shape so the API returns the
        /// YAML content verbatim (dom_signature, localization_strategies, params_schema,
        /// maintenance, etc.) without a brittle 1:1 C# model.
        /// </summary>
        private class DnaDocument
        {
            public string Version { get; set; }
            public string LastUpdated { get; set; }
            public string Project { get; set; }
            public List<Dictionary<string, object>> Elements { get; set; }
        }
    }
}
