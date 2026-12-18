using System;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// Metadata descriptor for a builtin variable in the <see cref="BuiltinVariableManager"/> registry.
    /// Each entry defines how to detect, generate, and reverse-replace a builtin variable.
    /// </summary>
    public class BuiltinVariableInfo
    {
        /// <summary>
        /// Variable name in lowercase (e.g., "datetime", "guid", "random_n").
        /// Used as the key in lookup dictionaries and as the placeholder name inside {}.
        /// </summary>
        public string Name { get; set; }

        /// <summary>
        /// Human-readable description of what this variable represents.
        /// Used for documentation and frontend display.
        /// </summary>
        public string Description { get; set; }

        /// <summary>
        /// Example output value for documentation purposes.
        /// </summary>
        public string Example { get; set; }

        /// <summary>
        /// Regex pattern for matching resolved runtime values of this builtin variable.
        /// Used by DetectBuiltinVariableValues and ReplaceCompositeVariable.
        /// Required for non-parameterized variables; must be null for parameterized variables.
        /// </summary>
        public string DetectionPattern { get; set; }

        /// <summary>
        /// Function that generates the runtime value for this non-parameterized builtin variable.
        /// Required for non-parameterized variables; must be null for parameterized variables.
        /// </summary>
        public Func<string> ValueGenerator { get; set; }

        /// <summary>
        /// Whether this variable supports parameterized format (e.g., random_6).
        /// Parameterized variables use a prefix match instead of exact match.
        /// </summary>
        public bool IsParameterized { get; set; }

        /// <summary>
        /// For parameterized variables: the prefix that identifies the variable name (e.g., "random_").
        /// The suffix after the prefix is the parameter (e.g., "6" in "random_6").
        /// Required for parameterized variables; must be null for non-parameterized variables.
        /// </summary>
        public string ParameterPrefix { get; set; }

        /// <summary>
        /// For parameterized variables: function that generates value from the full variable name.
        /// Receives the full variable name (e.g., "random_6") and returns the generated value.
        /// Required for parameterized variables; must be null for non-parameterized variables.
        /// </summary>
        public Func<string, string> ParameterizedValueGenerator { get; set; }

        /// <summary>
        /// For parameterized variables: function that computes detection pattern from the full variable name.
        /// Receives the full variable name (e.g., "random_6") and returns the regex pattern string.
        /// Required for parameterized variables; must be null for non-parameterized variables.
        /// </summary>
        public Func<string, string> ParameterizedDetectionPatternResolver { get; set; }
    }
}
