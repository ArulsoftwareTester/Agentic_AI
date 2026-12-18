using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using YiSha.Util;
using System.Threading;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// Builtin variable manager — SINGLE SOURCE OF TRUTH for all deterministic/builtin variables.
    /// </summary>
    /// <remarks>
    /// Supported builtin variables:
    /// - {datetime}     - Full ISO timestamp (yyyy-MM-ddTHH:mm:ss.fff)
    /// - {date}         - Date (yyyy-MM-dd)
    /// - {time}         - Time (HH:mm:ss)
    /// - {timestamp}    - Unix timestamp in seconds
    /// - {timestamp_ms} - Unix timestamp in milliseconds
    /// - {guid}         - Random GUID with hyphens
    /// - {uuid}         - Random UUID without hyphens
    /// - {random}       - Random number (0-999999)
    /// - {random_n}     - Parameterized random number (e.g., {random_6} = 6-digit random)
    ///
    /// To add a new builtin variable, see the step-by-step guide at the end of this file.
    /// </remarks>
    public class BuiltinVariableManager
    {
        /// <summary>
        /// Singleton instance for shared access without DI.
        /// BuiltinVariableManager is stateless — all data is static readonly, so sharing is safe.
        /// </summary>
        public static readonly BuiltinVariableManager Instance = new BuiltinVariableManager();

        private static readonly AsyncLocal<long> _currentSuiteId = new AsyncLocal<long>();
        private static readonly ConcurrentDictionary<string, ConcurrentDictionary<string, string>> _suiteBuiltinCache = new ConcurrentDictionary<string, ConcurrentDictionary<string, string>>();

        private static readonly Regex PlaceholderRegex = new Regex(@"\{([^{}\s][^{}]*)\}", RegexOptions.Compiled);

        /// <summary>
        /// Unified builtin variable registry — SINGLE SOURCE OF TRUTH.
        /// ===heyssion====When adding a new builtin variable, ONLY this list needs to be updated.
        /// See "Adding a New Builtin Variable" steps at the end of this file.
        /// </summary>
        private static readonly List<BuiltinVariableInfo> BuiltinVariableRegistry = new List<BuiltinVariableInfo>
        {
            new BuiltinVariableInfo
            {
                Name = "datetime",
                Description = "Full ISO timestamp",
                Example = "2026-04-24T15:30:45.123",
                DetectionPattern = @"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}",
                ValueGenerator = () => DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss.fff"),
                IsParameterized = false
            },
            new BuiltinVariableInfo
            {
                Name = "date",
                Description = "Date in yyyy-MM-dd format",
                Example = "2026-04-24",
                DetectionPattern = @"\d{4}-\d{2}-\d{2}",
                ValueGenerator = () => DateTime.Now.ToString("yyyy-MM-dd"),
                IsParameterized = false
            },
            new BuiltinVariableInfo
            {
                Name = "time",
                Description = "Time in HH:mm:ss format",
                Example = "15:30:45",
                DetectionPattern = @"\d{2}:\d{2}:\d{2}",
                ValueGenerator = () => DateTime.Now.ToString("HH:mm:ss"),
                IsParameterized = false
            },
            new BuiltinVariableInfo
            {
                Name = "timestamp",
                Description = "Unix timestamp in seconds",
                Example = "1713965445",
                DetectionPattern = @"(?<!\d)\d{10}(?!\d)",
                ValueGenerator = () => ((long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds).ToString(),
                IsParameterized = false
            },
            new BuiltinVariableInfo
            {
                Name = "timestamp_ms",
                Description = "Unix timestamp in milliseconds",
                Example = "1713965445123",
                DetectionPattern = @"(?<!\d)\d{13}(?!\d)",
                ValueGenerator = () => ((long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalMilliseconds).ToString(),
                IsParameterized = false
            },
            new BuiltinVariableInfo
            {
                Name = "guid",
                Description = "Random GUID with hyphens",
                Example = "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
                DetectionPattern = @"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
                ValueGenerator = () => Guid.NewGuid().ToString(),
                IsParameterized = false
            },
            new BuiltinVariableInfo
            {
                Name = "uuid",
                Description = "Random UUID without hyphens",
                Example = "a1b2c3d4e5f67890abcdef1234567890",
                DetectionPattern = @"[0-9a-fA-F]{32}",
                ValueGenerator = () => Guid.NewGuid().ToString("N"),
                IsParameterized = false
            },
            new BuiltinVariableInfo
            {
                Name = "random",
                Description = "Random number 0-999999",
                Example = "123456",
                DetectionPattern = @"\d{1,7}",
                ValueGenerator = () => new Random().Next(0, 1000000).ToString(),
                IsParameterized = false
            },
            new BuiltinVariableInfo
            {
                Name = "random_n",
                Description = "Parameterized random number (e.g., random_6 = 6-digit random)",
                Example = "654321",
                DetectionPattern = null,
                ValueGenerator = null,
                IsParameterized = true,
                ParameterPrefix = "random_",
                ParameterizedValueGenerator = (fullName) =>
                {
                    var parts = fullName.Split('_');
                    if (parts.Length == 2 && int.TryParse(parts[1], out int digits) && digits >= 1)
                    {
                        digits = Math.Min(20, digits);
                        var random = new Random();
                        var minValue = (long)Math.Pow(10, digits - 1);
                        var maxValue = (long)Math.Pow(10, digits) - 1;
                        return random.NextInt64(minValue, maxValue).ToString();
                    }
                    return new Random().Next(100000, 999999).ToString();
                },
                ParameterizedDetectionPatternResolver = (fullName) =>
                {
                    int digitCount = 6;
                    var match = Regex.Match(fullName, @"random_(\d+)");
                    if (match.Success && int.TryParse(match.Groups[1].Value, out int parsed) && parsed >= 1)
                        digitCount = Math.Clamp(parsed, 1, 20);
                    return $@"\d{{{digitCount}}}";
                }
            }
        };

        /// <summary>
        /// Cached lookup dictionary built from BuiltinVariableRegistry (non-parameterized only).
        /// </summary>
        private static readonly Dictionary<string, BuiltinVariableInfo> BuiltinVariableLookup =
            BuiltinVariableRegistry.Where(v => !v.IsParameterized).ToDictionary(v => v.Name, v => v);

        /// <summary>
        /// Static constructor validates registry integrity at application startup.
        /// Throws InvalidOperationException if any entry is incomplete or inconsistent.
        /// </summary>
        static BuiltinVariableManager()
        {
            ValidateRegistry();
        }

        /// <summary>
        /// Validates the builtin variable registry for completeness and consistency.
        /// Called once at startup from the static constructor.
        /// Provides fail-fast behavior — incomplete registry entries are caught immediately.
        /// </summary>
        private static void ValidateRegistry()
        {
            var names = new HashSet<string>();

            foreach (var entry in BuiltinVariableRegistry)
            {
                if (string.IsNullOrEmpty(entry.Name))
                    throw new InvalidOperationException("BuiltinVariableRegistry contains an entry with a null or empty Name.");

                if (names.Contains(entry.Name))
                    throw new InvalidOperationException($"Duplicate builtin variable name: '{entry.Name}'");
                names.Add(entry.Name);

                if (!entry.IsParameterized)
                {
                    if (string.IsNullOrEmpty(entry.DetectionPattern))
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is non-parameterized but has no DetectionPattern.");
                    if (entry.ValueGenerator == null)
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is non-parameterized but has no ValueGenerator.");
                    if (entry.ParameterizedValueGenerator != null)
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is non-parameterized but has a ParameterizedValueGenerator (should be null).");
                    if (entry.ParameterizedDetectionPatternResolver != null)
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is non-parameterized but has a ParameterizedDetectionPatternResolver (should be null).");
                }
                else
                {
                    if (string.IsNullOrEmpty(entry.ParameterPrefix))
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is parameterized but has no ParameterPrefix.");
                    if (entry.DetectionPattern != null)
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is parameterized but has a static DetectionPattern (should be null).");
                    if (entry.ValueGenerator != null)
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is parameterized but has a static ValueGenerator (should be null).");
                    if (entry.ParameterizedValueGenerator == null)
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is parameterized but has no ParameterizedValueGenerator.");
                    if (entry.ParameterizedDetectionPatternResolver == null)
                        throw new InvalidOperationException($"Builtin variable '{entry.Name}' is parameterized but has no ParameterizedDetectionPatternResolver.");
                }
            }
        }

        /// <summary>
        /// Detects builtin variable placeholders in content.
        /// </summary>
        /// <param name="content">Content to scan for {variable} placeholders.</param>
        /// <returns>List of detected builtin variable names (lowercase, unique).</returns>
        public List<string> DetectBuiltinVariables(string content)
        {
            var detectedVariables = new List<string>();

            if (string.IsNullOrEmpty(content))
            {
                return detectedVariables;
            }

            try
            {
                var regex = PlaceholderRegex;
                var matches = regex.Matches(content);

                foreach (Match match in matches)
                {
                    if (match.Groups.Count > 1)
                    {
                        var variableName = match.Groups[1].Value.Trim().ToLower();

                        if (IsBuiltinVariable(variableName))
                        {
                            if (!detectedVariables.Contains(variableName))
                            {
                                detectedVariables.Add(variableName);
                            }
                        }
                    }
                }

                return detectedVariables;
            }
            catch (Exception ex)
            {
                YiSha.Util.LogHelper.Error($"Detect builtin variables failed: {ex.Message}", ex);
                return detectedVariables;
            }
        }

        public void SetSuiteContext(long suiteId)
        {
            var previousSuiteId = _currentSuiteId.Value;
            if (previousSuiteId > 0 && previousSuiteId != suiteId)
            {
                _suiteBuiltinCache.TryRemove(previousSuiteId.ToString(), out _);
            }

            _currentSuiteId.Value = suiteId;
            if (suiteId > 0)
            {
                // Fix#17: 每次设置 Suite 上下文时清空旧缓存，确保内置变量（timestamp/guid/random 等）每次 run 重新生成
                // 之前 TryAdd 不会覆盖已有缓存，导致同一 Suite 内多次 run 返回相同的 timestamp 值
                _suiteBuiltinCache.TryRemove(suiteId.ToString(), out _);
                _suiteBuiltinCache.TryAdd(suiteId.ToString(), new ConcurrentDictionary<string, string>());
            }
        }

        public void ClearSuiteContext()
        {
            _currentSuiteId.Value = 0;
        }

        public void ClearSuiteBuiltinCache(long suiteId)
        {
            _suiteBuiltinCache.TryRemove(suiteId.ToString(), out _);
        }

        /// <summary>
        /// Checks whether a variable name is a recognized builtin variable.
        /// Supports both exact match (e.g., "datetime") and prefix match for parameterized variables (e.g., "random_6").
        /// </summary>
        /// <param name="variableName">Variable name to check.</param>
        /// <returns>True if the variable name is a builtin variable.</returns>
        public bool IsBuiltinVariable(string variableName)
        {
            if (string.IsNullOrEmpty(variableName))
            {
                return false;
            }

            var lowerName = variableName.ToLower().Trim();

            if (BuiltinVariableLookup.ContainsKey(lowerName))
            {
                return true;
            }

            return BuiltinVariableRegistry.Any(v => v.IsParameterized && lowerName.StartsWith(v.ParameterPrefix));
        }

        /// <summary>
        /// Generates the runtime value for a builtin variable.
        /// For non-parameterized variables, uses the static ValueGenerator.
        /// For parameterized variables, uses the ParameterizedValueGenerator delegate.
        /// </summary>
        /// <param name="variableName">Variable name (e.g., "datetime", "random_6").</param>
        /// <returns>The generated value, or null if not a recognized builtin variable.</returns>
        public string GetBuiltinVariableValue(string variableName)
        {
            if (string.IsNullOrEmpty(variableName))
            {
                return null;
            }

            var lowerName = variableName.ToLower().Trim();

            try
            {
                if (_currentSuiteId.Value > 0)
                {
                    var suiteCache = _suiteBuiltinCache.GetValueOrDefault(_currentSuiteId.Value.ToString());
                    if (suiteCache != null && suiteCache.TryGetValue(lowerName, out var cachedValue))
                    {
                        return cachedValue;
                    }
                }

                string generatedValue = null;

                if (BuiltinVariableLookup.TryGetValue(lowerName, out var info) && info.ValueGenerator != null)
                {
                    generatedValue = info.ValueGenerator();
                }
                else
                {
                    var paramVar = BuiltinVariableRegistry.FirstOrDefault(v => v.IsParameterized && lowerName.StartsWith(v.ParameterPrefix));
                    if (paramVar != null && paramVar.ParameterizedValueGenerator != null)
                    {
                        generatedValue = paramVar.ParameterizedValueGenerator(lowerName);
                    }
                }

                if (_currentSuiteId.Value > 0 && generatedValue != null)
                {
                    var suiteCache = _suiteBuiltinCache.GetValueOrDefault(_currentSuiteId.Value.ToString());
                    if (suiteCache != null)
                    {
                        suiteCache.TryAdd(lowerName, generatedValue);
                    }
                }

                return generatedValue;
            }
            catch (Exception ex)
            {
                YiSha.Util.LogHelper.Error($"Get builtin variable value failed: VariableName={variableName}, Error={ex.Message}", ex);
                return null;
            }
        }

        /// <summary>
        /// Replaces all builtin variable placeholders in content with their runtime values.
        /// Supports nested {} structures (processes from inner to outer).
        /// Supports escaped braces: {{ and }} are treated as literal braces.
        /// </summary>
        /// <param name="content">Content with builtin variable placeholders.</param>
        /// <returns>Content with placeholders replaced by runtime values.</returns>
        public string ReplaceBuiltinVariables(string content)
        {
            if (string.IsNullOrEmpty(content))
            {
                return content;
            }

            try
            {
                string result = content;

                result = VariablePlaceholderConstants.EscapeDoubleBraces(result);

                bool hasChanges = true;
                int maxIterations = 10;
                int iteration = 0;

                while (hasChanges && iteration < maxIterations)
                {
                    hasChanges = false;
                    iteration++;

                    var regex = PlaceholderRegex;
                    var matches = regex.Matches(result);

                    for (int i = matches.Count - 1; i >= 0; i--)
                    {
                        var match = matches[i];
                        if (match.Groups.Count > 1)
                        {
                            var variableName = match.Groups[1].Value.Trim();
                            var lowerName = variableName.ToLower();

                            if (IsBuiltinVariable(lowerName))
                            {
                                var value = GetBuiltinVariableValue(lowerName);
                                if (!string.IsNullOrEmpty(value))
                                {
                                    result = result.Remove(match.Index, match.Length).Insert(match.Index, value);
                                    hasChanges = true;
                                }
                            }
                        }
                    }
                }

                result = VariablePlaceholderConstants.UnescapeDoubleBraces(result);

                return result;
            }
            catch (Exception ex)
            {
                YiSha.Util.LogHelper.Error($"Replace builtin variables failed: {ex.Message}", ex);
                return content;
            }
        }

        /// <summary>
        /// Replaces builtin variable placeholders with runtime values and records the value→name mapping.
        /// Used during forward processing to enable later reverse replacement.
        /// </summary>
        /// <param name="content">Content with builtin variable placeholders.</param>
        /// <param name="valueToNameMapping">Dictionary to populate with value→name mappings.</param>
        /// <returns>Content with placeholders replaced by runtime values.</returns>
        public string ReplaceDeterministicVariablesAndRecordMapping(
            string content,
            Dictionary<string, string> valueToNameMapping)
        {
            if (string.IsNullOrEmpty(content))
            {
                return content;
            }

            if (valueToNameMapping == null)
            {
                valueToNameMapping = new Dictionary<string, string>();
            }

            try
            {
                string result = content;
                bool hasChanges = true;
                int maxIterations = 10;
                int iteration = 0;

                while (hasChanges && iteration < maxIterations)
                {
                    hasChanges = false;
                    iteration++;

                    var regex = PlaceholderRegex;
                    var matches = regex.Matches(result);

                    for (int i = matches.Count - 1; i >= 0; i--)
                    {
                        var match = matches[i];
                        if (match.Groups.Count > 1)
                        {
                            var variableName = match.Groups[1].Value.Trim();
                            var lowerName = variableName.ToLower();

                            if (IsBuiltinVariable(lowerName))
                            {
                                var value = GetBuiltinVariableValue(lowerName);
                                if (!string.IsNullOrEmpty(value))
                                {
                                    result = result.Remove(match.Index, match.Length).Insert(match.Index, value);

                                    if (!valueToNameMapping.ContainsKey(value))
                                    {
                                        valueToNameMapping[value] = lowerName;
                                    }

                                    hasChanges = true;
                                }
                            }
                        }
                    }
                }

                return result;
            }
            catch (Exception ex)
            {
                YiSha.Util.LogHelper.Error($"Replace deterministic variables and record mapping failed: {ex.Message}", ex);
                return content;
            }
        }

        /// <summary>
        /// Restores builtin variable placeholders from runtime values.
        /// Inverse of ReplaceDeterministicVariablesAndRecordMapping.
        /// </summary>
        /// <param name="content">Content with resolved deterministic values.</param>
        /// <param name="valueToNameMapping">Value→name mapping from forward processing.</param>
        /// <returns>Content with values replaced by {variable} placeholders.</returns>
        public string RestoreDeterministicVariablePlaceholders(
            string content,
            Dictionary<string, string> valueToNameMapping)
        {
            if (string.IsNullOrEmpty(content) || valueToNameMapping == null || !valueToNameMapping.Any())
            {
                return content;
            }

            try
            {
                string result = content;

                foreach (var kvp in valueToNameMapping.OrderByDescending(x => x.Key.Length))
                {
                    if (result.Contains(kvp.Key))
                    {
                        result = result.Replace(kvp.Key, $"{{{kvp.Value}}}");
                    }
                }

                return result;
            }
            catch (Exception ex)
            {
                YiSha.Util.LogHelper.Error($"Restore deterministic variable placeholders failed: {ex.Message}", ex);
                return content;
            }
        }

        /// <summary>
        /// Returns all registered builtin variable metadata entries.
        /// Used by reverse processors to iterate over all builtin variables for detection.
        /// </summary>
        /// <returns>List of all BuiltinVariableInfo entries.</returns>
        public List<BuiltinVariableInfo> GetAllBuiltinVariables()
        {
            return BuiltinVariableRegistry.ToList();
        }

        /// <summary>
        /// Gets the detection regex pattern for a builtin variable by name.
        /// For non-parameterized variables, returns the static DetectionPattern.
        /// For parameterized variables (e.g., random_6), computes the pattern dynamically
        /// using the ParameterizedDetectionPatternResolver delegate.
        /// Returns null if the variable name is not a recognized builtin variable.
        /// </summary>
        /// <param name="variableName">The builtin variable name (e.g., "datetime", "random_6").</param>
        /// <returns>The regex pattern string, or null if not found.</returns>
        public string GetDetectionPattern(string variableName)
        {
            if (string.IsNullOrEmpty(variableName))
                return null;

            var lowerName = variableName.ToLower().Trim();

            if (BuiltinVariableLookup.TryGetValue(lowerName, out var info) && info.DetectionPattern != null)
            {
                return info.DetectionPattern;
            }

            var paramVar = BuiltinVariableRegistry.FirstOrDefault(v => v.IsParameterized && lowerName.StartsWith(v.ParameterPrefix));
            if (paramVar != null && paramVar.ParameterizedDetectionPatternResolver != null)
            {
                return paramVar.ParameterizedDetectionPatternResolver(lowerName);
            }

            return null;
        }
    }

    // =====================================================================
    // ADDING A NEW BUILTIN VARIABLE — STEP-BY-STEP GUIDE
    // =====================================================================
    //
    // To add a new builtin variable, you ONLY need to add an entry to
    // BuiltinVariableRegistry in BuiltinVariableManager.cs.
    // NO OTHER FILES need modification.
    //
    // ─────────────────────────────────────────────────────────────────────
    // CASE A: Non-parameterized variable (e.g., {email})
    // ─────────────────────────────────────────────────────────────────────
    //
    //   new BuiltinVariableInfo
    //   {
    //       Name = "email",                          // REQUIRED: lowercase
    //       Description = "Random email address",     // REQUIRED
    //       Example = "user123@test.com",             // REQUIRED
    //       DetectionPattern = @"[\w.]+@[\w.]+\.com", // REQUIRED: regex for resolved values
    //       ValueGenerator = () => $"user{new Random().Next(1000,9999)}@test.com", // REQUIRED
    //       IsParameterized = false                   // REQUIRED: must be false
    //       // Do NOT set: ParameterPrefix, ParameterizedValueGenerator,
    //       //             ParameterizedDetectionPatternResolver
    //   },
    //
    // ─────────────────────────────────────────────────────────────────────
    // CASE B: Parameterized variable (e.g., {prefix_n})
    // ─────────────────────────────────────────────────────────────────────
    //
    //   new BuiltinVariableInfo
    //   {
    //       Name = "prefix_n",                        // REQUIRED: base name with _n suffix
    //       Description = "Parameterized prefix value",// REQUIRED
    //       Example = "abc123",                       // REQUIRED
    //       DetectionPattern = null,                  // MUST be null (computed dynamically)
    //       ValueGenerator = null,                    // MUST be null (computed dynamically)
    //       IsParameterized = true,                   // REQUIRED: must be true
    //       ParameterPrefix = "prefix_",              // REQUIRED: prefix for matching
    //       ParameterizedValueGenerator = (fullName) => // REQUIRED: generates value
    //       {
    //           // Parse parameter from fullName (e.g., "prefix_5" → 5)
    //           // Return generated value string
    //       },
    //       ParameterizedDetectionPatternResolver = (fullName) => // REQUIRED: computes pattern
    //       {
    //           // Parse parameter from fullName
    //           // Return regex pattern string
    //       }
    //   },
    //
    // ─────────────────────────────────────────────────────────────────────
    // VERIFICATION — No other files need changes!
    // ─────────────────────────────────────────────────────────────────────
    //
    // ValidateRegistry() will catch missing fields at startup.
    // All downstream consumers automatically pick up the new variable:
    //   - IsBuiltinVariable()              → uses BuiltinVariableLookup / ParameterPrefix ✓
    //   - GetBuiltinVariableValue()         → uses ValueGenerator / ParameterizedValueGenerator ✓
    //   - GetDetectionPattern()             → uses DetectionPattern / ParameterizedDetectionPatternResolver ✓
    //   - GetAllBuiltinVariables()          → uses BuiltinVariableRegistry ✓
    //   - DetectBuiltinVariables()          → uses IsBuiltinVariable() ✓
    //   - ReplaceBuiltinVariables()         → uses IsBuiltinVariable() + GetBuiltinVariableValue() ✓
    //   - DetectBuiltinVariableValues()     → calls GetDetectionPattern() ✓
    //   - ReplaceCompositeVariable()        → calls GetDetectionPattern() ✓
    //   - ReverseBuiltinVariables()         → calls GetAllBuiltinVariables() + DetectBuiltinVariableValues() ✓
    //
    // ─────────────────────────────────────────────────────────────────────
    // TEST the new variable
    // ─────────────────────────────────────────────────────────────────────
    //   Forward:  {email} → user3847@test.com
    //   Reverse:  user3847@test.com → {email} (via WriteBack/GenPhase)
    //   Composite: "contact-{email}" → "contact-user3847@test.com" → "contact-{email}"
    //   IsBuiltinVariable("email") → true
    //   GetAllBuiltinVariables() → list includes email entry
    //
    // =====================================================================
}
