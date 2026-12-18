using System;
using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// C# mirror of Python src/mcp_server/intent_models.py (Pydantic schema).
    /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Section 3 Phase P1 Milestone 2.
    ///
    /// Why this file exists:
    ///     IntentHint JSON had no schema contract on the C# side. The existing
    ///     IntentHintParser.Parse silently accepted any field values and ignored
    ///     unknown fields. This caused "yesterday passed, today failed" because
    ///     a producer (LLM, nl_converter, FastPath cache) could emit
    ///     {"action":"clik"} (typo) or {"targe_type":"button"} (typo) and the
    ///     parser silently produced an IntentHint with null Action / null TargetType.
    ///
    ///     This file mirrors the Python Pydantic schema's strict validation:
    ///       1. Declares allowed Literal values as const string arrays.
    ///       2. Validates flat AND nested IntentHint JSON shapes.
    ///       3. Detects unknown fields (extra="forbid" equivalent).
    ///       4. Detects invalid Literal values (typos, case mismatches).
    ///       5. Detects missing required fields (action, assertion.type).
    ///       6. Returns structured violations for diagnostics + CapabilityGap reporting.
    ///
    /// Single-source generation (Wave 1 Task 1):
    ///     The const arrays (AllowedActions / AllowedTargetTypes / etc.) and the
    ///     field-name sets (AllowedRootFields / AllowedSemanticLocatorFields / etc.)
    ///     are GENERATED into IntentHintSchema.Generated.cs (the other partial of
    ///     this class) from src/mcp_server/intent_models.py by
    ///     scripts/generate_schema_artifacts.py. DO NOT re-add them here — edit
    ///     intent_models.py and re-run the generator. Python
    ///     tests/test_schema_sync.py enforces that the generated arrays match the
    ///     LIVE Python Literal unions / Pydantic model_fields (closing the gap
    ///     where the old C#-vs-JSON test passed while both sides were stale).
    ///
    /// Usage:
    ///     var result = IntentHintValidator.Validate(jsonString);
    ///     if (!result.IsValid)
    ///     {
    ///         logger.Warn($"SCHEMA_VIOLATION: {result.GetSummary()}");
    ///         // report to CapabilityGap with RootCauseCode.SchemaViolation
    ///     }
    /// </summary>
    public static partial class IntentHintSchema
    {
        // ─────────────────────────────────────────────────────────────────────
        // Allowed Literal values + field-name sets live in IntentHintSchema.Generated.cs
        // (generated from intent_models.py). Only behavioral (non-Literal) data
        // remains hand-written here.
        // ─────────────────────────────────────────────────────────────────────

        /// <summary>Flat-to-nested field map. Mirrors normalize_flat_to_nested in intent_models.py.
        /// Key = flat field at root; Value = (nested path, nested field name).
        /// Used by IntentHintValidator to consume flat fields before strict validation.
        /// Behavioral (not a Literal mirror), so kept hand-written here; if the
        /// flat-to-nested mapping in intent_models.py changes, update this map too.</summary>
        public static readonly IReadOnlyDictionary<string, (string path, string field)> FlatToNestedMap =
            new Dictionary<string, (string, string)>
            {
                ["target_type"] = ("target", "type"),
                ["label"] = ("target.semantic_locator", "label"),
                ["value"] = ("target", "value"),
                ["context"] = ("target.semantic_locator", "context"),
                ["column"] = ("target.semantic_locator", "column"),
                ["row"] = ("target.semantic_locator", "row"),
                ["container_anchor"] = ("target.semantic_locator", "container_anchor"),
                // P-Fix-ExecutabilityContractGate: positional descriptor fields.
                // Mirrors normalize_flat_to_nested in intent_models.py. Without
                // these entries, C# IntentHintValidator treats row_spec/column_spec
                // as unknown fields (extra="forbid") → SCHEMA_VIOLATION warnings
                // pollute logs and STRICT_SCHEMA=1 runs fail.
                ["row_spec"] = ("target.semantic_locator", "row_spec"),
                ["column_spec"] = ("target.semantic_locator", "column_spec"),
            };
    }

    /// <summary>
    /// Single schema violation record. Mirrors Python SchemaError.violations list items.
    /// </summary>
    public class IntentHintViolation
    {
        /// <summary>Dot-separated field path (e.g., "target.semantic_locator.label", "assertion.type").</summary>
        public string Field { get; set; }

        /// <summary>Human-readable description of the violation.</summary>
        public string Message { get; set; }

        /// <summary>Violation type: "missing_required", "unknown_field", "invalid_literal", "type_error".</summary>
        public string Type { get; set; }

        public IntentHintViolation(string field, string message, string type)
        {
            Field = field ?? throw new ArgumentNullException(nameof(field));
            Message = message ?? throw new ArgumentNullException(nameof(message));
            Type = type ?? throw new ArgumentNullException(nameof(type));
        }

        public override string ToString() => $"[{Type}] {Field}: {Message}";
    }

    /// <summary>
    /// Result of IntentHint schema validation. Mirrors Python SchemaError structure.
    /// </summary>
    public class IntentHintValidationResult
    {
        public bool IsValid => Violations.Count == 0;

        public List<IntentHintViolation> Violations { get; } = new List<IntentHintViolation>();

        public void Add(string field, string message, string type)
        {
            Violations.Add(new IntentHintViolation(field, message, type));
        }

        /// <summary>Compact summary for log lines: "2 violation(s): [unknown_field] xxx, [invalid_literal] yyy".</summary>
        public string GetSummary()
        {
            if (IsValid) return "valid";
            var parts = Violations.Select(v => v.ToString());
            return $"{Violations.Count} violation(s): {string.Join("; ", parts)}";
        }
    }

    /// <summary>
    /// Strict IntentHint schema validator. Mirrors Python validate_intent_hint + normalize_flat_to_nested.
    ///
    /// Design:
    ///   - PURE function: does not mutate the input JObject.
    ///   - Lenient input: accepts flat AND nested shapes (normalizes first).
    ///   - Strict output: after normalization, validates against canonical schema
    ///     with extra="forbid" semantics (unknown fields → violation).
    ///   - Does NOT throw on invalid input — returns result with violations list.
    ///     Callers decide whether to fail, warn, or retry based on STRICT_SCHEMA flag.
    /// </summary>
    public static class IntentHintValidator
    {
        // Violation type constants (mirror Pydantic error types)
        public const string TypeMissingRequired = "missing_required";
        public const string TypeUnknownField = "unknown_field";
        public const string TypeInvalidLiteral = "invalid_literal";
        public const string TypeTypeError = "type_error";

        /// <summary>
        /// Validate an IntentHint JSON string. Returns result with violations list.
        /// Empty/null input returns a single missing_required violation.
        /// Invalid JSON returns a single type_error violation.
        /// </summary>
        public static IntentHintValidationResult Validate(string json)
        {
            var result = new IntentHintValidationResult();

            if (string.IsNullOrWhiteSpace(json))
            {
                result.Add("__root__", "IntentHint JSON is null or empty", TypeMissingRequired);
                return result;
            }

            JObject jo;
            try
            {
                jo = JObject.Parse(json);
            }
            catch (Exception ex)
            {
                result.Add("__root__", $"Invalid JSON: {ex.Message}", TypeTypeError);
                return result;
            }

            return Validate(jo);
        }

        /// <summary>
        /// Validate a JObject as IntentHint. Returns result with violations list.
        /// Does NOT mutate the input.
        /// </summary>
        public static IntentHintValidationResult Validate(JObject input)
        {
            if (input == null) throw new ArgumentNullException(nameof(input));
            var result = new IntentHintValidationResult();

            // Step 1: Normalize flat → nested (mirror normalize_flat_to_nested)
            // Use deep clone to avoid mutation.
            var normalized = (JObject)input.DeepClone();
            NormalizeFlatToNested(normalized);

            // Step 2: Validate root level
            ValidateRoot(normalized, result);

            // Step 3: Validate target block (if present)
            var target = normalized["target"] as JObject;
            if (target != null)
            {
                ValidateTarget(target, result);
            }

            // Step 4: Validate assertion block (if present)
            var assertion = normalized["assertion"] as JObject;
            if (assertion != null)
            {
                ValidateAssertion(assertion, result);
            }

            return result;
        }

        // ─────────────────────────────────────────────────────────────────────
        // Normalization (mirror Python normalize_flat_to_nested)
        // ─────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Normalize flat fields (target_type, label, value, context, column, row,
        /// container_anchor) into nested target.semantic_locator structure.
        /// Mutates the input JObject in place (caller passes a deep clone).
        /// Mirrors normalize_flat_to_nested in intent_models.py.
        /// </summary>
        internal static void NormalizeFlatToNested(JObject root)
        {
            // Ensure target + semantic_locator containers exist
            var target = root.SafeEnsureObject("target");
            var sem = target.SafeEnsureObject("semantic_locator");

            // For each flat field: move into nested IF nested is empty; always remove from root.
            MoveFlatField(root, "target_type", target, "type");
            MoveFlatField(root, "label", sem, "label");
            MoveFlatField(root, "value", target, "value");
            MoveFlatField(root, "context", sem, "context");
            MoveFlatField(root, "column", sem, "column");
            MoveFlatField(root, "row", sem, "row");
            MoveFlatField(root, "container_anchor", sem, "container_anchor");
            // P-Fix-ExecutabilityContractGate: positional descriptor fields.
            MoveFlatField(root, "row_spec", sem, "row_spec");
            MoveFlatField(root, "column_spec", sem, "column_spec");

            // If target object is now empty (wasn't there originally and no flat moved in),
            // remove it to keep schema clean. (Already-empty target was added above; harmless.)
        }

        private static void MoveFlatField(JObject root, string flatName, JObject nestedParent, string nestedName)
        {
            var flatToken = root[flatName];
            if (flatToken == null) return;

            // Move only if nested is absent/null
            var existing = nestedParent[nestedName];
            if (existing == null || existing.Type == JTokenType.Null)
            {
                nestedParent[nestedName] = flatToken.DeepClone();
            }
            // Always remove flat from root (prevents extra="forbid" violation)
            root.Remove(flatName);
        }

        // ─────────────────────────────────────────────────────────────────────
        // Per-level validation
        // ─────────────────────────────────────────────────────────────────────

        private static void ValidateRoot(JObject root, IntentHintValidationResult result)
        {
            // Check unknown fields (extra="forbid")
            foreach (var prop in root.Properties())
            {
                if (!IntentHintSchema.AllowedRootFields.Contains(prop.Name))
                {
                    result.Add(prop.Name, $"Unknown field '{prop.Name}' at root", TypeUnknownField);
                }
            }

            // Check required: action
            var actionToken = root["action"];
            if (actionToken == null || actionToken.Type == JTokenType.Null)
            {
                result.Add("action", "'action' is required", TypeMissingRequired);
            }
            else if (actionToken.Type != JTokenType.String)
            {
                result.Add("action", $"Expected string, got {actionToken.Type}", TypeTypeError);
            }
            else
            {
                var actionVal = actionToken.Value<string>();
                if (!IntentHintSchema.AllowedActions.Contains(actionVal))
                {
                    result.Add("action", $"'{actionVal}' is not a valid action. Allowed: {string.Join(", ", IntentHintSchema.AllowedActions)}", TypeInvalidLiteral);
                }
            }
        }

        private static void ValidateTarget(JObject target, IntentHintValidationResult result)
        {
            // Check unknown fields
            foreach (var prop in target.Properties())
            {
                if (!IntentHintSchema.AllowedTargetFields.Contains(prop.Name))
                {
                    result.Add($"target.{prop.Name}", $"Unknown field '{prop.Name}' in target", TypeUnknownField);
                }
            }

            // Validate target.type (Literal)
            var typeToken = target["type"];
            if (typeToken != null && typeToken.Type == JTokenType.String)
            {
                var typeVal = typeToken.Value<string>();
                if (!IntentHintSchema.AllowedTargetTypes.Contains(typeVal))
                {
                    result.Add("target.type", $"'{typeVal}' is not a valid target_type. Allowed: {string.Join(", ", IntentHintSchema.AllowedTargetTypes)}", TypeInvalidLiteral);
                }
            }

            // Validate target.semantic_locator (recursive)
            var sem = target["semantic_locator"] as JObject;
            if (sem != null)
            {
                ValidateSemanticLocator(sem, result);
            }
        }

        private static void ValidateSemanticLocator(JObject sem, IntentHintValidationResult result)
        {
            // Check unknown fields
            foreach (var prop in sem.Properties())
            {
                if (!IntentHintSchema.AllowedSemanticLocatorFields.Contains(prop.Name))
                {
                    result.Add($"target.semantic_locator.{prop.Name}", $"Unknown field '{prop.Name}' in semantic_locator", TypeUnknownField);
                }
            }

            // Validate context (Literal)
            var ctxToken = sem["context"];
            if (ctxToken != null && ctxToken.Type == JTokenType.String)
            {
                var ctxVal = ctxToken.Value<string>();
                if (!IntentHintSchema.AllowedContexts.Contains(ctxVal))
                {
                    result.Add("target.semantic_locator.context", $"'{ctxVal}' is not a valid context. Allowed: {string.Join(", ", IntentHintSchema.AllowedContexts)}", TypeInvalidLiteral);
                }
            }

            // P-Fix-ExecutabilityContractGate: validate row_spec (Literal).
            // Catches typos like "firt" / "frist" that would silently fall
            // through to the table executor's "first" default.
            var rowSpecToken = sem["row_spec"];
            if (rowSpecToken != null && rowSpecToken.Type == JTokenType.String)
            {
                var rowSpecVal = rowSpecToken.Value<string>();
                if (!IntentHintSchema.AllowedRowSpecValues.Contains(rowSpecVal))
                {
                    result.Add("target.semantic_locator.row_spec", $"'{rowSpecVal}' is not a valid row_spec. Allowed: {string.Join(", ", IntentHintSchema.AllowedRowSpecValues)}", TypeInvalidLiteral);
                }
            }

            // P-Fix-ExecutabilityContractGate: validate column_spec (Literal).
            var colSpecToken = sem["column_spec"];
            if (colSpecToken != null && colSpecToken.Type == JTokenType.String)
            {
                var colSpecVal = colSpecToken.Value<string>();
                if (!IntentHintSchema.AllowedColumnSpecValues.Contains(colSpecVal))
                {
                    result.Add("target.semantic_locator.column_spec", $"'{colSpecVal}' is not a valid column_spec. Allowed: {string.Join(", ", IntentHintSchema.AllowedColumnSpecValues)}", TypeInvalidLiteral);
                }
            }

            // Validate container_anchor (recursive)
            var anchor = sem["container_anchor"] as JObject;
            if (anchor != null)
            {
                ValidateContainerAnchor(anchor, result);
            }
        }

        private static void ValidateContainerAnchor(JObject anchor, IntentHintValidationResult result)
        {
            // Check unknown fields
            foreach (var prop in anchor.Properties())
            {
                if (!IntentHintSchema.AllowedContainerAnchorFields.Contains(prop.Name))
                {
                    result.Add($"target.semantic_locator.container_anchor.{prop.Name}", $"Unknown field '{prop.Name}' in container_anchor", TypeUnknownField);
                }
            }
            // All container_anchor fields are Optional[str] — no Literal check, no required.
        }

        private static void ValidateAssertion(JObject assertion, IntentHintValidationResult result)
        {
            // Check unknown fields
            foreach (var prop in assertion.Properties())
            {
                if (!IntentHintSchema.AllowedAssertionFields.Contains(prop.Name))
                {
                    result.Add($"assertion.{prop.Name}", $"Unknown field '{prop.Name}' in assertion", TypeUnknownField);
                }
            }

            // Check required: type
            var typeToken = assertion["type"];
            if (typeToken == null || typeToken.Type == JTokenType.Null)
            {
                result.Add("assertion.type", "'type' is required in assertion", TypeMissingRequired);
            }
            else if (typeToken.Type != JTokenType.String)
            {
                result.Add("assertion.type", $"Expected string, got {typeToken.Type}", TypeTypeError);
            }
            else
            {
                var typeVal = typeToken.Value<string>();
                if (!IntentHintSchema.AllowedAssertionTypes.Contains(typeVal))
                {
                    result.Add("assertion.type", $"'{typeVal}' is not a valid assertion type. Allowed: {string.Join(", ", IntentHintSchema.AllowedAssertionTypes)}", TypeInvalidLiteral);
                }
            }

            // Validate operator (Literal)
            var opToken = assertion["operator"];
            if (opToken != null && opToken.Type == JTokenType.String)
            {
                var opVal = opToken.Value<string>();
                if (!IntentHintSchema.AllowedOperators.Contains(opVal))
                {
                    result.Add("assertion.operator", $"'{opVal}' is not a valid operator. Allowed: {string.Join(", ", IntentHintSchema.AllowedOperators)}", TypeInvalidLiteral);
                }
            }
        }
    }

    /// <summary>
    /// JObject extension helpers for safe nested object access.
    /// </summary>
    internal static class JObjectExtensions
    {
        /// <summary>
        /// Get the property as JObject, or create+attach an empty JObject if missing/null.
        /// Returns the (possibly newly created) JObject.
        /// </summary>
        public static JObject SafeEnsureObject(this JObject parent, string propertyName)
        {
            var token = parent[propertyName];
            if (token is JObject jo) return jo;
            var newObj = new JObject();
            parent[propertyName] = newObj;
            return newObj;
        }
    }
}
