using System;
using System.Collections.Generic;
using System.Text;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    public class TemplatePreservingProcessor : IVariableProcessor
    {
        public Task<VariableProcessingResult> ProcessAsync(VariableProcessingContext context)
        {
            string content = context.Content ?? string.Empty;

            if (string.IsNullOrEmpty(content))
            {
                string fallback = WrapPlainTextAsTestStepEntity(context.TestCaseDetail ?? string.Empty);
                return Task.FromResult(VariableProcessingResult.Ok(fallback));
            }

            // For locked test cases, preserve the content as is (it's a locked script, not JSON)
            if (context.IsLockQuery)
            {
                return Task.FromResult(VariableProcessingResult.Ok(content));
            }

            if (IsValidBase64Json(content))
            {
                return Task.FromResult(VariableProcessingResult.Ok(content));
            }

            string wrapped = WrapPlainTextAsTestStepEntity(content);
            return Task.FromResult(VariableProcessingResult.Ok(wrapped));
        }

        private bool IsValidBase64Json(string content)
        {
            if (string.IsNullOrEmpty(content))
                return false;
            try
            {
                byte[] bytes = Convert.FromBase64String(content);
                string decoded = Encoding.UTF8.GetString(bytes);
                return decoded.TrimStart().StartsWith("{") || decoded.TrimStart().StartsWith("[");
            }
            catch
            {
                return false;
            }
        }

        private string WrapPlainTextAsTestStepEntity(string plainText)
        {
            if (string.IsNullOrEmpty(plainText))
            {
                // Phase B: use TscVariableAdapter to encode without variable contract fields.
                return TscVariableAdapter.EncodeWithoutVariables(new List<TestCaseSteps>());
            }

            var steps = new List<TestCaseSteps>
            {
                new TestCaseSteps { action = plainText, step_no = 1, expectation = "" }
            };
            // Phase B: use TscVariableAdapter to encode without variable contract fields.
            return TscVariableAdapter.EncodeWithoutVariables(steps);
        }
    }
}
