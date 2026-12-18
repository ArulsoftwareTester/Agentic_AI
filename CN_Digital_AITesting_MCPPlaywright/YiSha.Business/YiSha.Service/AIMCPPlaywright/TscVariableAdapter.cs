using System;
using System.Collections.Generic;
using System.Text;
using Newtonsoft.Json;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Adapter for TSC (TestStepComplete) Base64 encode/decode.
    /// Strips variable contract fields (parameter, contractType) on decode for
    /// backward compatibility with old TSC data. Ensures no variable fields on
    /// encode for new TSC data.
    /// Phase B migration: variable contracts moved to TestCaseVariable table.
    ///
    /// TSC JSON shape: { "steps": [ { "step_no":1, "action":"...", "expectation":"...",
    ///   "parameter":"...", "contractType":1, "mcptool":"...", "lockedStepScript":"...",
    ///   "intent_hint":{...} }, ... ] }
    /// TestStepEntity is the wrapper { steps: [...] }; TestCaseSteps is each item.
    ///
    /// NOTE (Phase B): This type lives in the YiSha.Service assembly so that all TSC
    /// decode/encode call sites (including those in YiSha.Service, which cannot reference
    /// YiSha.Business without creating a circular project dependency) can use it. The
    /// namespace is intentionally kept as YiSha.Business.AIMCPPlaywright for stability.
    /// </summary>
    public static class TscVariableAdapter
    {
        /// <summary>
        /// Decode TSC Base64 and strip variable fields (for backward compat with old data).
        /// Variable fields (parameter, contractType) are stripped because they now live
        /// in TestCaseVariableEntity table (Phase B migration).
        /// Returns the list of TestCaseSteps (the inner "steps" array of the wrapper).
        /// </summary>
        public static List<TestCaseSteps> DecodeAndStripVariables(string base64Tsc)
        {
            if (string.IsNullOrEmpty(base64Tsc))
            {
                return new List<TestCaseSteps>();
            }

            try
            {
                var json = Encoding.UTF8.GetString(Convert.FromBase64String(base64Tsc));
                var wrapper = JsonConvert.DeserializeObject<TestStepEntity>(json);
                var steps = wrapper?.steps ?? new List<TestCaseSteps>();

                foreach (var step in steps)
                {
                    step.parameter = null;
                    step.contractType = null;
                }

                return steps;
            }
            catch (Exception)
            {
                // Malformed Base64 or JSON — return empty list gracefully
                return new List<TestCaseSteps>();
            }
        }

        /// <summary>
        /// Encode steps to TSC Base64, ensuring no variable fields are included.
        /// Variable fields are stripped before encoding because they now live
        /// in TestCaseVariableEntity table (Phase B migration).
        /// Accepts the inner steps list and wraps it in TestStepEntity before encoding
        /// to preserve the { "steps": [...] } TSC JSON shape.
        /// </summary>
        public static string EncodeWithoutVariables(List<TestCaseSteps> steps)
        {
            if (steps == null || steps.Count == 0)
            {
                return Convert.ToBase64String(Encoding.UTF8.GetBytes("{\"steps\":[]}"));
            }

            foreach (var step in steps)
            {
                step.parameter = null;
                step.contractType = null;
            }

            var wrapper = new TestStepEntity { steps = steps };
            var json = JsonConvert.SerializeObject(wrapper);
            return Convert.ToBase64String(Encoding.UTF8.GetBytes(json));
        }
    }
}
