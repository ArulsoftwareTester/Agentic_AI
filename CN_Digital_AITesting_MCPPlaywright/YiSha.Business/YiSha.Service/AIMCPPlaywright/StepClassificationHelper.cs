using System;
using System.Collections.Generic;
using System.Linq;

namespace YiSha.Service.AIMCPPlaywright
{
    public static class StepClassificationHelper
    {
        public const int WORKFLOW_STEP_NO = -3;
        public const int START_STEP_NO = -2;
        public const int LOGIN_STEP_NO = -1;
        public const int END_STEP_NO = 9999;
        [Obsolete("Use TestCaseRunHistoryEntity.IsRunFromStart flag instead")]
        public const string RUN_FROM_START_SIGNAL = "-1";

        public static bool IsAuxiliaryStep(string testSteps)
        {
            if (string.IsNullOrEmpty(testSteps)) return false;
            return testSteps.Contains("Workflow formatted prompt words")
                || testSteps.StartsWith("start", StringComparison.OrdinalIgnoreCase)
                || testSteps.IndexOf("login", StringComparison.OrdinalIgnoreCase) >= 0
                || testSteps.StartsWith("end", StringComparison.OrdinalIgnoreCase)
                || IsPageLoadWaitStep(testSteps);
        }

        public static bool IsAuxiliaryStepWithOutLogin(string testSteps)
        {
            if (string.IsNullOrEmpty(testSteps)) return false;
            return testSteps.Contains("Workflow formatted prompt words")
                || testSteps.StartsWith("start", StringComparison.OrdinalIgnoreCase)
                || testSteps.StartsWith("end", StringComparison.OrdinalIgnoreCase)
                || IsPageLoadWaitStep(testSteps);
        }

        /// <summary>
        /// Detect navigation wait steps like "Wait for the page to be loaded successfully".
        /// These are auxiliary steps (no click/select/fill action) that wait for page
        /// navigation to complete. Without this, such steps are misclassified as business
        /// steps, get IsStepLock=true in LockTestCaseQueryEntity, and carry misaligned
        /// MCPToolCallInput from the next step — forming a lock-feedback misalignment loop.
        /// </summary>
        private static bool IsPageLoadWaitStep(string testSteps)
        {
            if (string.IsNullOrEmpty(testSteps)) return false;
            // Strip leading "N. " step-number prefix for accurate keyword matching
            string normalized = testSteps;
            var match = System.Text.RegularExpressions.Regex.Match(testSteps, @"^\d+\.\s*");
            if (match.Success) normalized = testSteps.Substring(match.Length);

            bool hasWait = normalized.IndexOf("wait", StringComparison.OrdinalIgnoreCase) >= 0;
            bool hasPage = normalized.IndexOf("page", StringComparison.OrdinalIgnoreCase) >= 0;
            bool hasLoad = normalized.IndexOf("load", StringComparison.OrdinalIgnoreCase) >= 0;
            // Exclude steps with action verbs — those are business steps
            bool hasActionVerb = normalized.IndexOf("click", StringComparison.OrdinalIgnoreCase) >= 0
                || normalized.IndexOf("select", StringComparison.OrdinalIgnoreCase) >= 0
                || normalized.IndexOf("fill", StringComparison.OrdinalIgnoreCase) >= 0
                || normalized.IndexOf("navigate", StringComparison.OrdinalIgnoreCase) >= 0
                || normalized.IndexOf("verify", StringComparison.OrdinalIgnoreCase) >= 0;

            return hasWait && hasPage && hasLoad && !hasActionVerb;
        }

        public static bool IsAuxiliaryStep(int stepNo)
        {
            return stepNo == WORKFLOW_STEP_NO
                || stepNo == START_STEP_NO
                || stepNo == LOGIN_STEP_NO
                || stepNo == END_STEP_NO;
        }

        public static int ClassifyStepNo(string testSteps)
        {
            if (string.IsNullOrEmpty(testSteps)) return 0;

            if (testSteps.Contains("Workflow formatted prompt words"))
                return WORKFLOW_STEP_NO;

            if (testSteps.StartsWith("start", StringComparison.OrdinalIgnoreCase))
                return START_STEP_NO;

            if (testSteps.IndexOf("login", StringComparison.OrdinalIgnoreCase) >= 0)
                return LOGIN_STEP_NO;

            if (testSteps.StartsWith("end", StringComparison.OrdinalIgnoreCase))
                return END_STEP_NO;

            return 0;
        }

        public static int CountAuxiliarySteps(IEnumerable<string> stepTexts)
        {
            return stepTexts.Count(s => IsAuxiliaryStep(s));
        }

        public static int CountAuxiliarySteps<T>(IEnumerable<T> steps, Func<T, string> getTestSteps)
        {
            int count = 0;
            foreach (var step in steps)
            {
                if (IsAuxiliaryStep(getTestSteps(step)))
                    count++;
            }
            return count;
        }
    }
}
